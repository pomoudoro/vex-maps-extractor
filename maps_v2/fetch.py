"""Cliente HTTP defensivo para o enriquecimento de contatos.

Aplica validação de esquema/porta, proteção contra SSRF, respeito a
``robots.txt``, limite de taxa por host, timeout, teto de bytes e retry
para erros transitórios. ``get`` nunca levanta exceção: qualquer falha
vira um :class:`FetchResult` com ``erro`` preenchido.
"""

from __future__ import annotations

import ipaddress
import socket
import threading
import time
import urllib.robotparser
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit

import httpx

from .util import sem_rede


class _TransporteSemRede(httpx.BaseTransport):
    """Transporte usado com VEX_SEM_REDE=1: toda requisicao falha sem sair."""

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("VEX_SEM_REDE=1: requisicao real bloqueada", request=request)

ESQUEMAS = frozenset({"http", "https"})
PORTAS = frozenset({80, 443})
TIPOS_TEXTO = frozenset({"text/html", "text/plain", "application/xhtml+xml"})
STATUS_RETRY = frozenset({429, 500, 502, 503, 504})
TENTATIVAS_EXTRAS = 2
ESPERAS_BACKOFF = (1.0, 3.0)
TETO_RETRY_AFTER = 30.0
TETO_CRAWL_DELAY = 10.0


@dataclass
class FetchResult:
    """Resultado de uma tentativa de busca, sempre devolvido ao chamador."""

    url: str
    final_url: str | None
    status: int | None
    texto: str | None
    content_type: str | None
    erro: str | None
    robots_bloqueado: bool
    bytes_lidos: int


