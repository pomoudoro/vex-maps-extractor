#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Testes do gerenciador de jobs de enriquecimento (100% offline).

Nenhum teste executa `maps_v2.enrich` de verdade: o argv é injetado no
``EnrichJobManager`` e aponta para ``python -c`` curtos. Todo o estado fica em
``tmp_path`` — nunca no ``out/`` real.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import psutil
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import server.app as app_mod  # noqa: E402
import server.enrich_jobs as ej  # noqa: E402


DATASET_ID = "SP-campinas-teste"

# Processo fake que termina com sucesso e imprime progresso (com espaços de
# propósito na segunda linha, para exercitar o parser tolerante).
ARGV_OK = [
    sys.executable,
    "-c",
    "import time; print('[1/2] a', flush=True); time.sleep(0.1); print('[ 2 / 2 ] b', flush=True)",
]
ARGV_FALHA = [sys.executable, "-c", "import sys; print('erro proposital', flush=True); sys.exit(1)"]
ARGV_LONGO = [
    sys.executable,
    "-c",
    "import time; print('[0/1] inicio', flush=True); time.sleep(30)",
]


# --------------------------------------------------------------------------- #
# Fixtures: dataset sintético em tmp_path + manager/client isolados
# --------------------------------------------------------------------------- #


@pytest.fixture()
def out_dir(tmp_path: Path) -> Path:
    """Dataset v1 mínimo (index.json na raiz) dentro de um out/ temporário."""
    out = tmp_path / "out"
    dataset = out / DATASET_ID
    dataset.mkdir(parents=True)
    (dataset / "index.json").write_text(
        json.dumps(
            {
                "estado": "SP",
                "cidade": "Campinas",
                "termo": "pizzaria",
                "lugares": [
                    {
                        "place_id": "0x1",
                        "nome": "Pizzaria Teste",
                        "site": "https://example.com",
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return out


@pytest.fixture()
def client(out_dir: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("MAPS_OUT_DIR", str(out_dir))
    monkeypatch.setattr(app_mod, "_enrich_manager", None)
    app_mod._repo.cache_clear()
    yield TestClient(app_mod.app)
    manager = app_mod._enrich_manager
    if manager is not None:
        manager.parar()
    app_mod._enrich_manager = None


@pytest.fixture()
def manager(out_dir: Path, monkeypatch: pytest.MonkeyPatch):
    """Fábrica de managers com argv fake injetado e estado em tmp_path."""
    criados: list[ej.EnrichJobManager] = []

    def _criar(argv: list[str]) -> ej.EnrichJobManager:
        m = ej.EnrichJobManager(
            out_dir=out_dir, argv_builder=lambda **_: list(argv)
        )
        criados.append(m)
        monkeypatch.setattr(app_mod, "_enrich_manager", m)
        return m

    yield _criar
    for m in criados:
        m.parar()
    app_mod._enrich_manager = None


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _aguardar(
    manager: ej.EnrichJobManager, job_id: str, estados: set[str], timeout: float = 15.0
) -> ej.EnrichJob:
    limite = time.monotonic() + timeout
    job = manager.status(job_id)
    while time.monotonic() < limite:
        job = manager.status(job_id)
        if job is not None and job.status in estados:
            return job
        time.sleep(0.02)
    atual = job.status if job is not None else None
    raise AssertionError(f"job {job_id} não chegou a {estados}: {atual}")


def _morto(pid: int, timeout: float = 10.0) -> bool:
    limite = time.monotonic() + timeout
    while time.monotonic() < limite:
        try:
            proc = psutil.Process(pid)
        except psutil.NoSuchProcess:
            return True
        if not proc.is_running():
            return True
        time.sleep(0.05)
    return False


# --------------------------------------------------------------------------- #
# Montagem do comando
# --------------------------------------------------------------------------- #


def test_argv_padrao_flags(out_dir: Path):
    dataset = out_dir / DATASET_ID
    argv = ej._argv_padrao(
        dataset_dir=dataset,
        escopo=ej.ESCOPO_SEM_EMAIL,
        workers=4,
        max_sites=3,
        refazer=True,
    )
    assert argv[:3] == [sys.executable, "-m", "maps_v2.enrich"]
    assert argv[argv.index("--out") + 1] == str(dataset)
    assert argv[argv.index("--workers") + 1] == "4"
    assert "--somente-sem-email" in argv
    assert "--refazer" in argv
    assert argv[argv.index("--max-sites") + 1] == "3"

    padrao = ej._argv_padrao(
        dataset_dir=dataset,
        escopo=ej.ESCOPO_TODOS,
        workers=8,
        max_sites=0,
        refazer=False,
    )
    assert "--somente-sem-email" not in padrao
    assert "--refazer" not in padrao
    assert "--max-sites" not in padrao


# --------------------------------------------------------------------------- #
# Ciclo de vida
# --------------------------------------------------------------------------- #


def test_job_conclui_com_progresso(out_dir: Path, manager):
    m = manager(ARGV_OK)
    job = m.iniciar(DATASET_ID, out_dir / DATASET_ID)
    assert job.status == ej.EXECUTANDO

    final = _aguardar(m, job.id, {ej.CONCLUIDO})
    assert final.status == "concluido"
    assert final.exit_code == 0
    assert final.pid
    assert final.terminado_em

    log = m.logs(job.id)
    assert log is not None
    assert "[1/2] a" in log
    assert "[ 2 / 2 ] b" in log
    assert final.progresso == {"feitos": 2, "total": 2}

    persistido = json.loads(
        (out_dir / "_enrich_jobs" / "jobs.json").read_text(encoding="utf-8")
    )
    assert persistido[0]["status"] == "concluido"
    assert persistido[0]["exit_code"] == 0


def test_job_falha_com_exit_1(out_dir: Path, manager):
    m = manager(ARGV_FALHA)
    job = m.iniciar(DATASET_ID, out_dir / DATASET_ID)

    final = _aguardar(m, job.id, {ej.FALHOU})
    assert final.status == "falhou"
    assert final.exit_code == 1
    assert "código 1" in final.erro
    assert "erro proposital" in m.logs(job.id)


def test_resumo_alimenta_progresso(out_dir: Path, manager):
    alvo = out_dir / DATASET_ID / ej.ARQUIVO_RESUMO
    codigo = (
        "import json; "
        f"open({str(alvo)!r}, 'w', encoding='utf-8').write("
        "json.dumps({'lugares_com_site': 3, 'com_email': 1}))"
    )
    m = manager([sys.executable, "-c", codigo])
    job = m.iniciar(DATASET_ID, out_dir / DATASET_ID)

    final = _aguardar(m, job.id, {ej.CONCLUIDO})
    assert final.resumo == {"lugares_com_site": 3, "com_email": 1}
    assert final.progresso == {"feitos": 3, "total": 3}


def test_cancelar_job_longo(out_dir: Path, manager):
    m = manager(ARGV_LONGO)
    job = m.iniciar(DATASET_ID, out_dir / DATASET_ID)
    pid = job.pid
    assert pid

    assert m.cancelar(job.id) is True
    final = _aguardar(m, job.id, {ej.CANCELADO})
    assert final.status == "cancelado"
    assert _morto(pid)
    assert m.cancelar(job.id) is False  # já terminal


def test_segundo_job_no_mesmo_dataset_409(client: TestClient, manager):
    m = manager(ARGV_LONGO)
    r1 = client.post(f"/api/datasets/{DATASET_ID}/enriquecer", json={})
    assert r1.status_code == 202
    assert r1.json()["status"] == "executando"
    job_id = r1.json()["jobId"]

    r2 = client.post(f"/api/datasets/{DATASET_ID}/enriquecer", json={})
    assert r2.status_code == 409
    assert r2.json()["detail"]["code"] == "job_ativo"

    assert m.cancelar(job_id) is True
    _aguardar(m, job_id, {ej.CANCELADO})


# --------------------------------------------------------------------------- #
# Endpoints
# --------------------------------------------------------------------------- #


def test_dataset_inexistente_404(client: TestClient):
    r = client.post("/api/datasets/nao-existe/enriquecer", json={})
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "dataset_not_found"


@pytest.mark.parametrize("body", [{"escopo": "x"}, {"workers": 0}, {"workers": "muitos"}])
def test_body_invalido_422(client: TestClient, body: dict):
    r = client.post(f"/api/datasets/{DATASET_ID}/enriquecer", json=body)
    assert r.status_code == 422


def test_log_offset_e_limit(client: TestClient, out_dir: Path, manager):
    argv = [
        sys.executable,
        "-c",
        "print('[1/2] a', flush=True); print('[2/2] b', flush=True)",
    ]
    m = manager(argv)
    job = m.iniciar(DATASET_ID, out_dir / DATASET_ID)
    _aguardar(m, job.id, {ej.CONCLUIDO})

    r = client.get(f"/api/enriquecer/jobs/{job.id}/log?offset=1&limit=1")
    assert r.status_code == 200
    assert r.text == "[2/2] b"
    assert r.headers["content-type"].startswith("text/plain")

    r0 = client.get(f"/api/enriquecer/jobs/{job.id}/log?offset=0&limit=1")
    assert r0.text == "[1/2] a"


def test_listar_e_status(client: TestClient, out_dir: Path, manager):
    m = manager(ARGV_OK)
    job = m.iniciar(DATASET_ID, out_dir / DATASET_ID)
    _aguardar(m, job.id, {ej.CONCLUIDO})

    r = client.get("/api/enriquecer/jobs")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 1
    assert body["jobs"][0]["id"] == job.id
    assert body["jobs"][0]["progresso"] == {"feitos": 2, "total": 2}

    detalhe = client.get(f"/api/enriquecer/jobs/{job.id}")
    assert detalhe.status_code == 200
    assert detalhe.json()["status"] == "concluido"
    assert detalhe.json()["datasetId"] == DATASET_ID


def test_cancelar_endpoint(client: TestClient, manager):
    m = manager(ARGV_LONGO)
    r = client.post(f"/api/datasets/{DATASET_ID}/enriquecer", json={})
    job_id = r.json()["jobId"]

    cancelado = client.post(f"/api/enriquecer/jobs/{job_id}/cancelar")
    assert cancelado.status_code == 200
    assert cancelado.json() == {"ok": True, "jobId": job_id, "status": "cancelado"}

    de_novo = client.post(f"/api/enriquecer/jobs/{job_id}/cancelar")
    assert de_novo.status_code == 409
    assert de_novo.json()["detail"]["code"] == "job_terminal"
    _aguardar(m, job_id, {ej.CANCELADO})


def test_job_inexistente_404(client: TestClient):
    assert client.get("/api/enriquecer/jobs/nao-existe").status_code == 404
    assert client.get("/api/enriquecer/jobs/nao-existe/log").status_code == 404
    assert client.post("/api/enriquecer/jobs/nao-existe/cancelar").status_code == 404


# --------------------------------------------------------------------------- #
# Recuperação após restart
# --------------------------------------------------------------------------- #


def test_recuperacao_processo_perdido(out_dir: Path):
    jobs_dir = out_dir / "_enrich_jobs"
    jobs_dir.mkdir()
    pid_inexistente = max(psutil.pids() or [1]) + 1000
    payload = [
        {
            "id": "perdido12345",
            "dataset_id": DATASET_ID,
            "dataset_dir": str(out_dir / DATASET_ID),
            "escopo": "todos",
            "status": "executando",
            "pid": pid_inexistente,
            "iniciado_em": "2026-01-01T00:00:00+00:00",
            "terminado_em": None,
            "exit_code": None,
            "erro": None,
            "log_file": str(jobs_dir / "perdido12345.log"),
            "progresso": {"feitos": 1, "total": 4},
            "resumo": None,
        }
    ]
    (jobs_dir / "jobs.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )

    m = ej.EnrichJobManager(out_dir=out_dir)
    try:
        job = m.status("perdido12345")
        assert job is not None
        assert job.status == ej.FALHOU
        assert job.erro == "processo_perdido"
        assert job.terminado_em

        persistido = json.loads(
            (jobs_dir / "jobs.json").read_text(encoding="utf-8")
        )
        assert persistido[0]["status"] == "falhou"
    finally:
        m.parar()
