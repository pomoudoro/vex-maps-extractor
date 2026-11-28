#!/usr/bin/env python3
"""Exemplo: planejar o tiling de um municipio sem abrir o Chrome.

    .venv/Scripts/python.exe exemplos/ver_tiles_de_uma_cidade.py "Sao Paulo"
    .venv/Scripts/python.exe exemplos/ver_tiles_de_uma_cidade.py Campinas --tile-km 6 --geojson campinas_tiles.geojson

Baixa (ou le do cache malhas/) o poligono IBGE, monta a grade inicial do quadtree
e estima o custo. O .geojson abre em geojson.io / QGIS para ver os tiles no mapa.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from maps_v2 import geo as geo_mod  # noqa: E402
from maps_v2 import parse as p  # noqa: E402
from maps_v2.tiling import KM_LAT, carregar_malha, dist_do_tile, grade  # noqa: E402


def quadrado(tile: dict) -> list[list[float]]:
    dlat = tile["passo_km"] / 2 / KM_LAT
    dlng = tile["passo_km"] / 2 / (KM_LAT * math.cos(math.radians(tile["lat"])))
    la, ln = tile["lat"], tile["lng"]
    return [[ln - dlng, la - dlat], [ln + dlng, la - dlat], [ln + dlng, la + dlat],
            [ln - dlng, la + dlat], [ln - dlng, la - dlat]]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cidade")
    ap.add_argument("--uf", default="SP")
    ap.add_argument("--tile-km", type=float, default=12.0)
    ap.add_argument("--geojson", type=Path, help="grava municipio + tiles em GeoJSON")
    args = ap.parse_args()

    g = geo_mod.indexar_por_nome(geo_mod.load_geo()).get((args.uf, p.norm(args.cidade)))
    if not g:
        print(f"municipio nao encontrado: {args.cidade}/{args.uf}")
        return 1
    aneis = carregar_malha(g["id"])
    tiles = grade(aneis, args.tile_km)

    lats = [y for a in aneis for _, y in a]
    lngs = [x for a in aneis for x, _ in a]
    alt_km = (max(lats) - min(lats)) * KM_LAT
    larg_km = (max(lngs) - min(lngs)) * KM_LAT * math.cos(math.radians(g["lat"]))
    print(f"{g['nome']}/{args.uf} (IBGE {g['id']}): caixa de {larg_km:.0f} x {alt_km:.0f} km")
    print(f"grade inicial: {len(tiles)} tile(s) de {args.tile_km:g} km | viewport 1d={dist_do_tile(args.tile_km)} m")
    print(f"custo minimo: {len(tiles)} req (~{len(tiles) / 2.5 / 60:.1f} min a 2,5 req/s); "
          f"tiles densos se dividem em 4 ate 1,5 km e paginam mais")

    if args.geojson:
        feats = [{"type": "Feature", "properties": {"nome": g["nome"]},
                  "geometry": {"type": "Polygon", "coordinates": [[list(pt) for pt in a] for a in aneis]}}]
        feats += [{"type": "Feature", "properties": {"chave": t["chave"], "passo_km": t["passo_km"]},
                   "geometry": {"type": "Polygon", "coordinates": [quadrado(t)]}} for t in tiles]
        args.geojson.write_text(json.dumps({"type": "FeatureCollection", "features": feats}), encoding="utf-8")
        print(f"gravado: {args.geojson}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
