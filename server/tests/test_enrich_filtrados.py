"""E-mails só dos lugares filtrados, validade do cache e páginas por site."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import server.app as app_mod  # noqa: E402
import server.enrich_jobs as ej  # noqa: E402
from maps_v2 import enrich  # noqa: E402

DATASET_ID = "SP-campinas-teste"


@pytest.fixture()
def out_dir(tmp_path: Path) -> Path:
    out = tmp_path / "out"
    dataset = out / DATASET_ID
    dataset.mkdir(parents=True)
    lugares = [
        {"place_id": "0x1", "nome": "Pet Shop Azul", "site": "https://azul.example.com",
         "whatsapp": "+5519999990001", "nota": 4.8},
        {"place_id": "0x2", "nome": "Pet Shop Verde", "site": "https://verde.example.com",
         "nota": 3.9},
        {"place_id": "0x3", "nome": "Pet Shop Sem Site", "nota": 4.9},
    ]
    (dataset / "index.json").write_text(
        json.dumps({"estado": "SP", "cidade": "Campinas", "termo": "pet shop",
                    "lugares": lugares}, ensure_ascii=False),
        encoding="utf-8",
    )
    return out


@pytest.fixture()
def client(out_dir: Path, monkeypatch: pytest.MonkeyPatch):
    argvs: list[list[str]] = []

    def _argv(**kw):
        argvs.append(kw)
        return [sys.executable, "-c", "print('[1/1] ok')"]

    manager = ej.EnrichJobManager(out_dir=out_dir, argv_builder=_argv)
    monkeypatch.setenv("MAPS_OUT_DIR", str(out_dir))
    monkeypatch.setattr(app_mod, "_enrich_manager", manager)
    app_mod._repo.cache_clear()
    c = TestClient(app_mod.app)
    c.argvs = argvs  # type: ignore[attr-defined]
    yield c
    manager.parar()
    app_mod._enrich_manager = None


def test_previa_todos_e_so_filtrados(client):
    todos = client.get(f"/api/datasets/{DATASET_ID}/enriquecer/previa").json()
    assert todos == {"lugares": 3, "comSite": 2, "sites": 2,
                     "segundosEstimados": round(2 * app_mod.SEGUNDOS_POR_SITE / 8)}

    filtrados = client.get(
        f"/api/datasets/{DATASET_ID}/enriquecer/previa?somente_filtrados=true&nota_min=4.5"
    ).json()
    assert filtrados["lugares"] == 2      # 0x1 e 0x3
    assert filtrados["comSite"] == 1      # só 0x1 tem site
    assert filtrados["sites"] == 1


def test_post_so_filtrados_grava_ids_e_passa_ao_cli(client, out_dir: Path):
    r = client.post(
        f"/api/datasets/{DATASET_ID}/enriquecer?nota_min=4.5",
        json={"somenteFiltrados": True, "ttlDias": 30, "maxPaginas": 3},
    )
    assert r.status_code == 202, r.text
    kw = client.argvs[-1]
    assert kw["ttl_dias"] == 30 and kw["max_paginas"] == 3
    arquivo = kw["place_ids_arquivo"]
    assert arquivo is not None
    assert enrich.ler_place_ids(arquivo) == {"0x1", "0x3"}


def test_post_sem_filtrados_usa_todos(client):
    r = client.post(f"/api/datasets/{DATASET_ID}/enriquecer?nota_min=4.5", json={})
    assert r.status_code == 202, r.text
    assert client.argvs[-1]["place_ids_arquivo"] is None


def test_post_filtro_vazio_422(client):
    r = client.post(
        f"/api/datasets/{DATASET_ID}/enriquecer?q=nada-bate-com-isso",
        json={"somenteFiltrados": True},
    )
    assert r.status_code == 422
    assert "nenhum lugar" in r.json()["detail"]["msg"]


@pytest.mark.parametrize("body", [{"ttlDias": 0}, {"maxPaginas": 99}])
def test_post_limites_422(client, body):
    r = client.post(f"/api/datasets/{DATASET_ID}/enriquecer", json=body)
    assert r.status_code == 422


def test_argv_padrao_novas_flags(tmp_path: Path):
    ids = tmp_path / "ids.txt"
    argv = ej._argv_padrao(dataset_dir=tmp_path, escopo="todos", workers=8, max_sites=0,
                           refazer=False, ttl_dias=30, max_paginas=3, place_ids_arquivo=ids)
    assert argv[argv.index("--ttl-dias") + 1] == "30"
    assert argv[argv.index("--max-paginas") + 1] == "3"
    assert argv[argv.index("--place-ids-arquivo") + 1] == str(ids)
    padrao = ej._argv_padrao(dataset_dir=tmp_path, escopo="todos", workers=8, max_sites=0,
                             refazer=False)
    assert "--ttl-dias" not in padrao and "--max-paginas" not in padrao
    assert "--place-ids-arquivo" not in padrao


def test_cli_enriquece_so_os_ids(out_dir: Path):
    visitados: list[str] = []

    class Fetcher:
        def get(self, url):
            visitados.append(url)
            from maps_v2.fetch import FetchResult
            return FetchResult(url=url, final_url=url, status=200, texto="<html></html>",
                               content_type="text/html", erro=None, robots_bloqueado=False,
                               bytes_lidos=13)

        def pode_visitar(self, url):
            return True

        def close(self):
            pass

    resumo = enrich.enriquecer(out_dir / DATASET_ID, fetcher=Fetcher(), workers=1,
                               place_ids={"0x2"})
    assert resumo["lugares_com_site"] == 1
    assert all("verde" in url for url in visitados)
    assert visitados
