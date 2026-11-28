#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Descoberta, normalização e cache dos datasets produzidos pelo scraper.

Só leitura. As fontes, na ordem de preferência por dataset:

  1. ``_lugares_unicos.jsonl``  (consolidado do scraper: dedupe por place_id)
  2. ``<cidade>/index.json``    (runs v2, um arquivo por cidade)
  3. ``index.json`` na raiz     (runs v1, coleta de uma cidade)

Nada aqui reescreve os dados: o formato original fica intacto no disco. A
normalização produz os registros do contrato (docs/DATA_CONTRACT.md) e a
invalidação é por (mtime, tamanho) do conjunto de arquivos de origem.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from pydantic import ValidationError

from .schemas import AlertaDataset

# --------------------------------------------------------------------------- #
# Normalização de texto (mesmas regras do scraper: maps_v2/parse.norm)
# --------------------------------------------------------------------------- #

_WHITESPACE_RE = re.compile(r"\s+")


def norm(text: Any) -> str:
    """casefold + sem acento, para comparar nomes/filtros."""
    text = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(c for c in text if not unicodedata.combining(c)).casefold().strip()


def tokens_de(texto: str) -> list[str]:
    return [t for t in _WHITESPACE_RE.sub(" ", norm(texto)).split(" ") if t]


def _trueish(value: Any) -> bool:
    """CSV do consolidado manda bool como "True"/"False"; JSONL manda bool."""
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() == "true"


# Lugares sem endereço (atendem em área, sem loja) vêm do Google com a
# coordenada do centro do Brasil; alguns poucos vêm com lixo fora do país.
# Para o mapa, os dois casos são "sem localização" (os dados brutos não mudam).
CENTRO_DO_BRASIL = (-14.4095, -51.3169)
CAIXA_DO_BRASIL = (-34.0, 5.5, -74.1, -28.6)  # minLat, maxLat, minLng, maxLng (com folga)


def enquadramento(lats: list[float], lngs: list[float]) -> dict | None:
    """Caixa para enquadrar o mapa ao abrir a coleta.

    Com 50+ pontos, usa a faixa de 5% a 95% em cada eixo, com 10% de folga:
    os lugares distantes (o Google às vezes devolve alguns de outros estados,
    e lugares sem endereço vêm com coordenada genérica) continuam no mapa,
    mas não afastam o zoom de onde está quase tudo. Medido numa coleta real de
    Campinas: 2,2% dos pontos estavam longe da região.
    """
    if not lats or not lngs:
        return None
    lats, lngs = sorted(lats), sorted(lngs)
    if len(lats) < 50:
        return {"minLng": lngs[0], "minLat": lats[0], "maxLng": lngs[-1], "maxLat": lats[-1]}
    corte = int(len(lats) * 0.05)
    fim = len(lats) - 1 - corte
    min_lat, max_lat, min_lng, max_lng = lats[corte], lats[fim], lngs[corte], lngs[fim]
    folga_lat = (max_lat - min_lat) * 0.10
    folga_lng = (max_lng - min_lng) * 0.10
    return {
        "minLng": min_lng - folga_lng,
        "minLat": min_lat - folga_lat,
        "maxLng": max_lng + folga_lng,
        "maxLat": max_lat + folga_lat,
    }


def coordenada_confiavel(lat: float | None, lng: float | None) -> bool:
    """False para coordenada ausente, do centro do Brasil ou fora do país."""
    if lat is None or lng is None:
        return False
    if abs(lat - CENTRO_DO_BRASIL[0]) < 1e-3 and abs(lng - CENTRO_DO_BRASIL[1]) < 1e-3:
        return False
    min_lat, max_lat, min_lng, max_lng = CAIXA_DO_BRASIL
    return min_lat <= lat <= max_lat and min_lng <= lng <= max_lng


def _float(value: Any) -> float | None:
    if value is None or value == "" or value is False:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _int(value: Any) -> int | None:
    value = _float(value)
    return None if value is None else int(value)


# --------------------------------------------------------------------------- #
# Registro normalizado (contrato: schemas.Place)
# --------------------------------------------------------------------------- #

_FIELDS_FILL = ("nota", "avaliacoes", "endereco", "telefone", "site", "lat",
                "categoria", "bairro", "cep", "dist_centro_km")


