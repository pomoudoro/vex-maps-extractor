"""Testes unitarios do parser/URL/endereco do motor v2."""

from __future__ import annotations

import json
import unittest
import urllib.parse
from pathlib import Path

from maps_v2 import parse as p
from maps_v2.template import build_url

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def load(name: str):
    with (FIXTURES / name).open(encoding="utf-8") as fh:
        return json.load(fh)


class DecodeTests(unittest.TestCase):
    def test_decode_xssi(self):
        raw = b")]}'[[\"ok\"]]\n"
        self.assertEqual(p.decode_payload(raw), [["ok"]])

    def test_decode_wrapper(self):
        inner = ")]}'[{\"a\": 1}]"
        raw = json.dumps({"c": "0", "d": inner}).encode("utf-8")
        self.assertEqual(p.decode_payload(raw), [{"a": 1}])

    def test_decode_wrapper_with_garbage(self):
        inner = ")]}'[1, 2, 3]"
        raw = (json.dumps({"c": "0", "d": inner}) + '/*""*/').encode("utf-8")
        self.assertEqual(p.decode_payload(raw), [1, 2, 3])


class ResultsListTests(unittest.TestCase):
    def test_sp_index_64(self):
        payload = load("sp_lote_001.json")
        container, index = p.find_results_list(payload)
        self.assertEqual(index, 64)
        self.assertIsNotNone(container)
        self.assertGreaterEqual(len(container), 20)
        places = p.extrair_lugares(payload, 1)
        self.assertEqual(len(places), 20)

    def test_sp_place_fields(self):
        payload = load("sp_lote_001.json")
        places = p.extrair_lugares(payload, 1)
        first = places[0]
        self.assertTrue(first["place_id"].startswith("0x"))
        self.assertTrue(first["nome"])
        self.assertIsInstance(first["coordenadas"], dict)
        self.assertTrue(first["endereco"])
        self.assertTrue(first["place_id_url"])

    def test_single_seed_zacarias(self):
        payload = load("zacarias_lote_001.json")
        seed = p.find_single_seed(payload)
        self.assertIsNotNone(seed)
        places = p.places_from_payload(payload, 0)
        self.assertEqual(len(places), 1)
        self.assertEqual(places[0]["nome"], "Papa pizzaria")
        self.assertTrue(places[0]["origem"].get("single"))

    def test_single_seed_caiabu(self):
        payload = load("caiabu_lote_001.json")
        places = p.places_from_payload(payload, 0)
        self.assertEqual(len(places), 1)
        self.assertEqual(places[0]["nome"], "Caiabu")


class EnderecoTests(unittest.TestCase):
    def test_completo(self):
        end = p.parse_endereco("Alameda Tietê, 255 - Jardins, São Paulo - SP, 01417-020")
        self.assertEqual(end["bairro"], "Jardins")
        self.assertEqual(end["cep"], "01417-020")
        self.assertEqual(end["cidade_endereco"], "São Paulo")
        self.assertEqual(end["uf_endereco"], "SP")

    def test_cidade_com_hifen(self):
        end = p.parse_endereco("Rua X, 10 - Centro, Embu-Guaçu - SP, 06900-000")
        self.assertEqual(end["cidade_endereco"], "Embu-Guaçu")
        self.assertEqual(end["bairro"], "Centro")

    def test_sem_cep(self):
        end = p.parse_endereco("Av. Paulista, 1000 - Bela Vista, São Paulo - SP")
        self.assertEqual(end["cidade_endereco"], "São Paulo")
        self.assertEqual(end["uf_endereco"], "SP")
        self.assertIsNone(end["cep"])

    def test_vazio(self):
        self.assertEqual(p.parse_endereco(None)["cidade_endereco"], None)

    def test_telefone(self):
        self.assertEqual(p.normalize_phone("(11) 2714-3000"), "+55 (11) 2714-3000")
        self.assertEqual(p.normalize_phone("+55 11 99999-8888"), "+55 (11) 99999-8888")
        self.assertEqual(p.normalize_phone("0800 123 4567"), "0800 123-4567")


class UrlTests(unittest.TestCase):
    TEMPLATE = (
        "https://www.google.com/search?tbm=map&authuser=0&hl=pt-BR&gl=br"
        "&q=old&psi=TOKEN123&pb=%211sold%217i20%218i20%211m3%211d1000"
        "%212d-46.0%213d-23.0%2110b1"
    )

    def test_swap(self):
        url = build_url(self.TEMPLATE, "pizzaria em Campinas, SP, Brasil", -22.9, -47.05, 46000, 40)
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        self.assertEqual(query["q"], ["pizzaria em Campinas, SP, Brasil"])
        self.assertEqual(query["psi"], ["TOKEN123"])
        pb = query["pb"][0]
        self.assertIn("!1d46000", pb)
        self.assertIn("!2d-47.0500000", pb)
        self.assertIn("!3d-22.9000000", pb)
        self.assertIn("!8i40", pb)
        self.assertIn("!7i20", pb)

    def test_sem_8i_falha(self):
        from maps_v2.template import TemplateError

        with self.assertRaises(TemplateError):
            build_url(
                "https://www.google.com/search?tbm=map&q=x&pb=%217i20%211d1%212d0%213d0",
                "x", 0, 0, 1000, 0,
            )


if __name__ == "__main__":
    unittest.main()
