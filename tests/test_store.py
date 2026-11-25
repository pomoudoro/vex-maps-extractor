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


class SlugMultiUfTests(unittest.TestCase):
    GEO = {
        "municipios": {
            "2201903": {"uf": "PI", "nome": "Bom Jesus"},
            "4302303": {"uf": "RS", "nome": "Bom Jesus"},
        }
    }
    CIDADES = [
        {"id": 2201903, "nome": "Bom Jesus"},
        {"id": 4302303, "nome": "Bom Jesus"},
    ]

    def _slugs(self, prefixar_uf: bool) -> list[str]:
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "_progresso.db")
            try:
                store.seed(self.CIDADES, geo=self.GEO, prefixar_uf=prefixar_uf)
                rows = store.conn.execute("SELECT slug FROM cidades ORDER BY id").fetchall()
                return [row["slug"] for row in rows]
            finally:
                store.close()

    def test_prefixar_uf_separa_municipios_homonimos(self):
        self.assertEqual(self._slugs(True), ["pi-bom-jesus", "rs-bom-jesus"])

    def test_sem_prefixar_uf_mantem_slug_legado(self):
        self.assertEqual(self._slugs(False), ["bom-jesus", "bom-jesus"])


if __name__ == "__main__":
    unittest.main()
