#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Aplicação de filtros, ordenação e facetas sobre os registros normalizados.

Todos os filtros são combináveis (AND entre grupos; OU dentro do grupo).
Nada aqui inventa valor: filtros restritivos (nota/avaliações) só se aplicam a
quem TEM o campo, e null é mantido no resultado quando o filtro não restringe.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Iterable, Literal, Optional

from .datasource import norm, site_morto, tem_email, tem_social, tokens_de

BboxTuple = tuple[float, float, float, float]  # minLng, minLat, maxLng, maxLat

SortField = Literal[
    "relevancia", "nome", "nota", "avaliacoes", "endereco", "cidade",
    "distancia", "contato_score",
]


@dataclass
class Filters:
    q: list[str] = field(default_factory=list)          # tokens (AND)
    categorias: list[str] = field(default_factory=list)  # normalizados (OU, substring)
    municipios: list[str] = field(default_factory=list)  # normalizados (OU, igual)
    cidades: list[str] = field(default_factory=list)     # normalizados (OU, igual)
    estados: list[str] = field(default_factory=list)     # normalizados (OU, igual)
    bairros: list[str] = field(default_factory=list)     # normalizados (OU, substring)
    has_site: Optional[bool] = None
    has_telefone: Optional[bool] = None
    has_whatsapp: Optional[bool] = None
    has_coordenadas: Optional[bool] = None
    has_email: Optional[bool] = None
    has_social: Optional[bool] = None
    site_status: Optional[str] = None                     # ativo|parado|erro
    contato_score_min: Optional[int] = None
    nota_min: Optional[float] = None
    nota_max: Optional[float] = None
    av_min: Optional[int] = None
    av_max: Optional[int] = None
    bbox: Optional[BboxTuple] = None

    def vazio(self) -> bool:
        return (
            not self.q and not self.categorias and not self.municipios
            and not self.cidades and not self.estados and not self.bairros
            and self.has_site is None and self.has_telefone is None
            and self.has_whatsapp is None and self.has_coordenadas is None
            and self.has_email is None and self.has_social is None
            and self.site_status is None and self.contato_score_min is None
            and self.nota_min is None and self.nota_max is None
            and self.av_min is None and self.av_max is None
            and self.bbox is None
        )


# --------------------------------------------------------------------------- #
# Predicados
# --------------------------------------------------------------------------- #

def _match_texto(rec: dict, tokens: list[str]) -> bool:
    if not tokens:
        return True
    stack = rec.get("haystack") or ""
    return all(token in stack for token in tokens)


def _match_categorias(rec: dict, filtros: list[str]) -> bool:
    if not filtros:
        return True
    candidatos = [norm(rec.get("categoria") or "")]
    candidatos += [norm(c) for c in (rec.get("categorias") or [])]
    candidatos = [c for c in candidatos if c]
    if not candidatos:
        return False
    return any(any(f in c or c in f for c in candidatos) for f in filtros)


def _match_igual(rec: dict, campos: tuple[str, ...], filtros: list[str]) -> bool:
    if not filtros:
        return True
    valores = {norm(rec.get(campo) or "") for campo in campos}
    valores.discard("")
    if not valores:
        return False
    return bool(valores & {f for f in filtros})


def _match_substring(rec: dict, campo: str, filtros: list[str]) -> bool:
    if not filtros:
        return True
    valor = norm(rec.get(campo) or "")
    if not valor:
        return False
    return any(f in valor for f in filtros)


def _match_presenca(rec: dict, campo: str, exigir: Optional[bool]) -> bool:
    if exigir is None:
        return True
    tem = bool(rec.get(campo))
    return tem if exigir else not tem


def _match_site_status(rec: dict, valor: Optional[str]) -> bool:
    """ativo = 200-399; parado = >=400; erro = sem status e com erro_contato."""
    if valor not in ("ativo", "parado", "erro"):
        return True
    status = rec.get("site_status")
    if valor == "ativo":
        return status is not None and 200 <= status <= 399
    if valor == "parado":
        return status is not None and status >= 400
    return status is None and bool(rec.get("erro_contato"))


