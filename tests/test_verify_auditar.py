"""Auditoria só de leitura usada pelo botão "Verificar esta coleta"."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

import verify
from maps_v2.store import Store


def _cidade(out: Path, pasta: str, nome: str, lugares: list[dict]) -> None:
    d = out / pasta
    d.mkdir()
    (d / "index.json").write_text(
        json.dumps({"cidade": nome, "lugares": lugares}, ensure_ascii=False), encoding="utf-8"
    )


def _coleta(tmp_path: Path, *, status_campinas="ok", linhas=None) -> Path:
    out = tmp_path / "coleta"
    out.mkdir()
    store = Store(out / "_progresso.db")
    try:
        store.seed([{"id": 1, "nome": "Campinas"}, {"id": 2, "nome": "Santos"}])
        store.claim("w1", lease_s=60)
        store.finish(1, "w1", status_campinas, engine="endpoint", lugares=2,
                     erro="falha de rede" if status_campinas == "erro" else None)
    finally:
        store.close()
    _cidade(out, "campinas", "Campinas", [
        {"place_id": "a", "nome": "A", "telefone": "1", "site": "x", "coordenadas": {"lat": 1}},
        {"place_id": "b", "nome": "B"},
    ])
    (out / "_resumo.json").write_text(
        json.dumps({"linhas": 2 if linhas is None else linhas, "unicos": 2,
                    "metricas": {"requisicoes": 10, "erros": 0}}),
        encoding="utf-8",
    )
    return out


def _niveis(resultado):
    return {c["titulo"]: c["nivel"] for c in resultado["checagens"]}


def test_coleta_parcial_aponta_pendentes(tmp_path: Path):
    out = _coleta(tmp_path)
    r = verify.auditar(out)
    niveis = _niveis(r)
    assert niveis["1 cidade(s) ainda não coletada(s)"] == "aviso"
    assert niveis["Resultado consolidado em dia"] == "ok"
    assert r["numeros"]["cidades"] == 2
    assert r["numeros"]["lugares"] == 2
    assert r["numeros"]["cobertura_pct"]["telefone"] == 50.0
    assert r["numeros"]["resultado"] == "aviso"
    # avisos/erros vêm antes dos ok
    assert r["checagens"][0]["nivel"] != "ok"


def test_cidade_com_erro_e_consolidado_desatualizado(tmp_path: Path):
    out = _coleta(tmp_path, status_campinas="erro", linhas=5)
    r = verify.auditar(out)
    niveis = _niveis(r)
    assert niveis["1 cidade(s) com erro"] == "erro"
    assert niveis["O resultado consolidado está desatualizado"] == "aviso"
    assert r["numeros"]["resultado"] == "erro"


def _arquivos(out: Path) -> dict:
    # -wal/-shm são arquivos auxiliares do SQLite em modo WAL: aparecem até numa
    # leitura somente leitura e não mudam dados.
    return {p: p.stat().st_mtime_ns for p in out.rglob("*")
            if p.is_file() and not p.name.endswith(("-wal", "-shm"))}


def test_nao_escreve_nada(tmp_path: Path):
    out = _coleta(tmp_path)
    antes = _arquivos(out)
    verify.auditar(out)
    depois = _arquivos(out)
    assert set(depois) == set(antes)  # nenhum arquivo novo (ex.: _progresso.json)
    assert depois == antes


def test_pasta_inexistente(tmp_path: Path):
    r = verify.auditar(tmp_path / "nao-existe")
    assert r["checagens"][0]["nivel"] == "erro"


def test_endpoint_verificar(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from fastapi.testclient import TestClient

    import server.app as app_mod

    out_root = tmp_path / "out"
    out_root.mkdir()
    coleta = _coleta(tmp_path)
    coleta.rename(out_root / "batch-SP-pizzaria-v2")
    monkeypatch.setenv("MAPS_OUT_DIR", str(out_root))
    app_mod._repo.cache_clear()
    try:
        client = TestClient(app_mod.app)
        r = client.get("/api/datasets/batch-SP-pizzaria-v2/verificar")
        assert r.status_code == 200, r.text
        assert r.json()["numeros"]["cidades"] == 2
        assert client.get("/api/datasets/nao-existe/verificar").status_code == 404
    finally:
        app_mod._repo.cache_clear()
