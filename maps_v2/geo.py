"""Centroides e raio de viewport por municipio.

Fonte de coordenadas: dataset publico `kelvins/municipios-brasileiros`
(codigo IBGE + latitude/longitude). Para SP, o raio e refinado com a
dispersao dos lugares observados na execucao v1.
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path

from . import parse as p
from .util import BASE_DIR, haversine_km, now_iso, read_json

MUNICIPIOS_PATH = BASE_DIR / "municipios.json"
KELVINS_PATH = BASE_DIR / "municipios_geo_raw.json"
GEO_PATH = BASE_DIR / "municipios_geo.json"
BASELINE_V1 = BASE_DIR / "out" / "batch-SP-pizzaria"

RAIO_PADRAO_SP = 12.0
RAIO_PADRAO_OUTRAS = 25.0
RAIO_MIN = 6.0
RAIO_MAX = 60.0

CAPITAIS = {
    "Rio Branco", "Maceió", "Manaus", "Macapá", "Salvador", "Fortaleza",
    "Brasília", "Vitória", "Goiânia", "São Luís", "Belo Horizonte",
    "Campo Grande", "Cuiabá", "Belém", "João Pessoa", "Recife", "Teresina",
    "Curitiba", "Rio de Janeiro", "Natal", "Porto Velho", "Boa Vista",
    "Porto Alegre", "Florianópolis", "Aracaju", "São Paulo", "Palmas",
}


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _distancia_p90(lat: float, lng: float, coords: list[tuple[float, float]]) -> float | None:
    if len(coords) < 2:
        return None
    dists = sorted(haversine_km(lat, lng, la, ln) for la, ln in coords)
    idx = min(len(dists) - 1, int(round(0.9 * (len(dists) - 1))))
    return dists[idx]


def _coords_do_baseline(cidade_nome: str) -> list[tuple[float, float]]:
    pasta = BASELINE_V1 / p.slug(cidade_nome)
    index = pasta / "index.json"
    if not index.exists():
        return []
    try:
        data = read_json(index)
    except Exception:
        return []
    coords = []
    for place in data.get("lugares") or []:
        c = place.get("coordenadas") or {}
        lat, lng = c.get("lat"), c.get("lng")
        if isinstance(lat, (int, float)) and isinstance(lng, (int, float)):
            coords.append((float(lat), float(lng)))
    return coords


def build_geo(force: bool = False) -> dict:
    if GEO_PATH.exists() and not force:
        try:
            data = read_json(GEO_PATH)
            if isinstance(data, dict) and data.get("municipios"):
                return data
        except Exception:
            pass

    municipios = read_json(MUNICIPIOS_PATH)
    kelvins = []
    if KELVINS_PATH.exists():
        try:
            kelvins = read_json(KELVINS_PATH)
        except Exception:
            kelvins = []
    kel_by_id = {int(x["codigo_ibge"]): x for x in kelvins if x.get("codigo_ibge")}

    entries: dict[str, dict] = {}
    for municipio in municipios:
        muni_id = int(municipio["id"])
        uf = p.uf_of(municipio)
        nome = municipio["nome"]
        k = kel_by_id.get(muni_id)
        lat = float(k["latitude"]) if k and k.get("latitude") is not None else None
        lng = float(k["longitude"]) if k and k.get("longitude") is not None else None
        fonte = "kelvins" if lat is not None else None

        coords = _coords_do_baseline(nome) if uf == "SP" else []
        raio = RAIO_PADRAO_SP if uf == "SP" else RAIO_PADRAO_OUTRAS

        if coords:
            # centro pela mediana: menos sensivel a outliers que a media
            if len(coords) >= 3:
                lat = statistics.median(x[0] for x in coords)
                lng = statistics.median(x[1] for x in coords)
                fonte = "baseline-v1"
            # A amostra v1 esta truncada (35-39 em cidades grandes), entao a
            # dispersao observada subestima a area. Usamos o tamanho da amostra
            # como proxy conservador e deixamos o p90 apenas como piso.
            p90 = _distancia_p90(lat, lng, coords) if lat is not None and lng is not None else None
            raio_amostra = 8.0 + (len(coords) ** 0.5) * 2.5
            if p90 is not None:
                raio_amostra = max(raio_amostra, p90 * 1.5 + 3.0)
            raio = _clamp(raio_amostra, RAIO_MIN, RAIO_MAX)

        if nome in CAPITAIS:
            raio = max(raio, 25.0)

        if lat is None or lng is None:
            continue

        entries[str(muni_id)] = {
            "id": muni_id,
            "nome": nome,
            "uf": uf,
            "lat": round(lat, 7),
            "lng": round(lng, 7),
            "raio_km": round(raio, 1),
            "centro_fonte": fonte,
            "area_km2": None,
            "populacao": None,
        }

    data = {
        "gerado_em": now_iso(),
        "fonte_centroides": "kelvins/municipios-brasileiros + baseline v1 (SP)",
        "total": len(entries),
        "municipios": entries,
    }
    GEO_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8"
    )
    return data


def load_geo(force: bool = False) -> dict:
    return build_geo(force=force)


def geo_de(municipio: dict, geo: dict) -> dict | None:
    return (geo.get("municipios") or {}).get(str(municipio["id"]))


def viewport_de(municipio: dict, geo: dict) -> tuple[float, float, int] | None:
    entry = geo_de(municipio, geo)
    if not entry:
        return None
    raio_km = float(entry.get("raio_km") or RAIO_PADRAO_OUTRAS)
    # `1d` do pb e a altura do viewport em metros; usamos o dobro do raio.
    dist_m = int(round(raio_km * 2000))
    return float(entry["lat"]), float(entry["lng"]), dist_m


def indexar_por_nome(geo: dict) -> dict[tuple[str, str], dict]:
    index = {}
    for entry in (geo.get("municipios") or {}).values():
        index[(entry.get("uf"), p.norm(entry.get("nome")))] = entry
    return index
