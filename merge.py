#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Merge de varias coletas por identidade de lugar (Fase 2C).

    .venv/Scripts/python.exe merge.py --saida out/batch-SP-combinado-v2 A B
    .venv/Scripts/python.exe merge.py --saida out/batch-SP-combinado-v2 A B C --preferir 2
    .venv/Scripts/python.exe merge.py --saida out/batch-SP-combinado-v2 A B --sem-preencher --json

Le cada entrada com maps_v2.diff.carregar_lugares, agrupa pela mesma chave do
diff.py e escolhe a linha base por completude, ultima ocorrencia ou indice
1-based da entrada. Com --sem-preencher os campos vazios da base nao sao
completados. Grava _lugares_unicos.jsonl/.csv, _resumo.json e _merge.json em
--saida (obrigatorio); sem --saida o argparse recusa e nada e escrito.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from maps_v2.merge import escrever, mesclar
from maps_v2.util import configure_stdio


def parse_args(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(
        description="Mescla coletas por identidade de lugar, sem sobrescrever valores.",
    )
    parser.add_argument(
        "entradas", type=Path, nargs="+",
        help="out_dirs das coletas a mesclar (ao menos 2).",
    )
    parser.add_argument(
        "--saida", type=Path, required=True,
        help="Diretorio onde gravar o layout do consolidado (obrigatorio).",
    )
    parser.add_argument(
        "--preferir", default="mais-completo",
        help="Linha base: mais-completo (padrao), ultima ou o indice 1-based.",
    )
    parser.add_argument(
        "--sem-preencher", action="store_true",
        help="Nao completa campos vazios da base com as outras entradas.",
    )
    parser.add_argument(
        "--forcar", action="store_true",
        help="Sobrescreve os quatro arquivos do merge em um destino com conteudo.",
    )
    parser.add_argument(
        "--json", action="store_true",
        help="Imprime o merge em JSON no stdout, sem as linhas (caminhos em stderr).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    configure_stdio()
    args = parse_args(argv)
    try:
        resultado = mesclar(
            args.entradas,
            preferir=args.preferir,
            preencher_vazios=not args.sem_preencher,
        )
        caminhos = escrever(resultado, args.saida, forcar=args.forcar)
    except (ValueError, FileNotFoundError, OSError) as exc:
        print(f"ERRO: {exc}", file=sys.stderr)
        return 2

    if args.json:
        saida = {chave: valor for chave, valor in resultado.items() if chave != "linhas"}
        print(json.dumps(saida, ensure_ascii=False, indent=2, default=str))
        for rotulo, caminho in caminhos.items():
            print(f"{rotulo}: {caminho}", file=sys.stderr)
        return 0

    resumo = resultado["resumo"]
    fontes = ", ".join(fonte["id"] for fonte in resultado["fontes"])
    print(
        f"unicos: {resumo['unicos']} de {resumo['linhas']} linhas | "
        f"duplicados: {resumo['duplicados']} | fontes: {fontes}"
    )
    print(f"termos: {', '.join(resumo['termos']) or '(nenhum)'}")
    print(f"ufs: {', '.join(resumo['ufs']) or '(nenhuma)'}")
    for rotulo, caminho in caminhos.items():
        print(f"{rotulo}: {caminho}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