def _fill_score(rec: dict) -> int:
    return sum(1 for key in _FIELDS_FILL if rec.get(key) not in (None, ""))


def _chave_sem_pid(data: dict) -> str:
    """Sem place_id (caso raro), identidade = nome|endereco normalizados.

    Mesma chave do dedupe do consolidate.py. Sem nome nem endereco a chave e
    vazia: o chamador usa um identificador sintetico unico (nunca ``"|"``).
    """
    nome = norm(data.get("nome"))
    endereco = norm(data.get("endereco"))
    if not nome and not endereco:
        return ""
    return f"{nome}|{endereco}"


def normalize_consolidado(row: dict, indice: int = 0) -> dict:
    """Linha do `_lugares_unicos.jsonl` -> registro interno normalizado."""
    categorias = row.get("categorias")
    if isinstance(categorias, str):
        categorias = [c.strip() for c in categorias.split("|") if c.strip()]
    categorias = categorias if isinstance(categorias, list) and categorias else None
    data = {
        "place_id": str(row.get("place_id") or "").strip(),
        "place_id_url": row.get("place_id_url") or None,
        "nome": str(row.get("nome") or "").strip(),
        "categoria": row.get("categoria") or (categorias[0] if categorias else None),
        "categorias": categorias,
        "nota": _float(row.get("nota")),
        "avaliacoes": _int(row.get("avaliacoes")),
        "endereco": row.get("endereco") or None,
        "bairro": row.get("bairro") or None,
        "cep": row.get("cep") or None,
        "cidade": row.get("cidade") or None,
        "cidade_principal": row.get("cidade_principal") or None,
        "cidade_endereco": row.get("cidade_endereco") or None,
        "uf": row.get("uf") or None,
        "uf_endereco": row.get("uf_endereco") or None,
        "telefone": row.get("telefone") or None,
        "whatsapp": row.get("whatsapp") or None,
        "whatsapp_url": row.get("whatsapp_url") or None,
        "site": row.get("site") or None,
        "foto": row.get("foto") or None,
        "lat": _float(row.get("lat")),
        "lng": _float(row.get("lng")),
        "url_maps": row.get("url_maps") or None,
        "url_detalhe": row.get("url_detalhe") or None,
        "dist_centro_km": _float(row.get("dist_centro_km")),
        "detalhe": row.get("detalhe") or None,
        "cidades_origem": [c for c in str(row.get("cidades_origem") or "").split(", ") if c],
        "paginas_run": _int(row.get("paginas")),
        "parada_run": row.get("parada") or None,
        "saturado_run": _trueish(row.get("saturado")) if row.get("saturado") is not None else None,
        "_mconf": _trueish(row.get("municipio_confere")) if row.get("municipio_confere") is not None else None,
        "origem": {
            "pasta": row.get("pasta") or None,
            "engine": row.get("engine") or None,
            "consulta": _int(row.get("consulta")),
            "tile": row.get("tile") or None,
        },
    }
    data["place_id"] = data["place_id"] or _chave_sem_pid(data) or f"~{indice}"
    return data


