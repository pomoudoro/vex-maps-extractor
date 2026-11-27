"""Captura e montagem da URL template de paginacao (/search?tbm=map)."""

from __future__ import annotations

import re
import time
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime

from .endpoint import BlockedError, bloqueio_na_pagina
from .util import now_iso


class TemplateError(RuntimeError):
    pass


@dataclass
class Template:
    url: str
    seed_city: str
    captured_at: str = field(default_factory=now_iso)
    captured_monotonic: float = field(default_factory=time.monotonic)

    @property
    def age_s(self) -> float:
        return max(0.0, time.monotonic() - self.captured_monotonic)


def _dismiss_overlays(page) -> None:
    labels = ["Aceitar tudo", "Aceito", "Concordo", "Aceitar todos", "Entendi", "Fechar"]
    for label in labels:
        try:
            button = page.get_by_role("button", name=label, exact=False).first
            if button.count() and button.is_visible():
                button.click(timeout=2000)
                page.wait_for_timeout(400)
                return
        except Exception:
            continue


def _capturar_urls(page) -> tuple[list[str], object]:
    urls: list[str] = []
    seen: set[str] = set()

    def on_response(resp):
        try:
            url = resp.url
            if "tbm=map" in url and "pb=" in url and url not in seen:
                seen.add(url)
                urls.append(url)
        except Exception:
            pass

    page.on("response", on_response)
    return urls, on_response


def capture_template(
    page,
    seed_city: str,
    uf: str,
    termo: str = "pizzaria",
    max_scrolls: int = 10,
) -> Template:
    """Abre uma busca e captura uma URL paginada com !8i>0.

    O warm-up e a unica etapa que usa DOM/scroll. Ele roda uma vez por worker
    e o template e reutilizado para todas as cidades.
    """
    query = f"{termo} em {seed_city}, {uf}, Brasil"
    url = (
        "https://www.google.com/maps/search/"
        + urllib.parse.quote_plus(query)
        + "?hl=pt-BR&gl=br"
    )
    urls, handler = _capturar_urls(page)
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=60_000)
        _checar_bloqueio(page)
        _dismiss_overlays(page)
        try:
            page.wait_for_selector('div[role="feed"]', timeout=20_000)
        except Exception:
            pass

        for _ in range(max_scrolls):
            try:
                page.eval_on_selector(
                    'div[role="feed"]', "el => el.scrollBy(0, el.scrollHeight)"
                )
            except Exception:
                try:
                    page.mouse.wheel(0, 3000)
                except Exception:
                    pass
            page.wait_for_timeout(1300)
            for captured in urls:
                if re.search(r"!8i(?:[1-9]\d*)", captured) and "!1d" in captured:
                    return Template(url=captured, seed_city=seed_city)

        # ultimo recurso: aceita qualquer URL paginada e injeta !8i20
        for captured in urls:
            if "!1d" in captured and "!2d" in captured and "!3d" in captured:
                pb = _pb_of(captured)
                if "!8i" not in pb:
                    pb = re.sub(r"(!7i20)", r"\1!8i20", pb, count=1)
                return Template(
                    url=_set_param(captured, "pb", urllib.parse.quote(pb, safe="")),
                    seed_city=seed_city,
                )
    finally:
        try:
            page.remove_listener("response", handler)
        except Exception:
            pass

    # Sem template: o motivo mais comum e o Google ter trocado a busca pelo
    # anti-bot no meio do caminho. Isso e bloqueio (42), nao erro de template.
    _checar_bloqueio(page)
    resumo = [u.split("?")[0] for u in urls[-5:]]
    raise TemplateError(
        f"nao foi possivel capturar template de {seed_city}; "
        f"{len(urls)} resposta(s) tbm=map, ultimas: {resumo}"
    )


def _checar_bloqueio(page) -> None:
    motivo = bloqueio_na_pagina(page)
    if motivo:
        raise BlockedError(f"warm-up: {motivo}")


def _pb_of(url: str) -> str:
    query = urllib.parse.urlsplit(url).query
    for part in query.split("&"):
        if part.startswith("pb="):
            return urllib.parse.unquote(part[3:])
    raise TemplateError("URL sem parametro pb")


def _set_param(url: str, key: str, value: str) -> str:
    parts = urllib.parse.urlsplit(url)
    query = parts.query
    found = False
    new_parts = []
    for part in query.split("&"):
        if part.startswith(key + "="):
            new_parts.append(key + "=" + value)
            found = True
        else:
            new_parts.append(part)
    if not found:
        new_parts.append(key + "=" + value)
    return urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, parts.path, "&".join(new_parts), parts.fragment)
    )


def build_url(
    template: str | Template,
    query: str,
    lat: float,
    lng: float,
    dist_m: int,
    offset: int,
) -> str:
    """Troca q, viewport e !8i<offset> preservando os demais tokens do pb."""
    template_url = template.url if isinstance(template, Template) else template
    pb = _pb_of(template_url)

    pb, n1 = re.subn(r"!1d[0-9.]+", f"!1d{dist_m}", pb, count=1)
    pb, n2 = re.subn(r"!2d-?[0-9.]+", f"!2d{lng:.7f}", pb, count=1)
    pb, n3 = re.subn(r"!3d-?[0-9.]+", f"!3d{lat:.7f}", pb, count=1)
    pb, n4 = re.subn(r"!8i\d+", f"!8i{int(offset)}", pb, count=1)

    faltando = [
        nome
        for nome, n in (("1d", n1), ("2d", n2), ("3d", n3), ("8i", n4))
        if not n
    ]
    if faltando:
        raise TemplateError(f"template sem campo(s) {faltando} no pb")
    if "!7i20" not in pb:
        # tamanho de pagina diferente de 20 quebraria a logica de offsets
        raise TemplateError("template sem !7i20; pagina de 20 nao confirmada")

    url = _set_param(template_url, "q", urllib.parse.quote_plus(query))
    url = _set_param(url, "pb", urllib.parse.quote(pb, safe=""))
    return url


def refresh_needed(
    template: Template, max_age_s: float = 1800, max_cities: int = 200, cidades_feitas: int = 0
) -> bool:
    return template.age_s >= max_age_s or cidades_feitas >= max_cities
