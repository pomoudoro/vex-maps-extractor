#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Diff entre duas coletas por identidade de lugar (Fase 2C).

    .venv/Scripts/python.exe diff.py --antes out/batch-SP-pizzaria-v2 --depois out/batch-SP-pizzaria-v2-nova
    .venv/Scripts/python.exe diff.py --antes A --depois B --saida C --json

Le _lugares_unicos.jsonl/_lugares.jsonl (ou CSVs/pastas index.json) dos dois
diretorios e mostra novos, removidos, alterados e iguais. Sem --saida nao grava
nada; com --saida grava _diff.json e _diff.csv no diretorio informado.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from maps_v2.diff import comparar, escrever
from maps_v2.util import configure_stdio


def parse_args(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(
        description="Compara dois out_dir de coleta por identidade de lugar.",
    )
    parser.add_argument("--antes", type=Path, required=True, help="out_dir da coleta antiga.")
    parser.add_argument("--depois", type=Path, required=True, help="out_dir da coleta nova.")
    parser.add_argument(
        "--saida", type=Path, default=None,
        help="Diretorio onde gravar _diff.json/_diff.csv (sem isso, nao grava).",
    )
    parser.add_argument(
        "--json", action="store_true",
        help="Imprime o diff completo em JSON no stdout (caminhos vao para stderr).",
    )
    return parser.parse_args(argv)


def _mostrar(rotulo: str, linhas: list[dict], *, detalhe=None) -> None:
    if not linhas:
        return
    print(f"\n{rotulo} ({len(linhas)}):")
    for item in linhas[:10]:
        if detalhe is not None:
            print(f"  - {detalhe(item)}")
        else:
            nome = str(item.get("nome") or "(sem nome)").strip()
            identidade = str(item.get("place_id") or "sem place_id").strip()
            print(f"  - {nome} [{identidade}]")
    if len(linhas) > 10:
        print(f"  ... e mais {len(linhas) - 10}")


def main(argv: list[str] | None = None) -> int:
    configure_stdio()
    args = parse_args(argv)
    try:
        diff = comparar(args.antes, args.depois)
        caminhos = escrever(diff, args.saida) if args.saida is not None else None
    except (ValueError, FileNotFoundError, OSError) as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(diff, ensure_ascii=False, indent=2, default=str))
        if caminhos:
            json_path, csv_path = caminhos
            print(f"json: {json_path}", file=sys.stderr)
            print(f"csv: {csv_path}", file=sys.stderr)
        return 0

    resumo = diff["resumo"]
    print(
        f"antes: {diff['antes']['total']} | depois: {diff['depois']['total']} | "
        f"novos {resumo['novos']} | removidos {resumo['removidos']} | "
        f"alterados {resumo['alterados']} | iguais {resumo['iguais']}"
    )
    _mostrar("novos", diff["novos"])
    _mostrar("removidos", diff["removidos"])

    def _alterado(item: dict) -> str:
        campos = ", ".join(item.get("campos") or {})
        return f"{item.get('nome') or '(sem nome)'} [{item.get('chave')}]: {campos}"

    _mostrar("alterados", diff["alterados"], detalhe=_alterado)

    if caminhos:
        json_path, csv_path = caminhos
        print(f"\njson: {json_path}")
        print(f"csv: {csv_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