def normalize_index_place(place: dict, contexto: dict, indice: int = 0) -> dict:
    """`lugares[]` de um index.json (v1 ou v2) -> registro normalizado."""
    coords = place.get("coordenadas") or {}
    categorias = place.get("categorias")
    categorias = categorias if isinstance(categorias, list) and categorias else None
    cidade_ctx = contexto.get("cidade")
    cidade = place.get("cidade_coleta") or cidade_ctx
    origem_info = place.get("origem") if isinstance(place.get("origem"), dict) else {}
    data = {
        "place_id": str(place.get("place_id") or "").strip(),
        "place_id_url": place.get("place_id_url") or None,
        "nome": str(place.get("nome") or "").strip(),
        "categoria": place.get("categoria") or (categorias[0] if categorias else None),
        "categorias": categorias,
        "nota": _float(place.get("nota")),
        "avaliacoes": _int(place.get("avaliacoes")),
        "endereco": place.get("endereco") or None,
        "bairro": place.get("bairro") or None,
        "cep": place.get("cep") or None,
        "cidade": cidade,
        # v1 não tem cidade_principal consolidada; o melhor proxy disponível é
        # cidade_endereco (mun. do endereço) caindo para a cidade buscada.
        "cidade_principal": place.get("cidade_endereco") or cidade,
        "cidade_endereco": place.get("cidade_endereco") or None,
        "uf": place.get("uf") or contexto.get("uf"),
        "uf_endereco": place.get("uf_endereco") or None,
        "telefone": place.get("telefone") or None,
        "whatsapp": place.get("whatsapp") or None,
        "whatsapp_url": place.get("whatsapp_url") or None,
        "site": place.get("site") or None,
        "foto": place.get("foto") or None,
        "lat": _float(coords.get("lat") if isinstance(coords, dict) else None),
        "lng": _float(coords.get("lng") if isinstance(coords, dict) else None),
        "url_maps": place.get("url_maps") or None,
        "url_detalhe": place.get("url_detalhe") or None,
        "dist_centro_km": _float(place.get("dist_centro_km")),
        "detalhe": place.get("detalhe") or None,
        "cidades_origem": [cidade] if cidade else [],
        "paginas_run": contexto.get("paginas"),
        "parada_run": contexto.get("parada"),
        "saturado_run": contexto.get("saturado"),
        "_mconf": _trueish(place.get("municipio_confere"))
                  if place.get("municipio_confere") is not None else None,
        "origem": {
            "pasta": contexto.get("pasta"),
            "engine": contexto.get("engine"),
            "consulta": _int(place.get("consulta")),
            "tile": origem_info.get("tile"),
        },
    }
    data["place_id"] = data["place_id"] or _chave_sem_pid(data) or f"~{indice}"
    return data


def dedupe(records: Iterable[dict]) -> list[dict]:
    """Dedupe por place_id escolhendo a ocorrência mais informativa.

    Regra (alinhada ao consolidate.py): 1) municipio_confere; 2) tem
    cidade_endereco; 3) mais campos preenchidos; 4) a primeira ocorrência.
    """
    grupos: dict[str, list[dict]] = defaultdict(list)
    for rec in records:
        grupos[rec["place_id"]].append(rec)
    out: list[dict] = []
    for ocorrencias in grupos.values():
        melhor = max(
            enumerate(ocorrencias),
            key=lambda item: (
                0 if item[1].get("_mconf") else 1,
                0 if item[1].get("cidade_endereco") else 1,
                _fill_score(item[1]),
                -item[0],
            ),
        )[1]
        if len(ocorrencias) > 1:
            cidades = melhor.setdefault("cidades_origem", [])
            for ocor in ocorrencias:
                cidade = ocor.get("cidade")
                if cidade and cidade not in cidades:
                    cidades.append(cidade)
        out.append(melhor)
    return out


def _preparar(rec: dict) -> dict:
    """Derivados do contrato + haystack de busca (cacheado no próprio registro)."""
    if not coordenada_confiavel(rec.get("lat"), rec.get("lng")):
        rec["lat"] = None
        rec["lng"] = None
    rec["has_coordenadas"] = rec.get("lat") is not None and rec.get("lng") is not None
    rec["has_site"] = rec.get("site") not in (None, "")
    rec["has_telefone"] = rec.get("telefone") not in (None, "")
    if "haystack" not in rec:
        partes = [
            rec.get("nome"), rec.get("categoria"),
            " ".join(rec.get("categorias") or []),
            rec.get("bairro"), rec.get("cidade_principal"),
            rec.get("cidade"), rec.get("endereco"),
        ]
        rec["haystack"] = norm(" ".join(str(p) for p in partes if p))
    return rec


# --------------------------------------------------------------------------- #
# Descoberta de datasets
# --------------------------------------------------------------------------- #

@dataclass
class DatasetInfo:
    id: str
    path: Path
    tipo: Optional[str]            # "v1" (index.json na raiz) | "v2" (pasta por cidade)
    consolidado: bool              # `_lugares_unicos.jsonl` disponível
    fonte: Optional[Path]
    arquivos: list[Path]           # fontes de dados (base da invalidação)
    resumo: dict                   # conteúdo do _resumo.json (ou {})

    def mtime_key(self) -> tuple:
        out = []
        for p in self.arquivos:
            try:
                st = p.stat()
            except OSError:
                return ("missing",)
            out.append((str(p), st.st_mtime_ns, st.st_size))
        return tuple(out)


