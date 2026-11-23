#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""API de consulta e coleta sobre os datasets do VEX Maps Extractor.

Somente leitura sobre `out/` (o scraper continua sendo o dono dos dados).
Sobe com:

    .venv/Scripts/python.exe -m uvicorn server.app:app --port 8000
    (em dev: --reload)

Em produção serve também o build da SPA quando `web/dist` existir, num único
processo, sem CORS. Documentação automática: /docs (OpenAPI).
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import datasource as ds
from . import query
from .jobs import (
    AGUARDANDO,
    CANCELADA,
    CONCLUIDA,
    EXECUTANDO,
    FALHOU,
    FINALIZANDO,
    JobManager,
)
from .schemas import (
    Bbox,
    Dataset,
    DatasetDetalhe,
    Facets,
    Health,
    Job,
    JobCancel,
    JobCreate,
    JobList,
    JobLogs,
    MarksResponse,
    MunicipiosResponse,
    EstadosResponse,
    Ponto,
    Place,
    PlaceDetail,
    PlacesResponse,
)

APP_DIR = Path(__file__).resolve().parent
BASE_DIR = APP_DIR.parent
WEB_DIST = BASE_DIR / "web" / "dist"
DEFAULT_OUT = BASE_DIR / "out"
OUT_DIR = Path(os.environ.get("MAPS_OUT_DIR", DEFAULT_OUT))
MUNICIPIOS_GEO = BASE_DIR / "municipios_geo.json"
CATALOGO_SEGMENTOS = BASE_DIR / "lista.json"

ORDENS_VALIDAS = {"relevancia", "nome", "nota", "avaliacoes", "endereco", "cidade", "distancia"}
PRESENCA = {"sim": True, "nao": False}
PAGE_SIZE_MAX = 200
MARKS_CAP_PADRAO = 60000

app = FastAPI(
    title="VEX Maps Extractor - API",
    version="1.0",
    description="Consulta de datasets e gerenciamento de coletas sobre out/ (docs/DATA_CONTRACT.md).",
)


@app.middleware("http")
async def no_store(request: Request, call_next):
    resposta = await call_next(request)
    resposta.headers["Cache-Control"] = "no-store"
    return resposta


app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@lru_cache(maxsize=1)
def _repo() -> ds.DatasetRepository:
    out = Path(os.environ.get("MAPS_OUT_DIR", DEFAULT_OUT))
    return ds.DatasetRepository(out)


@lru_cache(maxsize=1)
def _municipios() -> query.MunicipioIndex:
    if not MUNICIPIOS_GEO.exists():
        return query.MunicipioIndex([])
    with MUNICIPIOS_GEO.open("r", encoding="utf-8-sig") as fh:
        data = json.load(fh)
    return query.MunicipioIndex(list((data.get("municipios") or {}).values()))


# Gerenciador de jobs de coleta (instância única por processo do servidor).
_jobs = JobManager()


def _job_ou_404(job_id: str) -> Job:
    job = _jobs.obter(job_id)
    if job is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "not_found", "msg": f"job não encontrado: {job_id}"},
        )
    return job


def _dataset_ou_404(dataset_id: str) -> ds.DatasetCache:
    try:
        return _repo().registros_de(dataset_id)
    except KeyError:
        raise HTTPException(
            status_code=404,
            detail={"code": "dataset_not_found", "msg": f"dataset não encontrado: {dataset_id}"},
        )