class Fetcher:
    """Buscador HTTP com as travas de segurança do enriquecimento."""

    def __init__(
        self,
        *,
        timeout: float = 10.0,
        max_bytes: int = 2_000_000,
        delay: float = 1.5,
        max_redirects: int = 5,
        respeitar_robots: bool = True,
        user_agent: str = "VEXMapsExtractor/1.0 (+contato: vex@localhost)",
        client: httpx.Client | None = None,
    ):
        self.timeout = float(timeout)
        self.max_bytes = max(1, int(max_bytes))
        self.delay = max(0.0, float(delay))
        self.max_redirects = max(0, int(max_redirects))
        self.respeitar_robots = bool(respeitar_robots)
        self.user_agent = user_agent
        self._client = client or httpx.Client(
            transport=_TransporteSemRede() if sem_rede() else None,
            timeout=httpx.Timeout(self.timeout),
            follow_redirects=False,
            max_redirects=self.max_redirects,
            headers={
                "User-Agent": user_agent,
                "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.1",
            },
        )
        self._robots: dict[tuple[str, str], urllib.robotparser.RobotFileParser | None] = {}
        self._crawl_delay: dict[str, float] = {}
        self._robots_lock = threading.Lock()
        self._rate_lock = threading.Lock()
        self._host_locks: dict[str, threading.Lock] = {}
        self._ultimo_pedido: dict[str, float] = {}

    # ------------------------------------------------------------------ API

    def get(self, url: str) -> FetchResult:
        """Busca ``url`` e devolve sempre um resultado, sem levantar exceção."""
        try:
            return self._get(url)
        except Exception:
            return self._resultado(url, erro="falha")

    def pode_visitar(self, url: str) -> bool:
        """Diz se a URL passa pelas travas de esquema/host e por ``robots.txt``."""
        try:
            erro, _, host = self._validar(url)
            if erro:
                return False
            return self._robots_permite(url, host)
        except Exception:
            return False

    def close(self) -> None:
        """Fecha o cliente HTTP subjacente, ignorando erros de encerramento."""
        try:
            self._client.close()
        except Exception:
            pass

    def __enter__(self) -> "Fetcher":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------- execução

    def _get(self, url: str) -> FetchResult:
        resultado, retry_after = self._executar(url)
        tentativa = 0
        while resultado.status in STATUS_RETRY and tentativa < TENTATIVAS_EXTRAS:
            time.sleep(self._espera_retry(retry_after, tentativa))
            tentativa += 1
            resultado, retry_after = self._executar(url)
        return resultado

    def _executar(self, url: str) -> tuple[FetchResult, float | None]:
        original = url
        atual = url
        for _ in range(self.max_redirects + 1):
            erro, _, host = self._validar(atual)
            if erro:
                return self._resultado(original, erro=erro), None
            if not self._robots_permite(atual, host):
                return (
                    self._resultado(original, final_url=atual, erro="robots", robots=True),
                    None,
                )

            self._throttle(host, self._delay_do_host(host))
            with self._client.stream("GET", atual, follow_redirects=False) as resposta:
                if resposta.is_redirect:
                    destino = resposta.headers.get("location")
                    if not destino:
                        return (
                            self._resultado(
                                original,
                                final_url=str(resposta.url),
                                status=resposta.status_code,
                                erro="redirect",
                            ),
                            None,
                        )
                    atual = urljoin(atual, destino)
                    continue

                status = resposta.status_code
                final_url = str(resposta.url)
                content_type = self._tipo_conteudo(resposta)

                if status in STATUS_RETRY:
                    return (
                        self._resultado(
                            original,
                            final_url=final_url,
                            status=status,
                            content_type=content_type,
                        ),
                        self._retry_after(resposta),
                    )
                if status >= 400:
                    return (
                        self._resultado(
                            original,
                            final_url=final_url,
                            status=status,
                            content_type=content_type,
                            erro=f"http_{status}",
                        ),
                        None,
                    )
                if content_type not in TIPOS_TEXTO:
                    return (
                        self._resultado(
                            original,
                            final_url=final_url,
                            status=status,
                            content_type=content_type,
                            erro="content_type",
                        ),
                        None,
                    )

                corpo, lidos = self._ler_corpo(resposta)
                texto = self._decodificar(corpo, resposta)
                return (
                    self._resultado(
                        original,
                        final_url=final_url,
                        status=status,
                        texto=texto,
                        content_type=content_type,
                        bytes_lidos=lidos,
                    ),
                    None,
                )

        return self._resultado(original, final_url=atual, erro="redirect"), None

    # -------------------------------------------------------------- validação

    def _validar(self, url: str) -> tuple[str | None, str | None, str | None]:
        """Valida esquema, userinfo, porta e IPs; devolve (erro, esquema, host)."""
        if not isinstance(url, str) or not url.strip():
            return "url_invalida", None, None
        try:
            partes = urlsplit(url.strip())
            esquema = (partes.scheme or "").lower()
        except ValueError:
            return "url_invalida", None, None
        if esquema not in ESQUEMAS:
            return "esquema_invalido", None, None
        if partes.username is not None or partes.password is not None:
            return "url_invalida", None, None

        host = (partes.hostname or "").lower().rstrip(".")
        if not host:
            return "url_invalida", None, None
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
            return "host_bloqueado", None, None

        try:
            porta = partes.port
        except ValueError:
            return "porta_bloqueada", None, None
        porta = porta or (443 if esquema == "https" else 80)
        if porta not in PORTAS:
            return "porta_bloqueada", None, None

        erro = self._validar_ip(host, porta)
        if erro:
            return erro, None, None
        return None, esquema, host

    @staticmethod
    def _validar_ip(host: str, porta: int) -> str | None:
        """Resolve o host e rejeita qualquer IP privado/reservado (anti-SSRF)."""
        try:
            infos = socket.getaddrinfo(host, porta, type=socket.SOCK_STREAM)
        except (socket.gaierror, OSError, UnicodeError):
            return "dns"
        if not infos:
            return "dns"

        for info in infos:
            endereco = info[4][0]
            if "%" in endereco:
                endereco = endereco.split("%", 1)[0]
            try:
                ip = ipaddress.ip_address(endereco)
            except ValueError:
                return "host_bloqueado"
            if (
                not ip.is_global
                or ip.is_multicast
                or ip.is_unspecified
            ):
                return "host_bloqueado"
        return None

    # ----------------------------------------------------------------- robots

    def _robots_permite(self, url: str, host: str) -> bool:
        if not self.respeitar_robots:
            return True
        try:
            esquema = (urlsplit(url).scheme or "").lower()
        except ValueError:
            return True
        parser = self._robots_para(esquema, host)
        if parser is None:
            return True
        try:
            return parser.can_fetch(self.user_agent, url)
        except Exception:
            return True

    def _robots_para(self, esquema: str, host: str) -> urllib.robotparser.RobotFileParser | None:
        """Carrega e cacheia ``robots.txt`` por origem; falha libera a visita."""
        chave = (esquema, host)
        with self._robots_lock:
            if chave in self._robots:
                return self._robots[chave]

        parser: urllib.robotparser.RobotFileParser | None = None
        try:
            self._throttle(host, self.delay)
            resposta = self._client.get(
                f"{esquema}://{host}/robots.txt", follow_redirects=False
            )
            if resposta.status_code == 200:
                parser = urllib.robotparser.RobotFileParser()
                parser.parse(resposta.text[:200_000].splitlines())
                atraso = parser.crawl_delay(self.user_agent)
                if atraso:
                    with self._robots_lock:
                        self._crawl_delay[host] = min(
                            max(0.0, float(atraso)), TETO_CRAWL_DELAY
                        )
        except Exception:
            parser = None

        with self._robots_lock:
            self._robots[chave] = parser
        return parser

    # ------------------------------------------------------------ rate limit

    def _delay_do_host(self, host: str) -> float:
        with self._robots_lock:
            atraso = self._crawl_delay.get(host, 0.0)
        return max(self.delay, atraso)

    def _throttle(self, host: str, delay: float) -> None:
        """Garante no máximo uma requisição por ``delay`` segundos por host."""
        with self._rate_lock:
            trava = self._host_locks.setdefault(host, threading.Lock())
        with trava:
            with self._rate_lock:
                ultimo = self._ultimo_pedido.get(host)
            if ultimo is not None:
                espera = delay - (time.monotonic() - ultimo)
                if espera > 0:
                    time.sleep(espera)
            with self._rate_lock:
                self._ultimo_pedido[host] = time.monotonic()

    # ------------------------------------------------------------------ corpo

    def _ler_corpo(self, resposta: httpx.Response) -> tuple[bytes, int]:
        """Lê em streaming e para exatamente no teto de ``max_bytes``."""
        partes: list[bytes] = []
        lidos = 0
        for bloco in resposta.iter_bytes():
            if not bloco:
                continue
            restante = self.max_bytes - lidos
            if restante <= 0:
                break
            pedaco = bloco[:restante]
            partes.append(pedaco)
            lidos += len(pedaco)
            if len(pedaco) < len(bloco):
                break
        return b"".join(partes), lidos

    @staticmethod
    def _decodificar(corpo: bytes, resposta: httpx.Response) -> str:
        try:
            charset = resposta.charset_encoding
        except Exception:
            charset = None
        for codificacao in (charset, "utf-8"):
            if not codificacao:
                continue
            try:
                return corpo.decode(codificacao, errors="replace")
            except (LookupError, UnicodeDecodeError):
                continue
        return corpo.decode("utf-8", errors="replace")

    @staticmethod
    def _tipo_conteudo(resposta: httpx.Response) -> str | None:
        valor = (resposta.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
        return valor or None

    @staticmethod
    def _retry_after(resposta: httpx.Response) -> float | None:
        valor = resposta.headers.get("retry-after")
        if not valor:
            return None
        texto = valor.strip()
        try:
            segundos = float(texto)
        except ValueError:
            try:
                quando = parsedate_to_datetime(texto)
                if quando.tzinfo is None:
                    quando = quando.replace(tzinfo=timezone.utc)
                segundos = (quando - datetime.now(timezone.utc)).total_seconds()
            except (TypeError, ValueError, OverflowError):
                return None
        return max(0.0, min(segundos, TETO_RETRY_AFTER))

    @staticmethod
    def _espera_retry(retry_after: float | None, tentativa: int) -> float:
        if retry_after is not None:
            return min(max(0.0, retry_after), TETO_RETRY_AFTER)
        return ESPERAS_BACKOFF[min(tentativa, len(ESPERAS_BACKOFF) - 1)]

    @staticmethod
    def _resultado(
        url: str,
        *,
        final_url: str | None = None,
        status: int | None = None,
        texto: str | None = None,
        content_type: str | None = None,
        erro: str | None = None,
        robots: bool = False,
        bytes_lidos: int = 0,
    ) -> FetchResult:
        return FetchResult(
            url=url,
            final_url=final_url,
            status=status,
            texto=texto,
            content_type=content_type,
            erro=erro,
            robots_bloqueado=robots,
            bytes_lidos=bytes_lidos,
        )
