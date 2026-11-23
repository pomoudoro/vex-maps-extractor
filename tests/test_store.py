"""Testes da fila SQLite: claim e recuperacao de worker que caiu."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from maps_v2.store import Store


class ReleaseWorkerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "_progresso.db")
        self.store.seed([{"id": 1, "nome": "A"}, {"id": 2, "nome": "B"}, {"id": 3, "nome": "C"}])

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_devolve_so_as_cidades_do_worker_morto(self):
        a = self.store.claim("w1", lease_s=600)
        b = self.store.claim("w2", lease_s=600)
        self.assertEqual(self.store.release_worker("w2"), [b["nome"]])
        # a lease longa nao impede o reclaim: a cidade voltou a ser pendente
        c = self.store.claim("w3", lease_s=600)
        self.assertEqual(c["nome"], b["nome"])
        self.assertNotEqual(c["nome"], a["nome"])

    def test_nao_mexe_em_cidade_finalizada(self):
        a = self.store.claim("w1", lease_s=600)
        self.store.finish(a["id"], "w1", "ok", lugares=5)
        self.assertEqual(self.store.release_worker("w1"), [])


if __name__ == "__main__":
    unittest.main()