def _filtros_do_request(
    q: str,
    categoria: list[str],
    municipio: list[str],
    cidade: list[str],
    estado: str,
    bairro: list[str],
    has_site: Optional[str],
    has_telefone: Optional[str],
    has_whatsapp: Optional[str],
    has_coordenadas: Optional[str],
    nota_min: Optional[float],
    nota_max: Optional[float],
    av_min: Optional[int],
    av_max: Optional[int],
    bbox: Optional[str],
) -> query.Filters:
    if has_site not in (None, "sim", "nao") or has_telefone not in (None, "sim", "nao"):
        raise HTTPException(422, detail={"code": "param_invalid", "msg": "has_site/has_telefone: sim|nao"})
    if has_whatsapp not in (None, "sim", "nao"):
        raise HTTPException(422, detail={"code": "param_invalid", "msg": "has_whatsapp: sim|nao"})
    if has_coordenadas not in (None, "sim", "nao"):
        raise HTTPException(422, detail={"code": "param_invalid", "msg": "has_coordenadas: sim|nao"})

    filtro = query.Filters(q=ds.tokens_de(q), estado=ds.norm(estado))
    filtro.categorias = [ds.norm(c) for c in categoria if ds.norm(c)]
    filtro.municipios = [ds.norm(m) for m in municipio if ds.norm(m)]
    filtro.cidades = [ds.norm(c) for c in cidade if ds.norm(c)]
    filtro.bairros = [ds.norm(b) for b in bairro if ds.norm(b)]
    if has_site: filtro.has_site = PRESENCA[has_site]
    if has_telefone: filtro.has_telefone = PRESENCA[has_telefone]
    if has_whatsapp: filtro.has_whatsapp = PRESENCA[has_whatsapp]
    if has_coordenadas: filtro.has_coordenadas = PRESENCA[has_coordenadas]
    filtro.nota_min = nota_min
    filtro.nota_max = nota_max
    filtro.av_min = av_min
    filtro.av_max = av_max
    if bbox:
        partes = [p.strip() for p in bbox.split(",")]
        if len(partes) != 4:
            raise HTTPException(422, detail={"code": "param_invalid", "msg": "bbox: minLng,minLat,maxLng,maxLat"})
        try:
            filtro.bbox = (float(partes[0]), float(partes[1]), float(partes[2]), float(partes[3]))
        except ValueError:
            raise HTTPException(422, detail={"code": "param_invalid", "msg": "bbox não numérico"})
    return filtro


# --------------------------------------------------------------------------- #
# Endpoints
# --------------------------------------------------------------------------- #

@app.get("/api/health", response_model=Health)
def health() -> Health:
    return Health(datasets=len(_repo().listar()))


@app.get("/api/datasets", response_model=list[Dataset])
def datasets() -> list[Dataset]:
    repos = _repo()
    out: list[Dataset] = []
    for info in repos.listar():
        cache = repos.cache_de(info)  # recarrega só quando a fonte mudou
        out.append(Dataset(**repos.dataset_meta(info, cache)))
    return out


@app.get("/api/datasets/{dataset_id}", response_model=Dataset)
def dataset_detail(dataset_id: str) -> Dataset:
    cache = _dataset_ou_404(dataset_id)
    meta = _repo().dataset_meta(cache.info, cache)
    return Dataset(**meta)


@app.get("/api/datasets/{dataset_id}/facets", response_model=Facets)
def dataset_facets(dataset_id: str, top_n: int = Query(200, ge=1, le=1000)) -> Facets:
    cache = _dataset_ou_404(dataset_id)
    return Facets(**query.calcular_facetas(cache.records, top_n=top_n))


def _ordenar_ok(ordenar: str, dir: str) -> None:
    if ordenar not in ORDENS_VALIDAS:
        raise HTTPException(422, detail={"code": "param_invalid", "msg": f"ordenar ∈ {sorted(ORDENS_VALIDAS)}"})
    if dir not in ("asc", "desc"):
        raise HTTPException(422, detail={"code": "param_invalid", "msg": "dir: asc|desc"})


@app.get("/api/datasets/{dataset_id}/places", response_model=PlacesResponse)
def dataset_places(
    dataset_id: str,
    q: str = "",
    categoria: list[str] = Query(default=[]),
    municipio: list[str] = Query(default=[]),
    cidade: list[str] = Query(default=[]),
    estado: str = "",
    bairro: list[str] = Query(default=[]),
    has_site: Optional[str] = None,
    has_telefone: Optional[str] = None,
    has_whatsapp: Optional[str] = None,
    has_coordenadas: Optional[str] = None,
    nota_min: Optional[float] = Query(None, ge=0, le=5),
    nota_max: Optional[float] = Query(None, ge=0, le=5),
    av_min: Optional[int] = Query(None, ge=0),
    av_max: Optional[int] = Query(None, ge=0),
    bbox: Optional[str] = None,
    ordenar: str = "avaliacoes",
    dir: str = "desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=PAGE_SIZE_MAX),
) -> PlacesResponse:
    _ordenar_ok(ordenar, dir)
    cache = _dataset_ou_404(dataset_id)
    filtros = _filtros_do_request(
        q, categoria, municipio, cidade, estado, bairro,
        has_site, has_telefone, has_whatsapp, has_coordenadas,
        nota_min, nota_max, av_min, av_max, bbox,
    )
    selecionados = query.aplicar_filtros(cache.records, filtros)
    ordenados = query._ordenar(selecionados, ordenar, dir, filtros.q)
    total = len(ordenados)
    pages = (total + page_size - 1) // page_size if total else 0
    fatia = ordenados[(page - 1) * page_size : (page - 1) * page_size + page_size]
    itens = [Place.model_validate(_rec_api(r)) for r in fatia]
    return PlacesResponse(total=total, pages=pages, page=page, page_size=page_size, itens=itens)


