#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Auditoria da varredura (v1 dom e v2 endpoint).

    .venv/Scripts/python.exe verify.py --out out/batch-SP-pizzaria --uf SP
    .venv/Scripts/python.exe verify.py --out out/batch-SP-pizzaria-v2 --uf SP --strict

Verifica checkpoint, integridade das pastas, totais, duplicacao, cobertura
de campos, saturacao das cidades grandes, tempo e consolidacao.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

import main as m
import batch as b

BASE_DIR = Path(__file__).resolve().parent
ISO_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2}T[^\]]+)\]")
HMS_RE = re.compile(r"^\[(\d{2}:\d{2}:\d{2})\]")

# Lista explicita do plano (secao 2.2). O heuristico "v2 >= 100" marcaria
# cidades medias como Aparecida/Bertioga como se fossem grandes.
GRANDES_SP = {
    "São Paulo", "Campinas", "Guarulhos", "Santos", "Ribeirão Preto",
    "Sorocaba", "São José do Rio Preto", "Osasco", "Santo André",
    "Jundiaí", "Marília", "Presidente Prudente", "Bauru", "Araçatuba",
    "São Carlos", "Piracicaba",
}


def parse_args():
    p = argparse.ArgumentParser(description="Auditoria do batch v1/v2.")
    p.add_argument("--out", type=Path, default=BASE_DIR / "out" / "batch-SP-pizzaria")
    p.add_argument("--uf", default="SP")
    p.add_argument("--termo", default="pizzaria")
    p.add_argument("--strict", action="store_true", help="Falha em avisos e cidades faltantes.")
    p.add_argument(
        "--v1-dir", type=Path, default=None,
        help="Coleta v1 para o diff (padrao: out/batch-UF-termo, se existir).",
    )
    p.add_argument("--min-grande", type=int, default=150, help="Minimo para cidade grande.")
    p.add_argument(
        "--parcial", action="store_true",
        help="Execucao parcial (canario): cidades pendentes nao contam como problema.",
    )
    args = p.parse_args()
    if args.v1_dir is None:
        args.v1_dir = BASE_DIR / "out" / f"batch-{args.uf}-{m.slug(args.termo)}"
    return args


NAO_EXECUTADAS = {"pendente", "em_andamento", None}
# A lista do endpoint terminou antes do teto: resultado completo para o viewport.
ESGOTADA = {"ultima_pagina_curta", "pagina_vazia"}


def _is_v2(out: Path) -> bool:
    if (out / "_progresso.db").exists():
        return True
    for pasta in out.iterdir():
        index = pasta / "index.json"
        if not pasta.is_dir() or not index.exists():
            continue
        try:
            data = json.loads(index.read_text(encoding="utf-8"))
        except Exception:
            continue
        if data.get("engine") == "endpoint":
            return True
    return False


def _checkpoint(out: Path) -> dict:
    path = out / "_progresso.json"
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data.get("cidades"), dict):
                return data
        except Exception:
            pass
    db = out / "_progresso.db"
    if db.exists():
        from maps_v2.store import Store

        store = Store(db)
        try:
            return store.export_progress(out / "_progresso.json")
        finally:
            store.close()
    return {"cidades": {}}


def _expected_cities(uf: str) -> int | None:
    path = BASE_DIR / "municipios.json"
    if not path.exists():
        return None
    try:
        municipios = json.loads(path.read_text(encoding="utf-8-sig"))
        return sum(1 for x in municipios if m.uf_of(x) == uf)
    except Exception:
        return None


