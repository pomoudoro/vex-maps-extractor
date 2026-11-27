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
    # Para o monitor ANTES de o mock do Popen ser desfeito: senao a thread
    # pega um job da fila depois do teste e roda o scraper de verdade.
    app_mod._jobs_manager().parar_monitor()
    app_mod._jobs_manager.cache_clear()


# --------------------------------------------------------------------------- #
# Estados
# --------------------------------------------------------------------------- #


def test_estados(client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    geo = tmp_path / "municipios_geo.json"
    geo.write_text(json.dumps({"municipios": {
        "3550308": {"id": 3550308, "nome": "São Paulo", "uf": "SP",
                    "lat": -23.55, "lng": -46.63, "raio_km": 12.0},
        "3509502": {"id": 3509502, "nome": "Campinas", "uf": "SP",
                    "lat": -22.90, "lng": -47.06, "raio_km": 10.0},
        "3304557": {"id": 3304557, "nome": "Rio de Janeiro", "uf": "RJ",
                    "lat": -22.91, "lng": -43.17, "raio_km": 12.0},
        "5300108": {"id": 5300108, "nome": "Brasília", "uf": "DF",
                    "lat": -15.78, "lng": -47.91, "raio_km": 25.0},
    }}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(app_mod, "MUNICIPIOS_GEO", geo)
    app_mod._municipios.cache_clear()
    try:
        r = client.get("/api/estados")
        assert r.status_code == 200
        body = r.json()
        assert body["total"] == 27
        siglas = {i["sigla"] for i in body["itens"]}
        assert "SP" in siglas and "RJ" in siglas and "MG" in siglas
        nomes = {i["sigla"]: i["nome"] for i in body["itens"]}
        assert nomes["SP"] == "São Paulo"
        por_sigla = {i["sigla"]: i for i in body["itens"]}
        assert por_sigla["SP"]["regiao"]["sigla"] == "SE"
        assert por_sigla["SP"]["regiao"]["nome"] == "Sudeste"
        assert por_sigla["RS"]["regiao"]["sigla"] == "S"
        assert por_sigla["DF"]["regiao"]["sigla"] == "CO"
        # Contagens do fixture sintético: 2 SP, 1 RJ, 1 DF.
        assert por_sigla["SP"]["municipios"] == 2
        assert por_sigla["RJ"]["municipios"] == 1
        assert por_sigla["DF"]["municipios"] == 1
        assert por_sigla["MG"]["municipios"] == 0
        assert sum(i["municipios"] for i in body["itens"]) == 4
        for item in body["itens"]:
            assert isinstance(item["municipios"], int)
            assert item["municipios"] >= 0
    finally:
        app_mod._municipios.cache_clear()


def test_normalizar_ufs_regioes_e_nomes():
    assert jobs_mod._normalizar_ufs("sul") == ["PR", "SC", "RS"]
    assert jobs_mod._normalizar_ufs("Sudeste") == ["MG", "ES", "RJ", "SP"]
    assert len(jobs_mod._normalizar_ufs("nordeste")) == 9
    assert len(jobs_mod._normalizar_ufs("centro-oeste")) == 4
    assert len(jobs_mod._normalizar_ufs("CO")) == 4
    assert len(jobs_mod._normalizar_ufs("all")) == 27
    assert jobs_mod._normalizar_ufs("sp") == ["SP"]
    assert jobs_mod._normalizar_ufs("São Paulo") == ["SP"]
    assert jobs_mod._normalizar_ufs("sé") == ["SE"]


def test_normalizar_ufs_invalida_levanta_value_error():
    with pytest.raises(ValueError) as ctx:
        jobs_mod._normalizar_ufs("XX")
    assert "XX" in str(ctx.value)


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


def test_criar_job_v2_uf_regiao_por_sigla(client: TestClient):
    norte = client.post(
        "/api/jobs",
        json={"engine": "v2", "uf": "N", "termo": "pizzaria"},
    )
    assert norte.status_code == 201
    assert norte.json()["ufs"] == ["RO", "AC", "AM", "RR", "PA", "AP", "TO"]

    sul = client.post(
        "/api/jobs",
        json={"engine": "v2", "uf": "S", "termo": "pizzaria"},
    )
    assert sul.status_code == 201
    assert sul.json()["ufs"] == ["PR", "SC", "RS"]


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


def test_wait_process_falha_deteccao_nao_pendura_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    jm = jobs_mod.JobManager(
        jobs_dir=tmp_path / "j", jobs_file=tmp_path / "j" / "jobs.json",
        out_root=tmp_path,
    )
    run = tmp_path / "_runs" / "job1"
    run.mkdir(parents=True)
    log_path = tmp_path / "job1.log"
    log_path.write_text("", encoding="utf-8")
    try:
        jm.parar_monitor()
        job = jm.criar("v2", "SP", "termo", {})
        job.out_base = str(run)
        proc = _ProcFake(0)
        with jm._lock:
            jm._current_proc = proc
            jm._current_job_id = job.id

        def _falha(_job):
            raise OSError("out/ inacessível")

        monkeypatch.setattr(jm, "_detectar_saida", _falha)
        jm._wait_process(proc, job, log_path)
        current_proc = jm._current_proc
        current_job_id = jm._current_job_id
    finally:
        jm.parar_monitor()

    # Sem a correção, o OSError escapa da thread e deixa ambos setados.
    assert current_proc is None
    assert current_job_id is None
    assert job.status == jobs_mod.CONCLUIDA
    assert job.exit_code == 0
    assert "[detectar-saida] out/ inacessível" in log_path.read_text(encoding="utf-8")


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


# --------------------------------------------------------------------------- #
# Tiling encadeado e retomada de coleta
# --------------------------------------------------------------------------- #


def _manager(tmp_path: Path, **kwargs) -> jobs_mod.JobManager:
    return jobs_mod.JobManager(
        jobs_dir=tmp_path / "j", jobs_file=tmp_path / "j" / "jobs.json",
        out_root=tmp_path, **kwargs,
    )


def test_build_command_v2_completar_tiling_nao_adiciona_flag(tmp_path: Path):
    jm = _manager(tmp_path)
    try:
        jm.parar_monitor()
        job = jm.criar("v2", "SP", "pizzaria", {}, completar_tiling=True)
        cmd = jm._build_command(job)
    finally:
        jm.parar_monitor()
    assert job.fase == jobs_mod.FASE_VARREDURA
    assert job.completar_tiling is True
    assert "--tiling" not in cmd


def test_build_command_v2_fase_tiling_adiciona_flag(tmp_path: Path):
    jm = _manager(tmp_path)
    try:
        jm.parar_monitor()
        job = jm.criar("v2", "SP", "pizzaria", {})
        job.fase = jobs_mod.FASE_TILING
        cmd = jm._build_command(job)
    finally:
        jm.parar_monitor()
    assert "--tiling" in cmd


def test_criar_tiling_rejeita_v1(client: TestClient):
    r = client.post(
        "/api/jobs",
        json={"engine": "v1", "uf": "SP", "termo": "pizzaria",
              "cidade": "Campinas", "completarTiling": True},
    )
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["code"] == "param_invalid"
    assert "motor v2" in detail["msg"]


def test_criar_tiling_rejeita_multi_termo(client: TestClient):
    r = client.post(
        "/api/jobs",
        json={"engine": "v2", "uf": "SP", "termo": "pizzaria,hamburgueria",
              "completarTiling": True},
    )
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["code"] == "param_invalid"
    assert "múltiplos termos" in detail["msg"]


def test_criar_job_tiling_v2_aceito(client: TestClient):
    app_mod._jobs_manager().parar_monitor()
    r = client.post(
        "/api/jobs",
        json={"engine": "v2", "uf": "SP", "termo": "pizzaria",
              "completarTiling": True},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["completarTiling"] is True
    assert body["fase"] == "varredura"


def test_continuar_reaproveita_out_base_e_parametros(tmp_path: Path):
    jm = _manager(tmp_path)
    run = tmp_path / "_runs" / "job1"
    run.mkdir(parents=True)
    try:
        jm.parar_monitor()
        job = jm.criar(
            "v2", "SP", "pizzaria", {"origem": "teste"},
            cidades="Campinas", limite=10, workers=2, concurrency=3,
            rate=2.5, max_minutos=30, extras="--foo", enriquecer=True,
        )
        job.out_base = str(run)
        job.status = jobs_mod.FALHOU
        novo = jm.continuar(job.id)
    finally:
        jm.parar_monitor()

    assert novo is not None
    assert novo.id != job.id
    assert novo.out_base == str(run)
    assert novo.status == jobs_mod.AGUARDANDO
    assert novo.refazer is False
    assert novo.rate == 2.5
    assert novo.limite == 10
    assert novo.workers == 2
    assert novo.concurrency == 3
    assert novo.max_minutos == 30
    assert novo.cidades == "Campinas"
    assert novo.extras == "--foo"
    assert novo.enriquecer is True
    assert novo.params == {"origem": "teste"}
    assert novo.origem_id == job.id
    assert novo.fase == jobs_mod.FASE_VARREDURA
    assert novo.completar_tiling is False

    salvos = json.loads((tmp_path / "j" / "jobs.json").read_text(encoding="utf-8"))
    assert novo.id in {item["id"] for item in salvos}


def test_continuar_limpa_params_derivados(tmp_path: Path):
    jm = _manager(tmp_path)
    run = tmp_path / "_runs" / "job1"
    run.mkdir(parents=True)
    try:
        jm.parar_monitor()
        job = jm.criar(
            "v2", "SP", "pizzaria",
            {"refazer": True, "completar_tiling": True,
             "completarTiling": True, "origem": "teste"},
        )
        job.out_base = str(run)
        job.status = jobs_mod.FALHOU
        novo = jm.continuar(job.id)
    finally:
        jm.parar_monitor()

    assert novo is not None
    assert novo.params == {"origem": "teste"}
    assert novo.refazer is False
    assert novo.completar_tiling is False


def test_continuar_fase_tiling(tmp_path: Path):
    jm = _manager(tmp_path)
    run = tmp_path / "_runs" / "job1"
    run.mkdir(parents=True)
    try:
        jm.parar_monitor()
        job = jm.criar("v2", "SP", "pizzaria", {})
        job.out_base = str(run)
        job.status = jobs_mod.FALHOU
        job.fase = jobs_mod.FASE_TILING
        job.completar_tiling = True
        novo = jm.continuar(job.id)
        cmd = jm._build_command(novo)
    finally:
        jm.parar_monitor()
    assert novo.fase == jobs_mod.FASE_TILING
    assert novo.completar_tiling is False
    assert "--tiling" in cmd


def test_continuar_rejeita_concluida(tmp_path: Path):
    jm = _manager(tmp_path)
    run = tmp_path / "_runs" / "job1"
    run.mkdir(parents=True)
    try:
        jm.parar_monitor()
        job = jm.criar("v2", "SP", "pizzaria", {})
        job.out_base = str(run)
        job.status = jobs_mod.CONCLUIDA
        with pytest.raises(ValueError, match="status"):
            jm.continuar(job.id)
    finally:
        jm.parar_monitor()


def test_continuar_rejeita_v1(tmp_path: Path):
    jm = _manager(tmp_path)
    run = tmp_path / "_runs" / "job1"
    run.mkdir(parents=True)
    try:
        jm.parar_monitor()
        job = jm.criar("v1", "SP", "pizzaria", {}, cidade="Campinas")
        job.out_base = str(run)
        job.status = jobs_mod.FALHOU
        with pytest.raises(ValueError, match="motor v2"):
            jm.continuar(job.id)
    finally:
        jm.parar_monitor()


def test_continuar_sem_out_base(tmp_path: Path):
    jm = _manager(tmp_path)
    try:
        jm.parar_monitor()
        job = jm.criar("v2", "SP", "pizzaria", {})
        job.status = jobs_mod.FALHOU
        with pytest.raises(ValueError, match="out_base"):
            jm.continuar(job.id)
        job.out_base = str(tmp_path / "sumiu")
        with pytest.raises(ValueError, match="out_base"):
            jm.continuar(job.id)
    finally:
        jm.parar_monitor()


def test_start_job_preserva_out_base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    jm = _manager(tmp_path)
    run = tmp_path / "_runs" / "existente"
    run.mkdir(parents=True)
    try:
        jm.parar_monitor()
        job = jm.criar("v2", "SP", "pizzaria", {})
        job.out_base = str(run)

        def _falha(_job):
            raise ValueError("boom")

        monkeypatch.setattr(jm, "_build_command", _falha)
        jm._start_job_locked(job)
    finally:
        jm.parar_monitor()
    assert job.out_base == str(run)
    assert job.status == jobs_mod.FALHOU
    assert run.is_dir()


def test_encadeia_tiling_apos_varredura(tmp_path: Path):
    chamados = []
    jm = _manager(tmp_path, on_concluido=chamados.append)
    run = tmp_path / "_runs" / "job1"
    run.mkdir(parents=True)
    (run / "_resumo.json").write_text("{}", encoding="utf-8")
    (run / "_lugares_unicos.jsonl").write_text('{"nome": "a"}\n', encoding="utf-8")
    log_path = tmp_path / "job1.log"
    log_path.write_text("", encoding="utf-8")
    try:
        jm.parar_monitor()
        job = jm.criar(
            "v2", "SP,RJ", "pizzaria", {"k": "v"},
            cidades="Campinas", limite=10, workers=2, concurrency=3,
            rate=2.5, max_minutos=30, extras="--foo",
            completar_tiling=True, enriquecer=True,
        )
        job.out_base = str(run)
        with jm._lock:
            jm._current_proc = _ProcFake(0)
            jm._current_job_id = job.id
        jm._wait_process(_ProcFake(0), job, log_path)
        encadeado = jm.obter(job.proximo_job_id)
        current_job_id = jm._current_job_id
    finally:
        jm.parar_monitor()

    assert job.status == jobs_mod.CONCLUIDA
    assert job.proximo_job_id
    assert current_job_id is None
    assert chamados == []
    assert encadeado is not None
    assert encadeado.id != job.id
    assert encadeado.engine == "v2"
    assert encadeado.fase == jobs_mod.FASE_TILING
    assert encadeado.completar_tiling is False
    assert encadeado.origem_id == job.id
    assert encadeado.out_base == str(run)
    assert encadeado.status == jobs_mod.AGUARDANDO
    assert encadeado.refazer is False
    assert encadeado.uf == job.uf
    assert encadeado.ufs == job.ufs
    assert encadeado.termo == job.termo
    assert encadeado.limite == 10
    assert encadeado.workers == 2
    assert encadeado.concurrency == 3
    assert encadeado.rate == 2.5
    assert encadeado.max_minutos == 30
    assert encadeado.extras == "--foo"
    assert encadeado.enriquecer is True
    assert encadeado.params == {"k": "v"}


def test_encadeia_tiling_limpa_params_derivados(tmp_path: Path):
    jm = _manager(tmp_path)
    run = tmp_path / "_runs" / "job1"
    run.mkdir(parents=True)
    log_path = tmp_path / "job1.log"
    log_path.write_text("", encoding="utf-8")
    try:
        jm.parar_monitor()
        job = jm.criar(
            "v2", "SP", "pizzaria",
            {"refazer": True, "completar_tiling": True, "workers": 2},
            completar_tiling=True,
        )
        job.out_base = str(run)
        jm._wait_process(_ProcFake(0), job, log_path)
        encadeado = jm.obter(job.proximo_job_id)
    finally:
        jm.parar_monitor()

    assert encadeado is not None
    # Campos do Job são a fonte de verdade; params não pode contradizê-los.
    assert encadeado.params == {"workers": 2}
    assert encadeado.refazer is False
    assert encadeado.completar_tiling is False


def test_encadeia_tiling_falha_marca_falhou(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    chamados = []
    jm = _manager(tmp_path, on_concluido=chamados.append)
    run = tmp_path / "_runs" / "job1"
    run.mkdir(parents=True)
    log_path = tmp_path / "job1.log"
    log_path.write_text("", encoding="utf-8")
    try:
        jm.parar_monitor()
        job = jm.criar(
            "v2", "SP", "pizzaria", {}, completar_tiling=True, enriquecer=True,
        )
        job.out_base = str(run)

        def _falha(_job):
            raise RuntimeError("boom")

        monkeypatch.setattr(jm, "_criar_encadeado_locked", _falha)
        jm._wait_process(_ProcFake(0), job, log_path)
        current_job_id = jm._current_job_id
    finally:
        jm.parar_monitor()
    assert job.status == jobs_mod.FALHOU
    assert "tiling" in job.error
    assert job.proximo_job_id is None
    assert current_job_id is None
    assert chamados == []


def test_job_from_dict_ignora_campos_antigos():
    job = jobs_mod.Job.from_dict({
        "id": "antigo", "engine": "v2", "uf": "SP", "termo": "pizzaria",
        "consolidar": True, "campo_removido": 1,
    })
    assert not hasattr(job, "consolidar")
    assert job.completar_tiling is False
    assert job.fase == jobs_mod.FASE_VARREDURA
    assert job.origem_id is None
    assert job.proximo_job_id is None
    dados = job.to_dict()
    assert "consolidar" not in dados
    assert dados["fase"] == "varredura"


def test_continuar_endpoint_201(client: TestClient, tmp_path: Path):
    jm = app_mod._jobs_manager()
    jm.parar_monitor()
    run = tmp_path / "out" / "_runs" / "manual"
    run.mkdir(parents=True)
    job = jm.criar(
        "v2", "SP", "pizzaria", {"k": 1},
        limite=10, rate=1.5, completar_tiling=True,
    )
    job.out_base = str(run)
    job.status = jobs_mod.FALHOU

    r = client.post(f"/api/jobs/{job.id}/continuar")
    assert r.status_code == 201
    body = r.json()
    assert body["id"] != job.id
    assert body["status"] == "aguardando"
    assert body["origemId"] == job.id
    assert body["fase"] == "varredura"
    assert body["completarTiling"] is True
    assert body["limite"] == 10
    assert body["rate"] == 1.5


def test_continuar_endpoint_404(client: TestClient):
    r = client.post("/api/jobs/nao-existe/continuar")
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "not_found"


def test_continuar_endpoint_422(client: TestClient):
    jm = app_mod._jobs_manager()
    jm.parar_monitor()
    job = jm.criar("v2", "SP", "pizzaria", {})
    job.status = jobs_mod.CONCLUIDA

    r = client.post(f"/api/jobs/{job.id}/continuar")
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["code"] == "param_invalid"
    assert "status" in detail["msg"]


def test_continuar_endpoint_422_sem_out_base(client: TestClient):
    jm = app_mod._jobs_manager()
    jm.parar_monitor()
    job = jm.criar("v2", "SP", "pizzaria", {})
    job.status = jobs_mod.FALHOU
    job.out_base = None

    r = client.post(f"/api/jobs/{job.id}/continuar")
    assert r.status_code == 422
    detail = r.json()["detail"]
    assert detail["code"] == "param_invalid"
    assert "out_base" in detail["msg"]