def aplicar_filtros(records: Iterable[dict], filtros: Filters) -> list[dict]:
    out: list[dict] = []
    for rec in records:
        if not _match_texto(rec, filtros.q):
            continue
        if filtros.estados and not _match_igual(rec, ("uf",), filtros.estados):
            continue
        if not _match_categorias(rec, filtros.categorias):
            continue
        if not _match_igual(rec, ("cidade_principal", "cidade"), filtros.municipios):
            continue
        if not _match_igual(rec, ("cidade",), filtros.cidades):
            continue
        if not _match_substring(rec, "bairro", filtros.bairros):
            continue
        if not _match_presenca(rec, "site", filtros.has_site):
            continue
        if not _match_presenca(rec, "telefone", filtros.has_telefone):
            continue
        if not _match_presenca(rec, "whatsapp", filtros.has_whatsapp):
            continue
        if not _match_presenca(rec, "has_coordenadas", filtros.has_coordenadas):
            continue
        if filtros.has_email is not None and tem_email(rec) != filtros.has_email:
            continue
        if filtros.has_social is not None and tem_social(rec) != filtros.has_social:
            continue
        if not _match_site_status(rec, filtros.site_status):
            continue
        if filtros.contato_score_min is not None:
            score = rec.get("contato_score")
            if score is None or score < filtros.contato_score_min:
                continue
        nota = rec.get("nota")
        if filtros.nota_min is not None or filtros.nota_max is not None:
            if nota is None:  # restritivo: quem não tem nota sai
                continue
            if filtros.nota_min is not None and nota < filtros.nota_min:
                continue
            if filtros.nota_max is not None and nota > filtros.nota_max:
                continue
        av = rec.get("avaliacoes")
        if filtros.av_min is not None or filtros.av_max is not None:
            if av is None:
                continue
            if filtros.av_min is not None and av < filtros.av_min:
                continue
            if filtros.av_max is not None and av > filtros.av_max:
                continue
        if filtros.bbox is not None:
            if not rec.get("has_coordenadas"):
                continue
            min_lng, min_lat, max_lng, max_lat = filtros.bbox
            # normalização de cantos invertidos
            lo_lng, hi_lng = min(min_lng, max_lng), max(min_lng, max_lng)
            lo_lat, hi_lat = min(min_lat, max_lat), max(min_lat, max_lat)
            if not (lo_lng <= rec["lng"] <= hi_lng and lo_lat <= rec["lat"] <= hi_lat):
                continue
        out.append(rec)
    return out


# --------------------------------------------------------------------------- #
# Ordenação (nulls sempre no fim)
# --------------------------------------------------------------------------- #

def _ordenar(records: list[dict], campo: SortField, direcao: str, q: list[str]) -> list[dict]:
    """Ordenação com nulls sempre no fim, em asc e desc."""
    desc = direcao == "desc"

    def por_valor(campo_src: str, numeric: bool = False) -> tuple[list[dict], list[dict]]:
        """Ordenados por valor presente (asc/desc) + nulls mantidos no fim."""
        com_valor: list[dict] = []
        sem_valor: list[dict] = []
        for r in records:
            v = r.get(campo_src)
            if v in (None, ""):
                sem_valor.append(r)
            else:
                com_valor.append(r)
        if numeric:
            ordenados = sorted(com_valor, key=lambda r: r.get(campo_src), reverse=desc)
        else:
            ordenados = sorted(com_valor, key=lambda r: norm(r.get(campo_src) or ""), reverse=desc)
        return ordenados, sem_valor

    if campo == "relevancia":
        if not q:
            return _ordenar(records, "nota", "desc", [])

        def rel(r):
            nome = norm(r.get("nome") or "")
            return (
                0 if any(nome.startswith(t) for t in q) else 1,
                -(r.get("avaliacoes") or 0),
                -(r.get("nota") or 0.0),
                nome,
            )

        return sorted(records, key=rel)

    if campo == "nota":
        com, sem = por_valor("nota", numeric=True)
        return com + sem
    if campo == "avaliacoes":
        com, sem = por_valor("avaliacoes", numeric=True)
        return com + sem
    if campo == "contato_score":
        com, sem = por_valor("contato_score", numeric=True)
        return com + sem
    if campo == "nome":
        com, sem = por_valor("nome")
        return com + sem
    if campo == "endereco":
        com, sem = por_valor("endereco")
        return com + sem
    if campo == "cidade":
        def chave(r):
            return norm(r.get("cidade_principal") or r.get("cidade") or "")
        com = [r for r in records if r.get("cidade_principal") or r.get("cidade")]
        sem = [r for r in records if not (r.get("cidade_principal") or r.get("cidade"))]
        return sorted(com, key=chave, reverse=desc) + sem
    if campo == "distancia":
        com = [r for r in records if r.get("dist_centro_km") is not None]
        sem = [r for r in records if r.get("dist_centro_km") is None]
        return sorted(com, key=lambda r: r.get("dist_centro_km"), reverse=desc) + sem
    return _ordenar(records, "nota", "desc", [])


# --------------------------------------------------------------------------- #
# Facetas (universo do dataset, sem filtros)
# --------------------------------------------------------------------------- #

