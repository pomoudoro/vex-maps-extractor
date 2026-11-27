"""Configuracao global do pytest (raiz do repositorio).

Liga VEX_SEM_REDE=1 antes de qualquer teste. A variavel fica em os.environ e e
herdada por todo processo filho, entao nem um job que escape de um mock consegue
abrir o Chrome, conectar no CDP, disparar o scraper real ou fazer HTTP de
verdade (ver maps_v2/util.py:exigir_rede). Ja aconteceu: testes de jobs
deixaram coletas reais rodando contra o Google por horas.
"""

from __future__ import annotations

import os


def pytest_configure(config):
    os.environ["VEX_SEM_REDE"] = "1"
