"""Consolidacao v2: CSV/JSONL, dedupe por place_id e diff v1 x v2."""

from __future__ import annotations

import csv
import io
import json
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from . import parse as p
from .util import atomic_write_json, atomic_write_text, haversine_km, now_iso, read_json

CAMPOS = [
    "uf", "cidade", "cidade_principal", "termo", "ordem", "nome", "categoria",
    "nota", "avaliacoes", "endereco", "bairro", "cep", "cidade_endereco",
    "uf_endereco", "municipio_confere", "telefone", "whatsapp", "whatsapp_url",
    "site", "place_id", "place_id_url", "lat", "lng", "url_maps", "detalhe",
    "pasta", "engine", "paginas", "saturado", "parada", "consulta", "tile", "dist_centro_km",
    "longe", "cidades_origem", "categorias", "foto", "url_detalhe",
]
# Place a mais disso do centro da cidade buscada provavelmente e de outro
# lugar (ex.: bairro Mirandopolis da capital na busca da cidade Mirandopolis).
LONGE_KM = 30.0


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    atomic_write_text(path, buf.getvalue(), encoding="utf-8-sig")


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    atomic_write_text(
        path,
        "".join(json.dumps(row, ensure_ascii=False, default=str) + "\n" for row in rows),
    )


def _carregar(out_dir: Path):
    cidades = []
    for pasta in sorted(x for x in out_dir.iterdir() if x.is_dir()):
        index = pasta / "index.json"
        if not index.exists():
            continue
        try:
            data = read_json(index)
        except Exception:
            continue
        cidades.append((pasta, data))
    return cidades


def _normalizar_ufs(valores: list[str] | None) -> list[str]:
    ufs: list[str] = []
    for valor in valores or []:
        uf = str(valor or "").strip().upper()
        if uf and uf not in ufs:
            ufs.append(uf)
    return ufs


def _termos_unicos(valores: list[str] | None) -> list[str]:
    """Termos sem espacos/vazios e deduplicados sem diferenciar maiusculas."""
    termos: list[str] = []
    vistos: set[str] = set()
    for valor in valores or []:
        termo = str(valor or "").strip()
        if not termo:
            continue
        chave = termo.casefold()
        if chave in vistos:
            continue
        vistos.add(chave)
        termos.append(termo)
    return termos


def _ufs_do_rotulo(out_dir: Path, uf: str) -> list[str]:
    """UFs do rotulo: 'SP+RJ' ou 'BR' (UFs da execucao anterior em _resumo.json)."""
    ufs = _normalizar_ufs(str(uf or "").split("+"))
    if "BR" not in ufs:
        return ufs
    path = out_dir / "_resumo.json"
    anterior: dict = {}
    if path.exists():
        try:
            anterior = read_json(path)
        except Exception:
            anterior = {}
    ufs = _normalizar_ufs(anterior.get("ufs") or [])
    if not ufs:
        raise SystemExit("informe ufs ou gere _resumo.json para o rótulo BR")
    return ufs


def _geo_do_endereco(geo_index: dict, cidade: str, uf_endereco, uf_linha) -> dict | None:
    """Municipio do endereco: tenta a UF do endereco e depois a UF da linha."""
    nome = p.norm(cidade)
    for uf in (uf_endereco, uf_linha):
        chave = (str(uf or "").strip().upper(), nome)
        if chave[0] and chave in geo_index:
            return geo_index[chave]
    return None


def _centroide_cidade(rows: list[dict], geo_index: dict) -> tuple[float, float] | None:
    if not rows:
        return None
    uf = rows[0].get("uf")
    nome = rows[0].get("cidade")
    entry = geo_index.get((uf, p.norm(nome)))
    if entry:
        return float(entry["lat"]), float(entry["lng"])
    coords = [(r["lat"], r["lng"]) for r in rows if r.get("lat") is not None]
    if not coords:
        return None
    return (
        statistics.median(x[0] for x in coords),
        statistics.median(x[1] for x in coords),
    )


def _escolher_principal(ocorrencias: list[dict], geo_index: dict) -> dict:
    confere = [r for r in ocorrencias if r.get("municipio_confere") is True]
    pool = confere or ocorrencias

    # prioriza ocorrencia cujo endereco aponta para o proprio municipio
    for row in pool:
        end = row.get("cidade_endereco")
        if end and _geo_do_endereco(
            geo_index, end, row.get("uf_endereco"), row.get("uf")
        ):
            return row

    # senao, a ocorrencia mais proxima do centroide da cidade onde foi coletada
    melhor = pool[0]
    melhor_dist = float("inf")
    for row in pool:
        if row.get("lat") is None or row.get("lng") is None:
            continue
        centro = _centroide_cidade([row], geo_index)
        if not centro:
            continue
        dist = haversine_km(centro[0], centro[1], row["lat"], row["lng"])
        if dist < melhor_dist:
            melhor_dist = dist
            melhor = row
    return melhor


