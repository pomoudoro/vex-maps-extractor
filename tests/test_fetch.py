"""Testes do cliente HTTP defensivo, sem nenhuma rede real."""

from __future__ import annotations

import ipaddress
import socket
import time
import unittest
from unittest import mock

import httpx

from maps_v2.fetch import FetchResult, Fetcher

PUBLICO = "93.184.216.34"


def _getaddrinfo(host, port, *args, **kwargs):
    """Resolve qualquer nome para um IP público; literais IP seguem intactos."""
    try:
        ipaddress.ip_address(host)
        endereco = host
    except ValueError:
        endereco = PUBLICO
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (endereco, port))]


def _resposta_ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200,
        headers={"content-type": "text/html; charset=utf-8"},
        content=b"<html>ok</html>",
    )


class FetchBase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch("maps_v2.fetch.socket.getaddrinfo", side_effect=_getaddrinfo)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fetcher(self, handler, **kwargs) -> Fetcher:
        kwargs.setdefault("respeitar_robots", False)
        kwargs.setdefault("delay", 0.0)
        client = httpx.Client(transport=httpx.MockTransport(handler), timeout=5.0)
        self.addCleanup(client.close)
        return Fetcher(client=client, **kwargs)


class SsrfTests(FetchBase):
    def test_bloqueia_urls_internas(self):
        chamadas: list[str] = []

        def handler(request):
            chamadas.append(str(request.url))
            return _resposta_ok(request)

        fetcher = self.fetcher(handler)
        casos = {
            "http://127.0.0.1/": "host_bloqueado",
            "http://10.0.0.1/": "host_bloqueado",
            "http://169.254.1.1/": "host_bloqueado",
            "http://[::1]/": "host_bloqueado",
            "http://localhost/": "host_bloqueado",
            "http://servidor.local/": "host_bloqueado",
            "file:///etc/passwd": "esquema_invalido",
            "http://user:pass@host/": "url_invalida",
        }
        for url, esperado in casos.items():
            with self.subTest(url=url):
                resultado = fetcher.get(url)
                self.assertEqual(resultado.erro, esperado)
                self.assertIsNone(resultado.status)
                self.assertFalse(fetcher.pode_visitar(url))
        self.assertEqual(chamadas, [])

    def test_dns_falha(self):
        with mock.patch(
            "maps_v2.fetch.socket.getaddrinfo", side_effect=socket.gaierror
        ):
            resultado = self.fetcher(_resposta_ok).get("https://inexistente.invalid/")
        self.assertEqual(resultado.erro, "dns")
        self.assertIsNone(resultado.status)

    def test_portas_permitidas_e_bloqueadas(self):
        fetcher = self.fetcher(_resposta_ok)
        self.assertEqual(fetcher.get("http://example.com:8080/").erro, "porta_bloqueada")
        self.assertEqual(fetcher.get("https://example.com:8443/").erro, "porta_bloqueada")
        self.assertEqual(fetcher.get("http://example.com/").status, 200)
        self.assertEqual(fetcher.get("http://example.com:80/").status, 200)
        self.assertEqual(fetcher.get("https://example.com/").status, 200)
        self.assertEqual(fetcher.get("https://example.com:443/").status, 200)

    def test_redirect_para_ip_privado_bloqueado(self):
        destinos: list[str] = []

        def handler(request):
            destinos.append(str(request.url))
            return httpx.Response(302, headers={"location": "http://127.0.0.1/segredo"})

        resultado = self.fetcher(handler).get("https://example.com/")
        self.assertEqual(resultado.erro, "host_bloqueado")
        self.assertEqual(len(destinos), 1)
        self.assertNotIn("127.0.0.1", " ".join(destinos))


