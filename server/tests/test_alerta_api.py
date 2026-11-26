#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Alerta de mudancas (`_alertas.json`) exposto nos metadados do dataset.

As fixtures sao SINTETICAS, criadas em tmp por este arquivo, e nao dependem de
`out/` nem executam o scraper.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import server.app as app_mod  # noqa: E402

ALERTA_VALIDO = {
    "baseline": "batch-SP-baseline-v2",
    "gerado_em": "2026-11-25T10:00:00-03:00",
    "minimo": 2,
    "resumo": {"novos": 3, "removidos": 1, "alterados": 2, "iguais": 40},
    "total": 4,
    "disparado": True,
    # campo extra: tolerado pelo schema, nao aparece no wire
    "observacao": "ignorada",
}


def _index(pasta: Path) -> None:
    """FIXTURE: dataset v1 minimo (index.json na raiz)."""
    pasta.mkdir(parents=True)
    (pasta / "index.json").write_text(json.dumps({
        "estado": "SP", "cidade": "Campinas", "termo": "pizzaria",
        "lugares": [{
            "place_id": "0xf:0x1", "nome": "Pizzaria Alerta",
            "coordenadas": {"lat": -22.90, "lng": -47.06},
        }],
    }, ensure_ascii=False), encoding="utf-8")


@pytest.fixture()
def out_alertas(tmp_path: Path) -> Path:
    """FIXTURE: dataset com alerta valido, sem alerta e com alerta invalido."""
    out = tmp_path / "out_alertas"
    out.mkdir()

    com_alerta = out / "batch-SP-alerta-v2"
    _index(com_alerta)
    (com_alerta / "_alertas.json").write_text(
        json.dumps(ALERTA_VALIDO, ensure_ascii=False), encoding="utf-8")

    sem_alerta = out / "batch-SP-sem-alerta-v2"
    _index(sem_alerta)

    quebrado = out / "batch-SP-alerta-quebrado-v2"
    _index(quebrado)
    (quebrado / "_alertas.json").write_text("{invalido", encoding="utf-8")

    schema_invalido = out / "batch-SP-alerta-schema-v2"
    _index(schema_invalido)
    (schema_invalido / "_alertas.json").write_text(
        json.dumps({"baseline": None, "minimo": "x"}), encoding="utf-8")
    return out


@pytest.fixture()
def client(out_alertas: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("MAPS_OUT_DIR", str(out_alertas))
    app_mod._repo.cache_clear()
    return TestClient(app_mod.app)


def test_alertas_na_lista_e_no_detalhe(client: TestClient):
    lista = client.get("/api/datasets").json()
    por_id = {d["id"]: d for d in lista}
    assert por_id["batch-SP-alerta-v2"]["alertas"] == {
        "baseline": "batch-SP-baseline-v2",
        "geradoEm": "2026-11-25T10:00:00-03:00",
        "minimo": 2,
        "resumo": {"novos": 3, "removidos": 1, "alterados": 2, "iguais": 40},
        "total": 4,
        "disparado": True,
    }

    detalhe = client.get("/api/datasets/batch-SP-alerta-v2").json()
    assert detalhe["alertas"]["disparado"] is True
    assert detalhe["alertas"]["total"] == 4
    assert detalhe["alertas"]["baseline"] == "batch-SP-baseline-v2"
    assert "observacao" not in detalhe["alertas"]


def test_sem_arquivo_de_alerta_retorna_null(client: TestClient):
    lista = client.get("/api/datasets").json()
    por_id = {d["id"]: d for d in lista}
    assert por_id["batch-SP-sem-alerta-v2"]["alertas"] is None
    assert client.get(
        "/api/datasets/batch-SP-sem-alerta-v2").json()["alertas"] is None


def test_alerta_quebrado_nao_quebra_a_api(client: TestClient):
    r = client.get("/api/datasets/batch-SP-alerta-quebrado-v2")
    assert r.status_code == 200
    assert r.json()["alertas"] is None


def test_alerta_fora_do_schema_retorna_null(client: TestClient):
    r = client.get("/api/datasets/batch-SP-alerta-schema-v2")
    assert r.status_code == 200
    assert r.json()["alertas"] is None
