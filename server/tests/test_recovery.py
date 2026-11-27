import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server.jobs as jobs_mod


def test_processo_inexistente(monkeypatch, tmp_path):
    jm = jobs_mod.JobManager(jobs_dir=tmp_path/"j", jobs_file=tmp_path/"j"/"jobs.json",
                             out_root=tmp_path, iniciar_monitor=False)
    job = jm.criar("v2", "SP", "termo", {})
    job.pid = 999999
    job.process_created_at = "x"
    job.executable = "python"
    job.args = ["python"]
    job.cwd = str(tmp_path)
    vivo, motivo = jm._processo_valido(job)
    assert not vivo


def test_scraper_real_bloqueado_em_teste(tmp_path):
    """Sentinela: sem mock do Popen, o job falha em vez de abrir o Chrome.

    O conftest.py da raiz liga VEX_SEM_REDE=1. Se esta trava sumir, um job que
    escapar de um mock volta a buscar no Google de verdade.
    """
    import os
    import time

    assert os.environ.get("VEX_SEM_REDE") == "1"
    jm = jobs_mod.JobManager(jobs_dir=tmp_path/"j", jobs_file=tmp_path/"j"/"jobs.json",
                             out_root=tmp_path, iniciar_monitor=False)
    job = jm.criar("v2", "SP", "pizzaria", {})
    with jm._lock:
        jm._start_job_locked(job)
    assert job.status == jobs_mod.FALHOU
    assert "VEX_SEM_REDE" in (job.error or "")
    assert job.pid is None
    assert jm._current_proc is None


def test_mensagens_de_saida_explicam_42_e_43():
    assert "Google" in jobs_mod._mensagem_saida(42)
    assert "Continuar" in jobs_mod._mensagem_saida(42)
    assert "seguidas com erro" in jobs_mod._mensagem_saida(43)
    assert jobs_mod._mensagem_saida(7) == "processo terminou com código 7"
