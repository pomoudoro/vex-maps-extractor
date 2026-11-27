"""Testes da geometria do quadtree (F4) e do TileState."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from maps_v2 import tiling as t
from maps_v2.collector import PAGE_SIZE
from maps_v2.endpoint import PageResult

# quadrado de ~11 x 11 km perto da capital
QUADRADO = [[(-46.70, -23.60), (-46.60, -23.60), (-46.60, -23.50), (-46.70, -23.50), (-46.70, -23.60)]]


def page(n: int, prefixo: str) -> PageResult:
    places = [{"place_id": f"{prefixo}{i}", "coordenadas": {"lat": -23.55, "lng": -46.65}} for i in range(n)]
    return PageResult(offset=0, url="u", ok=True, status=200, places=places, bytes=1, elapsed_ms=1)


class GeometriaTests(unittest.TestCase):
    def test_dentro(self):
        self.assertTrue(t.dentro(-46.65, -23.55, QUADRADO))
        self.assertFalse(t.dentro(-46.50, -23.55, QUADRADO))

    def test_grade_cobre_o_poligono(self):
        tiles = t.grade(QUADRADO, 6.0)
        # ~11 km de lado com passo 6 km -> 2x2 (cantos dos tiles das bordas tocam o poligono)
        self.assertGreaterEqual(len(tiles), 4)
        self.assertLessEqual(len(tiles), 9)
        self.assertTrue(all(t._toca(x["lat"], x["lng"], 6.0, QUADRADO) for x in tiles))
        self.assertEqual(len({x["chave"] for x in tiles}), len(tiles))

    def test_municipio_menor_que_o_tile_ganha_um_tile(self):
        # ~2 x 2 km, fora do centro e dos cantos do tile de 6 km que o contem
        pequeno = [[(-46.660, -23.560), (-46.640, -23.560), (-46.640, -23.540),
                    (-46.660, -23.540), (-46.660, -23.560)]]
        tiles = t.grade(pequeno, 6.0)
        self.assertGreaterEqual(len(tiles), 1)

    def test_filhos_metade_do_passo(self):
        pai = {"chave": "0.0", "lat": -23.55, "lng": -46.65, "passo_km": 6.0, "nivel": 0}
        kids = t.filhos(pai, QUADRADO)
        self.assertEqual(len(kids), 4)
        self.assertTrue(all(k["passo_km"] == 3.0 and k["nivel"] == 1 for k in kids))
        self.assertEqual(sorted(k["chave"] for k in kids), ["0.0/0", "0.0/1", "0.0/2", "0.0/3"])

    def test_filho_fora_do_municipio_e_descartado(self):
        pai = {"chave": "x", "lat": -23.50, "lng": -46.50, "passo_km": 6.0, "nivel": 0}
        self.assertEqual(t.filhos(pai, QUADRADO), [])

    def test_malha_do_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            geo = {"type": "FeatureCollection", "features": [{"geometry": {
                "type": "Polygon", "coordinates": [[list(x) for x in QUADRADO[0]]]}}]}
            (Path(tmp) / "123.json").write_text(json.dumps(geo), encoding="utf-8")
            aneis = t.carregar_malha(123, cache_dir=Path(tmp))
            self.assertEqual(len(aneis), 1)
            self.assertEqual(aneis[0][0], (-46.70, -23.60))


class ReabrirTests(unittest.TestCase):
    def test_reabre_so_tile_cheio_que_cabe_no_novo_minimo(self):
        from types import SimpleNamespace

        from maps_v2.store import Store

        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "_progresso.db")
            base = {"lat": -23.55, "lng": -46.65, "passo_km": 1.5, "nivel": 2}
            store.add_tiles(1, [dict(base, chave="cheio"), dict(base, chave="vazio")])
            store.finish_tile(1, "cheio", "ok", retornados=120, paginas=6)
            store.finish_tile(1, "vazio", "ok", retornados=30, paginas=2)
            runner = t.TilingRunner.__new__(t.TilingRunner)
            runner.store = store
            runner.args = SimpleNamespace(tile_split=100, tile_min_km=0.75)
            runner._reabrir(1, QUADRADO)
            status = {x["chave"]: x["status"] for x in store.tiles(1)}
            self.assertEqual(status["cheio"], "dividido")
            self.assertEqual(status["vazio"], "ok")
            kids = store.tiles(1, status="pendente")
            self.assertEqual(len(kids), 4)
            self.assertTrue(all(k["passo_km"] == 0.75 for k in kids))
            store.close()


class CidadesTests(unittest.TestCase):
    def _runner(self, tmp: str, ufs: list[str], cidades=None):
        from types import SimpleNamespace

        from maps_v2.store import Store

        store = Store(Path(tmp) / "_progresso.db")
        with store.conn:
            store.conn.executemany(
                "INSERT INTO cidades (id, uf, nome, slug, status, lugares) "
                "VALUES (?, ?, ?, ?, 'ok', 10)",
                [
                    (1, "SP", "Campinas", "campinas"),
                    (2, "RJ", "Niterói", "niteroi"),
                ],
            )
        runner = t.TilingRunner.__new__(t.TilingRunner)
        runner.store = store
        runner.args = SimpleNamespace(
            out=Path(tmp), uf="+".join(ufs), ufs=ufs, cidades=cidades, tiling_min=0
        )
        return runner, store

    def test_filtra_pelas_ufs_selecionadas(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner, store = self._runner(tmp, ["SP", "RJ"])
            try:
                nomes = [row["nome"] for row in runner._cidades()]
            finally:
                store.close()
        self.assertEqual(set(nomes), {"Campinas", "Niterói"})

    def test_uma_uf_traz_so_ela(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner, store = self._runner(tmp, ["SP"])
            try:
                nomes = [row["nome"] for row in runner._cidades()]
            finally:
                store.close()
        self.assertEqual(nomes, ["Campinas"])

    def test_filtra_cidade_qualificada_por_uf(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner, store = self._runner(tmp, ["SP", "RJ"], cidades="Campinas (SP)")
            try:
                nomes = [row["nome"] for row in runner._cidades()]
            finally:
                store.close()
        self.assertEqual(nomes, ["Campinas"])

    def test_filtra_cidade_qualificada_com_homonimo(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner, store = self._runner(tmp, ["SP", "RJ"], cidades="Campinas (SP)")
            try:
                with store.conn:
                    store.conn.execute(
                        "INSERT INTO cidades (id, uf, nome, slug, status, lugares) "
                        "VALUES (3, 'RJ', 'Campinas', 'campinas-rj', 'ok', 10)"
                    )
                sp = [(row["nome"], row["uf"]) for row in runner._cidades()]
                runner.args.cidades = "Campinas (RJ)"
                rj = [(row["nome"], row["uf"]) for row in runner._cidades()]
            finally:
                store.close()
        self.assertEqual(sp, [("Campinas", "SP")])
        self.assertEqual(rj, [("Campinas", "RJ")])

    def test_filtra_cidade_sem_qualificacao(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner, store = self._runner(tmp, ["SP", "RJ"], cidades="Campinas")
            try:
                nomes = [row["nome"] for row in runner._cidades()]
            finally:
                store.close()
        self.assertEqual(nomes, ["Campinas"])


class TileStateTests(unittest.TestCase):
    def _state(self, vistos):
        return t.TileState(cidade={"id": 1, "nome": "São Paulo"}, uf="SP", termo="pizzaria",
                           lat=-23.55, lng=-46.65, dist_m=5000, vistos=vistos,
                           tile={"chave": "0.0", "passo_km": 6.0, "nivel": 0})

    def test_consulta_sem_cidade(self):
        self.assertEqual(self._state({}).query, "pizzaria")

    def test_vistos_compartilhado_para_no_tile_coberto(self):
        vistos = {f"a{i}": {} for i in range(PAGE_SIZE)}
        st = self._state(vistos)
        novos = st.apply_page(page(PAGE_SIZE, "a"))  # pagina cheia so com repetidos
        self.assertEqual(novos, 0)
        self.assertTrue(st.done)
        self.assertEqual(st.stop_reason, "sem_novos")
        self.assertEqual(st.retornados, PAGE_SIZE)

    def test_vistos_global_conta_place_de_outra_cidade_como_repetido(self):
        global_ids = {f"v{i}" for i in range(PAGE_SIZE)}  # achados no tiling de Valinhos
        vistos = t.VistosCidade({}, global_ids)
        st = self._state(vistos)
        self.assertEqual(st.apply_page(page(PAGE_SIZE, "v")), 0)
        self.assertEqual(st.stop_reason, "sem_novos")
        self.assertEqual(len(vistos), 0)  # nao duplica no index desta cidade
        st2 = self._state(vistos)
        st2.apply_page(page(3, "n"))
        self.assertIn("n0", global_ids)  # novo entra no conjunto global

    def test_novos_entram_no_dict_da_cidade(self):
        vistos = {}
        st = self._state(vistos)
        st.apply_page(page(PAGE_SIZE, "b"))
        self.assertEqual(len(vistos), PAGE_SIZE)
        self.assertFalse(st.done)


if __name__ == "__main__":
    unittest.main()
