#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Testes de gerenciamento de jobs de coleta (Fase 8).

Usam fixtures sintéticas e monkeypatch de subprocess.Popen para nunca
executar o scraper real. O contrato da API usa camelCase no wire.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import server.app as app_mod  # noqa: E402
import server.jobs as jobs_mod  # noqa: E402


# --------------------------------------------------------------------------- #
# Fixture: JobManager isolado em tmp_path (sem tocar out/_jobs de verdade)
# --------------------------------------------------------------------------- #


@pytest.fixture()
def jobs_dir(tmp_path: Path) -> Path:
    d = tmp_path / "out" / "_jobs"
    d.mkdir(parents=True)
    return d


@pytest.fixture()
def client(jobs_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """TestClient com JobManager isolado em tmp_path e Popen mockado."""
    # _jobs_manager resolve MAPS_OUT_DIR sob demanda; isola o estado em tmp_path
    monkeypatch.setenv("MAPS_OUT_DIR", str(jobs_dir.parent))
    app_mod._jobs_manager.cache_clear()
    app_mod._jobs_manager()

    # mock de subprocess.Popen: não inicia processo real
    class _Proc:
        def __init__(self, *args, **kwargs):
            self.pid = 1234

        def poll(self):
            return None  # ainda rodando

        def terminate(self):
            pass

        def kill(self):
            pass

        def wait(self, timeout=None):
            return 0

    monkeypatch.setattr(jobs_mod.subprocess, "Popen", _Proc)
    yield TestClient(app_mod.app)
    app_mod._jobs_manager.cache_clear()


# --------------------------------------------------------------------------- #
# Estados
# --------------------------------------------------------------------------- #


def test_estados(client: TestClient):
    r = client.get("/api/estados")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 27
    siglas = {i["sigla"] for i in body["itens"]}
    assert "SP" in siglas and "RJ" in siglas and "MG" in siglas
    nomes = {i["sigla"]: i["nome"] for i in body["itens"]}
    assert nomes["SP"] == "São Paulo"


# --------------------------------------------------------------------------- #
# Criação de jobs
# --------------------------------------------------------------------------- #


def test_criar_job_v1(client: TestClient):
    r = client.post(
        "/api/jobs",
        json={"engine": "v1", "uf": "SP", "termo": "pizzaria", "cidade": "Campinas",
              "scrolls": 0, "semDetalhes": True},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["id"] and len(body["id"]) == 12
    assert body["engine"] == "v1"
    assert body["uf"] == "SP"
    assert body["termo"] == "pizzaria"
    assert body["status"] == "aguardando"
    assert body["cidade"] == "Campinas"
    assert body["semDetalhes"] is True


def test_criar_job_v2(client: TestClient):
    r = client.post(
        "/api/jobs",
        json={"engine": "v2", "uf": "SP", "termo": "pizzaria",
              "workers": 1, "concurrency": 4, "rate": 2.5},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["engine"] == "v2"
    assert body["uf"] == "SP"
    assert body["status"] == "aguardando"
    assert body["workers"] == 1
    assert body["rate"] == 2.5


def test_criar_job_uf_invalida(client: TestClient):
    r = client.post(
        "/api/jobs",
        json={"engine": "v1", "uf": "XX", "termo": "x", "cidade": "y"},
    )
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "param_invalid"


def test_criar_job_termo_vazio(client: TestClient):
    r = client.post(
        "/api/jobs",
        json={"engine": "v1", "uf": "SP", "termo": "", "cidade": "y"},
    )
    assert r.status_code == 422


def test_criar_job_uf_nao_duas_letras(client: TestClient):
    r = client.post(
        "/api/jobs",
        json={"engine": "v1", "uf": "SAO", "termo": "x", "cidade": "y"},
    )
    assert r.status_code == 422


# --------------------------------------------------------------------------- #
# Listagem / consulta
# --------------------------------------------------------------------------- #


def test_listar_jobs(client: TestClient):
    client.post("/api/jobs", json={"engine": "v1", "uf": "SP", "termo": "a", "cidade": "c"})
    client.post("/api/jobs", json={"engine": "v2", "uf": "RJ", "termo": "b"})

    r = client.get("/api/jobs")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 2
    assert len(body["jobs"]) == 2
    assert body["jobs"][0]["createdAt"] >= body["jobs"][1]["createdAt"]


def test_obter_job(client: TestClient):
    criado = client.post(
        "/api/jobs", json={"engine": "v1", "uf": "SP", "termo": "x", "cidade": "c"}
    ).json()
    r = client.get(f"/api/jobs/{criado['id']}")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == criado["id"]
    assert body["termo"] == "x"


def test_obter_job_inexistente(client: TestClient):
    r = client.get("/api/jobs/nao-existe")
    assert r.status_code == 404


# --------------------------------------------------------------------------- #
# Logs
# --------------------------------------------------------------------------- #


def test_job_logs(client: TestClient, jobs_dir: Path):
    criado = client.post(
        "/api/jobs", json={"engine": "v1", "uf": "SP", "termo": "x", "cidade": "c"}
    ).json()
    job_id = criado["id"]

    # o job aguardando nao tem log_file ainda; inicia ele manualmente
    jm = app_mod._jobs_manager()
    job = jm.obter(job_id)
    job.status = jobs_mod.EXECUTANDO
    job.started_at = jobs_mod._utc_iso()
    job.log_file = str(jobs_dir / f"{job_id}.log")
    Path(job.log_file).write_text("linha 1\nlinha 2\nlinha 3\n", encoding="utf-8")

    r = client.get(f"/api/jobs/{job_id}/logs")
    assert r.status_code == 200
    body = r.json()
    assert body["jobId"] == job_id
    assert "linha 1" in body["logs"] and "linha 3" in body["logs"]
    assert body["totalLines"] == 3


def test_job_logs_inexistente(client: TestClient):
    r = client.get("/api/jobs/nao-existe/logs")
    assert r.status_code == 404


def test_podar_logs_mantem_mais_recentes(tmp_path: Path):
    jobs_dir = tmp_path / "out" / "_jobs"
    jobs_dir.mkdir(parents=True)
    base = 1_700_000_000
    for i in range(7):
        p = jobs_dir / f"job{i}.log"
        p.write_text(f"log {i}\n", encoding="utf-8")
        os.utime(p, (base + i * 60, base + i * 60))
    jobs_json = jobs_dir / "jobs.json"
    jobs_json.write_text("[]", encoding="utf-8")
    nota = jobs_dir / "nota.txt"
    nota.write_text("manter\n", encoding="utf-8")

    jm = jobs_mod.JobManager(jobs_dir=jobs_dir, jobs_file=jobs_json)
    try:
        jm._podar_logs(manter=5)

        restantes = {p.name for p in jobs_dir.glob("*.log")}
        assert restantes == {f"job{i}.log" for i in range(2, 7)}
        assert jobs_json.exists()
        assert nota.exists()

        # diretório inexistente não levanta exceção
        jm.jobs_dir = tmp_path / "inexistente"
        jm._podar_logs()
    finally:
        jm.parar_monitor()


# --------------------------------------------------------------------------- #
# Cancelamento
# --------------------------------------------------------------------------- #


def test_cancelar_job(client: TestClient):
    criado = client.post(
        "/api/jobs", json={"engine": "v1", "uf": "SP", "termo": "x", "cidade": "c"}
    ).json()
    job_id = criado["id"]

    jm = app_mod._jobs_manager()
    job = jm.obter(job_id)
    job.status = jobs_mod.EXECUTANDO
    job.started_at = jobs_mod._utc_iso()

    class _Proc:
        def poll(self):
            return None

        def terminate(self):
            pass

        def kill(self):
            pass

    with jm._lock:
        jm._current_proc = _Proc()
        jm._current_job_id = job_id

    r = client.post(f"/api/jobs/{job_id}/cancel")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["jobId"] == job_id


def test_cancelar_job_inexistente(client: TestClient):
    r = client.post("/api/jobs/nao-existe/cancel")
    assert r.status_code == 404
