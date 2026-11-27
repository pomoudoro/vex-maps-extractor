"""Disjuntor de erros seguidos do worker v2 e retomada de cidades bloqueadas."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from maps_v2 import runner as r
from maps_v2.store import Store


def _worker(limite: int = 3, navegador_fechado: bool = False) -> r.Worker:
    w = r.Worker.__new__(r.Worker)
    w.args = SimpleNamespace(max_erros_seguidos=limite, debug=False)
    w.erros_seguidos = 0
    w.reaberturas = 0
    w.log = MagicMock()
    w.page = MagicMock()
    w.page.is_closed.return_value = navegador_fechado
    w.bs = MagicMock()
    w.bs.browser.is_connected.return_value = not navegador_fechado
    w.template = SimpleNamespace(seed_city="São Paulo")
    w.seed_uf = "SP"
    w._abortar_ativos = MagicMock()
    return w


class ContarTests(unittest.TestCase):
    def test_erro_soma_e_sucesso_zera(self):
        w = _worker()
        for status in ("erro", "erro", "erro"):
            w._contar(status)
        self.assertEqual(w.erros_seguidos, 3)
        w._contar("ok")
        self.assertEqual(w.erros_seguidos, 0)

    def test_bloqueado_nao_mexe_na_sequencia(self):
        w = _worker()
        w._contar("erro")
        w._contar("bloqueado")
        self.assertEqual(w.erros_seguidos, 1)

    def test_vazio_e_parcial_zeram(self):
        for status in ("vazio", "parcial"):
            w = _worker()
            w._contar("erro")
            w._contar(status)
            self.assertEqual(w.erros_seguidos, 0, status)


class DisjuntorTests(unittest.TestCase):
    def test_abaixo_do_limite_segue(self):
        w = _worker(limite=3)
        w.erros_seguidos = 2
        cliente = object()
        self.assertIs(w._checar_erros_seguidos(cliente, None, {}, []), cliente)
        w._abortar_ativos.assert_not_called()

    def test_limite_zero_desliga(self):
        w = _worker(limite=0)
        w.erros_seguidos = 999
        cliente = object()
        self.assertIs(w._checar_erros_seguidos(cliente, None, {}, []), cliente)

    def test_no_limite_com_chrome_aberto_para(self):
        w = _worker(limite=3)
        w.erros_seguidos = 3
        with self.assertRaises(r.ErrosEmSequencia) as ctx:
            w._checar_erros_seguidos(object(), None, {}, [])
        self.assertEqual(ctx.exception.n, 3)
        w._abortar_ativos.assert_called_once()

    def test_chrome_fechado_reabre_uma_vez_e_depois_para(self):
        w = _worker(limite=3, navegador_fechado=True)
        w.erros_seguidos = 3
        w._pagina = MagicMock()
        w._warmup = MagicMock()
        with patch.object(r, "EndpointClient") as endpoint:
            novo = w._checar_erros_seguidos(object(), "bucket", {}, [])
        self.assertIs(novo, endpoint.return_value)
        self.assertEqual(w.erros_seguidos, 0)
        self.assertEqual(w.reaberturas, 1)
        w._pagina.assert_called_once()
        w._warmup.assert_called_once_with("São Paulo", "SP")

        w.erros_seguidos = 3
        with self.assertRaises(r.ErrosEmSequencia):
            w._checar_erros_seguidos(novo, "bucket", {}, [])
        self.assertEqual(w._pagina.call_count, 1)

    def test_reabrir_falha_para(self):
        w = _worker(limite=3, navegador_fechado=True)
        w.erros_seguidos = 3
        w._pagina = MagicMock(side_effect=RuntimeError("sem chrome"))
        with self.assertRaises(r.ErrosEmSequencia):
            w._checar_erros_seguidos(object(), None, {}, [])
        w._abortar_ativos.assert_called_once()


class RunCodigoTests(unittest.TestCase):
    def test_run_devolve_43(self):
        w = _worker()
        w.args = SimpleNamespace(ufs=["SP"], cidades=None, seed_cidade=None, debug=False)
        w.store = MagicMock()
        w.progresso_json = Path("x.json")
        w._pagina = MagicMock(return_value=MagicMock())
        w._warmup = MagicMock()
        w._pipeline = MagicMock(side_effect=r.ErrosEmSequencia(10))
        with patch.object(r.v1, "load_json", return_value=[]), \
                patch.object(r, "_selecionar", return_value=[]), \
                patch.object(r, "_seed_cidade", return_value=("São Paulo", "SP")):
            codigo = w.run()
        self.assertEqual(codigo, r.CODIGO_ERROS_SEGUIDOS)
        self.assertEqual(codigo, 43)
        w.bs.__exit__.assert_called()
        w.store.close.assert_called_once()


class ParseArgsTests(unittest.TestCase):
    def test_padrao_e_10(self):
        self.assertEqual(r.parse_args(["--uf", "SP"]).max_erros_seguidos, 10)


class BloqueadoRetomaTests(unittest.TestCase):
    def test_cidade_bloqueada_volta_para_a_fila(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "p.db")
            try:
                store.seed([{"id": 1, "nome": "Campinas"}])
                self.assertEqual(store.claim("w1", lease_s=60)["id"], 1)
                store.finish(1, "w1", "bloqueado", erro="bloqueio detectado", engine="endpoint")

                self.assertEqual(store.pending_count(), 1)
                self.assertTrue(store.tem_pendentes())
                self.assertEqual(store.claim("w1", lease_s=60)["id"], 1)
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
