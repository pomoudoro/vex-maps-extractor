#!/usr/bin/env python3
"""Exemplo: analisar a saida de uma varredura (so biblioteca padrao).

    .venv/Scripts/python.exe exemplos/analisar_resultado.py out/batch-SP-pizzaria-v3
    .venv/Scripts/python.exe exemplos/analisar_resultado.py out/batch-SP-pizzaria-v3 --cidade Campinas --exportar campinas.csv

Mostra totais, top municipios (pelo endereco), melhores avaliadas, cobertura de
contato e de onde vieram os places (consulta principal, extras ou tiles).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import unicodedata
from collections import Counter
from pathlib import Path


def norm(texto: str) -> str:
    base = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in base if not unicodedata.combining(c)).lower().strip()


def ler_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def num(valor, padrao=0.0) -> float:
    try:
        return float(valor)
    except (TypeError, ValueError):
        return padrao


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path, help="Pasta da varredura (com _filtrados.csv)")
    ap.add_argument("--arquivo", default=None,
                    help="_filtrados.csv (padrao; coletas antigas: _pizzarias.csv) ou _lugares_unicos.csv")
    ap.add_argument("--cidade", help="Filtra pelo municipio do endereco (cidade_principal)")
    ap.add_argument("--min-avaliacoes", type=int, default=50, help="Corte do ranking de notas")
    ap.add_argument("--exportar", type=Path, help="Grava o recorte filtrado em CSV")
    args = ap.parse_args()

    arquivo = args.arquivo
    if arquivo is None:
        # coletas antigas so tem _pizzarias.csv
        arquivo = next(
            (n for n in ("_filtrados.csv", "_pizzarias.csv") if (args.out / n).exists()),
            "_filtrados.csv",
        )
    path = args.out / arquivo
    if not path.exists():
        print(f"nao encontrado: {path}")
        return 1
    rows = ler_csv(path)
    if args.cidade:
        rows = [r for r in rows if norm(r["cidade_principal"]) == norm(args.cidade)]
    print(f"{path}  ->  {len(rows)} lugar(es){' em ' + args.cidade if args.cidade else ''}\n")
    if not rows:
        return 0

    resumo = args.out / "_resumo.json"
    if resumo.exists() and not args.cidade:
        r = json.loads(resumo.read_text(encoding="utf-8"))
        m = r.get("metricas") or {}
        print(f"varredura: {r['cidades']} cidades | {r['unicos']} unicos | {r.get('filtrados', r.get('pizzarias'))} do termo | "
              f"{m.get('requisicoes')} req | p95 {m.get('p95_ms')} ms | erros {m.get('erros')}\n")

    print("top municipios (pelo endereco):")
    for cidade, n in Counter(r["cidade_principal"] for r in rows).most_common(10):
        print(f"  {n:>6}  {cidade}")

    print(f"\nmelhores avaliadas (>= {args.min_avaliacoes} avaliacoes):")
    ranking = sorted(
        (r for r in rows if num(r["avaliacoes"]) >= args.min_avaliacoes),
        key=lambda r: (-num(r["nota"]), -num(r["avaliacoes"])),
    )
    for r in ranking[:10]:
        print(f"  {num(r['nota']):.1f}  ({int(num(r['avaliacoes'])):>5})  {r['nome'][:40]:<40}  {r['cidade_principal']}")

    total = len(rows)
    print("\ncontato:")
    for campo in ("telefone", "whatsapp", "site"):
        n = sum(1 for r in rows if r.get(campo))
        print(f"  {campo:<9} {n:>6}  ({100 * n / total:.1f}%)")

    print("\norigem (consulta que achou o place):")
    nomes = {"0": "principal", "1": "extra 1", "2": "extra 2", "tile": "tiling"}
    for chave, n in Counter(r.get("consulta") or "0" for r in rows).most_common():
        print(f"  {nomes.get(chave, chave):<10} {n:>6}")

    longe = sum(1 for r in rows if r.get("longe") == "True")
    if longe:
        print(f"\n{longe} place(s) a >30 km do centro da cidade buscada (coluna 'longe')")

    if args.exportar:
        with args.exportar.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        print(f"\nexportado: {args.exportar} ({len(rows)} linhas)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
