import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import server.jobs as jobs_mod


def test_processo_inexistente(monkeypatch, tmp_path):
    import psutil
    jm = jobs_mod.JobManager(jobs_dir=tmp_path/"j", jobs_file=tmp_path/"j"/"jobs.json")
    job = jm.criar("v2", "SP", "termo", {})
    job.pid = 999999
    job.process_created_at = "x"
    job.executable = "python"
    job.args = ["python"]
    job.cwd = str(tmp_path)
    vivo, motivo = jm._processo_valido(job)
    assert not vivo
