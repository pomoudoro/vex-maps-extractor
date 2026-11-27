"""Deteccao da pagina anti-bot do Google no warm-up e no endpoint."""

from __future__ import annotations

import unittest

from maps_v2 import endpoint as e
from maps_v2 import template as t


class FakePage:
    def __init__(self, url: str, texto: str = ""):
        self.url = url
        self.texto = texto
        self.gotos: list[str] = []
        self._handlers = []

    def inner_text(self, selector, timeout=None):
        return self.texto

    def goto(self, url, **kwargs):
        self.gotos.append(url)

    def on(self, evento, handler):
        self._handlers.append(handler)

    def remove_listener(self, evento, handler):
        pass

    def get_by_role(self, *a, **k):
        raise RuntimeError("sem overlays")

    def wait_for_selector(self, *a, **k):
        raise RuntimeError("sem feed")

    def eval_on_selector(self, *a, **k):
        raise RuntimeError("sem feed")

    @property
    def mouse(self):
        class _M:
            def wheel(self, *a):
                pass
        return _M()

    def wait_for_timeout(self, ms):
        pass


class BloqueioNaPaginaTests(unittest.TestCase):
    def test_url_sorry(self):
        page = FakePage("https://www.google.com/sorry/index?continue=https://www.google.com/maps")
        self.assertIn("verificacao", e.bloqueio_na_pagina(page))

    def test_texto_trafego_incomum(self):
        page = FakePage(
            "https://www.google.com/maps/search/x",
            "Nossos sistemas detectaram tráfego incomum da sua rede de computadores.",
        )
        self.assertTrue(e.bloqueio_na_pagina(page))

    def test_maps_normal_que_cita_recaptcha_nao_e_bloqueio(self):
        page = FakePage("https://www.google.com/maps/search/pizzaria", "Pizzaria Boa · recaptcha")
        self.assertIsNone(e.bloqueio_na_pagina(page))

    def test_url_de_bloqueio(self):
        self.assertTrue(e.url_de_bloqueio("https://www.google.com.br/sorry/index?x=1"))
        self.assertFalse(e.url_de_bloqueio("https://www.google.com/maps/search/sorry+pizzaria"))


class WarmupTests(unittest.TestCase):
    def test_warmup_no_antibot_vira_blocked_error_e_nao_template_error(self):
        page = FakePage("https://www.google.com/sorry/index?continue=maps")
        with self.assertRaises(e.BlockedError) as ctx:
            t.capture_template(page, "São Paulo", "SP", "pizzaria", max_scrolls=1)
        self.assertIn("warm-up", ctx.exception.motivo)

    def test_warmup_sem_template_e_sem_bloqueio_continua_template_error(self):
        page = FakePage("https://www.google.com/maps/search/pizzaria", "Pizzaria Boa")
        with self.assertRaises(t.TemplateError):
            t.capture_template(page, "São Paulo", "SP", "pizzaria", max_scrolls=1)


class EndpointRedirectTests(unittest.TestCase):
    def test_redirect_para_sorry_e_bloqueio(self):
        client = e.EndpointClient(page=None)
        raw = {"ok": True, "status": 200,
               "url": "https://www.google.com/sorry/index?continue=x", "text": "<html>"}
        with self.assertRaises(e.BlockedError):
            client._parse_one(0, "https://www.google.com/search?tbm=map", raw, 10)


if __name__ == "__main__":
    unittest.main()