def _duracao(out: Path) -> tuple[str, float] | None:
    path = out / "_log.txt"
    if not path.exists():
        return None
    marcas_iso, marcas_hms = [], []
    for linha in path.read_text(encoding="utf-8", errors="replace").splitlines():
        mi = ISO_RE.match(linha)
        if mi:
            try:
                marcas_iso.append(datetime.fromisoformat(mi.group(1)))
            except Exception:
                pass
        mh = HMS_RE.match(linha)
        if mh:
            marcas_hms.append(mh.group(1))
    if marcas_iso:
        t0, t1 = min(marcas_iso), max(marcas_iso)
        return t0.isoformat(timespec="seconds"), (t1 - t0).total_seconds()
    if marcas_hms:
        fmt = "%H:%M:%S"
        t0 = datetime.strptime(marcas_hms[0], fmt)
        t1 = datetime.strptime(marcas_hms[-1], fmt)
        seg = (t1 - t0).total_seconds()
        if seg < 0:
            seg += 86400
        return marcas_hms[0], seg
    return None


def _v1_counts(path: Path) -> dict[str, int]:
    ck = path / "_progresso.json"
    if not ck.exists():
        return {}
    try:
        data = json.loads(ck.read_text(encoding="utf-8"))
        return {
            str(k): int(v.get("lugares") or 0)
            for k, v in (data.get("cidades") or {}).items()
        }
    except Exception:
        return {}


# --------------------------------------------------------------------------- #
# Auditoria so de leitura (interface: GET /api/datasets/{id}/verificar)
# --------------------------------------------------------------------------- #

def _milhar(n: int) -> str:
    """12345 -> "12.345" (separador brasileiro)."""
    return f"{n:,}".replace(",", ".")


def _cidades_do_checkpoint(out: Path) -> dict[str, dict]:
    """Cidades de todos os checkpoints (multi-termo incluso), sem escrever nada.

    Prefere o SQLite (aberto em modo somente leitura); cai para o JSON exportado.
    """
    import sqlite3

    cidades: dict[str, dict] = {}
    for db in sorted(out.glob("_progresso*.db")):
        try:
            conn = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        except sqlite3.Error:
            continue
        try:
            conn.row_factory = sqlite3.Row
            for row in conn.execute("SELECT id, nome, status, lugares, erro FROM cidades"):
                chave = f"{db.stem}:{row['id']}"
                cidades[chave] = dict(row)
        except sqlite3.Error:
            pass
        finally:
            conn.close()
    if cidades:
        return cidades
    for arquivo in sorted(out.glob("_progresso*.json")):
        try:
            data = json.loads(arquivo.read_text(encoding="utf-8"))
        except Exception:
            continue
        for cid, cidade in (data.get("cidades") or {}).items():
            cidades[f"{arquivo.stem}:{cid}"] = cidade
    return cidades


