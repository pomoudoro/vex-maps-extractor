#!/usr/bin/env python3
"""Exemplo: usar o motor v2 como biblioteca para coletar UMA cidade.

    .venv/Scripts/python.exe exemplos/coletar_uma_cidade.py "Campinas"
    .venv/Scripts/python.exe exemplos/coletar_uma_cidade.py "Pederneiras" --termo pizzaria --uf SP --json pederneiras.json

Passos (os mesmos do run_parallel.py, sem fila/SQLite):
  1. abre o Chrome real via CDP (perfil dedicado)
  2. captura o template da URL do endpoint numa busca da capital (unico uso de DOM)
  3. pagina a cidade pelo endpoint JSON, com as consultas extras se vierem poucos lugares
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

import main as v1  # noqa: E402  (BrowserSession, CHROME)
from maps_v2 import geo as geo_mod  # noqa: E402
from maps_v2 import parse as p  # noqa: E402
from maps_v2.collector import CityState, build_extra_queries  # noqa: E402
from maps_v2.endpoint import EndpointClient  # noqa: E402
from maps_v2.runner import CAPITAIS, formatos_extras  # noqa: E402
from maps_v2.template import capture_template  # noqa: E402
from maps_v2.util import TokenBucket  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cidade")
    ap.add_argument("--uf", default="SP")
    ap.add_argument("--termo", default="pizzaria")
    ap.add_argument("--rate", type=float, default=2.0, help="requisicoes/s")
    ap.add_argument("--json", type=Path, help="grava os lugares em JSON")
    args = ap.parse_args()

    geo = geo_mod.indexar_por_nome(geo_mod.load_geo())
    g = geo.get((args.uf, p.norm(args.cidade)))
    if not g:
        print(f"municipio nao encontrado: {args.cidade}/{args.uf}")
        return 1

    with v1.BrowserSession(chrome=v1.CHROME, profile=r"C:\chrome-bot-profile-exemplo", port=9350) as page:
        template = capture_template(page, CAPITAIS[args.uf], args.uf, args.termo)
        client = EndpointClient(page, bucket=TokenBucket(args.rate, capacity=2.0))

        state = CityState(
            cidade={"id": g["id"], "nome": g["nome"]}, uf=args.uf, termo=args.termo,
            lat=float(g["lat"]), lng=float(g["lng"]),
            dist_m=int(float(g.get("raio_km") or 25) * 2000),
            extras=build_extra_queries(formatos_extras(None, args.termo), g["nome"], args.uf, args.termo),
            extras_ate=40,
        )
        while not state.done:
            consulta, offset = state.query, state.offset  # apply_page pode avancar para a proxima consulta
            res = client.fetch_batch([(offset, state.next_url(template))])[0]
            novos = state.apply_page(res)
            print(f"  [{consulta}] offset {offset:>3}: {len(res.places):>2} places, {novos:>2} novos")
        result = state.result()

    print(f"\n{result.nome}: {len(result.places)} lugares | {result.paginas} paginas | "
          f"parada={result.stop_reason} | por consulta={result.por_consulta}")
    for place in result.places[:10]:
        print(f"  {place.get('nota') or '-':>3}  {place['nome'][:45]:<45}  {place.get('telefone') or ''}")
    if args.json:
        args.json.write_text(json.dumps(result.places, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(f"\ngravado: {args.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