def _linhas(
    out_dir: Path,
    uf: str,
    termo: str,
    geo: dict,
    ufs: list[str] | None = None,
    termos: list[str] | None = None,
) -> tuple[list[dict], list[dict]]:
    ufs = _normalizar_ufs(ufs or [uf])
    # Em execucao multi-termo so entram pastas dos termos pedidos; pasta sem
    # "termo" (dataset antigo) fica, para nao perder dados.
    filtro_termos = {p.norm(t) for t in (termos or []) if str(t or "").strip()}
    geo_index = {}
    for entry in (geo.get("municipios") or {}).values():
        geo_index[(entry.get("uf"), p.norm(entry.get("nome")))] = entry

    linhas: list[dict] = []
    resumo: list[dict] = []
    for pasta, data in _carregar(out_dir):
        if filtro_termos and data.get("termo") and p.norm(data["termo"]) not in filtro_termos:
            continue
        estado = str(data.get("estado") or "").strip().upper()
        if not estado:
            if len(ufs) != 1:
                # dataset antigo sem UF: em multi-UF a pasta e ambigua, pula
                continue
            estado = ufs[0]
        if estado not in ufs:
            # pasta de UF fora do conjunto pedido
            continue
        cidade = data.get("cidade") or pasta.name
        lugares = data.get("lugares") or []
        detalhes = 0
        for place in lugares:
            coords = place.get("coordenadas") or {}
            detalhe = place.get("detalhe") or ""
            if detalhe:
                detalhes += 1
            categorias = place.get("categorias")
            categorias = (
                [str(c).strip() for c in categorias if str(c).strip()]
                if isinstance(categorias, list) else []
            )
            end_city = place.get("cidade_endereco")
            principal = cidade
            confere = place.get("municipio_confere")
            entry = (
                _geo_do_endereco(geo_index, end_city, place.get("uf_endereco"), estado)
                if end_city else None
            )
            if entry:
                principal = entry["nome"]
                confere = p.norm(end_city) == p.norm(cidade)
            linhas.append({
                "uf": estado,
                "cidade": cidade,
                "cidade_principal": principal,
                "termo": data.get("termo") or termo,
                "ordem": place.get("ordem"),
                "nome": place.get("nome"),
                "categoria": place.get("categoria") or (place.get("categorias") or [None])[0],
                "categorias": "|".join(categorias),
                "foto": place.get("foto") or "",
                "url_detalhe": place.get("url_detalhe") or "",
                "nota": place.get("nota"),
                "avaliacoes": place.get("avaliacoes"),
                "endereco": place.get("endereco"),
                "bairro": place.get("bairro"),
                "cep": place.get("cep"),
                "cidade_endereco": end_city,
                "uf_endereco": place.get("uf_endereco"),
                "municipio_confere": confere,
                "telefone": place.get("telefone"),
                "whatsapp": place.get("whatsapp"),
                "whatsapp_url": place.get("whatsapp_url"),
                "site": place.get("site"),
                "place_id": place.get("place_id"),
                "place_id_url": place.get("place_id_url"),
                "lat": coords.get("lat"),
                "lng": coords.get("lng"),
                "url_maps": place.get("url_maps"),
                "detalhe": f"{pasta.name}/{detalhe}" if detalhe else "",
                "pasta": pasta.name,
                "engine": data.get("engine") or "dom",
                "paginas": data.get("paginas") or 0,
                "saturado": bool(data.get("saturado")),
                "parada": data.get("parada") or "",
                "consulta": place.get("consulta", 0),
                "tile": place.get("tile") or "",
                "dist_centro_km": place.get("dist_centro_km"),
                "longe": (place.get("dist_centro_km") or 0) > LONGE_KM,
            })
        resumo.append({
            "cidade": cidade,
            "lugares": len(lugares),
            "unicos": len({x.get("place_id") for x in lugares if x.get("place_id")}),
            "detalhes": detalhes,
            "paginas": data.get("paginas") or 0,
            "saturado": bool(data.get("saturado")),
            "engine": data.get("engine") or "dom",
            "gerado_em": data.get("gerado_em") or "",
            "pasta": pasta.name,
        })
    return linhas, resumo


