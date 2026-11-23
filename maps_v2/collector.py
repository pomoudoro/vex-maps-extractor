"""Estado de coleta por cidade e loop de paginacao do endpoint."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from . import parse as p
from . import template as tpl
from .util import haversine_km, now_iso

PAGE_SIZE = 20
MAX_OFFSET = 400
# Consultas extras (F3.5) sao so complemento: no maximo 2 paginas cada.
EXTRA_MAX_OFFSET = PAGE_SIZE
# Place que so uma consulta extra trouxe e fica longe do centro e ruido
# ("pizzaria Buri" pode devolver lugares de outra regiao).
EXTRA_MAX_DIST_KM = 30.0


def build_query(cidade: str, uf: str, termo: str) -> str:
    return f"{termo} em {cidade}, {uf}, Brasil"


def build_extra_queries(formatos: list[str], cidade: str, uf: str, termo: str) -> list[str]:
    principal = build_query(cidade, uf, termo)
    vistas, out = {principal}, []
    for fmt in formatos:
        q = fmt.format(cidade=cidade, uf=uf, termo=termo).strip()
        if q and q not in vistas:
            vistas.add(q)
            out.append(q)
    return out


@dataclass
class PageInfo:
    offset: int
    url: str
    status: int
    n: int
    novos: int
    bytes: int
    elapsed_ms: int
    error: str | None = None
    payload: object | None = None
    consulta: int = 0


@dataclass
class CityState:
    cidade: dict
    uf: str
    termo: str
    lat: float
    lng: float
    dist_m: int
    offset: int = 0
    vistos: dict[str, dict] = field(default_factory=dict)
    pages: list[PageInfo] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    done: bool = False
    saturado: bool = False
    stop_reason: str | None = None
    started: float = field(default_factory=time.monotonic)
    started_at: str = field(default_factory=now_iso)
    requests: int = 0
    bytes: int = 0
    last_full: bool = False
    # F3.5: consultas extras quando a principal traz menos que extras_ate
    extras: list[str] = field(default_factory=list)
    extras_ate: int = 0
    qi: int = 0
    avisos: list[str] = field(default_factory=list)
    por_consulta: list[int] = field(default_factory=list)

    @property
    def nome(self) -> str:
        return self.cidade["nome"]

    @property
    def consultas(self) -> list[str]:
        return [build_query(self.nome, self.uf, self.termo), *self.extras]

    @property
    def query(self) -> str:
        return self.consultas[self.qi]

    def next_url(self, template) -> str:
        return tpl.build_url(template, self.query, self.lat, self.lng, self.dist_m, self.offset)

    def apply_page(self, result) -> int:
        """Aplica uma pagina e decide se a cidade terminou. Retorna nº de novos."""
        self.requests += 1
        self.bytes += result.bytes
        if not result.ok:
            msg = result.error or f"status {result.status}"
            if self.qi > 0:
                # consulta extra falhou: a cidade fica com o que ja tem
                self.avisos.append(f"extra {self.qi}: {msg}")
            else:
                self.errors.append(msg)
                self.stop_reason = "erro"
            # erro definitivo: nao vale continuar paginando no escuro
            self.done = True
            self.pages.append(
                PageInfo(
                    offset=self.offset,
                    url=result.url,
                    status=result.status,
                    n=0,
                    novos=0,
                    bytes=result.bytes,
                    elapsed_ms=result.elapsed_ms,
                    error=result.error,
                    consulta=self.qi,
                )
            )
            return 0

        novos = 0
        for place in result.places:
            pid = place.get("place_id")
            if not pid or pid in self.vistos:
                continue
            dist = self._dist_km(place)
            if self.qi > 0 and dist is not None and dist > EXTRA_MAX_DIST_KM:
                continue
            place["consulta"] = self.qi
            place["dist_centro_km"] = None if dist is None else round(dist, 2)
            self.vistos[pid] = place
            novos += 1
        while len(self.por_consulta) <= self.qi:
            self.por_consulta.append(0)
        self.por_consulta[self.qi] += novos

        self.pages.append(
            PageInfo(
                offset=self.offset,
                url=result.url,
                status=result.status,
                n=len(result.places),
                novos=novos,
                bytes=result.bytes,
                elapsed_ms=result.elapsed_ms,
                payload=result.payload,
                consulta=self.qi,
            )
        )
        if self.qi > 0:
            self._pagina_extra(result, novos)
            return novos

        self.last_full = len(result.places) >= PAGE_SIZE

        if not result.places:
            self.done = True
            self.stop_reason = "pagina_vazia"
        elif len(result.places) < PAGE_SIZE:
            self.done = True
            self.stop_reason = "ultima_pagina_curta"
        elif novos == 0:
            self.done = True
            self.stop_reason = "sem_novos"
        elif self.offset + PAGE_SIZE > MAX_OFFSET:
            self.done = True
            self.saturado = True
            self.stop_reason = "limite_offset"
        else:
            self.offset += PAGE_SIZE

        if self.done:
            self.saturado = self.saturado or (
                len(self.vistos) >= 180 or (self.last_full and self.stop_reason == "sem_novos")
            )
            if self.extras and len(self.vistos) < self.extras_ate:
                self._proxima_consulta()
        return novos

    def _pagina_extra(self, result, novos: int) -> None:
        # stop_reason/saturado continuam os da consulta principal
        if (
            len(result.places) < PAGE_SIZE
            or novos == 0
            or self.offset + PAGE_SIZE > EXTRA_MAX_OFFSET
        ):
            self.done = True
            self._proxima_consulta()
        else:
            self.offset += PAGE_SIZE

    def _proxima_consulta(self) -> None:
        if self.qi + 1 < len(self.consultas):
            self.qi += 1
            self.offset = 0
            self.done = False

    def _dist_km(self, place: dict) -> float | None:
        coords = place.get("coordenadas") or {}
        if coords.get("lat") is None or coords.get("lng") is None:
            return None
        return haversine_km(self.lat, self.lng, float(coords["lat"]), float(coords["lng"]))

    def result(self):
        places = list(self.vistos.values())
        for i, place in enumerate(places, 1):
            place["ordem"] = i
            p.enrich_place(place, self.nome, self.uf)
        return CityResult(
            cidade=self.cidade,
            places=places,
            pages=self.pages,
            saturado=self.saturado,
            stop_reason=self.stop_reason or "?",
            errors=self.errors,
            elapsed_s=time.monotonic() - self.started,
            requests=self.requests,
            bytes=self.bytes,
            query=self.consultas[0],
            finished_at=now_iso(),
            termo=self.termo,
            started_at=self.started_at,
            uf=self.uf,
            consultas=self.consultas[: self.qi + 1],
            por_consulta=list(self.por_consulta),
            avisos=list(self.avisos),
        )


@dataclass
class CityResult:
    cidade: dict
    places: list[dict]
    pages: list[PageInfo]
    saturado: bool
    stop_reason: str
    errors: list[str]
    elapsed_s: float
    requests: int
    bytes: int
    query: str
    finished_at: str
    termo: str = "pizzaria"
    started_at: str = ""
    uf: str = ""
    consultas: list[str] = field(default_factory=list)
    por_consulta: list[int] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    @property
    def nome(self) -> str:
        return self.cidade["nome"]

    @property
    def paginas(self) -> int:
        return len(self.pages)


def collect_city(
    client,
    cidade: dict,
    uf: str,
    termo: str,
    lat: float,
    lng: float,
    dist_m: int,
    template,
    max_paginas: int = 25,
) -> CityResult:
    """Coleta sequencial (usada no canario e no fallback de uma cidade)."""
    state = CityState(cidade=cidade, uf=uf, termo=termo, lat=lat, lng=lng, dist_m=dist_m)
    while not state.done and len(state.pages) < max_paginas:
        url = state.next_url(template)
        result = client.fetch_batch([(state.offset, url)])[0]
        state.apply_page(result)
    if len(state.pages) >= max_paginas and not state.done:
        state.done = True
        state.saturado = True
        state.stop_reason = "limite_paginas"
    return state.result()