def calcular_facetas(records: list[dict], top_n: int = 200) -> dict[str, Any]:
    categorias: Counter[str] = Counter()
    municipios: Counter[str] = Counter()
    estados: Counter[str] = Counter()
    bairros: Counter[str] = Counter()
    cidades_busca: Counter[str] = Counter()
    nota_min = nota_max = None
    av_min = av_max = None
    com = {
        "nota": 0, "avaliacoes": 0, "site": 0, "telefone": 0,
        "whatsapp": 0, "coordenadas": 0, "email": 0, "social": 0,
        "instagram": 0, "sites_mortos": 0,
    }

    def conta(counter: Counter, valor: str | None) -> None:
        if valor:
            counter[valor] += 1

    for rec in records:
        nota = rec.get("nota")
        av = rec.get("avaliacoes")
        conta(categorias, rec.get("categoria"))
        conta(municipios, rec.get("cidade_principal") or rec.get("cidade"))
        conta(estados, rec.get("uf"))
        conta(bairros, rec.get("bairro"))
        conta(cidades_busca, rec.get("cidade"))
        if nota is not None:
            com["nota"] += 1
            nota_min = nota if nota_min is None else min(nota_min, nota)
            nota_max = nota if nota_max is None else max(nota_max, nota)
        if av is not None:
            com["avaliacoes"] += 1
            av_min = av if av_min is None else min(av_min, av)
            av_max = av if av_max is None else max(av_max, av)
        if rec.get("has_site"):
            com["site"] += 1
        if rec.get("has_telefone"):
            com["telefone"] += 1
        if rec.get("whatsapp"):
            com["whatsapp"] += 1
        if rec.get("has_coordenadas"):
            com["coordenadas"] += 1
        if tem_email(rec):
            com["email"] += 1
        if tem_social(rec):
            com["social"] += 1
        if rec.get("instagram"):
            com["instagram"] += 1
        if site_morto(rec):
            com["sites_mortos"] += 1

    total = len(records)
    return {
        "total": total,
        "categorias": _top(categorias, top_n),
        "municipios": _top(municipios, top_n),
        "estados": _top(estados, top_n),
        "bairros": _top(bairros, top_n),
        "cidades_busca": _top(cidades_busca, top_n),
        "nota": {"min": nota_min, "max": nota_max, "com": com["nota"]},
        "avaliacoes": {"min": av_min, "max": av_max, "com": com["avaliacoes"]},
        "com_site": com["site"], "sem_site": total - com["site"],
        "com_telefone": com["telefone"], "sem_telefone": total - com["telefone"],
        "com_whatsapp": com["whatsapp"],
        "com_email": com["email"], "sem_email": total - com["email"],
        "com_social": com["social"], "com_instagram": com["instagram"],
        "sites_mortos": com["sites_mortos"],
        "com_coordenadas": com["coordenadas"], "sem_coordenadas": total - com["coordenadas"],
    }


def _top(counter: Counter, top_n: int) -> list[dict]:
    if not counter:
        return []
    items = counter.most_common(top_n)
    return [{"valor": v, "n": n} for v, n in items]


# --------------------------------------------------------------------------- #
# Busca de municipios (autocomplete — fonte municipios_geo.json)
# --------------------------------------------------------------------------- #

class MunicipioIndex:
    """Índice de localidades IBGE para "ir para" um lugar no mapa."""

    def __init__(self, entries: list[dict]):
        self.by_norm: dict[str, dict] = {}
        self._contagens: dict[str, int] = {}
        vistos: set[int] = set()
        for e in entries:
            if e.get("lat") is None or e.get("lng") is None:
                continue
            item = {
                "id": int(e["id"]),
                "nome": e.get("nome"),
                "uf": e.get("uf"),
                "lat": float(e["lat"]),
                "lng": float(e["lng"]),
                "raio_km": e.get("raio_km"),
            }
            self.by_norm[norm(f"{item['nome']} {item['uf']}")] = item
            if item["id"] not in vistos:
                vistos.add(item["id"])
                uf = str(item["uf"] or "").strip().upper()
                if uf:
                    self._contagens[uf] = self._contagens.get(uf, 0) + 1
        self._normalized = sorted(self.by_norm.values(),
                                  key=lambda x: norm(f"{x['nome']} {x['uf']}"))

    def contagens_por_uf(self) -> dict[str, int]:
        """Municípios por UF (uma vez por id), para ``/api/estados``."""
        return dict(self._contagens)

    def buscar(self, q: str, uf: str | None = None, limit: int = 10) -> list[dict]:
        chave = norm(q)
        if not chave:
            return []
        # ``uf`` aceita CSV (``SP,RJ``), sem diferenciar maiúsculas.
        ufs = {norm(parte) for parte in (uf or "").split(",") if parte.strip()}
        candidatos = [
            x for x in self._normalized
            if not ufs or norm(x["uf"]) in ufs
        ]
        exatos = [x for x in candidatos if norm(x["nome"]) == chave]
        if exatos:
            return exatos[:limit]
        prefixo = [x for x in candidatos if norm(x["nome"]).startswith(chave)]
        contém = [x for x in candidatos if chave in norm(x["nome"])]
        vistos: set[int] = set()
        out: list[dict] = []
        for item in (*prefixo, *contém):
            if item["id"] in vistos:
                continue
            vistos.add(item["id"])
            out.append(item)
            if len(out) >= limit:
                break
        return out
