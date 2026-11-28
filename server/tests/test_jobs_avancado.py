"""Opções avançadas, alerta por baseline e herança no tiling/continuar."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

import server.app as app_mod  # noqa: E402
import server.jobs as jobs_mod  # noqa: E402


def _manager(tmp_path: Path) -> jobs_mod.JobManager:
    return jobs_mod.JobManager(
        jobs_dir=tmp_path / "j", jobs_file=tmp_path / "j" / "jobs.json",
        out_root=tmp_path, iniciar_monitor=False,
    )


# ----------------------------------------------------------------- validação

def test_avancado_vazio_ou_none():
    assert jobs_mod.validar_avancado(None) == {}
    assert jobs_mod.validar_avancado({}) == {}
    assert jobs_mod.validar_avancado({"tile_km": None, "tiling_min": ""}) == {}


def test_avancado_normaliza_tipos():
    limpo = jobs_mod.validar_avancado(
        {"tiling_min": 150, "tile_km": 8, "tile_min_km": 2.5, "tiling_reabrir": True,
         "manter_chrome": False, "max_erros_seguidos": 0}
    )
    assert limpo == {"tiling_min": 150, "tile_km": 8.0, "tile_min_km": 2.5,
                     "tiling_reabrir": True, "max_erros_seguidos": 0}


@pytest.mark.parametrize("avancado, trecho", [
    ({"tile_km": 0.1}, "entre"),
    ({"tile_split": 1000}, "entre"),
    ({"tiling_min": 1.5}, "inteiro"),
    ({"tiling_min": "abc"}, "número"),
    ({"tiling_reabrir": "sim"}, "verdadeiro ou falso"),
    ({"tile_km": True}, "número"),
    ({"desconhecida": 1}, "desconhecida"),
    ({"tile_km": 2, "tile_min_km": 5}, "menor quadrado"),
])
def test_avancado_invalido(avancado, trecho):
    with pytest.raises(ValueError, match=trecho):
        jobs_mod.validar_avancado(avancado)


def test_navegador_so_aceita_nomes_conhecidos(tmp_path: Path):
    falso = tmp_path / "calc.exe"
    falso.write_text("x")
    with pytest.raises(ValueError, match="msedge.exe"):
        jobs_mod.validar_avancado({"chrome": str(falso)})
    with pytest.raises(ValueError, match="não encontrado"):
        jobs_mod.validar_avancado({"chrome": str(tmp_path / "msedge.exe")})
    edge = tmp_path / "msedge.exe"
    edge.write_text("x")
    assert jobs_mod.validar_avancado({"chrome": str(edge)}) == {"chrome": str(edge)}


# ----------------------------------------------------------------- comando

def test_flags_de_tiling_so_na_fase_de_tiling(tmp_path: Path):
    jm = _manager(tmp_path)
    job = jm.criar("v2", "SP", "pizzaria", {}, completar_tiling=True,
                   avancado={"tiling_min": 150, "tile_km": 8.0, "tiling_reabrir": True,
                             "max_erros_seguidos": 5, "manter_chrome": True})
    cmd = jm._build_command(job)
    assert "--tiling-min" not in cmd and "--tile-km" not in cmd
    assert cmd[cmd.index("--max-erros-seguidos") + 1] == "5"
    assert "--manter-chrome" in cmd

    with jm._lock:
        tiling = jm._criar_encadeado_locked(job)
    cmd_t = jm._build_command(tiling)
    assert "--tiling" in cmd_t
    assert cmd_t[cmd_t.index("--tiling-min") + 1] == "150"
    assert cmd_t[cmd_t.index("--tile-km") + 1] == "8"
    assert "--tiling-reabrir" in cmd_t
    assert cmd_t[cmd_t.index("--max-erros-seguidos") + 1] == "5"


def test_baseline_vira_flags(tmp_path: Path):
    anterior = tmp_path / "anterior"
    anterior.mkdir()
    jm = _manager(tmp_path)
    job = jm.criar("v2", "SP", "pizzaria", {}, baseline=str(anterior),
                   baseline_id="anterior", alerta_minimo=3)
    cmd = jm._build_command(job)
    assert cmd[cmd.index("--baseline") + 1] == str(anterior)
    assert cmd[cmd.index("--alerta-minimo") + 1] == "3"
    assert job.to_dict()["baseline_id"] == "anterior"


def test_baseline_inexistente_e_v1_recusados(tmp_path: Path):
    jm = _manager(tmp_path)
    with pytest.raises(ValueError, match="não encontrada"):
        jm.criar("v2", "SP", "pizzaria", {}, baseline=str(tmp_path / "nao-existe"))
    with pytest.raises(ValueError, match="motor v2"):
        jm.criar("v1", "SP", "pizzaria", {}, cidade="Campinas", baseline=str(tmp_path))


def test_sem_baseline_nao_guarda_alerta(tmp_path: Path):
    jm = _manager(tmp_path)
    job = jm.criar("v2", "SP", "pizzaria", {}, alerta_minimo=4)
    assert job.alerta_minimo is None
    assert "--alerta-minimo" not in jm._build_command(job)


def test_continuar_herda_avancado_e_baseline(tmp_path: Path):
    anterior = tmp_path / "anterior"
    anterior.mkdir()
    jm = _manager(tmp_path)
    job = jm.criar("v2", "SP", "pizzaria", {}, baseline=str(anterior), baseline_id="anterior",
                   avancado={"max_erros_seguidos": 7})
    job.status = jobs_mod.FALHOU
    job.out_base = str(tmp_path / "_runs" / job.id)
    Path(job.out_base).mkdir(parents=True)
    novo = jm.continuar(job.id)
    assert novo.avancado == {"max_erros_seguidos": 7}
    assert novo.baseline == str(anterior)
    assert novo.baseline_id == "anterior"


def test_v1_passa_o_navegador(tmp_path: Path):
    edge = tmp_path / "msedge.exe"
    edge.write_text("x")
    jm = _manager(tmp_path)
    job = jm.criar("v1", "SP", "pizzaria", {}, cidade="Campinas", avancado={"chrome": str(edge)})
    cmd = jm._build_command(job)
    assert cmd[cmd.index("--chrome") + 1] == str(edge)


# ----------------------------------------------------------------- API

@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    out = tmp_path / "out"
    (out / "_jobs").mkdir(parents=True)
    anterior = out / "batch-SP-pizzaria-v2"
    anterior.mkdir()
    (anterior / "_lugares_unicos.jsonl").write_text(
        json.dumps({"place_id": "a", "nome": "Pizzaria A", "uf": "SP"}) + "\n", encoding="utf-8"
    )
    (anterior / "_resumo.json").write_text(json.dumps({"uf": "SP", "termo": "pizzaria"}),
                                           encoding="utf-8")
    monkeypatch.setenv("MAPS_OUT_DIR", str(out))
    app_mod._jobs_manager.cache_clear()
    if hasattr(app_mod._repo, "cache_clear"):
        app_mod._repo.cache_clear()

    class _Proc:
        def __init__(self, *a, **k):
            self.pid = 4321

        def poll(self):
            return None

        def wait(self, timeout=None):
            return 0

        def terminate(self):
            pass

    monkeypatch.setattr(jobs_mod.subprocess, "Popen", _Proc)
    yield TestClient(app_mod.app)
    app_mod._jobs_manager().parar_monitor()
    app_mod._jobs_manager.cache_clear()
    if hasattr(app_mod._repo, "cache_clear"):
        app_mod._repo.cache_clear()


def test_api_aceita_avancado_e_baseline(client: TestClient):
    r = client.post("/api/jobs", json={
        "engine": "v2", "uf": "SP", "termo": "pizzaria",
        "baseline": "batch-SP-pizzaria-v2", "alertaMinimo": 2,
        "avancado": {"tiling_min": 120, "max_erros_seguidos": 3},
    })
    assert r.status_code == 201, r.text
    job = r.json()
    assert job["baselineId"] == "batch-SP-pizzaria-v2"
    assert job["alertaMinimo"] == 2
    assert job["avancado"] == {"tiling_min": 120, "max_erros_seguidos": 3}
    assert "baseline" not in job["params"] and "avancado" not in job["params"]


def test_api_baseline_inexistente_422(client: TestClient):
    r = client.post("/api/jobs", json={
        "engine": "v2", "uf": "SP", "termo": "pizzaria", "baseline": "nao-existe",
    })
    assert r.status_code == 422
    assert "não encontrada" in r.json()["detail"]["msg"]


def test_api_avancado_fora_do_limite_422(client: TestClient):
    r = client.post("/api/jobs", json={
        "engine": "v2", "uf": "SP", "termo": "pizzaria", "avancado": {"tile_km": 999},
    })
    assert r.status_code == 422
    assert "tile_km" in r.json()["detail"]["msg"]