@app.get("/api/datasets/{dataset_id}/marks", response_model=MarksResponse)
def dataset_marks(
    dataset_id: str,
    cap: int = Query(MARKS_CAP_PADRAO, ge=1, le=200000),
    q: str = "",
    categoria: list[str] = Query(default=[]),
    municipio: list[str] = Query(default=[]),
    cidade: list[str] = Query(default=[]),
    estado: str = "",
    bairro: list[str] = Query(default=[]),
    has_site: Optional[str] = None,
    has_telefone: Optional[str] = None,
    has_whatsapp: Optional[str] = None,
    has_coordenadas: Optional[str] = None,
    nota_min: Optional[float] = Query(None, ge=0, le=5),
    nota_max: Optional[float] = Query(None, ge=0, le=5),
    av_min: Optional[int] = Query(None, ge=0),
    av_max: Optional[int] = Query(None, ge=0),
    bbox: Optional[str] = None,
) -> MarksResponse:
    cache = _dataset_ou_404(dataset_id)
    filtros = _filtros_do_request(
        q, categoria, municipio, cidade, estado, bairro,
        has_site, has_telefone, has_whatsapp, has_coordenadas,
        nota_min, nota_max, av_min, av_max, bbox,
    )
    selecionados = query.aplicar_filtros(cache.records, filtros)
    # o mapa só mostra quem tem coordenadas; quem não tem segue na lista
    selecionados = [r for r in selecionados if r.get("has_coordenadas")]
    total = len(selecionados)
    pontos = [Ponto(place_id=r["place_id"], lat=r["lat"], lng=r["lng"]) for r in selecionados[:cap]]
    return MarksResponse(total=total, exibidos=len(pontos), cap=cap, pontos=pontos)


@app.get("/api/datasets/{dataset_id}/places/{place_id}", response_model=DatasetDetalhe)
def dataset_place(dataset_id: str, place_id: str) -> DatasetDetalhe:
    cache = _dataset_ou_404(dataset_id)
    rec = cache.por_id.get(place_id)
    if rec is None:
        raise HTTPException(404, detail={"code": "not_found", "msg": f"place_id {place_id} não está no dataset"})
    return DatasetDetalhe(dataset_id=dataset_id, place=PlaceDetail.model_validate(_rec_api(rec, for_detail=True)))


@app.get("/api/municipios", response_model=MunicipiosResponse)
def municipios(q: str = "", uf: Optional[str] = None, limit: int = Query(10, ge=1, le=10)) -> MunicipiosResponse:
    itens = _municipios().buscar(q, uf=uf, limit=limit)
    return MunicipiosResponse(total=len(itens), itens=itens)


@app.get("/api/estados", response_model=EstadosResponse)
def estados() -> EstadosResponse:
    """Catálogo de UFs válidas para início de coleta (mesmo catálogo do scraper)."""
    dados = json.loads((BASE_DIR / "estados.json").read_text(encoding="utf-8"))
    itens = [{"sigla": d["sigla"], "nome": d["nome"]} for d in dados if d.get("sigla")]
    itens.sort(key=lambda x: x["sigla"])
    return EstadosResponse(total=len(itens), itens=itens)


@app.get("/api/catalogo")
def catalogo() -> dict:
    """Catalogo de segmentos empresariais (lista.json)."""
    if not CATALOGO_SEGMENTOS.is_file():
        raise HTTPException(status_code=404, detail={"code": "not_found", "msg": "lista.json nao encontrado"})
    with CATALOGO_SEGMENTOS.open("r", encoding="utf-8") as fh:
        return json.load(fh)


# --------------------------------------------------------------------------- #
# Endpoints de gerenciamento de jobs de coleta
# --------------------------------------------------------------------------- #

@app.post("/api/jobs", response_model=Job, status_code=201)
def criar_job(body: JobCreate) -> Job:
    """Inicia uma nova coleta. Retorna o job criado (status aguardando)."""
    try:
        job = _jobs.criar(
            engine=body.engine,
            uf=body.uf,
            termo=body.termo,
            params=body.model_dump(exclude={"engine", "uf", "termo"}),
            cidade=body.cidade,
            scrolls=body.scrolls,
            detalhes=body.detalhes,
            sem_detalhes=body.sem_detalhes,
            cidades=body.cidades,
            limite=body.limite,
            workers=body.workers,
            concurrency=body.concurrency,
            rate=body.rate,
            max_minutos=body.max_minutos,
            extras=body.extras,
            refazer=body.refazer,
            consolidar=body.consolidar,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "param_invalid", "msg": str(exc)},
        )
    return Job.model_validate(job.to_dict())