def _chave_identidade(row: dict, indice: int) -> str:
    """Identidade unica: place_id ou nome|endereco normalizados.

    Linha sem place_id e sem nome/endereco recebe chave sintetica pelo indice,
    para nunca colapsar dois orfaos distintos (mesma regra de diff/merge).
    """
    place_id = str(row.get("place_id") or "").strip()
    if place_id:
        return place_id
    nome = p.norm(row.get("nome"))
    endereco = p.norm(row.get("endereco"))
    if nome or endereco:
        return f"{nome}|{endereco}"
    return f"~{indice}"


def _dedupe(linhas: list[dict], geo: dict) -> list[dict]:
    geo_index = {}
    for entry in (geo.get("municipios") or {}).values():
        geo_index[(entry.get("uf"), p.norm(entry.get("nome")))] = entry

    grupos: dict[str, list[dict]] = defaultdict(list)
    for indice, row in enumerate(linhas):
        grupos[_chave_identidade(row, indice)].append(row)

    unicos = []
    for ocorrencias in grupos.values():
        escolhida = dict(_escolher_principal(ocorrencias, geo_index))
        escolhida["cidades_origem"] = ", ".join(
            sorted({r.get("cidade") for r in ocorrencias if r.get("cidade")})
        )
        unicos.append({campo: escolhida.get(campo) for campo in CAMPOS})
    unicos.sort(key=lambda r: (p.norm(r.get("cidade_principal") or ""), p.norm(r.get("nome") or "")))
    return unicos


def _carregar_v1(v1_dir: Path | None) -> dict[str, dict]:
    if not v1_dir or not v1_dir.exists():
        return {}
    csv_path = v1_dir / "_lugares_unicos.csv"
    if csv_path.exists():
        try:
            with csv_path.open(encoding="utf-8-sig") as fh:
                return {row.get("place_id"): row for row in csv.DictReader(fh) if row.get("place_id")}
        except Exception:
            pass
    v1 = {}
    for pasta in v1_dir.iterdir():
        index = pasta / "index.json"
        if not pasta.is_dir() or not index.exists():
            continue
        try:
            data = read_json(index)
        except Exception:
            continue
        for place in data.get("lugares") or []:
            if place.get("place_id"):
                v1[place["place_id"]] = {
                    "place_id": place["place_id"],
                    "nome": place.get("nome"),
                    "cidade": data.get("cidade"),
                    "telefone": place.get("telefone"),
                    "site": place.get("site"),
                    "endereco": place.get("endereco"),
                }
    return v1


def _buscas_v1(v1_dir: Path | None) -> dict[str, set[str]]:
    """place_id -> cidades em cuja busca a v1 encontrou o place (todas as ocorrencias)."""
    buscas: dict[str, set[str]] = defaultdict(set)
    csv_path = v1_dir / "_lugares.csv" if v1_dir else None
    if not csv_path or not csv_path.exists():
        return buscas
    try:
        with csv_path.open(encoding="utf-8-sig") as fh:
            for row in csv.DictReader(fh):
                if row.get("place_id") and row.get("cidade"):
                    buscas[row["place_id"]].add(p.norm(row["cidade"]))
    except Exception:
        return defaultdict(set)
    return buscas


def _tel(valor) -> str:
    """Compara telefone so pelos digitos, sem o DDI 55 (v1 '(19) 3642-1234' x v2 '+55 (19) 3642-1234')."""
    digitos = "".join(ch for ch in str(valor or "") if ch.isdigit())
    if digitos.startswith("55") and len(digitos) in (12, 13):
        digitos = digitos[2:]
    return digitos


def _igual(campo: str, a, b) -> bool:
    if campo == "telefone":
        return _tel(a) == _tel(b)
    return (a or "") == (b or "")