def auditar(out: Path) -> dict:
    """Checagens da coleta em linguagem simples, sem alterar nenhum arquivo.

    Devolve ``{"checagens": [{"nivel": ok|aviso|erro, "titulo", "detalhe"}],
    "numeros": {...}}``. Diferente do ``main()``, nao reconsolida a coleta.
    """
    out = Path(out)
    checagens: list[dict] = []
    numeros: dict = {}

    def add(nivel: str, titulo: str, detalhe: str = "") -> None:
        checagens.append({"nivel": nivel, "titulo": titulo, "detalhe": detalhe})

    if not out.is_dir():
        add("erro", "Pasta da coleta não encontrada", str(out))
        return {"checagens": checagens, "numeros": numeros}

    cidades = _cidades_do_checkpoint(out)
    status = Counter(c.get("status") for c in cidades.values())
    numeros["cidades"] = len(cidades)
    numeros["por_status"] = dict(status)
    if cidades:
        pendentes = [c.get("nome") for c in cidades.values() if c.get("status") in NAO_EXECUTADAS]
        if pendentes:
            add("aviso", f"{len(pendentes)} cidade(s) ainda não coletada(s)",
                "A coleta parou antes do fim. Use Continuar no Histórico para terminar. "
                f"Exemplos: {', '.join(str(x) for x in pendentes[:5])}")
        else:
            add("ok", f"Todas as {len(cidades)} cidade(s) foram coletadas")
        for nome_status, titulo in (("erro", "com erro"), ("bloqueado", "interrompida(s) por bloqueio")):
            lista = [c for c in cidades.values() if c.get("status") == nome_status]
            if lista:
                exemplos = "; ".join(
                    f"{c.get('nome')}: {c.get('erro') or nome_status}" for c in lista[:5]
                )
                add("erro", f"{len(lista)} cidade(s) {titulo}",
                    "Elas voltam para a fila quando você usa Continuar. " + exemplos)
        vazias = [c.get("nome") for c in cidades.values()
                  if c.get("status") == "ok" and int(c.get("lugares") or 0) == 0]
        if vazias:
            add("aviso", f"{len(vazias)} cidade(s) terminaram sem nenhum lugar",
                f"Pode ser normal em cidades pequenas. Exemplos: {', '.join(map(str, vazias[:5]))}")

    pastas = [x for x in out.iterdir() if x.is_dir() and not x.name.startswith(("_", "."))]
    com_index = [x for x in pastas if (x / "index.json").exists()]
    sem_index = [x.name for x in pastas if not (x / "index.json").exists()]
    if (out / "index.json").exists():
        com_index.append(out)
    if sem_index:
        add("aviso", f"{len(sem_index)} pasta(s) de cidade sem resultado gravado",
            f"Exemplos: {', '.join(sem_index[:5])}")

    lugares_index = 0
    repetidos_internos = 0
    campos = Counter()
    ilegiveis = []
    for pasta in com_index:
        try:
            data = json.loads((pasta / "index.json").read_text(encoding="utf-8"))
        except Exception:
            ilegiveis.append(pasta.name)
            continue
        lugares = data.get("lugares") or []
        lugares_index += len(lugares)
        ids = [x.get("place_id") for x in lugares if x.get("place_id")]
        if len(ids) != len(set(ids)):
            repetidos_internos += 1
        for campo in ("telefone", "site", "nota", "endereco"):
            campos[campo] += sum(1 for x in lugares if x.get(campo))
        campos["coordenadas"] += sum(1 for x in lugares if x.get("coordenadas"))
    numeros["lugares"] = lugares_index
    if ilegiveis:
        add("erro", f"{len(ilegiveis)} arquivo(s) de cidade ilegível(is)",
            f"Exemplos: {', '.join(ilegiveis[:5])}")
    if repetidos_internos:
        add("aviso", f"{repetidos_internos} cidade(s) com o mesmo lugar repetido",
            "A coleta consolidada remove as repetições.")

    resumo: dict = {}
    resumo_path = out / "_resumo.json"
    if resumo_path.exists():
        try:
            resumo = json.loads(resumo_path.read_text(encoding="utf-8"))
        except Exception:
            add("erro", "Resumo da coleta ilegível", str(resumo_path.name))
    if resumo:
        numeros["unicos"] = resumo.get("unicos")
        linhas = resumo.get("linhas")
        if linhas is not None and com_index and int(linhas) != lugares_index:
            add("aviso", "O resultado consolidado está desatualizado",
                f"Consolidado com {_milhar(int(linhas))} linha(s), mas as cidades somam {_milhar(lugares_index)}. "
                "Continue a coleta (ou rode --consolidar) para atualizar.")
        elif linhas is not None:
            unicos = resumo.get("unicos")
            add("ok", "Resultado consolidado em dia",
                f"{_milhar(unicos)} lugar(es) único(s)" if isinstance(unicos, int) else "")
        metricas = resumo.get("metricas") or {}
        if metricas.get("requisicoes"):
            numeros["requisicoes"] = metricas.get("requisicoes")
            erros = int(metricas.get("erros") or 0)
            if erros:
                pct = 100 * erros / max(1, int(metricas["requisicoes"]))
                add("aviso" if pct < 5 else "erro",
                    f"{erros} busca(s) com erro ({pct:.1f}%)",
                    "Muitos erros costumam indicar bloqueio do Google ou internet instável.")
    elif com_index:
        add("aviso", "A coleta ainda não foi consolidada",
            "O resultado final aparece quando a coleta termina.")

    if lugares_index:
        cobertura = {campo: round(100 * n / lugares_index, 1) for campo, n in campos.items()}
        numeros["cobertura_pct"] = cobertura
        add("ok", "Dados encontrados",
            f"telefone {cobertura.get('telefone', 0)}% · site {cobertura.get('site', 0)}% · "
            f"nota {cobertura.get('nota', 0)}% · coordenadas {cobertura.get('coordenadas', 0)}%")
    elif com_index:
        add("aviso", "Nenhum lugar encontrado nesta coleta")

    dur = _duracao(out)
    if dur:
        numeros["duracao_s"] = round(dur[1])
    stderr = out / "_stderr.txt"
    if stderr.exists() and stderr.stat().st_size:
        add("aviso", "O processo registrou mensagens de erro", "Veja _stderr.txt na pasta da coleta.")

    ordem = {"erro": 0, "aviso": 1, "ok": 2}
    checagens.sort(key=lambda c: ordem.get(c["nivel"], 3))
    numeros["resultado"] = (
        "erro" if any(c["nivel"] == "erro" for c in checagens)
        else "aviso" if any(c["nivel"] == "aviso" for c in checagens) else "ok"
    )
    return {"checagens": checagens, "numeros": numeros}


