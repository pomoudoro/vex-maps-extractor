#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Testes da API de diff entre datasets (Fase 2C).

As fixtures são SINTÉTICAS, criadas em tmp por este arquivo (mesmo padrão de
`test_api.py`), para testar o endpoint sem depender de `out/`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import server.app as app_mod  # noqa: E402
from server import datasource as ds  # noqa: E402


# --------------------------------------------------------------------------- #
# FIXTURE: dois batches + dataset vazio + id ambíguo em _runs
# --------------------------------------------------------------------------- #

def _place(
    pid: str,
    nome: str,
    *,
    telefone: str | None = None,
    nota: float | None = 4.0,
    av: int | None = 10,
) -> dict:
    return {
        "nome": nome,
        "place_id": pid,
        "categoria": "Pizzaria",
        "nota": nota,
        "avaliacoes": av,
        "endereco": "Rua A - Centro, Campinas - SP, 13000-000",
        "bairro": "Centro",
        "cep": "13000-000",
        "cidade_endereco": "Campinas",
        "telefone": telefone,
        "site": None,
    }


def _escrever_index(dataset: Path, lugares: list[dict]) -> None:
    pasta = dataset / "sp-campinas"
    pasta.mkdir(parents=True)
    (pasta / "index.json").write_text(json.dumps({
        "estado": "SP", "cidade": "Campinas", "termo": "pizzaria",
        "lugares": lugares,
    }, ensure_ascii=False), encoding="utf-8")


@pytest.fixture()
def out_dir(tmp_path: Path) -> Path:
    out = tmp_path / "out"
    out.mkdir()

    # antes: 0xc:0x1 igual, 0xc:0x2 com telefone antigo, 0xc:0x3 removido
    _escrever_index(out / "batch-SP-a-v2", [
        _place("0xc:0x1", "Pizzaria Um", telefone="(19) 1111-1111", nota=4.5, av=10),
        _place("0xc:0x2", "Pizzaria Dois", telefone="(19) 2222-2222", nota=4.0, av=20),
        _place("0xc:0x3", "Pizzaria Tres", nota=3.5, av=5),
    ])
    # depois: 0xc:0x1 igual, 0xc:0x2 alterado, 0xc:0x4 novo
    _escrever_index(out / "batch-SP-b-v2", [
        _place("0xc:0x1", "Pizzaria Um", telefone="(19) 1111-1111", nota=4.5, av=10),
        _place("0xc:0x2", "Pizzaria Dois", telefone="(19) 9999-9999", nota=4.0, av=20),
        _place("0xc:0x4", "Pizzaria Quatro", nota=5.0, av=1),
    ])

    # dataset descoberto (tem _resumo.json), mas sem nenhum lugar
    vazio = out / "batch-SP-vazio-v2"
    vazio.mkdir()
    (vazio / "_resumo.json").write_text(
        json.dumps({"uf": "SP", "termo": "pizzaria"}, ensure_ascii=False),
        encoding="utf-8",
    )

    # mesmo id de dataset em duas runs: _runs/<job>/dup
    _escrever_index(out / "_runs" / "job-a" / "dup",
                    [_place("0xc:0x9", "Pizzaria Dup", nota=4.0, av=1)])
    _escrever_index(out / "_runs" / "job-b" / "dup",
                    [_place("0xc:0x9", "Pizzaria Dup", nota=4.1, av=1)])
    return out