def _diff_v1_v2(
    unicos: list[dict],
    v1: dict[str, dict],
    out_dir: Path,
    cidades_buscadas: set[str],
    buscas_v1: dict[str, set[str]] | None = None,
) -> dict:
    # Em execucao parcial, comparar so places que a v1 achou na busca de uma
    # cidade que a v2 tambem buscou. Usar cidade_principal (endereco) aqui fazia
    # Cubatao/Guaruja inteiros aparecerem como "removido" so porque a busca de
    # Santos trouxe 1 place de la.
    buscas_v1 = buscas_v1 or {}
    v1 = {
        pid: old for pid, old in v1.items()
        if (buscas_v1.get(pid) or {p.norm(old.get("cidade") or "")}) & cidades_buscadas
    }
    v2 = {row["place_id"]: row for row in unicos if row.get("place_id")}
    linhas = []
    alterados = 0
    for pid, row in v2.items():
        old = v1.get(pid)
        if not old:
            linhas.append({
                "status": "novo", "place_id": pid,
                "nome_v1": "", "nome_v2": row.get("nome"),
                "cidade_v1": "", "cidade_v2": row.get("cidade_principal"),
                "campos_alterados": "",
            })
            continue
        campos = [
            campo for campo in ("nome", "telefone", "site", "endereco")
            if not _igual(campo, old.get(campo), row.get(campo))
        ]
        if campos:
            alterados += 1
            status = "alterado"
        else:
            status = "mantido"
        linhas.append({
            "status": status, "place_id": pid,
            "nome_v1": old.get("nome"), "nome_v2": row.get("nome"),
            "cidade_v1": old.get("cidade"), "cidade_v2": row.get("cidade_principal"),
            "campos_alterados": ",".join(campos),
        })
    for pid, old in v1.items():
        if pid not in v2:
            linhas.append({
                "status": "removido", "place_id": pid,
                "nome_v1": old.get("nome"), "nome_v2": "",
                "cidade_v1": old.get("cidade"), "cidade_v2": "",
                "campos_alterados": "",
            })
    linhas.sort(key=lambda r: (r["status"], p.norm(r.get("nome_v2") or r.get("nome_v1") or "")))
    _write_csv(
        out_dir / "_diff-v1-v2.csv",
        ["status", "place_id", "nome_v1", "nome_v2", "cidade_v1", "cidade_v2", "campos_alterados"],
        linhas,
    )
    contagem = Counter(r["status"] for r in linhas)
    return {"por_status": dict(contagem), "alterados": alterados, "total": len(linhas)}


def _cobertura(unicos: list[dict]) -> dict:
    total = len(unicos) or 1
    campos = [
        "nome", "categoria", "nota", "avaliacoes", "endereco", "bairro", "cep",
        "cidade_endereco", "telefone", "site", "lat", "place_id", "place_id_url",
        "whatsapp_url",
    ]
    out = {}
    for campo in campos:
        n = sum(1 for row in unicos if row.get(campo) not in (None, "", False))
        out[campo] = {"n": n, "pct": round(100.0 * n / total, 2)}
    return out


def _metricas(out_dir: Path) -> dict:
    arquivos = sorted(out_dir.glob("_metricas*.jsonl"))
    if not arquivos:
        return {}
    tempos = []
    erros = 0
    total = 0
    for path in arquivos:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                row = json.loads(line)
            except Exception:
                continue
            total += 1
            if row.get("elapsed_ms") is not None:
                tempos.append(float(row["elapsed_ms"]))
            if not row.get("ok"):
                erros += 1
    if not tempos:
        return {"requisicoes": total, "erros": erros}
    tempos.sort()
    p50 = tempos[int(0.50 * (len(tempos) - 1))]
    p95 = tempos[int(0.95 * (len(tempos) - 1))]
    return {
        "requisicoes": total,
        "erros": erros,
        "p50_ms": round(p50, 1),
        "p95_ms": round(p95, 1),
        "media_ms": round(statistics.mean(tempos), 1),
    }


# Palavras que nao ajudam a reconhecer o segmento no nome/categoria.
_STOPWORDS_FILTRO = {"a", "o", "as", "os", "de", "da", "do", "das", "dos", "e", "em",
                     "na", "no", "nas", "nos", "para", "com"}


def chaves_filtro(termo: str | None) -> list[str]:
    """Palavras que nome+categoria precisam conter para o lugar ser do termo.

    Termos com "pizza" mantem o recorte historico (so "pizza"): pega
    "Pizzaria X" e "Pizza Hut". Nos demais, todas as palavras relevantes do
    termo normalizado (``farmacia`` -> ["farmacia"]; ``clinica veterinaria``
    -> ["clinica", "veterinaria"]). Sem palavra util, usa o termo inteiro.
    """
    texto = p.norm(termo or "")
    if not texto:
        return []
    if "pizza" in texto:
        return ["pizza"]
    palavras = [w for w in re.findall(r"\w+", texto) if w not in _STOPWORDS_FILTRO]
    return palavras or [texto]


def _casa_termo(row: dict, filtros: list[list[str]]) -> bool:
    alvo = p.norm(f"{row.get('nome') or ''} {row.get('categoria') or ''}")
    return any(chaves and all(c in alvo for c in chaves) for chaves in filtros)