def main() -> int:
    args = parse_args()
    out = args.out
    v2 = _is_v2(out)
    problemas: list[str] = []
    avisos: list[str] = []

    if not out.exists():
        print(f"ERRO: pasta nao encontrada: {out}")
        return 1

    print("=" * 72)
    print(f"AUDITORIA {'v2 endpoint' if v2 else 'v1 dom'}  {out}")
    print("=" * 72)

    ck = _checkpoint(out)
    cidades = ck.get("cidades", {})
    status = Counter(c.get("status") for c in cidades.values())
    print(f"\n[checkpoint] {len(cidades)} cidade(s): {dict(status)}")
    esperado = _expected_cities(args.uf)
    if esperado and len(cidades) != esperado:
        msg = f"checkpoint tem {len(cidades)} cidades (esperado {esperado} em {args.uf})"
        if args.parcial:
            print(f"  (parcial) {msg}")
        else:
            (problemas if args.strict else avisos).append(msg)

    faltantes = [c.get("nome") for c in cidades.values() if c.get("status") in NAO_EXECUTADAS]
    executadas = {cid: c for cid, c in cidades.items() if c.get("status") not in NAO_EXECUTADAS}
    if faltantes:
        msg = f"{len(faltantes)} cidade(s) faltantes (nao executadas): {faltantes[:5]}"
        if args.parcial:
            print(f"  (parcial) {msg}")
        else:
            (problemas if args.strict else avisos).append(msg)

    for nome_status in ("erro", "bloqueado", "interrompido"):
        if status.get(nome_status):
            problemas.append(f"{status[nome_status]} cidade(s) com status {nome_status}")
            for c in cidades.values():
                if c.get("status") == nome_status:
                    print(f"  ! {c.get('nome')}: {c.get('erro') or nome_status}")

    ok_vazias = [
        c.get("nome") for c in cidades.values()
        if c.get("status") == "ok" and int(c.get("lugares") or 0) == 0
    ]
    if ok_vazias:
        problemas.append(f"{len(ok_vazias)} cidade(s) ok com 0 lugares: {ok_vazias[:5]}")
    sem_resultados = [
        c.get("nome") for c in cidades.values() if c.get("status") == "sem_resultados"
    ]
    if sem_resultados:
        avisos.append(f"{len(sem_resultados)} cidade(s) sem_resultados: {sem_resultados[:5]}")

    # -- pastas / indices ---------------------------------------------------
    pastas = [x for x in out.iterdir() if x.is_dir()]
    com_index = [x for x in pastas if (x / "index.json").exists()]
    sem_index = [x.name for x in pastas if not (x / "index.json").exists()]
    print(f"\n[pastas] {len(pastas)} | com index.json: {len(com_index)}")
    if sem_index:
        problemas.append(f"{len(sem_index)} pasta(s) sem index.json: {sem_index[:5]}")

    sem_lote, lugares_index, detalhes_index = [], 0, 0
    completos = Counter()
    por_cidade: list[tuple[str, int, bool]] = []
    parada_por_cidade: dict[str, str] = {}
    duplicados_internos = 0

    for pasta in com_index:
        try:
            data = json.loads((pasta / "index.json").read_text(encoding="utf-8"))
        except Exception as exc:
            problemas.append(f"index ilegivel: {pasta.name} ({exc})")
            continue
        lugares = data.get("lugares") or []
        lugares_index += len(lugares)
        detalhes_index += sum(1 for x in lugares if x.get("detalhe"))
        nome = data.get("cidade") or pasta.name
        por_cidade.append((nome, len(lugares), bool(data.get("saturado"))))
        parada_por_cidade[nome] = data.get("parada") or ""

        if v2:
            if not (pasta / "search" / "paginas.jsonl.gz").exists():
                sem_lote.append(pasta.name)
        elif not list((pasta / "search").glob("lote_*.json")):
            sem_lote.append(pasta.name)

        ids = [x.get("place_id") for x in lugares if x.get("place_id")]
        if len(ids) != len(set(ids)):
            duplicados_internos += 1

        for campo in ("nome", "categoria", "nota", "avaliacoes", "endereco",
                      "bairro", "cep", "telefone", "site"):
            completos[campo] += sum(1 for x in lugares if x.get(campo))
        completos["coordenadas"] += sum(1 for x in lugares if x.get("coordenadas"))
        completos["cidade_endereco"] += sum(1 for x in lugares if x.get("cidade_endereco"))

    print(f"[indices] lugares: {lugares_index} | com detalhe: {detalhes_index}")
    if sem_lote:
        problemas.append(f"{len(sem_lote)} cidade(s) sem lote de pesquisa: {sem_lote[:5]}")
    if duplicados_internos:
        problemas.append(f"{duplicados_internos} cidade(s) com place_id repetido no proprio index")

    if lugares_index:
        print("\n[cobertura de campos]")
        for campo in ("nome", "categoria", "nota", "avaliacoes", "endereco",
                      "bairro", "cep", "cidade_endereco", "telefone", "site", "coordenadas"):
            n = completos[campo]
            print(f"  {campo:<16} {n:>6}  {100 * n / lugares_index:5.1f}%")

    # -- consolidacao -------------------------------------------------------
    if v2:
        from maps_v2 import consolidate as v2cons
        from maps_v2 import geo as v2geo

        geo = v2geo.load_geo()
        resumo = v2cons.consolidar(
            out, args.uf, args.termo, geo=geo,
            v1_dir=(args.v1_dir if args.v1_dir and args.v1_dir.exists() else None),
        )
        total, unicos, filtrados = resumo["linhas"], resumo["unicos"], resumo["filtrados"]
        n_cidades = resumo["cidades"]
    else:
        total, unicos, filtrados, n_cidades = b.consolidar(out, args.uf, args.termo)

    print(
        f"\n[consolidado] {total} linha(s) | {unicos} unicos | "
        f"{filtrados} do termo | {n_cidades} cidade(s)"
    )
    if v2:
        print(
            f"[consultas] unicos por consulta (0=principal): {resumo.get('por_consulta')} | "
            f"longe (>30 km do centro): {resumo.get('longe')} | "
            f"fora da UF (fora de _filtrados): {resumo.get('fora_uf')}"
        )
    if total != lugares_index:
        problemas.append(f"CSV ({total}) != soma dos indices ({lugares_index})")

    # -- duplicacao ---------------------------------------------------------
    ids = Counter()
    for pasta in com_index:
        try:
            data = json.loads((pasta / "index.json").read_text(encoding="utf-8"))
        except Exception:
            continue
        for x in data.get("lugares") or []:
            if x.get("place_id"):
                ids[x["place_id"]] += 1
    repetidos = {k: v for k, v in ids.items() if v > 1}
    print(
        f"\n[duplicacao] {len(ids)} place_id(s) distintos | "
        f"{len(repetidos)} aparecem em mais de uma cidade"
    )
    if repetidos:
        print("  top:", sorted(repetidos.items(), key=lambda kv: -kv[1])[:5])

    # -- saturacao / cidades grandes ---------------------------------------
    v1_counts = _v1_counts(args.v1_dir) if args.v1_dir else {}
    grandes = []
    for cid, c in executadas.items():
        nome = c.get("nome")
        v1_n = v1_counts.get(str(cid), 0)
        v2_n = int(c.get("lugares") or 0)
        if args.uf == "SP":
            eh_grande = nome in GRANDES_SP
        else:
            eh_grande = v1_n >= 40 or v2_n >= 100
        if eh_grande:
            grandes.append((
                nome, v1_n, v2_n, bool(c.get("saturado")),
                parada_por_cidade.get(nome) in ESGOTADA,
            ))
    if grandes:
        print("\n[cidades grandes]")
        for nome, v1_n, v2_n, sat, esgotada in sorted(grandes, key=lambda x: -x[2]):
            marca = " SATURADA" if sat else (" esgotada" if esgotada else "")
            print(f"  {v2_n:>4}  (v1 {v1_n:>3})  {nome}{marca}")
            if v2_n < args.min_grande and not sat and not esgotada:
                avisos.append(
                    f"{nome}: {v2_n} lugares (<{args.min_grande}), nao saturada "
                    f"(parada={parada_por_cidade.get(nome) or '?'})"
                )

    # crescimento individual: observacao, nao bloqueia o gate F3
    baixas = []
    for cid, c in executadas.items():
        v1_n = v1_counts.get(str(cid), 0)
        v2_n = int(c.get("lugares") or 0)
        if v1_n >= 20 and v2_n < 1.5 * v1_n:
            baixas.append((c.get("nome"), v1_n, v2_n, v2_n / v1_n))
    if baixas:
        print(f"\n[crescimento <1,5x a v1 em {len(baixas)} cidade(s) com v1>=20]")
        for nome, v1_n, v2_n, ratio in sorted(baixas, key=lambda x: x[3])[:15]:
            print(f"  {ratio:>5.2f}x  (v1 {v1_n:>3} -> v2 {v2_n:>3})  {nome}")

    # -- tempo --------------------------------------------------------------
    dur = _duracao(out)
    if dur:
        rotulo, seg = dur
        media = seg / len(executadas) if executadas else 0
        print(
            f"\n[tempo] {rotulo} -> {seg/3600:.2f}h ({seg/60:.0f} min) | "
            f"media {media:.1f}s/cidade"
        )
    resumo_path = out / "_resumo.json"
    if resumo_path.exists():
        try:
            resumo = json.loads(resumo_path.read_text(encoding="utf-8"))
            metricas = resumo.get("metricas") or {}
            if metricas:
                print(
                    f"[metricas] {metricas.get('requisicoes')} req | "
                    f"p50 {metricas.get('p50_ms')}ms | p95 {metricas.get('p95_ms')}ms | "
                    f"erros {metricas.get('erros')}"
                )
        except Exception:
            pass

    stderr = out / "_stderr.txt"
    if stderr.exists() and stderr.stat().st_size:
        problemas.append("stderr nao vazio")

    # -- veredito -----------------------------------------------------------
    if args.strict:
        problemas.extend(avisos)
        avisos = []
    print("\n" + "=" * 72)
    if problemas:
        print(f"RESULTADO: {len(problemas)} problema(s)")
        for item in problemas:
            print(f"  ! {item}")
    else:
        print("RESULTADO: OK - nenhum problema encontrado")
    if avisos:
        print(f"\n{len(avisos)} aviso(s):")
        for item in avisos:
            print(f"  - {item}")
    print("=" * 72)
    return 0 if not problemas else 2


if __name__ == "__main__":
    raise SystemExit(main())
