#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Baixa e gera os dados de referencia do VEX Maps Extractor.

Uso:
    .venv/Scripts/python.exe scripts/setup_dados.py
    .venv/Scripts/python.exe scripts/setup_dados.py --force

Arquivos gerados na raiz do projeto (ignorados pelo Git):
    estados.json             27 UFs (IBGE)
    municipios.json          5.571 municipios (IBGE)
    municipios_geo_raw.json  coordenadas (kelvins/municipios-brasileiros)
    municipios_geo.json      centro/raio por municipio (maps_v2.geo)

O script e idempotente: arquivos ja existentes sao mantidos, a menos que
`--force` seja informado.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

IBGE_ESTADOS = "https://servicodados.ibge.gov.br/api/v1/localidades/estados?orderBy=nome"
IBGE_MUNICIPIOS = (
    "https://servicodados.ibge.gov.br/api/v1/localidades/municipios?orderBy=nome"
)
KELVINS_MUNICIPIOS = (
    "https://raw.githubusercontent.com/kelvins/municipios-brasileiros/main/json/municipios.json"
)
USER_AGENT = "vex-maps-extractor/1.0 (+https://github.com/pomoudoro/vex-maps-extractor)"


def baixar_json(url: str):
    """Baixa e decodifica um JSON, removendo BOM se o servidor enviar."""
    req = urllib.request.Request(
        url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read()
    except (urllib.error.URLError, TimeoutError) as exc:
        raise SystemExit(f"Falha ao baixar {url}\n  {exc}") from exc

    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]

    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SystemExit(f"Resposta invalida de {url}\n  {exc}") from exc


def gravar_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    path.write_text(texto, encoding="utf-8")
    mb = path.stat().st_size / (1024 * 1024)
    print(f"  gravado {path.name} ({mb:.2f} MB)")


def pular(path: Path, force: bool) -> bool:
    if path.exists() and not force:
        print(f"  {path.name} ja existe; use --force para baixar de novo")
        return True
    return False


def garantir_estados(force: bool) -> None:
    path = BASE_DIR / "estados.json"
    if pular(path, force):
        return
    print("baixando estados do IBGE ...")
    data = baixar_json(IBGE_ESTADOS)
    if not isinstance(data, list) or len(data) != 27:
        raise SystemExit(f"IBGE retornou {len(data) if isinstance(data, list) else '?'} UFs; esperado 27")
    gravar_json(path, data)


def garantir_municipios(force: bool) -> None:
    path = BASE_DIR / "municipios.json"
    if pular(path, force):
        return
    print("baixando municipios do IBGE ...")
    data = baixar_json(IBGE_MUNICIPIOS)
    if not isinstance(data, list) or len(data) < 5000:
        raise SystemExit(
            f"IBGE retornou {len(data) if isinstance(data, list) else '?'} municipios; esperado ~5571"
        )
    gravar_json(path, data)
    print(f"  {len(data)} municipios")


def garantir_geo_raw(force: bool) -> None:
    path = BASE_DIR / "municipios_geo_raw.json"
    if pular(path, force):
        return
    print("baixando coordenadas (kelvins/municipios-brasileiros) ...")
    data = baixar_json(KELVINS_MUNICIPIOS)
    if not isinstance(data, list) or len(data) < 5000:
        raise SystemExit(
            f"kelvins retornou {len(data) if isinstance(data, list) else '?'} municipios; esperado ~5571"
        )
    gravar_json(path, data)
    print(f"  {len(data)} coordenadas")


def gerar_geo() -> None:
    print("gerando municipios_geo.json ...")
    from maps_v2 import geo as geo_mod

    data = geo_mod.build_geo(force=True)
    total = data.get("total", 0)
    if total < 5000:
        raise SystemExit(f"municipios_geo.json ficou com {total} municipios; esperado ~5571")
    print(f"  {total} municipios com centro/raio")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Baixa/gera os dados de municipios do VEX Maps Extractor."
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Baixa e regenera mesmo se os arquivos ja existirem.",
    )
    parser.add_argument(
        "--sem-geo",
        action="store_true",
        help="Baixa apenas os dados brutos, sem gerar municipios_geo.json.",
    )
    args = parser.parse_args()

    print("VEX Maps Extractor - dados de referencia")
    print(f"raiz: {BASE_DIR}")
    print()

    garantir_estados(args.force)
    garantir_municipios(args.force)
    garantir_geo_raw(args.force)
    if not args.sem_geo:
        gerar_geo()

    print()
    print("Pronto. Proximo passo:")
    print("  .venv/Scripts/python.exe run_parallel.py --help")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
