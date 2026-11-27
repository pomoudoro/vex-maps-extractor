"""Cliente do endpoint /search?tbm=map executado dentro da pagina do Chrome."""

from __future__ import annotations

import random
import time
from dataclasses import dataclass

from . import parse as p
from .util import TokenBucket, now_iso

JS_FETCH = r"""
async (urls) => {
  return await Promise.all(urls.map(async (url) => {
    const ctrl = new AbortController();
    const timer = setTimeout(() => ctrl.abort(), 30000);
    try {
      const resp = await fetch(url, {
        credentials: 'include',
        signal: ctrl.signal,
        headers: {'accept': '*/*'}
      });
      const text = await resp.text();
      return {ok: true, status: resp.status, url: resp.url, text: text};
    } catch (e) {
      return {ok: false, status: 0, url: url, text: '', error: String(e)};
    } finally {
      clearTimeout(timer);
    }
  }));
}
"""

BLOCK_MARKERS = (
    "google.com/sorry",
    "recaptcha",
    "unusual traffic",
    "tráfego incomum",
    "trafego incomum",
    "não é um robô",
    "nao e um robo",
    "detectamos tráfego",
    "sistemas detectaram",
)


class BlockedError(RuntimeError):
    def __init__(self, motivo: str, status: int = 0):
        super().__init__(motivo)
        self.motivo = motivo
        self.status = status


@dataclass
class PageResult:
    offset: int
    url: str
    ok: bool
    status: int
    places: list[dict]
    bytes: int
    elapsed_ms: int
    error: str | None = None
    payload: object | None = None
    fetched_at: str = ""


# Para o TEXTO VISIVEL de uma pagina (warm-up). Sem "recaptcha" e sem a URL:
# o HTML normal do Maps pode citar recaptcha sem estar bloqueado.
BLOCK_MARKERS_PAGINA = tuple(
    m for m in BLOCK_MARKERS if m not in ("recaptcha", "google.com/sorry")
)


def url_de_bloqueio(url: str) -> bool:
    """O Google manda o trafego suspeito para google.com/sorry/..."""
    return "/sorry/" in (url or "") and "google." in (url or "")


def bloqueio_na_pagina(page) -> str | None:
    """Motivo do bloqueio se a aba do Chrome caiu no anti-bot do Google."""
    try:
        url = page.url or ""
    except Exception:
        url = ""
    if url_de_bloqueio(url):
        return f"pagina de verificacao do Google ({url.split('?')[0]})"
    try:
        texto = (page.inner_text("body", timeout=3000) or "")[:20000].lower()
    except Exception:
        return None
    for marker in BLOCK_MARKERS_PAGINA:
        if marker in texto:
            return f"pagina pede verificacao: {marker}"
    return None


def _parece_bloqueio(text: str) -> str | None:
    low = (text or "").lower()
    for marker in BLOCK_MARKERS:
        if marker in low:
            return marker
    return None