def _ler_jsonlist(path: Path) -> list[dict]:
    """JSONL tolerante: última linha em escrita incompleta é descartada."""
    rows: list[dict] = []
    with path.open("r", encoding="utf-8-sig", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


# --------------------------------------------------------------------------- #
# Contatos enriquecidos (sidecar `_contatos.jsonl`; merge só em memória)
# --------------------------------------------------------------------------- #

REDES_TIPOS = ("instagram", "facebook", "linkedin", "tiktok", "youtube", "twitter")


def _lista_texto(valor: Any) -> list[str]:
    if not isinstance(valor, (list, tuple)):
        return []
    return [str(item).strip() for item in valor if str(item or "").strip()]


def _redes_validas(valor: Any) -> list[dict]:
    if not isinstance(valor, list):
        return []
    return [rede for rede in valor if isinstance(rede, dict) and rede.get("tipo")]


def _merge_contato(rec: dict, contato: dict) -> None:
    """Injeta o sidecar no registro normalizado (não sobrescreve o que já veio)."""
    emails = _lista_texto(contato.get("emails"))
    if emails:
        rec["emails"] = emails
    principal = str(contato.get("email_principal") or "").strip()
    if not principal and emails:
        principal = emails[0]
    if principal:
        rec["email_principal"] = principal
    if contato.get("email_status"):
        rec["email_status"] = contato["email_status"]
    telefones = _lista_texto(contato.get("telefones"))
    if telefones:
        rec["telefones"] = telefones
    if contato.get("whatsapp") and not rec.get("whatsapp"):
        rec["whatsapp"] = contato["whatsapp"]
    redes = _redes_validas(contato.get("redes"))
    if redes:
        rec["redes"] = redes
        for rede in redes:
            tipo = norm(rede.get("tipo"))
            if tipo in REDES_TIPOS and not rec.get(tipo):
                rec[tipo] = rede.get("url") or rede.get("handle") or None
    status = _int(contato.get("site_status"))
    if status is not None:
        rec["site_status"] = status
    for campo in ("site_final", "site_titulo"):
        if contato.get(campo):
            rec[campo] = contato[campo]
    fontes = contato.get("fontes")
    if isinstance(fontes, list) and fontes:
        rec["fontes"] = [fonte for fonte in fontes if isinstance(fonte, dict)]
    if contato.get("coletado_em"):
        rec["enriquecido_em"] = contato["coletado_em"]
    if contato.get("erro"):
        rec["erro_contato"] = str(contato["erro"])


def _contato_score(rec: dict) -> int:
    """Score 0-100 de contatabilidade; só calculado para registros com sidecar."""
    score = 35 if rec.get("email_principal") else 0
    if rec.get("telefone") or rec.get("telefones"):
        score += 20
    if rec.get("whatsapp"):
        score += 10
    status = rec.get("site_status")
    if status is not None and 200 <= status <= 399:
        score += 10
    tipos = {norm(rede.get("tipo")) for rede in (rec.get("redes") or [])
             if isinstance(rede, dict)}
    score += min(15, 5 * len(tipos & set(REDES_TIPOS)))
    if (rec.get("nota") or 0) >= 4.0:
        score += 10
    if (rec.get("avaliacoes") or 0) >= 20:
        score += 5
    return min(100, score)


def tem_email(rec: dict) -> bool:
    return bool(rec.get("email_principal") or rec.get("emails"))


def tem_social(rec: dict) -> bool:
    return any(rec.get(tipo) for tipo in REDES_TIPOS)


def site_morto(rec: dict) -> bool:
    status = rec.get("site_status")
    if status is not None:
        return status >= 400
    return bool(rec.get("erro_contato"))


def _ler_contatos(info: DatasetInfo) -> dict[str, dict]:
    """Sidecar -> {place_id: contato}; linha inválida ou sem place_id é ignorada."""
    caminho = next((p for p in info.arquivos if p.name == "_contatos.jsonl"), None)
    if caminho is None or not caminho.exists():
        return {}
    contatos: dict[str, dict] = {}
    for row in _ler_jsonlist(caminho):
        place_id = str(row.get("place_id") or "").strip()
        if place_id:
            contatos[place_id] = row
    return contatos


def _ler_index(path: Path | None) -> dict | None:
    if path is None or not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8-sig", errors="replace") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


class DatasetInvalido(ValueError):
    """Dataset corrompido (index.json invalido), nunca lido como vazio."""


def _rotulo_index(path: Path, raiz: Path) -> str:
    try:
        return path.relative_to(raiz).as_posix()
    except ValueError:
        return path.name


def _ler_index_estrito(path: Path, info: DatasetInfo) -> dict | None:
    """``index.json`` estrito: objeto com ``lugares`` lista de objetos.

    Corrompido -> :class:`DatasetInvalido` com o id e o motivo; a mensagem
    nunca inclui caminho absoluto.
    """
    if not path.exists():
        return None
    rotulo = _rotulo_index(path, info.path)
    try:
        with path.open("r", encoding="utf-8-sig", errors="replace") as fh:
            data = json.load(fh)
    except ValueError as exc:  # JSONDecodeError/UnicodeDecodeError
        raise DatasetInvalido(
            f"dataset invalido: {info.id}: {rotulo}: JSON invalido: {exc}"
        ) from exc
    except OSError as exc:
        raise DatasetInvalido(
            f"dataset invalido: {info.id}: {rotulo}: falha ao ler: {exc.strerror or 'erro de E/S'}"
        ) from exc
    if not isinstance(data, dict):
        raise DatasetInvalido(
            f"dataset invalido: {info.id}: {rotulo}: esperado objeto JSON"
        )
    lugares = data.get("lugares")
    if not isinstance(lugares, list):
        raise DatasetInvalido(
            f"dataset invalido: {info.id}: {rotulo}: lugares deve ser lista"
        )
    for posicao, place in enumerate(lugares):
        if not isinstance(place, dict):
            raise DatasetInvalido(
                f"dataset invalido: {info.id}: {rotulo}: lugares[{posicao}] deve ser objeto"
            )
    return data


def _ler_jsonlist_estrito(path: Path, info: DatasetInfo) -> list[dict]:
    """JSONL de dados estrito: linha invalida aborta com ``arquivo:linha``.

    Diferente do sidecar de contatos, ``_lugares_unicos.jsonl`` e dado do
    dataset: linha ilegivel nunca e descartada em silencio (docs §3).
    """
    rotulo = _rotulo_index(path, info.path)
    rows: list[dict] = []
    try:
        with path.open("r", encoding="utf-8-sig") as fh:
            for numero, linha in enumerate(fh, 1):
                texto = linha.strip()
                if not texto:
                    continue
                try:
                    row = json.loads(texto)
                except json.JSONDecodeError as exc:
                    raise DatasetInvalido(
                        f"dataset invalido: {info.id}: {rotulo}:{numero}: "
                        f"JSON invalido: {exc.msg}"
                    ) from exc
                if not isinstance(row, dict):
                    raise DatasetInvalido(
                        f"dataset invalido: {info.id}: {rotulo}:{numero}: "
                        "esperado objeto JSON"
                    )
                rows.append(row)
    except UnicodeDecodeError as exc:
        raise DatasetInvalido(
            f"dataset invalido: {info.id}: {rotulo}: UTF-8 invalido (byte {exc.start})"
        ) from exc
    except OSError as exc:
        raise DatasetInvalido(
            f"dataset invalido: {info.id}: {rotulo}: falha ao ler: "
            f"{exc.strerror or 'erro de E/S'}"
        ) from exc
    return rows


def _ler_alertas(path: Path) -> dict | None:
    """Sidecar `_alertas.json` -> wire camelCase; ausente/corrompido = None."""
    data = _ler_index(path / "_alertas.json")
    if data is None:
        return None
    try:
        return AlertaDataset.model_validate(data).model_dump(by_alias=True)
    except ValidationError:
        return None


def descobrir_datasets(out_dir: Path) -> list[DatasetInfo]:
    """Mapeia `out/` -> datasets consultáveis (ainda sem carregar registros)."""
    if not out_dir.is_dir():
        return []
    datasets: list[DatasetInfo] = []
    
    def processar_pasta(path: Path) -> DatasetInfo | None:
        if not path.is_dir():
            return None
        try:
            entradas = list(path.iterdir())
        except OSError:
            return None
        resumo_path = path / "_resumo.json"
        resumo = _ler_index(resumo_path) or {}
        consolidado_path = path / "_lugares_unicos.jsonl"
        contatos_path = path / "_contatos.jsonl"
        root_index = path / "index.json"

        cidades_dir = [x for x in entradas if x.is_dir() and (x / "index.json").exists()]
        arquivos: list[Path] = []
        fonte: Path | None = None
        tipo: str | None = None

        if consolidado_path.exists():
            tipo = "v2"
            fonte = consolidado_path
            arquivos = [consolidado_path] + ([resumo_path] if resumo_path.exists() else [])
        elif cidades_dir:
            tipo = "v2"
            arquivos = sorted(x / "index.json" for x in cidades_dir)
        elif resumo_path.exists():
            tipo = "v2"
            fonte = root_index if root_index.exists() else None
            arquivos = [p for p in (root_index, resumo_path) if p.exists()]
        elif root_index.exists():
            tipo = "v1"
            fonte = root_index
            arquivos = [root_index]
        else:
            return None  # pasta de saída incompleta: ignorar

        # o sidecar de contatos participa da invalidação em todos os layouts
        if contatos_path.exists():
            arquivos.append(contatos_path)

        return DatasetInfo(
            id=path.name, path=path, tipo=tipo,
            consolidado=consolidado_path.exists(),
            fonte=fonte, arquivos=arquivos, resumo=resumo,
        )

    # Busca em out/ (nível 1) e out/_runs/ (nível 2: _runs/<job_id>/<dataset>)
    for raiz in [out_dir, out_dir / "_runs"]:
        if not raiz.is_dir():
            continue
        for path in sorted(raiz.iterdir()):
            if not path.is_dir():
                continue
            # Para _runs/, o job folder (_runs/<job_id>) é apenas um container
            # O dataset real está em _runs/<job_id>/<dataset>
            if raiz.name == "_runs":
                continue  # Pula o job folder, processa os filhos abaixo
            info = processar_pasta(path)
            if info:
                datasets.append(info)
    
    # Processa subpastas de _runs/<job_id>/
    runs_dir = out_dir / "_runs"
    if runs_dir.is_dir():
        for job_dir in sorted(runs_dir.iterdir()):
            if not job_dir.is_dir():
                continue
            # Run v2: o consolidado mora na própria raiz de _runs/<job_id>.
            if ((job_dir / "_resumo.json").exists()
                    or (job_dir / "_lugares_unicos.jsonl").exists()):
                info = processar_pasta(job_dir)
                if info:
                    datasets.append(info)
                continue
            for path in sorted(job_dir.iterdir()):
                if not path.is_dir():
                    continue
                info = processar_pasta(path)
                if info:
                    datasets.append(info)
    
    # Remove duplicados por path (pode haver o mesmo dataset em out/ e out/_runs/)
    vistos = set()
    unicos = []
    for d in datasets:
        if d.path not in vistos:
            vistos.add(d.path)
            unicos.append(d)
    
    datasets = unicos
    datasets.sort(key=lambda d: (_gerado_em_ts(d), d.id), reverse=True)
    return datasets


def _gerado_em_ts(info: DatasetInfo) -> float:
    stamp = info.resumo.get("gerado_em")
    if stamp:
        try:
            return datetime.fromisoformat(str(stamp)).timestamp()
        except ValueError:
            pass
    try:
        return max(p.stat().st_mtime for p in info.arquivos)
    except OSError:
        return 0.0


def _iso_recente(info: DatasetInfo) -> str | None:
    try:
        newest = max(p.stat().st_mtime for p in info.arquivos)
    except OSError:
        return None
    return datetime.fromtimestamp(newest).astimezone().isoformat(timespec="seconds")


def _meta_do_run(info: DatasetInfo) -> dict:
    """uf/termo quando o _resumo.json não existe: lê run.json (v1) ou o index da
    primeira cidade (v2)."""
    if info.consolidado and info.resumo:
        return info.resumo
    if info.tipo == "v1":
        data = _ler_index(info.path / "run.json") or _ler_index(info.path / "index.json") or {}
        return {"uf": data.get("estado"), "termo": data.get("termo"),
                "gerado_em": data.get("gerado_em")}
    # v2 sem consolidado: primeira cidade em ordem
    for arquivo in info.arquivos[:1]:
        data = _ler_index(arquivo) or {}
        return {"uf": data.get("estado"), "termo": data.get("termo"),
                "gerado_em": data.get("gerado_em")}
    return {}


# --------------------------------------------------------------------------- #
# Cache por dataset
# --------------------------------------------------------------------------- #

@dataclass
class DatasetCache:
    info: DatasetInfo
    mtime_key: tuple
    records: list[dict] = field(default_factory=list)
    por_id: dict[str, dict] = field(default_factory=dict)


class DatasetRepository:
    """Cache em memória com invalidação por mtime (tolera coleta em execução)."""

    def __init__(self, out_dir: Path, check_interval: float = 2.0):
        self.out_dir = Path(out_dir)
        self._caches: dict[str, DatasetCache] = {}
        self._last_check = 0.0
        self._check_interval = check_interval
        self._infos: list[DatasetInfo] = []

    # -- descoberta -------------------------------------------------------------

    def _refresh_infos(self, force: bool = False) -> list[DatasetInfo]:
        now = datetime.now().timestamp()
        if force or not self._infos or now - self._last_check > self._check_interval:
            self._infos = descobrir_datasets(self.out_dir)
            self._last_check = now
        return self._infos

    def listar(self) -> list[DatasetInfo]:
        return self._refresh_infos()

    def info_de(self, dataset_id: str) -> DatasetInfo:
        for info in self._refresh_infos():
            if info.id == dataset_id:
                return info
        raise KeyError(dataset_id)

    def caminho_de(self, dataset_id: str) -> Path:
        """Resolve o id para a pasta do dataset (base do diff, Fase 2C).

        Ids de `_runs/<job>/<pasta>` podem colidir quando a mesma pasta é
        coletada em runs diferentes; nesse caso não há como escolher uma sem
        ambiguidade e o chamador deve consolidar a run.
        """
        encontrados = [info for info in self._refresh_infos() if info.id == dataset_id]
        if not encontrados:
            raise KeyError(dataset_id)
        caminhos = {info.path for info in encontrados}
        if len(caminhos) > 1:
            raise ValueError(
                f"id ambiguo: {len(caminhos)} datasets com o mesmo nome; "
                "consolide a run ou use um id unico"
            )
        return encontrados[0].path

    # -- carga --------------------------------------------------------------------

    def registros_de(self, dataset_id: str) -> DatasetCache:
        return self._carregar(self.info_de(dataset_id))

    def cache_de(self, info: DatasetInfo) -> DatasetCache:
        return self._carregar(info)

    def _carregar(self, info: DatasetInfo) -> DatasetCache:
        key = info.mtime_key()
        cache = self._caches.get(info.id)
        if cache is not None and cache.mtime_key == key:
            return cache
        records = self._ler_registros(info)
        cache = DatasetCache(info=info, mtime_key=key, records=records,
                             por_id={r["place_id"]: r for r in records})
        self._caches[info.id] = cache
        # datasets que saíram do disco não devem viver no cache
        vivos = {x.id for x in self._infos}
        for stale in [k for k in self._caches if k not in vivos]:
            self._caches.pop(stale, None)
        return cache

    def _ler_registros(self, info: DatasetInfo) -> list[dict]:
        fonte = info.fonte
        if (
            info.consolidado
            and fonte is not None
            and fonte.name == "_lugares_unicos.jsonl"
            and fonte.exists()
        ):
            # JSONL existente e vazio = 0 lugares; so cai para index/CSV antigo
            # quando o arquivo nao existe (fallback do descobrir_datasets).
            bruto = [
                normalize_consolidado(row, indice)
                for indice, row in enumerate(_ler_jsonlist_estrito(fonte, info))
            ]
        else:
            bruto = dedupe(self._ler_individuais(info))
        contatos = _ler_contatos(info)
        if contatos:
            for rec in bruto:
                contato = contatos.get(rec.get("place_id") or "")
                if contato is not None:
                    _merge_contato(rec, contato)
                    rec["contato_score"] = _contato_score(rec)
        return [_preparar(r) for r in bruto]

    def _ler_individuais(self, info: DatasetInfo) -> list[dict]:
        registros: list[dict] = []
        if info.tipo == "v1":
            data = _ler_index_estrito(info.path / "index.json", info) or {}
            contexto = {
                "cidade": data.get("cidade") or info.path.name,
                "uf": data.get("estado"),
                "engine": "dom",
                "pasta": "",
                "paginas": None, "parada": None, "saturado": None,
            }
            for place in data.get("lugares") or []:
                if place.get("place_id") or place.get("nome"):
                    registros.append(
                        normalize_index_place(place, contexto, len(registros))
                    )
            return registros
        for arquivo in info.arquivos:  # um index.json por cidade
            if arquivo.name != "index.json":
                continue  # `arquivos` também carrega o sidecar de contatos
            data = _ler_index_estrito(arquivo, info)
            if not data:
                continue
            pasta = arquivo.parent
            contexto = {
                "cidade": data.get("cidade") or pasta.name,
                "uf": data.get("estado"),
                "engine": data.get("engine") or "endpoint",
                "pasta": pasta.name,
                "paginas": _int(data.get("paginas")),
                "parada": data.get("parada"),
                "saturado": bool(data.get("saturado")) if data.get("saturado") is not None else None,
            }
            for place in data.get("lugares") or []:
                if place.get("place_id") or place.get("nome"):
                    registros.append(
                        normalize_index_place(place, contexto, len(registros))
                    )
        return registros

    # -- metadados ----------------------------------------------------------------

    def dataset_meta(self, info: DatasetInfo, cache: DatasetCache) -> dict:
        records = cache.records
        com_lat = [r for r in records if r.get("has_coordenadas")]
        bbox = enquadramento([r["lat"] for r in com_lat], [r["lng"] for r in com_lat])
        metricas_raw = info.resumo.get("metricas")
        metricas = None
        if isinstance(metricas_raw, dict) and metricas_raw:
            metricas = {
                "requisicoes": _int(metricas_raw.get("requisicoes")),
                "erros": _int(metricas_raw.get("erros")),
                "p50Ms": _float(metricas_raw.get("p50_ms")),
                "p95Ms": _float(metricas_raw.get("p95_ms")),
                "mediaMs": _float(metricas_raw.get("media_ms")),
            }
        try:
            cidades = len([p for p in info.path.iterdir() if p.is_dir()
                           and (p / "index.json").exists()])
        except OSError:
            cidades = 0
        run = _meta_do_run(info)
        com_email = sum(1 for r in records if tem_email(r))
        scores = [r["contato_score"] for r in records
                  if r.get("contato_score") is not None]
        enriquecido_em = max(
            (str(r["enriquecido_em"]) for r in records if r.get("enriquecido_em")),
            default=None,
        )
        return {
            "id": info.id,
            "tipo": info.tipo,
            "consolidado": info.consolidado,
            "uf": info.resumo.get("uf") or run.get("uf"),
            "termo": info.resumo.get("termo") or run.get("termo"),
            "termos": _lista_texto(info.resumo.get("termos")),
            "geradoEm": info.resumo.get("gerado_em") or _iso_recente(info),
            "cidades": cidades if info.tipo == "v2" else 1,
            "totalOcorrencias": _int(info.resumo.get("linhas")),
            "total": len(records),
            "semCoordenadas": len(records) - len(com_lat),
            "comSite": sum(1 for r in records if r.get("has_site")),
            "comTelefone": sum(1 for r in records if r.get("has_telefone")),
            "comNota": sum(1 for r in records if r.get("nota") is not None),
            "comAvaliacoes": sum(1 for r in records if r.get("avaliacoes") is not None),
            "enriquecido": bool(scores),
            "enriquecidoEm": enriquecido_em,
            "comEmail": com_email,
            "semEmail": len(records) - com_email,
            "comSocial": sum(1 for r in records if tem_social(r)),
            "comInstagram": sum(1 for r in records if r.get("instagram")),
            "sitesMortos": sum(1 for r in records if site_morto(r)),
            "scoreMedio": round(sum(scores) / len(scores), 1) if scores else None,
            "bbox": bbox,
            "cobertura": (info.resumo.get("cobertura") or None),
            "metricas": metricas,
            "alertas": _ler_alertas(info.path),
        }
