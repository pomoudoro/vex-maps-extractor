"""Testes do CityState: paginacao e consultas extras (F3.5)."""

from __future__ import annotations

import unittest

from maps_v2.collector import PAGE_SIZE, CityState, build_extra_queries
from maps_v2.endpoint import PageResult

CENTRO = (-21.14, -51.09)
EXTRAS = ["pizza em {cidade}, {uf}", "{termo} {cidade}"]


def place(pid: str, lat: float = CENTRO[0], lng: float = CENTRO[1]) -> dict:
    return {"place_id": pid, "nome": pid, "coordenadas": {"lat": lat, "lng": lng}}


def page(places: list[dict], ok: bool = True) -> PageResult:
    return PageResult(offset=0, url="u", ok=ok, status=200 if ok else 500,
                      places=places, bytes=10, elapsed_ms=5, error=None if ok else "x")


def state(extras_ate: int = 40) -> CityState:
    return CityState(
        cidade={"id": 1, "nome": "Buri"}, uf="SP", termo="pizzaria",
        lat=CENTRO[0], lng=CENTRO[1], dist_m=120000,
        extras=build_extra_queries(EXTRAS, "Buri", "SP", "pizzaria"), extras_ate=extras_ate,
    )


class ExtrasTests(unittest.TestCase):
    def test_build_extra_queries_sem_repetir_principal(self):
        qs = build_extra_queries(EXTRAS + ["{termo} em {cidade}, {uf}, Brasil"], "Buri", "SP", "pizzaria")
        self.assertEqual(qs, ["pizza em Buri, SP", "pizzaria Buri"])

    def test_cidade_pequena_roda_as_extras_e_mantem_parada_principal(self):
        s = state()
        s.apply_page(page([place("a"), place("b")]))
        self.assertFalse(s.done)
        self.assertEqual(s.query, "pizza em Buri, SP")
        s.apply_page(page([place("b"), place("c")]))
        self.assertEqual(s.query, "pizzaria Buri")
        s.apply_page(page([place("d")]))
        self.assertTrue(s.done)
        r = s.result()
        self.assertEqual([x["place_id"] for x in r.places], ["a", "b", "c", "d"])
        self.assertEqual([x["consulta"] for x in r.places], [0, 0, 1, 2])
        self.assertEqual(r.stop_reason, "ultima_pagina_curta")
        self.assertEqual(r.por_consulta, [2, 1, 1])
        self.assertEqual(len(r.consultas), 3)

    def test_cidade_grande_nao_roda_extras(self):
        s = state(extras_ate=3)
        s.apply_page(page([place(f"p{i}") for i in range(PAGE_SIZE)]))
        s.apply_page(page([place("x")]))
        self.assertTrue(s.done)
        self.assertEqual(s.result().consultas, [s.consultas[0]])

    def test_extra_descarta_place_longe_mas_principal_mantem(self):
        s = state()
        longe = (-23.55, -46.63)  # capital, ~500 km
        s.apply_page(page([place("perto"), place("longe0", *longe)]))
        s.apply_page(page([place("longe1", *longe), place("ok1")]))
        ids = set(s.vistos)
        self.assertIn("longe0", ids)
        self.assertNotIn("longe1", ids)
        self.assertGreater(s.vistos["longe0"]["dist_centro_km"], 300)

    def test_erro_em_extra_vira_aviso(self):
        s = state()
        s.apply_page(page([place("a")]))
        s.apply_page(page([], ok=False))
        self.assertTrue(s.done)
        r = s.result()
        self.assertEqual(r.errors, [])
        self.assertEqual(len(r.avisos), 1)
        self.assertEqual(r.stop_reason, "ultima_pagina_curta")

    def test_extra_pagina_no_maximo_duas_vezes(self):
        s = state()
        s.apply_page(page([place("a")]))
        s.apply_page(page([place(f"e{i}") for i in range(PAGE_SIZE)]))
        self.assertEqual((s.qi, s.offset), (1, PAGE_SIZE))
        s.apply_page(page([place(f"f{i}") for i in range(PAGE_SIZE)]))
        self.assertEqual((s.qi, s.offset), (2, 0))


if __name__ == "__main__":
    unittest.main()