class EndpointClient:
    def __init__(
        self,
        page,
        bucket: TokenBucket | None = None,
        max_retries: int = 3,
        on_page=None,
        debug: bool = False,
    ):
        self.page = page
        self.bucket = bucket or TokenBucket(2.5)
        self.max_retries = max(0, max_retries)
        self.on_page = on_page
        self.debug = debug
        self.total_requests = 0

    def _fetch_raw(self, urls: list[str]) -> list[dict]:
        try:
            raw = self.page.evaluate(JS_FETCH, urls)
        except Exception as exc:
            return [
                {"ok": False, "status": 0, "url": url, "text": "", "error": str(exc)}
                for url in urls
            ]
        if not isinstance(raw, list):
            return [
                {"ok": False, "status": 0, "url": url, "text": "", "error": "retorno invalido"}
                for url in urls
            ]
        return raw

    def _parse_one(self, offset: int, url: str, raw: dict, elapsed_ms: int) -> PageResult:
        self.total_requests += 1
        status = int(raw.get("status") or 0)
        text = raw.get("text") or ""
        error = raw.get("error")

        if not raw.get("ok"):
            return PageResult(
                offset=offset,
                url=url,
                ok=False,
                status=status,
                places=[],
                bytes=0,
                elapsed_ms=elapsed_ms,
                error=error or "falha de rede",
                fetched_at=now_iso(),
            )

        if status in (403, 429):
            raise BlockedError(f"HTTP {status}", status)
        if url_de_bloqueio(raw.get("url") or ""):
            raise BlockedError("redirecionado para google.com/sorry (anti-bot)", status)
        marker = _parece_bloqueio(text)
        if marker:
            raise BlockedError(f"marcador de bloqueio: {marker}", status)
        if status != 200:
            return PageResult(
                offset=offset,
                url=url,
                ok=False,
                status=status,
                places=[],
                bytes=len(text.encode("utf-8")),
                elapsed_ms=elapsed_ms,
                error=f"HTTP {status}",
                fetched_at=now_iso(),
            )
        if not text.strip():
            return PageResult(
                offset=offset,
                url=url,
                ok=False,
                status=status,
                places=[],
                bytes=0,
                elapsed_ms=elapsed_ms,
                error="resposta vazia",
                fetched_at=now_iso(),
            )

        try:
            payload = p.decode_payload(text.encode("utf-8"))
            places = p.places_from_payload(payload, offset)
        except Exception as exc:
            return PageResult(
                offset=offset,
                url=url,
                ok=False,
                status=status,
                places=[],
                bytes=len(text.encode("utf-8")),
                elapsed_ms=elapsed_ms,
                error=f"parse: {exc}",
                fetched_at=now_iso(),
            )

        return PageResult(
            offset=offset,
            url=url,
            ok=True,
            status=status,
            places=places,
            bytes=len(text.encode("utf-8")),
            elapsed_ms=elapsed_ms,
            payload=payload,
            fetched_at=now_iso(),
        )

    def _retryable(self, result: PageResult) -> bool:
        if result.ok:
            return False
        if result.error == "resposta vazia":
            return True
        if result.status == 0 or result.status >= 500 or result.status in (408, 425):
            return True
        if (result.error or "").startswith("parse:"):
            return True
        return False

    def fetch_batch(self, requests: list[tuple[int, str]]) -> list[PageResult]:
        """Busca varias paginas em paralelo. requests = [(offset, url), ...]."""
        if not requests:
            return []
        pendentes = [(idx, offset, url) for idx, (offset, url) in enumerate(requests)]
        final: dict[int, PageResult] = {}
        for attempt in range(self.max_retries + 1):
            urls = [url for _, _, url in pendentes]
            self.bucket.take(len(urls))
            if len(urls) == 1:
                self.bucket.sleep_jitter(20, 90)
            started = time.monotonic()
            raw_items = self._fetch_raw(urls)
            elapsed_ms = int((time.monotonic() - started) * 1000)

            retry: list[tuple[int, int, str]] = []
            for (idx, offset, url), raw in zip(pendentes, raw_items):
                result = self._parse_one(offset, url, raw, elapsed_ms)
                if result.ok or not self._retryable(result):
                    final[idx] = result
                    if self.on_page:
                        self.on_page(result)
                elif attempt < self.max_retries:
                    retry.append((idx, offset, url))
                else:
                    final[idx] = result
                    if self.on_page:
                        self.on_page(result)

            if not retry:
                break
            pendentes = retry
            if attempt < self.max_retries:
                backoff = (0.8 * (2**attempt)) + random.uniform(0.0, 0.4)
                if self.debug:
                    print(f"  [retry] {len(retry)} pagina(s) em {backoff:.1f}s")
                time.sleep(backoff)

        return [final[idx] for idx in range(len(requests))]

    def fetch_one(self, offset: int, url: str) -> PageResult:
        return self.fetch_batch([(offset, url)])[0]