class ConteudoTests(FetchBase):
    def test_content_type_nao_html(self):
        def handler(request):
            return httpx.Response(
                200,
                headers={"content-type": "application/pdf"},
                content=b"%PDF-1.7",
            )

        resultado = self.fetcher(handler).get("https://example.com/arquivo.pdf")
        self.assertEqual(resultado.erro, "content_type")
        self.assertEqual(resultado.status, 200)
        self.assertIsNone(resultado.texto)
        self.assertEqual(resultado.bytes_lidos, 0)

    def test_limite_de_max_bytes(self):
        corpo = b"a" * 5000

        def handler(request):
            return httpx.Response(
                200,
                headers={"content-type": "text/plain; charset=utf-8"},
                content=corpo,
            )

        resultado = self.fetcher(handler, max_bytes=100).get("https://example.com/")
        self.assertEqual(resultado.status, 200)
        self.assertEqual(resultado.bytes_lidos, 100)
        self.assertEqual(resultado.texto, "a" * 100)

    def test_content_type_xhtml_permitido(self):
        def handler(request):
            return httpx.Response(
                200,
                headers={"content-type": "application/xhtml+xml"},
                content=b"<html/>",
            )

        resultado = self.fetcher(handler).get("https://example.com/")
        self.assertEqual(resultado.status, 200)
        self.assertIsNone(resultado.erro)
        self.assertEqual(resultado.texto, "<html/>")

    def test_retry_after_respeitado(self):
        chamadas: list[str] = []

        def handler(request):
            chamadas.append(str(request.url))
            if len(chamadas) == 1:
                return httpx.Response(429, headers={"retry-after": "2"})
            return _resposta_ok(request)

        fetcher = self.fetcher(handler)
        with mock.patch("maps_v2.fetch.time.sleep") as dormir:
            resultado = fetcher.get("https://example.com/")
        self.assertEqual(resultado.status, 200)
        self.assertEqual(len(chamadas), 2)
        dormir.assert_called_once_with(2.0)

    def test_403_nao_repete(self):
        chamadas: list[str] = []

        def handler(request):
            chamadas.append(str(request.url))
            return httpx.Response(
                403,
                headers={"content-type": "text/html"},
                content=b"negado",
            )

        resultado = self.fetcher(handler).get("https://example.com/")
        self.assertEqual(len(chamadas), 1)
        self.assertEqual(resultado.status, 403)
        self.assertEqual(resultado.erro, "http_403")

    def test_redirect_seguido_e_final_url(self):
        def handler(request):
            if request.url.path == "/":
                return httpx.Response(301, headers={"location": "/novo"})
            return _resposta_ok(request)

        resultado = self.fetcher(handler).get("https://example.com/")
        self.assertEqual(resultado.status, 200)
        self.assertEqual(resultado.final_url, "https://example.com/novo")
        self.assertIsNone(resultado.erro)

    def test_retry_em_503_e_sucesso_na_segunda(self):
        chamadas: list[str] = []

        def handler(request):
            chamadas.append(str(request.url))
            if len(chamadas) == 1:
                return httpx.Response(
                    503,
                    headers={"content-type": "text/html"},
                    content=b"indisponivel",
                )
            return _resposta_ok(request)

        fetcher = self.fetcher(handler)
        with mock.patch("maps_v2.fetch.time.sleep") as dormir:
            resultado = fetcher.get("https://example.com/")
        self.assertEqual(resultado.status, 200)
        self.assertEqual(resultado.texto, "<html>ok</html>")
        self.assertEqual(len(chamadas), 2)
        dormir.assert_called()

    def test_404_nao_repete(self):
        chamadas: list[str] = []

        def handler(request):
            chamadas.append(str(request.url))
            return httpx.Response(
                404,
                headers={"content-type": "text/html"},
                content=b"nao encontrado",
            )

        resultado = self.fetcher(handler).get("https://example.com/sumiu")
        self.assertEqual(len(chamadas), 1)
        self.assertEqual(resultado.status, 404)
        self.assertEqual(resultado.erro, "http_404")

    def test_redirect_limitado(self):
        chamadas: list[str] = []

        def handler(request):
            chamadas.append(str(request.url))
            return httpx.Response(302, headers={"location": "/loop"})

        resultado = self.fetcher(handler, max_redirects=2).get("https://example.com/")
        self.assertEqual(resultado.erro, "redirect")
        self.assertEqual(len(chamadas), 3)


class RobotsTests(FetchBase):
    def test_robots_disallow_bloqueia(self):
        caminhos: list[str] = []

        def handler(request):
            caminhos.append(request.url.path)
            if request.url.path == "/robots.txt":
                return httpx.Response(
                    200,
                    headers={"content-type": "text/plain"},
                    content=b"User-agent: *\nDisallow: /privado\n",
                )
            return _resposta_ok(request)

        fetcher = self.fetcher(handler, respeitar_robots=True)
        resultado = fetcher.get("https://example.com/privado")
        self.assertTrue(resultado.robots_bloqueado)
        self.assertIsNotNone(resultado.erro)
        self.assertNotIn("/privado", caminhos)
        self.assertFalse(fetcher.pode_visitar("https://example.com/privado"))
        self.assertTrue(fetcher.pode_visitar("https://example.com/publico"))
        self.assertEqual(caminhos, ["/robots.txt"])

    def test_robots_indisponivel_permite(self):
        caminhos: list[str] = []

        def handler(request):
            caminhos.append(request.url.path)
            if request.url.path == "/robots.txt":
                return httpx.Response(500, headers={"content-type": "text/plain"}, content=b"erro")
            return _resposta_ok(request)

        resultado = self.fetcher(handler, respeitar_robots=True).get("https://example.com/")
        self.assertEqual(resultado.status, 200)
        self.assertEqual(caminhos, ["/robots.txt", "/"])

    def test_crawl_delay_limitado(self):
        def handler(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(
                    200,
                    headers={"content-type": "text/plain"},
                    content=b"User-agent: *\nCrawl-delay: 60\n",
                )
            return _resposta_ok(request)

        fetcher = self.fetcher(handler, respeitar_robots=True)
        with mock.patch.object(fetcher, "_throttle") as throttle:
            resultado = fetcher.get("https://example.com/")
        self.assertEqual(resultado.status, 200)
        atrasos = [chamada.args[1] for chamada in throttle.call_args_list]
        self.assertIn(10.0, atrasos)


class RateLimitTests(FetchBase):
    def test_duas_chamadas_respeitam_delay(self):
        fetcher = self.fetcher(_resposta_ok, delay=0.2)
        inicio = time.monotonic()
        fetcher.get("https://example.com/a")
        fetcher.get("https://example.com/b")
        decorrido = time.monotonic() - inicio
        self.assertGreaterEqual(decorrido, 0.15)


class RobustezTests(FetchBase):
    def test_get_nunca_levanta_excecao(self):
        def handler(request):
            raise RuntimeError("boom")

        fetcher = self.fetcher(handler)
        resultado = fetcher.get("https://example.com/")
        self.assertIsInstance(resultado, FetchResult)
        self.assertIsNotNone(resultado.erro)

    def test_url_invalida(self):
        fetcher = self.fetcher(_resposta_ok)
        self.assertEqual(fetcher.get("").erro, "url_invalida")
        self.assertEqual(fetcher.get("http://[::1").erro, "url_invalida")
        self.assertEqual(fetcher.get("http://example.com:abc/").erro, "porta_bloqueada")


if __name__ == "__main__":
    unittest.main()
