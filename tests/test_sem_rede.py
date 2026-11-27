"""A trava VEX_SEM_REDE=1 (ligada pelo conftest.py da raiz) impede rede real."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

import main as v1
from maps_v2 import fetch, runner, util


class SemRedeTests(unittest.TestCase):
    def test_pytest_liga_a_trava(self):
        self.assertEqual(os.environ.get("VEX_SEM_REDE"), "1")
        self.assertTrue(util.sem_rede())

    def test_valores_que_desligam(self):
        for valor in ("", "0"):
            with patch.dict(os.environ, {"VEX_SEM_REDE": valor}):
                self.assertFalse(util.sem_rede())

    def test_chrome_nao_abre_nem_conecta(self):
        sessao = v1.BrowserSession(chrome="chrome.exe", profile="x", port=1)
        with patch.object(v1, "cdp_version", side_effect=AssertionError("tocou o CDP")), \
                patch.object(v1.subprocess, "Popen", side_effect=AssertionError("abriu o Chrome")):
            with self.assertRaises(util.RedeBloqueada):
                sessao.__enter__()

    def test_fechar_chrome_nao_conecta(self):
        with patch("main.cdp_version", side_effect=AssertionError("tocou o CDP")):
            self.assertFalse(runner._fechar_chrome(9333))

    def test_fetcher_padrao_nao_sai_para_a_rede(self):
        with fetch.Fetcher(delay=0, respeitar_robots=False) as f:
            resultado = f.get("https://example.com/")
        self.assertTrue(resultado.erro)


if __name__ == "__main__":
    unittest.main()
