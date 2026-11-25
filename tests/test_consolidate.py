"""Testes do diff v1 x v2 da consolidacao."""

from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path

from maps_v2 import consolidate as c


class TelefoneTests(unittest.TestCase):
    def test_ddi_55_ignorado(self):
        self.assertTrue(c._igual("telefone", "(19) 3642-1234", "+55 (19) 3642-1234"))
        self.assertTrue(c._igual("telefone", "(17) 99723-5928", "+55 17 99723-5928"))

    def test_numero_diferente(self):
        self.assertFalse(c._igual("telefone", "(19) 3642-1234", "+55 (19) 3642-9999"))


class ContratoConsolidadoTests(unittest.TestCase):
    def test_lugares_unicos_jsonl_tem_exatamente_os_campos(self):
        foto = "https://lh3.googleusercontent.com/foto.jpg"
        url_detalhe = (
            "https://www.google.com/maps/search/?api=1&query=Pizzaria+Teste"
            "&query_place_id=0x1:0x2&hl=pt-BR&gl=br"
        )
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            cidade_dir = out_dir / "sp-campinas"
            cidade_dir.mkdir()
            (cidade_dir / "index.json").write_text(
                json.dumps({
                    "cidade": "Campinas",
                    "estado": "SP",
                    "termo": "pizzaria",
                    "lugares": [{
                        "ordem": 1,
                        "nome": "Pizzaria Teste",
                        "place_id": "0x1:0x2",
                        "coordenadas": {"lat": -22.9, "lng": -47.06},
                        "categoria": "Pizzaria",
                        "categorias": ["Pizzaria", "Italiana"],
                        "foto": foto,
                        "url_detalhe": url_detalhe,
                    }],
                }, ensure_ascii=False),
                encoding="utf-8",
            )

            c.consolidar(out_dir, "SP", "pizzaria")

            linhas = (out_dir / "_lugares_unicos.jsonl").read_text(
                encoding="utf-8"
            ).splitlines()
            rows = [json.loads(linha) for linha in linhas if linha.strip()]

        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(set(row), set(c.CAMPOS))
        self.assertEqual(row["foto"], foto)
        self.assertEqual(row["url_detalhe"], url_detalhe)
        self.assertEqual(row["categorias"], "Pizzaria|Italiana")


class DiffParcialTests(unittest.TestCase):
    def _diff(self, unicos, v1, buscadas, buscas_v1):
        with tempfile.TemporaryDirectory() as tmp:
            res = c._diff_v1_v2(unicos, v1, Path(tmp), buscadas, buscas_v1)
            with (Path(tmp) / "_diff-v1-v2.csv").open(encoding="utf-8-sig") as fh:
                return res, list(csv.DictReader(fh))

    def test_cidade_nao_buscada_nao_vira_removido(self):
        # v2 buscou so Santos e achou 1 place com endereco em Cubatao
        unicos = [{"place_id": "a", "nome": "A", "cidade": "Santos", "cidade_principal": "Cubatão"}]
        v1 = {
            "a": {"place_id": "a", "nome": "A", "cidade": "Cubatão"},
            "b": {"place_id": "b", "nome": "B", "cidade": "Cubatão"},
        }
        buscas_v1 = {"a": {"santos", "cubatao"}, "b": {"cubatao"}}
        res, linhas = self._diff(unicos, v1, {"santos"}, buscas_v1)
        self.assertEqual(res["por_status"], {"mantido": 1})
        self.assertEqual([x["place_id"] for x in linhas], ["a"])

    def test_removido_real_na_cidade_buscada(self):
        v1 = {"x": {"place_id": "x", "nome": "X", "cidade": "Santos"}}
        res, _ = self._diff([], v1, {"santos"}, {"x": {"santos"}})
        self.assertEqual(res["por_status"], {"removido": 1})


if __name__ == "__main__":
    unittest.main()