@app.get("/api/jobs", response_model=JobList)
def listar_jobs() -> JobList:
    """Lista todos os jobs de coleta, do mais recente para o mais antigo."""
    jobs = _jobs.listar()
    executando = any(j.status == EXECUTANDO for j in jobs)
    return JobList(
        jobs=[Job.model_validate(j.to_dict()) for j in jobs],
        total=len(jobs),
        executando=executando,
    )


@app.get("/api/jobs/{job_id}", response_model=Job)
def obter_job(job_id: str) -> Job:
    """Consulta o status de um job."""
    return Job.model_validate(_job_ou_404(job_id).to_dict())


@app.get("/api/jobs/{job_id}/logs", response_model=JobLogs)
def logs_job(job_id: str, offset: int = Query(0, ge=0), limit: int = Query(5000, ge=1, le=50000)) -> JobLogs:
    """Retorna os logs capturados de um job."""
    _job_ou_404(job_id)  # valida existência
    texto = _jobs.logs(job_id, offset=offset, limit=limit)
    if texto is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "not_found", "msg": f"logs não encontrados para o job {job_id}"},
        )
    linhas = texto.splitlines() if texto else []
    return JobLogs(
        job_id=job_id,
        logs=texto,
        total_lines=len(linhas),
        offset=offset,
        limit=limit,
    )


@app.post("/api/jobs/{job_id}/cancel", response_model=JobCancel)
def cancelar_job(job_id: str) -> JobCancel:
    """Solicita cancelamento de um job (se ainda não terminou)."""
    _job_ou_404(job_id)
    ok = _jobs.cancelar(job_id)
    job = _jobs.obter(job_id)
    return JobCancel(
        ok=ok,
        job_id=job_id,
        status=job.status if job else "",
    )


def _rec_api(rec: dict, for_detail: bool = False) -> dict:
    """Converte o registro interno no formato do contrato (camelCase)."""
    base = {
        "place_id": rec.get("place_id"),
        "place_id_url": rec.get("place_id_url"),
        "nome": rec.get("nome"),
        "categoria": rec.get("categoria"),
        "categorias": list(rec.get("categorias") or []),
        "nota": rec.get("nota"),
        "avaliacoes": rec.get("avaliacoes"),
        "endereco": rec.get("endereco"),
        "bairro": rec.get("bairro"),
        "cep": rec.get("cep"),
        "cidade": rec.get("cidade"),
        "cidade_principal": rec.get("cidade_principal"),
        "cidade_endereco": rec.get("cidade_endereco"),
        "uf": rec.get("uf"),
        "uf_endereco": rec.get("uf_endereco"),
        "telefone": rec.get("telefone"),
        "whatsapp": rec.get("whatsapp"),
        "whatsapp_url": rec.get("whatsapp_url"),
        "site": rec.get("site"),
        "foto": rec.get("foto"),
        "lat": rec.get("lat"),
        "lng": rec.get("lng"),
        "url_maps": rec.get("url_maps"),
        "url_detalhe": rec.get("url_detalhe"),
        "dist_centro_km": rec.get("dist_centro_km"),
        "has_coordenadas": bool(rec.get("has_coordenadas")),
        "has_site": bool(rec.get("has_site")),
        "has_telefone": bool(rec.get("has_telefone")),
        "origem": rec.get("origem") or {},
    }
    if for_detail:
        base.update({
            "detalhe": rec.get("detalhe"),
            "cidades_origem": list(rec.get("cidades_origem") or []),
            "paginas_run": rec.get("paginas_run"),
            "parada_run": rec.get("parada_run"),
            "saturado_run": rec.get("saturado_run"),
        })
    return base


# --------------------------------------------------------------------------- #
# SPA (web/dist) e fallback de raiz
# --------------------------------------------------------------------------- #

if WEB_DIST.is_dir():
    assets = WEB_DIST / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

    @app.get("/{caminho:path}", include_in_schema=False)
    def spa(caminho: str):
        # rotas /api caem antes (ordem do FastAPI); aqui só sobra a SPA
        arquivo = WEB_DIST / caminho
        if caminho and arquivo.is_file() and arquivo.resolve().is_relative_to(WEB_DIST.resolve()):
            return FileResponse(arquivo)
        return FileResponse(WEB_DIST / "index.html")
else:

    @app.get("/", include_in_schema=False)
    def raiz():
        return JSONResponse({
            "ok": True,
            "msg": "API de consulta. Build o frontend em web/ e gere web/dist para a UI.",
            "docs": "/docs",
        })
