"""Fixtures compartilhadas dos testes do servidor."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import server.jobs as jobs_mod  # noqa: E402


@pytest.fixture(autouse=True)
def _parar_monitores_ao_fim(monkeypatch: pytest.MonkeyPatch):
    """Para a thread de monitor de todo JobManager criado no teste.

    O JobManager liga um monitor que pega o proximo job da fila depois de ~1 s.
    Se o teste termina antes, o mock de ``subprocess.Popen`` e desfeito e o
    monitor que sobrou chamaria o Popen real. Esta fixture depende de
    ``monkeypatch``, entao o teardown dela roda antes de o mock ser desfeito.
    """
    criados: list[jobs_mod.JobManager] = []
    init_original = jobs_mod.JobManager.__init__

    def init_registrando(self, *args, **kwargs):
        init_original(self, *args, **kwargs)
        criados.append(self)

    monkeypatch.setattr(jobs_mod.JobManager, "__init__", init_registrando)
    yield criados
    for manager in criados:
        try:
            manager.parar_monitor()
        except Exception:
            pass