def consolidar(
    out_dir: Path,
    uf: str = "",
    termo: str = "pizzaria",
    geo: dict | None = None,
    v1_dir: Path | None = None,
    *,
    ufs: list[str] | None = None,
    termos: list[str] | None = None,
) -> dict:
    out_dir = Path(out_dir)
    geo = geo or {"municipios": {}}
    if ufs is None:
        ufs = _ufs_do_rotulo(out_dir, uf)
    else:
        ufs = _normalizar_ufs(ufs)
    if not ufs and uf:
        ufs = _normalizar_ufs([uf])
    if termos is None:
        texto = str(termo or "")
        rotulo_composto = False
        if "+" in texto:
            # Um termo real com "+" (ex.: "C++", "pizza+sushi") tem pasta com
            # esse termo no index.json; nesse caso o "+" nao separa termos.
            chave = p.norm(texto)
            rotulo_composto = not any(
                data.get("termo") and p.norm(data["termo"]) == chave
                for _pasta, data in _carregar(out_dir)
            )
        if rotulo_composto:
            termos = _termos_unicos(texto.split("+"))
        else:
            termos = [termo] if termo else []
    else:
        termos = _termos_unicos(termos)
    linhas, resumo = _linhas(out_dir, uf, termo, geo, ufs, termos)
    unicos = _dedupe(linhas, geo)

    # Tiles nas divisas (F4) trazem places de MG/RJ/PR: ficam em _lugares_unicos,
    # mas nao entram no recorte filtrado da UF.
    selecionadas = set(ufs)

    def _fora(row: dict) -> bool:
        return bool(row.get("uf_endereco")) and str(row["uf_endereco"]).upper() not in selecionadas

    fora_uf = [row for row in unicos if _fora(row)]
    na_uf = [row for row in unicos if not _fora(row)]
    # Recorte estrito: nome/categoria com as palavras de algum dos termos.
    filtros = [chaves for chaves in (chaves_filtro(t) for t in termos) if chaves]
    filtrados = [row for row in na_uf if _casa_termo(row, filtros)]
    # Compatibilidade: coletas de pizzaria seguem gravando _pizzarias.* (so "pizza").
    com_pizza = ["pizza"] in filtros
    pizzarias = [row for row in na_uf if _casa_termo(row, [["pizza"]])] if com_pizza else []

    _write_csv(out_dir / "_lugares.csv", CAMPOS, linhas)
    _write_jsonl(out_dir / "_lugares.jsonl", linhas)
    _write_csv(out_dir / "_lugares_unicos.csv", CAMPOS, unicos)
    _write_jsonl(out_dir / "_lugares_unicos.jsonl", unicos)
    _write_csv(out_dir / "_filtrados.csv", CAMPOS, filtrados)
    _write_jsonl(out_dir / "_filtrados.jsonl", filtrados)
    if com_pizza:
        _write_csv(out_dir / "_pizzarias.csv", CAMPOS, pizzarias)
        _write_jsonl(out_dir / "_pizzarias.jsonl", pizzarias)
    _write_csv(
        out_dir / "_cidades.csv",
        ["cidade", "lugares", "unicos", "detalhes", "paginas", "saturado", "engine", "gerado_em", "pasta"],
        resumo,
    )

    diff = {}
    if v1_dir:
        cidades_buscadas = {p.norm(row["cidade"]) for row in resumo if row.get("cidade")}
        diff = _diff_v1_v2(
            unicos, _carregar_v1(v1_dir), out_dir, cidades_buscadas, _buscas_v1(v1_dir)
        )

    resumo_final = {
        "gerado_em": now_iso(),
        "uf": uf or "+".join(ufs),
        "ufs": ufs,
        "termo": termo,
        "termos": termos,
        "cidades": len(resumo),
        "linhas": len(linhas),
        "unicos": len(unicos),
        "filtrados": len(filtrados),
        "filtro": [" ".join(chaves) for chaves in filtros],
        "duplicados_entre_cidades": len(linhas) - len(unicos),
        "saturadas": sum(1 for row in resumo if row.get("saturado")),
        "sem_resultados": sum(1 for row in resumo if row.get("lugares") == 0),
        "por_consulta": dict(Counter(str(row.get("consulta") or 0) for row in unicos)),
        "longe": sum(1 for row in unicos if row.get("longe")),
        "fora_uf": len(fora_uf),
        "cobertura": _cobertura(unicos),
        "metricas": _metricas(out_dir),
        "diff_v1": diff,
    }
    if com_pizza:
        resumo_final["pizzarias"] = len(pizzarias)
    atomic_write_json(out_dir / "_resumo.json", resumo_final, indent=2)
    return resumo_final