@pytest.fixture()
def client(out_dir: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("MAPS_OUT_DIR", str(out_dir))
    app_mod._repo.cache_clear()
    return TestClient(app_mod.app)


# --------------------------------------------------------------------------- #
# Resolução id -> pasta
# --------------------------------------------------------------------------- #

def test_caminho_de_resolve_e_sinaliza_ambiguidade(out_dir: Path):
    repos = ds.DatasetRepository(out_dir)
    assert repos.caminho_de("batch-SP-a-v2") == out_dir / "batch-SP-a-v2"
    with pytest.raises(KeyError):
        repos.caminho_de("nao-existe")
    with pytest.raises(ValueError, match="id ambiguo"):
        repos.caminho_de("dup")


# --------------------------------------------------------------------------- #
# GET /api/diff
# --------------------------------------------------------------------------- #

def test_diff_200_resumo_e_shape(client: TestClient, out_dir: Path):
    resposta = client.get(
        "/api/diff",
        params={"antes": "batch-SP-a-v2", "depois": "batch-SP-b-v2"},
    )
    assert resposta.status_code == 200, resposta.text
    body = resposta.json()

    assert body["antes"] == {"id": "batch-SP-a-v2", "total": 3}
    assert body["depois"] == {"id": "batch-SP-b-v2", "total": 3}
    assert body["resumo"] == {"novos": 1, "removidos": 1, "alterados": 1, "iguais": 1}

    assert [linha["place_id"] for linha in body["novos"]] == ["0xc:0x4"]
    assert body["novos"][0]["nome"] == "Pizzaria Quatro"
    assert [linha["place_id"] for linha in body["removidos"]] == ["0xc:0x3"]

    assert len(body["alterados"]) == 1
    alterado = body["alterados"][0]
    assert alterado["chave"] == "0xc:0x2"
    assert alterado["nome"] == "Pizzaria Dois"
    assert alterado["campos"] == {
        "telefone": {"antes": "(19) 2222-2222", "depois": "(19) 9999-9999"},
    }

    # caminho de filesystem nunca vai para o wire
    assert "caminho" not in body["antes"]
    assert "caminho" not in body["depois"]
    assert str(out_dir) not in resposta.text


def test_diff_ids_iguais_400(client: TestClient):
    resposta = client.get(
        "/api/diff",
        params={"antes": "batch-SP-a-v2", "depois": "batch-SP-a-v2"},
    )
    assert resposta.status_code == 400
    detail = resposta.json()["detail"]
    assert detail["code"] == "param_invalid"
    assert "diferentes" in detail["msg"]


def test_diff_id_inexistente_404(client: TestClient):
    resposta = client.get(
        "/api/diff",
        params={"antes": "batch-SP-nao-existe", "depois": "batch-SP-a-v2"},
    )
    assert resposta.status_code == 404
    detail = resposta.json()["detail"]
    assert detail["code"] == "dataset_not_found"
    assert "batch-SP-nao-existe" in detail["msg"]


def test_diff_id_ambiguo_400(client: TestClient):
    resposta = client.get(
        "/api/diff",
        params={"antes": "dup", "depois": "batch-SP-a-v2"},
    )
    assert resposta.status_code == 400
    detail = resposta.json()["detail"]
    assert detail["code"] == "param_invalid"
    assert "id ambiguo" in detail["msg"]
    assert "consolide a run" in detail["msg"]


def test_diff_query_faltando_422(client: TestClient):
    resposta = client.get("/api/diff", params={"antes": "batch-SP-a-v2"})
    assert resposta.status_code == 422
    assert isinstance(resposta.json()["detail"], list)


def test_diff_dataset_sem_lugares_400(client: TestClient, out_dir: Path):
    resposta = client.get(
        "/api/diff",
        params={"antes": "batch-SP-a-v2", "depois": "batch-SP-vazio-v2"},
    )
    assert resposta.status_code == 400
    detail = resposta.json()["detail"]
    assert detail["code"] == "param_invalid"
    assert "nenhum lugar encontrado" in detail["msg"]
    assert "batch-SP-vazio-v2" in detail["msg"]
    assert str(out_dir) not in detail["msg"]


def test_diff_dataset_corrompido_em_antes_422(client: TestClient, out_dir: Path):
    (out_dir / "batch-SP-a-v2" / "sp-campinas" / "index.json").write_text(
        '{"cidade": "Campinas", "lugares": [', encoding="utf-8",
    )

    resposta = client.get(
        "/api/diff",
        params={"antes": "batch-SP-a-v2", "depois": "batch-SP-b-v2"},
    )

    assert resposta.status_code == 422, resposta.text
    detail = resposta.json()["detail"]
    assert detail["code"] == "dataset_invalido"
    assert "batch-SP-a-v2" in detail["msg"]
    assert "sp-campinas/index.json" in detail["msg"]
    assert "JSON invalido" in detail["msg"]
    assert str(out_dir) not in resposta.text


def test_diff_dataset_corrompido_em_depois_422(client: TestClient, out_dir: Path):
    (out_dir / "batch-SP-b-v2" / "sp-campinas" / "index.json").write_text(
        "[]", encoding="utf-8",
    )

    resposta = client.get(
        "/api/diff",
        params={"antes": "batch-SP-a-v2", "depois": "batch-SP-b-v2"},
    )

    assert resposta.status_code == 422, resposta.text
    detail = resposta.json()["detail"]
    assert detail["code"] == "dataset_invalido"
    assert "batch-SP-b-v2" in detail["msg"]
    assert "esperado objeto JSON" in detail["msg"]
    assert str(out_dir) not in resposta.text
