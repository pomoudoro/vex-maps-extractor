#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Testes da API de merge de coletas (Fase 3).

As fixtures são SINTÉTICAS, criadas em tmp por este arquivo (mesmo padrão de
`test_api.py`), para testar o endpoint sem depender de `out/`.
"""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import server.app as app_mod  # noqa: E402


# --------------------------------------------------------------------------- #
# FIXTURE: dois batches + id ambíguo em _runs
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

    _escrever_index(out / "batch-SP-a-v2", [
        _place("0xc:0x1", "Pizzaria Um", telefone="(19) 1111-1111", nota=4.5, av=10),
        _place("0xc:0x2", "Pizzaria Dois", nota=4.0, av=20),
        _place("0xc:0x3", "Pizzaria Tres", nota=3.5, av=5),
    ])
    _escrever_index(out / "batch-SP-b-v2", [
        _place("0xc:0x1", "Pizzaria Um", telefone="(19) 1111-1111", nota=4.5, av=10),
        _place("0xc:0x2", "Pizzaria Dois", telefone="(19) 2222-2222", nota=4.0, av=20),
        _place("0xc:0x4", "Pizzaria Quatro", nota=5.0, av=1),
    ])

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


def _merge(client: TestClient, **corpo) -> object:
    return client.post("/api/merge", json=corpo)


# --------------------------------------------------------------------------- #
# POST /api/merge
# --------------------------------------------------------------------------- #

def test_merge_200_cria_dataset_visivel_em_datasets(client: TestClient, out_dir: Path):
    resposta = _merge(
        client,
        datasets=["batch-SP-a-v2", "batch-SP-b-v2"],
        saida="batch-SP-combinado-v2",
    )
    assert resposta.status_code == 200, resposta.text
    assert resposta.json() == {
        "id": "batch-SP-combinado-v2",
        "total": 6,
        "unicos": 4,
        "duplicados": 2,
        "fontes": ["batch-SP-a-v2", "batch-SP-b-v2"],
    }
    assert str(out_dir) not in resposta.text

    destino = out_dir / "batch-SP-combinado-v2"
    for nome in ("_lugares_unicos.jsonl", "_lugares_unicos.csv", "_resumo.json", "_merge.json"):
        assert (destino / nome).is_file(), nome

    listagem = client.get("/api/datasets")
    assert listagem.status_code == 200, listagem.text
    por_id = {dataset["id"]: dataset for dataset in listagem.json()}
    assert "batch-SP-combinado-v2" in por_id
    assert por_id["batch-SP-combinado-v2"]["total"] == 4


def test_merge_menos_de_dois_ids_400(client: TestClient, out_dir: Path):
    resposta = _merge(client, datasets=["batch-SP-a-v2"], saida="combinado-v2")
    assert resposta.status_code == 400, resposta.text
    assert resposta.json()["detail"]["code"] == "param_invalid"
    assert not (out_dir / "combinado-v2").exists()


def test_merge_ids_repetidos_400(client: TestClient, out_dir: Path):
    resposta = _merge(
        client,
        datasets=["batch-SP-a-v2", "batch-SP-a-v2"],
        saida="combinado-v2",
    )
    assert resposta.status_code == 400, resposta.text
    assert resposta.json()["detail"]["code"] == "param_invalid"
    assert not (out_dir / "combinado-v2").exists()


@pytest.mark.parametrize("saida", ["../x", "", "com/barra", "com\\barra", ".", ".."])
def test_merge_saida_invalida_400(client: TestClient, saida: str):
    resposta = _merge(
        client,
        datasets=["batch-SP-a-v2", "batch-SP-b-v2"],
        saida=saida,
    )
    assert resposta.status_code == 400, resposta.text
    assert resposta.json()["detail"]["code"] == "param_invalid"


def test_merge_destino_existente_409(client: TestClient, out_dir: Path):
    destino = out_dir / "batch-SP-combinado-v2"
    destino.mkdir()
    marcador = destino / "marcador.txt"
    marcador.write_text("intacto", encoding="utf-8")

    resposta = _merge(
        client,
        datasets=["batch-SP-a-v2", "batch-SP-b-v2"],
        saida="batch-SP-combinado-v2",
    )
    assert resposta.status_code == 409, resposta.text
    assert resposta.json()["detail"]["code"] == "merge_exists"
    assert "batch-SP-combinado-v2" in resposta.json()["detail"]["msg"]
    assert str(out_dir) not in resposta.text
    assert marcador.read_text(encoding="utf-8") == "intacto"
    assert not (destino / "_merge.json").exists()


def test_merge_id_inexistente_404(client: TestClient, out_dir: Path):
    resposta = _merge(
        client,
        datasets=["batch-SP-nao-existe", "batch-SP-a-v2"],
        saida="combinado-v2",
    )
    assert resposta.status_code == 404, resposta.text
    detail = resposta.json()["detail"]
    assert detail["code"] == "dataset_not_found"
    assert "batch-SP-nao-existe" in detail["msg"]
    assert not (out_dir / "combinado-v2").exists()


def test_merge_id_ambiguo_400(client: TestClient):
    resposta = _merge(
        client,
        datasets=["dup", "batch-SP-a-v2"],
        saida="combinado-v2",
    )
    assert resposta.status_code == 400, resposta.text
    detail = resposta.json()["detail"]
    assert detail["code"] == "param_invalid"
    assert "id ambiguo" in detail["msg"]


def test_merge_preenche_vazios_da_entrada_preferida(client: TestClient, out_dir: Path):
    resposta = _merge(
        client,
        datasets=["batch-SP-a-v2", "batch-SP-b-v2"],
        saida="batch-SP-combinado-v2",
        preferir="1",
        preencherVazios=True,
    )
    assert resposta.status_code == 200, resposta.text

    linhas = [
        json.loads(linha)
        for linha in (out_dir / "batch-SP-combinado-v2" / "_lugares_unicos.jsonl")
        .read_text(encoding="utf-8").splitlines()
        if linha.strip()
    ]
    dois = next(linha for linha in linhas if linha["place_id"] == "0xc:0x2")
    # base é a entrada 1 (sem telefone); o vazio foi completado pela entrada 2
    assert dois["telefone"] == "(19) 2222-2222"
    assert dois["fontes"] == ["batch-SP-a-v2", "batch-SP-b-v2"]


@pytest.mark.parametrize("arquivo", ["index.json", "_lugares_unicos.jsonl"])
@pytest.mark.parametrize("lado", [0, 1])
def test_merge_dataset_corrompido_422(
    client: TestClient, out_dir: Path, arquivo: str, lado: int,
):
    datasets = ["batch-SP-a-v2", "batch-SP-b-v2"]
    alvo = datasets[lado]
    if arquivo == "index.json":
        (out_dir / alvo / "sp-campinas" / arquivo).write_text(
            '{"lugares": [', encoding="utf-8",
        )
    else:
        (out_dir / alvo / arquivo).write_text(
            '{"nome": "Pizzaria"}\n{"nome":\n', encoding="utf-8",
        )

    resposta = _merge(client, datasets=datasets, saida="combinado-v2")

    assert resposta.status_code == 422, resposta.text
    detail = resposta.json()["detail"]
    assert detail["code"] == "dataset_invalido"
    assert alvo in detail["msg"]
    assert arquivo in detail["msg"]
    assert "JSON invalido" in detail["msg"]
    assert str(out_dir) not in resposta.text
    assert not (out_dir / "combinado-v2").exists()


@pytest.mark.parametrize("saida", [
    "CON", "con", "CON.txt", "CON.tar.gz", "PRN", "AUX", "NUL",
    "COM1", "com9", "LPT1", "LPT9",
])
def test_merge_saida_reservada_windows_400(client: TestClient, saida: str):
    resposta = _merge(
        client,
        datasets=["batch-SP-a-v2", "batch-SP-b-v2"],
        saida=saida,
    )
    assert resposta.status_code == 400, resposta.text
    detail = resposta.json()["detail"]
    assert detail["code"] == "param_invalid"
    assert "reservado" in detail["msg"]


def test_lock_do_merge_normaliza_nome_windows_e_poda():
    chave = app_mod._chave_lock("A.")
    assert chave == app_mod._chave_lock("A") == app_mod._chave_lock("a")
    assert chave == app_mod._chave_lock("a. ")
    assert chave != app_mod._chave_lock("B")

    app_mod._merge_locks.pop(chave, None)
    with app_mod._lock_do_merge("A.") as lock:
        assert app_mod._merge_locks[chave] is lock
    assert chave not in app_mod._merge_locks


def test_merge_corrida_mesmo_saida_serializa_sem_vazar_caminho(
    client: TestClient, out_dir: Path, monkeypatch: pytest.MonkeyPatch,
):
    from maps_v2 import merge as merge_mod

    original = merge_mod.escrever
    entrou = threading.Event()
    liberar = threading.Event()

    def escrever_lento(resultado, destino, **kwargs):
        entrou.set()
        assert liberar.wait(5)
        return original(resultado, destino, **kwargs)

    monkeypatch.setattr(merge_mod, "escrever", escrever_lento)

    respostas = []

    def chamar():
        with TestClient(app_mod.app) as c:
            respostas.append(_merge(
                c,
                datasets=["batch-SP-a-v2", "batch-SP-b-v2"],
                saida="corrida-v2",
            ))

    primeira = threading.Thread(target=chamar)
    primeira.start()
    assert entrou.wait(5)
    segunda = threading.Thread(target=chamar)
    segunda.start()
    liberar.set()
    primeira.join(5)
    segunda.join(5)

    assert not primeira.is_alive() and not segunda.is_alive()
    assert sorted(r.status_code for r in respostas) == [200, 409]
    for resposta in respostas:
        assert str(out_dir) not in resposta.text
    assert (out_dir / "corrida-v2" / "_merge.json").is_file()
