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


def test_criar_job_v2_multi_uf(client: TestClient):
    r = client.post(
        "/api/jobs",
        json={"engine": "v2", "uf": "SP,RJ", "termo": "pizzaria"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["uf"] == "SP+RJ"
    assert body["ufs"] == ["SP", "RJ"]


def test_criar_job_v2_uf_all(client: TestClient):
    r = client.post(
        "/api/jobs",
        json={"engine": "v2", "uf": "all", "termo": "pizzaria"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["uf"] == "BR"
    assert len(body["ufs"]) == 27


def test_criar_job_v1_multi_uf_rejeitado(client: TestClient):
    r = client.post(
        "/api/jobs",
        json={"engine": "v1", "uf": "SP,RJ", "termo": "x", "cidade": "y"},
    )
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "param_invalid"


def test_criar_job_v1_multi_termo_rejeitado(client: TestClient):
    r = client.post(
        "/api/jobs",
        json={"engine": "v1", "uf": "SP", "termo": "a,b", "cidade": "y"},
    )
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["code"] == "param_invalid"
    assert "único termo" in detail["msg"]


def test_criar_job_termo_total_acima_de_100_aceito(client: TestClient):
    termo = "a" * 60 + "," + "b" * 60
    r = client.post(
        "/api/jobs",
        json={"engine": "v2", "uf": "SP", "termo": termo},
    )
    assert r.status_code == 201
    assert r.json()["termo"] == "a" * 60 + ", " + "b" * 60


def test_criar_job_oito_termos_de_100_com_espaco_aceito(client: TestClient):
    # pior caso do JobForm: 8×100 + 7 separadores ", " = 814 caracteres
    termo = ", ".join(f"{i:02d}" + "x" * 98 for i in range(8))
    assert len(termo) == 814
    r = client.post(
        "/api/jobs",
        json={"engine": "v2", "uf": "SP", "termo": termo},
    )
    assert r.status_code == 201
    assert r.json()["termo"] == termo


def test_criar_job_termo_individual_longo_rejeitado(client: TestClient):
    r = client.post(
        "/api/jobs",
        json={"engine": "v2", "uf": "SP", "termo": "x" * 101},
    )
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["code"] == "param_invalid"
    assert "100 caracteres" in detail["msg"]


def test_criar_job_csv_com_uf_invalida(client: TestClient):
    r = client.post(
        "/api/jobs",
        json={"engine": "v2", "uf": "SP,XX", "termo": "x"},
    )
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "param_invalid"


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


# --------------------------------------------------------------------------- #
# Comando, detecção de saída e enriquecimento automático
# --------------------------------------------------------------------------- #


class _ProcFake:
    def __init__(self, exit_code: int):
        self.exit_code = exit_code

    def wait(self, timeout=None):
        return self.exit_code


def test_build_command_v2_multi_uf(tmp_path: Path):
    jm = jobs_mod.JobManager(
        jobs_dir=tmp_path / "j", jobs_file=tmp_path / "j" / "jobs.json",
        out_root=tmp_path,
    )
    try:
        jm.parar_monitor()
        job = jm.criar("v2", "SP,RJ", "pizzaria", {})
        cmd = jm._build_command(job)
    finally:
        jm.parar_monitor()
    pos = cmd.index("--uf")
    assert cmd[pos + 1] == "SP,RJ"


def test_criar_normaliza_multiplos_termos(tmp_path: Path):
    jm = jobs_mod.JobManager(
        jobs_dir=tmp_path / "j", jobs_file=tmp_path / "j" / "jobs.json",
        out_root=tmp_path,
    )
    try:
        jm.parar_monitor()
        job = jm.criar("v2", "SP", " pizzaria , Hamburgueria , pizzaria ", {})
        cmd = jm._build_command(job)
    finally:
        jm.parar_monitor()
    assert job.termo == "pizzaria, Hamburgueria"
    pos = cmd.index("--termo")
    assert cmd[pos + 1] == "pizzaria,Hamburgueria"


def test_criar_rejeita_termos_demais(tmp_path: Path):
    jm = jobs_mod.JobManager(
        jobs_dir=tmp_path / "j", jobs_file=tmp_path / "j" / "jobs.json",
        out_root=tmp_path,
    )
    try:
        jm.parar_monitor()
        with pytest.raises(ValueError, match="no máximo 8 termos"):
            jm.criar("v2", "SP", ",".join(f"termo{i}" for i in range(9)), {})
    finally:
        jm.parar_monitor()


def test_criar_rejeita_termo_longo(tmp_path: Path):
    jm = jobs_mod.JobManager(
        jobs_dir=tmp_path / "j", jobs_file=tmp_path / "j" / "jobs.json",
        out_root=tmp_path,
    )
    try:
        jm.parar_monitor()
        with pytest.raises(ValueError, match="máximo 100 caracteres"):
            jm.criar("v2", "SP", "x" * 101, {})
    finally:
        jm.parar_monitor()


def test_criar_rejeita_termos_vazios(tmp_path: Path):
    jm = jobs_mod.JobManager(
        jobs_dir=tmp_path / "j", jobs_file=tmp_path / "j" / "jobs.json",
        out_root=tmp_path,
    )
    try:
        jm.parar_monitor()
        with pytest.raises(ValueError, match="obrigatório"):
            jm.criar("v2", "SP", " , , ", {})
    finally:
        jm.parar_monitor()


def test_build_command_v1_termo_unico(tmp_path: Path):
    jm = jobs_mod.JobManager(
        jobs_dir=tmp_path / "j", jobs_file=tmp_path / "j" / "jobs.json",
        out_root=tmp_path,
    )
    try:
        jm.parar_monitor()
        job = jm.criar("v1", "SP", "pizzaria", {}, cidade="Campinas")
        cmd = jm._build_command(job)
    finally:
        jm.parar_monitor()
    pos = cmd.index("--termo")
    assert cmd[pos + 1] == "pizzaria"


def test_criar_rejeita_v1_multiplos_termos(tmp_path: Path):
    jm = jobs_mod.JobManager(
        jobs_dir=tmp_path / "j", jobs_file=tmp_path / "j" / "jobs.json",
        out_root=tmp_path,
    )
    try:
        jm.parar_monitor()
        with pytest.raises(ValueError, match="motor v1 aceita um único termo"):
            jm.criar("v1", "SP", "a,b", {}, cidade="Campinas")
    finally:
        jm.parar_monitor()


def test_job_antigo_termo_unico_continua_igual(tmp_path: Path):
    jm = jobs_mod.JobManager(
        jobs_dir=tmp_path / "j", jobs_file=tmp_path / "j" / "jobs.json",
        out_root=tmp_path,
    )
    try:
        jm.parar_monitor()
        job = jobs_mod.Job(id="antigo", engine="v2", uf="SP", termo="pizzaria")
        cmd = jm._build_command(job)
    finally:
        jm.parar_monitor()
    pos = cmd.index("--termo")
    assert cmd[pos + 1] == "pizzaria"


def test_detectar_saida_run_v2_na_raiz(tmp_path: Path):
    run = tmp_path / "out" / "_runs" / "job1"
    (run / "sp-campinas").mkdir(parents=True)
    (run / "sp-campinas" / "index.json").write_text('{"lugares": []}', encoding="utf-8")
    (run / "_resumo.json").write_text("{}", encoding="utf-8")
    (run / "_lugares_unicos.jsonl").write_text(
        '{"nome": "a"}\n{"nome": "b"}\n', encoding="utf-8")

    jm = jobs_mod.JobManager(
        jobs_dir=tmp_path / "j", jobs_file=tmp_path / "j" / "jobs.json",
        out_root=tmp_path / "out",
    )
    try:
        jm.parar_monitor()
        job = jobs_mod.Job(id="job1", engine="v2", uf="SP", termo="x",
                           out_base=str(run))
        jm._detectar_saida(job)
    finally:
        jm.parar_monitor()
    assert Path(job.out_dir) == run
    assert job.place_count == 2


def test_wait_process_detecta_saida_fora_do_lock(tmp_path: Path):
    chamados = []
    jm = jobs_mod.JobManager(
        jobs_dir=tmp_path / "j", jobs_file=tmp_path / "j" / "jobs.json",
        out_root=tmp_path, on_concluido=chamados.append,
    )
    run = tmp_path / "_runs" / "job1"
    run.mkdir(parents=True)
    (run / "_resumo.json").write_text("{}", encoding="utf-8")
    (run / "_lugares_unicos.jsonl").write_text(
        '{"nome": "a"}\n{"nome": "b"}\n{"nome": "c"}\n', encoding="utf-8")
    log_path = tmp_path / "job1.log"
    log_path.write_text("", encoding="utf-8")
    try:
        jm.parar_monitor()
        job = jm.criar("v2", "SP", "termo", {}, enriquecer=True)
        job.out_base = str(run)
        jm._wait_process(_ProcFake(0), job, log_path)
    finally:
        jm.parar_monitor()
    assert job.status == jobs_mod.CONCLUIDA
    assert job.place_count == 3
    assert chamados == [job]


def test_contar_lugares_jsonl_sem_quebra_final(tmp_path: Path):
    run = tmp_path / "run"
    run.mkdir()
    (run / "_lugares_unicos.jsonl").write_text(
        '{"nome": "a"}\n{"nome": "b"}', encoding="utf-8")
    jm = jobs_mod.JobManager(
        jobs_dir=tmp_path / "j", jobs_file=tmp_path / "j" / "jobs.json",
        out_root=tmp_path,
    )
    try:
        jm.parar_monitor()
        job = jobs_mod.Job(id="job2", engine="v2", uf="SP", termo="x",
                           out_dir=str(run))
        jm._contar_lugares(job)
    finally:
        jm.parar_monitor()
    assert job.place_count == 2


def test_detectar_saida_ignora_pastas_com_underscore(tmp_path: Path):
    out_root = tmp_path / "out"
    (out_root / "_enrich_jobs" / "x").mkdir(parents=True)
    alvo = out_root / "DF-brasilia"
    alvo.mkdir(parents=True)
    (alvo / "index.json").write_text('{"lugares": []}', encoding="utf-8")

    jm = jobs_mod.JobManager(
        jobs_dir=tmp_path / "j", jobs_file=tmp_path / "j" / "jobs.json",
        out_root=out_root,
    )
    try:
        jm.parar_monitor()
        job = jobs_mod.Job(id="job3", engine="v1", uf="DF", termo="x")
        jm._detectar_saida(job)
    finally:
        jm.parar_monitor()
    assert Path(job.out_dir).name == "DF-brasilia"


def test_notificar_enriquecimento_respeita_flag(tmp_path: Path):
    chamados = []
    jm = jobs_mod.JobManager(
        jobs_dir=tmp_path / "j", jobs_file=tmp_path / "j" / "jobs.json",
        out_root=tmp_path, on_concluido=chamados.append,
    )
    saida = tmp_path / "saida"
    saida.mkdir()
    try:
        jm.parar_monitor()
        com = jm.criar("v2", "SP", "termo", {}, enriquecer=True)
        com.out_base = str(saida)
        jm._wait_process(_ProcFake(0), com, tmp_path / "com.log")

        sem = jm.criar("v2", "SP", "termo", {}, enriquecer=False)
        sem.out_base = str(saida)
        jm._wait_process(_ProcFake(0), sem, tmp_path / "sem.log")
    finally:
        jm.parar_monitor()
    assert chamados == [com]
    assert com.status == jobs_mod.CONCLUIDA
    assert sem.status == jobs_mod.CONCLUIDA


def test_notificar_enriquecimento_captura_excecao(tmp_path: Path):
    def _falha(job):
        raise RuntimeError("boom")

    jm = jobs_mod.JobManager(
        jobs_dir=tmp_path / "j", jobs_file=tmp_path / "j" / "jobs.json",
        out_root=tmp_path, on_concluido=_falha,
    )
    log = tmp_path / "job.log"
    log.write_text("", encoding="utf-8")
    try:
        jm.parar_monitor()
        job = jm.criar("v2", "SP", "termo", {}, enriquecer=True)
        job.log_file = str(log)
        jm._notificar_enriquecimento(job)  # não propaga a exceção
    finally:
        jm.parar_monitor()
    assert "[auto-enriquecimento] boom" in log.read_text(encoding="utf-8")
