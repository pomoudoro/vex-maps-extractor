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

import csv
import io
import json
import math
import os
import re
import threading
import zipfile
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator, Literal, Optional
from xml.sax.saxutils import escape

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from . import datasource as ds
from . import query
from .enrich_jobs import EnrichJob, EnrichJobManager, JobAtivoError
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
    _camel,
    Bbox,
    Dataset,
    DatasetDetalhe,
    DiffLado,
    DiffResponse,
    DiffResumo,
    Facets,
    Health,
    Job,
    JobCancel,
    JobCreate,
    JobList,
    JobLogs,
    MarksResponse,
    MergeCreate,
    MergeResponse,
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

ORDENS_VALIDAS = {"relevancia", "nome", "nota", "avaliacoes", "endereco", "cidade", "distancia", "contato_score"}
MERGE_SAIDA_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
MERGE_RESERVADOS = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
_merge_locks: dict[str, threading.Lock] = {}
_merge_locks_guard = threading.Lock()
PRESENCA = {"sim": True, "nao": False}
PAGE_SIZE_MAX = 200
MARKS_CAP_PADRAO = 60000
FORMATOS_EXPORT = {"csv", "jsonl", "geojson", "xlsx"}
COLUNAS_EXPORT_PADRAO = (
    "nome", "categoria", "telefone", "whatsapp", "site", "endereco", "bairro",
    "cidade", "uf", "nota", "avaliacoes", "email_principal", "instagram",
    "facebook", "linkedin", "site_status", "contato_score", "place_id", "lat",
    "lng", "url_maps",
)

@asynccontextmanager
async def _lifespan(_: FastAPI):
    """Encerra os jobs de enriquecimento quando o servidor desligar."""
    yield
    if _enrich_manager is not None:
        _enrich_manager.parar()


app = FastAPI(
    title="VEX Maps Extractor - API",
    version="1.0",
    description="Consulta de datasets e gerenciamento de coletas sobre out/ (docs/DATA_CONTRACT.md).",
    lifespan=_lifespan,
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


# Gerenciador de jobs de coleta, resolvido sob demanda (não toca em out/ no import).
@lru_cache(maxsize=1)
def _jobs_manager() -> JobManager:
    out = Path(os.environ.get("MAPS_OUT_DIR", DEFAULT_OUT))
    jobs_dir = out / "_jobs"
    return JobManager(
        jobs_dir=jobs_dir,
        jobs_file=jobs_dir / "jobs.json",
        out_root=out,
        on_concluido=_auto_enriquecer,
    )


def _auto_enriquecer(job: Any) -> None:
    """Enriquece o dataset recém-coletado ao concluir o job (best effort)."""
    if not job.out_dir:
        return
    dataset_dir = Path(job.out_dir)
    if not dataset_dir.exists():
        return
    try:
        _enrich().iniciar(
            dataset_id=dataset_dir.name,
            dataset_dir=dataset_dir,
            escopo="todos",
            workers=8,
        )
    except (JobAtivoError, ValueError):
        # Já existe enriquecimento ativo ou o dataset não é elegível: a coleta
        # permanece concluída, sem transformar isso em falha do job.
        pass


def _job_ou_404(job_id: str) -> Job:
    job = _jobs_manager().obter(job_id)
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
    except ds.DatasetInvalido as exc:
        # corrompido nunca vira 200 vazio/500; mesmo padrão de /api/diff
        raise HTTPException(
            status_code=422,
            detail={"code": "dataset_invalido", "msg": str(exc)},
        )


def _chave_lock(saida: str) -> str:
    """Chave do lock: no Windows ``A``, ``a`` e ``A.`` são o mesmo destino."""
    return os.path.normcase(saida.rstrip(" ."))


@contextmanager
def _lock_do_merge(saida: str) -> Iterator[threading.Lock]:
    """Serializa merges para o mesmo destino e poda o dict ao liberar."""
    chave = _chave_lock(saida)
    with _merge_locks_guard:
        lock = _merge_locks.setdefault(chave, threading.Lock())
    try:
        with lock:
            yield lock
    finally:
        with _merge_locks_guard:
            # corrida benigna: outro request pode já ter a referência do lock
            if _merge_locks.get(chave) is lock and not lock.locked():
                _merge_locks.pop(chave, None)


def _saida_reservada(saida: str) -> bool:
    """`CON.txt` etc. continuam reservados no Windows (case-insensitive)."""
    return saida.split(".", 1)[0].upper() in MERGE_RESERVADOS


def _filtros_do_request(
    q: str,
    categoria: list[str],
    municipio: list[str],
    cidade: list[str],
    estado: list[str],
    bairro: list[str],
    has_site: Optional[str],
    has_telefone: Optional[str],
    has_whatsapp: Optional[str],
    has_coordenadas: Optional[str],
    has_email: Optional[str],
    has_social: Optional[str],
    site_status: Optional[str],
    contato_score_min: Optional[int],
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
    if has_email not in (None, "sim", "nao") or has_social not in (None, "sim", "nao"):
        raise HTTPException(422, detail={"code": "param_invalid", "msg": "has_email/has_social: sim|nao"})
    if site_status not in (None, "ativo", "parado", "erro"):
        raise HTTPException(422, detail={"code": "param_invalid", "msg": "site_status: ativo|parado|erro"})

    filtro = query.Filters(
        q=ds.tokens_de(q),
        estados=[ds.norm(e) for e in estado if e and e.strip()],
    )
    filtro.categorias = [ds.norm(c) for c in categoria if ds.norm(c)]
    filtro.municipios = [ds.norm(m) for m in municipio if ds.norm(m)]
    filtro.cidades = [ds.norm(c) for c in cidade if ds.norm(c)]
    filtro.bairros = [ds.norm(b) for b in bairro if ds.norm(b)]
    if has_site: filtro.has_site = PRESENCA[has_site]
    if has_telefone: filtro.has_telefone = PRESENCA[has_telefone]
    if has_whatsapp: filtro.has_whatsapp = PRESENCA[has_whatsapp]
    if has_coordenadas: filtro.has_coordenadas = PRESENCA[has_coordenadas]
    if has_email: filtro.has_email = PRESENCA[has_email]
    if has_social: filtro.has_social = PRESENCA[has_social]
    filtro.site_status = site_status
    filtro.contato_score_min = contato_score_min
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


def filtros_da_query(
    q: str = "",
    categoria: list[str] = Query(default=[]),
    municipio: list[str] = Query(default=[]),
    cidade: list[str] = Query(default=[]),
    estado: list[str] = Query(default=[]),
    bairro: list[str] = Query(default=[]),
    has_site: Optional[str] = None,
    has_telefone: Optional[str] = None,
    has_whatsapp: Optional[str] = None,
    has_coordenadas: Optional[str] = None,
    has_email: Optional[str] = None,
    has_social: Optional[str] = None,
    site_status: Optional[str] = None,
    contato_score_min: Optional[int] = Query(None, ge=0, le=100),
    nota_min: Optional[float] = Query(None, ge=0, le=5),
    nota_max: Optional[float] = Query(None, ge=0, le=5),
    av_min: Optional[int] = Query(None, ge=0),
    av_max: Optional[int] = Query(None, ge=0),
    bbox: Optional[str] = None,
) -> query.Filters:
    """Dependency única dos filtros de /places, /marks e /export."""
    return _filtros_do_request(
        q, categoria, municipio, cidade, estado, bairro,
        has_site, has_telefone, has_whatsapp, has_coordenadas,
        has_email, has_social, site_status, contato_score_min,
        nota_min, nota_max, av_min, av_max, bbox,
    )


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
        try:
            cache = repos.cache_de(info)  # recarrega só quando a fonte mudou
        except ds.DatasetInvalido:
            # dado corrompido não pode derrubar a listagem inteira: o dataset
            # continua visível com contagens zeradas; o detalhe responde 422.
            cache = ds.DatasetCache(
                info=info, mtime_key=info.mtime_key(), records=[],
            )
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
    filtros: query.Filters = Depends(filtros_da_query),
    ordenar: str = "avaliacoes",
    dir: str = "desc",
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=PAGE_SIZE_MAX),
) -> PlacesResponse:
    _ordenar_ok(ordenar, dir)
    cache = _dataset_ou_404(dataset_id)
    selecionados = query.aplicar_filtros(cache.records, filtros)
    ordenados = query._ordenar(selecionados, ordenar, dir, filtros.q)
    total = len(ordenados)
    pages = (total + page_size - 1) // page_size if total else 0
    fatia = ordenados[(page - 1) * page_size : (page - 1) * page_size + page_size]
    itens = [Place.model_validate(_rec_api(r)) for r in fatia]
    return PlacesResponse(total=total, pages=pages, page=page, page_size=page_size, itens=itens)


def _colunas_export(colunas: Optional[str]) -> list[str]:
    if not colunas:
        return list(COLUNAS_EXPORT_PADRAO)
    itens = [c.strip() for c in colunas.split(",") if c.strip()]
    return itens or list(COLUNAS_EXPORT_PADRAO)


def _celula_csv(valor: Any) -> str:
    """Valor -> célula; strings que iniciam fórmula ganham apóstrofo."""
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "true" if valor else "false"
    if isinstance(valor, dict):
        return json.dumps(valor, ensure_ascii=False, separators=(",", ":"))
    if isinstance(valor, (list, tuple)):
        texto = "|".join(str(v) for v in valor)
    elif isinstance(valor, str):
        texto = valor
    else:
        return str(valor)
    if texto[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + texto
    return texto


def _csv_linhas(registros: list[dict], colunas: list[str]):
    """Gerador CSV: BOM + header, depois lotes (csv usa CRLF por padrão)."""
    buffer = io.StringIO()
    escritor = csv.writer(buffer)
    escritor.writerow([_celula_csv(coluna) for coluna in colunas])
    yield "\ufeff" + buffer.getvalue()
    buffer.seek(0)
    buffer.truncate(0)
    for rec in registros:
        publico = _rec_api(rec)
        escritor.writerow([_celula_csv(publico.get(c)) for c in colunas])
        if buffer.tell() >= 64 * 1024:
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate(0)
    if buffer.tell():
        yield buffer.getvalue()


def _jsonl_linhas(registros: list[dict]):
    """Gerador JSONL: objeto público (camelCase) por linha."""
    for rec in registros:
        publico = Place.model_validate(_rec_api(rec)).model_dump(by_alias=True)
        yield json.dumps(publico, ensure_ascii=False) + "\n"


def _geojson_feature(rec: dict) -> Optional[dict]:
    if rec.get("lat") is None or rec.get("lng") is None:
        return None  # sem coordenada não vira ponto (nunca 0,0)
    props = Place.model_validate(_rec_api(rec)).model_dump(by_alias=True)
    props.pop("lat", None)
    props.pop("lng", None)
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [rec["lng"], rec["lat"]]},
        "properties": props,
    }


def _col_letra(indice: int) -> str:
    """Índice 0-based -> letra de coluna do Excel (A, B, ..., Z, AA...)."""
    letras = ""
    indice += 1
    while indice:
        indice, resto = divmod(indice - 1, 26)
        letras = chr(65 + resto) + letras
    return letras


_XML_CONTROLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _xml_texto(valor: Any) -> tuple[str, str]:
    """Valor -> (atributo ``t``, conteúdo interno) de uma célula XLSX.

    ``float`` não finito não é numérico válido para o Excel (``nan``/``inf``
    pedem reparo), então cai como texto (``inlineStr``).
    """
    if valor is None:
        return "", ""
    if isinstance(valor, bool):
        return "inlineStr", (
            f'<is><t xml:space="preserve">{"true" if valor else "false"}</t></is>'
        )
    if isinstance(valor, int):
        return "", f"<v>{valor}</v>"
    if isinstance(valor, float) and math.isfinite(valor):
        return "", f"<v>{valor}</v>"
    if isinstance(valor, dict):
        texto = json.dumps(valor, ensure_ascii=False, separators=(",", ":"))
    elif isinstance(valor, (list, tuple)):
        texto = "|".join(str(v) for v in valor)
    else:
        texto = str(valor)
    texto = _XML_CONTROLE.sub("", texto)[:32767]
    return "inlineStr", f'<is><t xml:space="preserve">{escape(texto)}</t></is>'


def _xlsx_celula(referencia: str, valor: Any) -> str:
    tipo, interno = _xml_texto(valor)
    if not interno:
        return f'<c r="{referencia}"/>'
    atributo = f' t="{tipo}"' if tipo else ""
    return f'<c r="{referencia}"{atributo}>{interno}</c>'


def _xlsx_bytes(registros: list[dict], colunas: list[str]) -> bytes:
    """XLSX mínimo (uma aba ``Lugares``) montado com zipfile, sem openpyxl."""
    linhas = [
        '<row r="1">'
        + "".join(_xlsx_celula(f"{_col_letra(i)}1", c) for i, c in enumerate(colunas))
        + "</row>"
    ]
    for numero, rec in enumerate(registros, start=2):
        publico = _rec_api(rec)
        celulas = "".join(
            _xlsx_celula(f"{_col_letra(i)}{numero}", publico.get(c))
            for i, c in enumerate(colunas)
        )
        linhas.append(f'<row r="{numero}">{celulas}</row>')
    sheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(linhas)}</sheetData></worksheet>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType='
        '"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType='
        '"application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type='
        '"http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Lugares" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type='
        '"http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("xl/workbook.xml", workbook)
        z.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return buf.getvalue()


@app.get("/api/datasets/{dataset_id}/export")
def dataset_export(
    dataset_id: str,
    formato: str = "csv",
    colunas: Optional[str] = None,
    ordenar: str = "avaliacoes",
    dir: str = "desc",
    direcao: Optional[str] = None,
    filtros: query.Filters = Depends(filtros_da_query),
):
    """Exporta todo o conjunto filtrado (mesmos filtros de /places).

    Ignora page/page_size; CSV/JSONL/XLSX têm exatamente o `total` de /places
    com os mesmos parâmetros. GeoJSON omite registros sem coordenadas.
    """
    if formato not in FORMATOS_EXPORT:
        raise HTTPException(
            400, detail={"code": "param_invalid", "msg": f"formato ∈ {sorted(FORMATOS_EXPORT)}"}
        )
    direcao = direcao or dir
    _ordenar_ok(ordenar, direcao)
    cache = _dataset_ou_404(dataset_id)
    selecionados = query.aplicar_filtros(cache.records, filtros)
    registros = query._ordenar(selecionados, ordenar, direcao, filtros.q)
    nome_base = f"vex-{dataset_id}-{datetime.now():%Y%m%d}"

    if formato == "csv":
        # lista em memória (o dataset já está cacheado); a resposta é stream
        return StreamingResponse(
            _csv_linhas(registros, _colunas_export(colunas)),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{nome_base}.csv"'},
        )
    if formato == "jsonl":
        return StreamingResponse(
            _jsonl_linhas(registros),
            media_type="application/x-ndjson",
            headers={"Content-Disposition": f'attachment; filename="{nome_base}.jsonl"'},
        )
    if formato == "xlsx":
        return Response(
            content=_xlsx_bytes(registros, _colunas_export(colunas)),
            media_type=(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
            headers={"Content-Disposition": f'attachment; filename="{nome_base}.xlsx"'},
        )
    features = [f for f in (_geojson_feature(r) for r in registros) if f is not None]
    return Response(
        content=json.dumps({"type": "FeatureCollection", "features": features}, ensure_ascii=False),
        media_type="application/geo+json",
        headers={"Content-Disposition": f'attachment; filename="{nome_base}.geojson"'},
    )


@app.get("/api/datasets/{dataset_id}/verificar")
def verificar_dataset(dataset_id: str) -> dict:
    """Auditoria só de leitura da coleta (mesmas checagens do verify.py, sem reconsolidar)."""
    try:
        caminho = _repo().caminho_de(dataset_id)
    except KeyError:
        raise HTTPException(
            status_code=404,
            detail={"code": "dataset_not_found", "msg": f"coleta não encontrada: {dataset_id}"},
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "param_invalid", "msg": str(exc)})
    import verify  # raiz do repositório (server/serve.py a coloca no sys.path)

    return verify.auditar(caminho)


@app.get("/api/datasets/{dataset_id}/marks", response_model=MarksResponse)
def dataset_marks(
    dataset_id: str,
    cap: int = Query(MARKS_CAP_PADRAO, ge=1, le=200000),
    filtros: query.Filters = Depends(filtros_da_query),
) -> MarksResponse:
    cache = _dataset_ou_404(dataset_id)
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


@app.get("/api/diff", response_model=DiffResponse)
def diff_datasets(antes: str, depois: str) -> DiffResponse:
    """Compara dois datasets por identidade de lugar (motor `maps_v2.diff`)."""
    if antes == depois:
        raise HTTPException(
            400,
            detail={"code": "param_invalid", "msg": "antes e depois devem ser datasets diferentes"},
        )
    repo = _repo()
    try:
        caminho_antes = repo.caminho_de(antes)
        caminho_depois = repo.caminho_de(depois)
    except KeyError as exc:
        raise HTTPException(
            404,
            detail={"code": "dataset_not_found", "msg": f"dataset não encontrado: {exc.args[0]}"},
        )
    except ValueError as exc:  # id repetido em _runs/<job>/<pasta>
        raise HTTPException(400, detail={"code": "param_invalid", "msg": str(exc)})

    from maps_v2.diff import DatasetInvalido, comparar  # tardio: não puxa o Playwright no boot da API

    try:
        resultado = comparar(caminho_antes, caminho_depois)
    except DatasetInvalido as exc:
        # dataset corrompido nao e "sem lugares": 422, nunca 500/traceback
        msg = str(exc).replace(str(caminho_antes), antes).replace(str(caminho_depois), depois)
        raise HTTPException(422, detail={"code": "dataset_invalido", "msg": msg})
    except ValueError as exc:
        # o motor cita o caminho na mensagem; a API expõe somente o id
        msg = str(exc).replace(str(caminho_antes), antes).replace(str(caminho_depois), depois)
        raise HTTPException(400, detail={"code": "param_invalid", "msg": msg})

    return DiffResponse(
        antes=DiffLado(id=antes, total=resultado["antes"]["total"]),
        depois=DiffLado(id=depois, total=resultado["depois"]["total"]),
        resumo=DiffResumo(**resultado["resumo"]),
        novos=resultado["novos"],
        removidos=resultado["removidos"],
        alterados=resultado["alterados"],
    )


@app.post("/api/merge", response_model=MergeResponse)
def merge_datasets(body: MergeCreate) -> MergeResponse:
    """Cria um dataset mesclado a partir de dois ou mais datasets existentes.

    Usa o mesmo motor do CLI (`maps_v2.merge`) e nunca sobrescreve o destino.
    """
    if len(body.datasets) < 2:
        raise HTTPException(
            400,
            detail={"code": "param_invalid", "msg": "datasets: informe ao menos 2 ids"},
        )
    if len(set(body.datasets)) != len(body.datasets):
        raise HTTPException(
            400,
            detail={"code": "param_invalid", "msg": "datasets: os ids devem ser distintos"},
        )
    saida = body.saida

    repo = _repo()
    caminhos: list[Path] = []
    try:
        for dataset_id in body.datasets:
            caminhos.append(repo.caminho_de(dataset_id))
    except KeyError as exc:
        raise HTTPException(
            404,
            detail={"code": "dataset_not_found", "msg": f"dataset não encontrado: {exc.args[0]}"},
        )
    except ValueError as exc:  # id repetido em _runs/<job>/<pasta>
        raise HTTPException(400, detail={"code": "param_invalid", "msg": str(exc)})

    if saida in (".", "..") or not MERGE_SAIDA_RE.fullmatch(saida):
        raise HTTPException(
            400,
            detail={
                "code": "param_invalid",
                "msg": "saida invalida: use 1-80 caracteres [A-Za-z0-9._-] e nao '.'/'..'",
            },
        )
    if _saida_reservada(saida):
        raise HTTPException(
            400,
            detail={
                "code": "param_invalid",
                "msg": (
                    "saida invalida: nome reservado do Windows "
                    "(CON, PRN, AUX, NUL, COM1-COM9, LPT1-LPT9)"
                ),
            },
        )

    destino = repo.out_dir / saida
    from maps_v2.diff import DatasetInvalido  # tardio, como o motor
    from maps_v2.merge import escrever, mesclar  # tardio: não puxa o Playwright no boot

    with _lock_do_merge(saida):
        if destino.exists():
            raise HTTPException(
                409,
                detail={"code": "merge_exists", "msg": f"destino já existe: {saida}"},
            )

        try:
            resultado = mesclar(
                caminhos,
                preferir=body.preferir,
                preencher_vazios=body.preencher_vazios,
            )
        except DatasetInvalido as exc:
            # dataset corrompido no merge é 422 (nunca 400 param_invalid)
            msg = str(exc)
            for dataset_id, caminho in zip(body.datasets, caminhos):
                msg = msg.replace(str(caminho), dataset_id)
            msg = msg.replace(str(repo.out_dir), "out")
            raise HTTPException(422, detail={"code": "dataset_invalido", "msg": msg})
        except ValueError as exc:
            # o motor cita o caminho na mensagem; a API expõe somente o id
            msg = str(exc)
            for dataset_id, caminho in zip(body.datasets, caminhos):
                msg = msg.replace(str(caminho), dataset_id)
            raise HTTPException(400, detail={"code": "param_invalid", "msg": msg})

        try:
            escrever(resultado, destino)
        except ValueError:
            # corrida: outra requisição criou o destino; nunca vaza o caminho
            raise HTTPException(
                409,
                detail={"code": "merge_exists", "msg": f"destino já existe: {saida}"},
            )

    _repo.cache_clear()  # o novo dataset precisa aparecer em GET /api/datasets
    resumo = resultado["resumo"]
    return MergeResponse(
        id=saida,
        total=resumo["linhas"],
        unicos=resumo["unicos"],
        duplicados=resumo["duplicados"],
        fontes=list(body.datasets),
    )


@app.get("/api/municipios", response_model=MunicipiosResponse)
def municipios(q: str = "", uf: Optional[str] = None, limit: int = Query(10, ge=1, le=10)) -> MunicipiosResponse:
    """Autocomplete de municípios; ``uf`` aceita CSV (``SP,RJ``)."""
    itens = _municipios().buscar(q, uf=uf, limit=limit)
    return MunicipiosResponse(total=len(itens), itens=itens)


@app.get("/api/estados", response_model=EstadosResponse)
def estados() -> EstadosResponse:
    """Catálogo de UFs válidas para início de coleta (mesmo catálogo do scraper)."""
    dados = json.loads((BASE_DIR / "estados.json").read_text(encoding="utf-8"))
    contagens = _municipios().contagens_por_uf()
    itens = []
    for d in dados:
        if not d.get("sigla"):
            continue
        origem_regiao = d.get("regiao") or {}
        regiao = None
        if origem_regiao.get("sigla") and origem_regiao.get("nome"):
            regiao = {"sigla": origem_regiao["sigla"], "nome": origem_regiao["nome"]}
        itens.append({
            "sigla": d["sigla"],
            "nome": d["nome"],
            "regiao": regiao,
            "municipios": contagens.get(d["sigla"], 0),
        })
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
    baseline_dir: Optional[str] = None
    if body.baseline:
        try:
            baseline_dir = str(_repo().caminho_de(body.baseline))
        except KeyError:
            raise HTTPException(
                status_code=422,
                detail={"code": "param_invalid",
                        "msg": f"coleta anterior não encontrada: {body.baseline}"},
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail={"code": "param_invalid", "msg": str(exc)},
            )
    try:
        job = _jobs_manager().criar(
            engine=body.engine,
            uf=body.uf,
            termo=body.termo,
            params=body.model_dump(exclude={"engine", "uf", "termo", "avancado", "baseline", "alerta_minimo"}),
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
            completar_tiling=body.completar_tiling,
            enriquecer=body.enriquecer,
            avancado=body.avancado,
            baseline=baseline_dir,
            baseline_id=body.baseline if baseline_dir else None,
            alerta_minimo=body.alerta_minimo,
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
    jobs = _jobs_manager().listar()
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


@app.post("/api/jobs/{job_id}/continuar", response_model=Job, status_code=201)
def continuar_job(job_id: str) -> Job:
    """Retoma um job terminal reaproveitando o mesmo ``out_base``."""
    _job_ou_404(job_id)
    try:
        job = _jobs_manager().continuar(job_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "param_invalid", "msg": str(exc)},
        )
    if job is None:  # corrida: job removido entre a checagem e a criação
        job = _job_ou_404(job_id)
    return Job.model_validate(job.to_dict())


@app.get("/api/jobs/{job_id}/logs", response_model=JobLogs)
def logs_job(job_id: str, offset: int = Query(0, ge=0), limit: int = Query(5000, ge=1, le=50000)) -> JobLogs:
    """Retorna os logs capturados de um job."""
    _job_ou_404(job_id)  # valida existência
    texto = _jobs_manager().logs(job_id, offset=offset, limit=limit)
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
    ok = _jobs_manager().cancelar(job_id)
    job = _jobs_manager().obter(job_id)
    return JobCancel(
        ok=ok,
        job_id=job_id,
        status=job.status if job else "",
    )


# --------------------------------------------------------------------------- #
# Endpoints de enriquecimento de contatos
# --------------------------------------------------------------------------- #

class EnriquecerBody(BaseModel):
    """Corpo de POST /api/datasets/{dataset_id}/enriquecer."""

    model_config = ConfigDict(populate_by_name=True, alias_generator=_camel)
    escopo: Literal["todos", "sem_email", "desatualizados"] = "todos"
    workers: int = Field(8, ge=1, le=32)
    max_sites: int = Field(0, ge=0)
    refazer: bool = False
    ttl_dias: int = Field(90, ge=1, le=3650)
    max_paginas: int = Field(5, ge=1, le=20)
    # Só os lugares que batem com os filtros da query string (mesmos de /places).
    somente_filtrados: bool = False


# Estimativa grosseira do enriquecimento: cada site leva ~5 s (homepage +
# páginas de contato com espera entre pedidos ao mesmo host), em paralelo.
SEGUNDOS_POR_SITE = 5.0


def _escolha_enriquecimento(cache, filtros: "query.Filters", somente_filtrados: bool) -> dict:
    """Lugares/sites que o enriquecimento visitaria (todos ou só os filtrados)."""
    registros = cache.records
    if somente_filtrados:
        registros = query.aplicar_filtros(registros, filtros)
    com_site = [r for r in registros if r.get("site")]
    sites = {str(r.get("site")).strip().lower().rstrip("/") for r in com_site}
    return {
        "lugares": len(registros),
        "com_site": len(com_site),
        "sites": len(sites),
        "place_ids": [r["place_id"] for r in registros if r.get("place_id")],
    }


# Manager lazy: não toca em out/ no import (nem nos testes da API).
_enrich_manager: Optional[EnrichJobManager] = None
_enrich_lock = threading.Lock()


def _enrich() -> EnrichJobManager:
    global _enrich_manager
    if _enrich_manager is None:
        with _enrich_lock:
            if _enrich_manager is None:
                out = Path(os.environ.get("MAPS_OUT_DIR", DEFAULT_OUT))
                _enrich_manager = EnrichJobManager(out_dir=out)
    return _enrich_manager


def _enrich_job_ou_404(job_id: str) -> EnrichJob:
    job = _enrich().status(job_id)
    if job is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "not_found", "msg": f"job de enriquecimento não encontrado: {job_id}"},
        )
    return job


@app.get("/api/datasets/{dataset_id}/enriquecer/previa")
def previa_enriquecimento(
    dataset_id: str,
    somente_filtrados: bool = False,
    workers: int = Query(8, ge=1, le=32),
    filtros: query.Filters = Depends(filtros_da_query),
) -> dict:
    """Quantos lugares e sites seriam visitados e quanto tempo deve levar."""
    cache = _dataset_ou_404(dataset_id)
    escolha = _escolha_enriquecimento(cache, filtros, somente_filtrados)
    segundos = escolha["sites"] * SEGUNDOS_POR_SITE / max(1, workers)
    return {
        "lugares": escolha["lugares"],
        "comSite": escolha["com_site"],
        "sites": escolha["sites"],
        "segundosEstimados": round(segundos),
    }


@app.post("/api/datasets/{dataset_id}/enriquecer", status_code=202)
def enriquecer_dataset(
    dataset_id: str,
    body: EnriquecerBody,
    filtros: query.Filters = Depends(filtros_da_query),
) -> dict:
    """Dispara `python -m maps_v2.enrich` para o dataset (um job por dataset).

    Com ``somenteFiltrados``, só os lugares que batem com os filtros da query
    string (os mesmos de /places) são visitados.
    """
    try:
        info = _repo().info_de(dataset_id)
    except KeyError:
        raise HTTPException(
            status_code=404,
            detail={"code": "dataset_not_found", "msg": f"dataset não encontrado: {dataset_id}"},
        )
    place_ids = None
    if body.somente_filtrados:
        escolha = _escolha_enriquecimento(_dataset_ou_404(dataset_id), filtros, True)
        place_ids = escolha["place_ids"]
        if not place_ids:
            raise HTTPException(
                status_code=422,
                detail={"code": "param_invalid",
                        "msg": "nenhum lugar com os filtros atuais"},
            )
    try:
        job = _enrich().iniciar(
            dataset_id=dataset_id,
            dataset_dir=info.path,
            escopo=body.escopo,
            workers=body.workers,
            max_sites=body.max_sites,
            refazer=body.refazer,
            ttl_dias=body.ttl_dias,
            max_paginas=body.max_paginas,
            place_ids=place_ids,
        )
    except JobAtivoError as exc:
        raise HTTPException(
            status_code=409,
            detail={"code": "job_ativo", "msg": str(exc), "jobId": exc.job.id},
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail={"code": "param_invalid", "msg": str(exc)}
        )
    return {"jobId": job.id, "status": job.status}


@app.get("/api/enriquecer/jobs")
def listar_enriquecimentos(limit: int = Query(20, ge=1, le=100)) -> dict:
    """Histórico dos enriquecimentos, do mais recente para o mais antigo."""
    jobs = _enrich().listar(limit=limit)
    return {"jobs": [job.to_api() for job in jobs], "total": len(jobs)}


@app.get("/api/enriquecer/jobs/{job_id}")
def obter_enriquecimento(job_id: str) -> dict:
    """Status, progresso e resumo de um job de enriquecimento."""
    return _enrich_job_ou_404(job_id).to_api()


@app.get("/api/enriquecer/jobs/{job_id}/log")
def log_enriquecimento(
    job_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(5000, ge=1, le=50000),
) -> PlainTextResponse:
    """Log capturado do job, em texto puro (mesmo fatiamento dos jobs de coleta)."""
    _enrich_job_ou_404(job_id)
    texto = _enrich().logs(job_id, offset=offset, limit=limit)
    return PlainTextResponse(texto or "")


@app.post("/api/enriquecer/jobs/{job_id}/cancelar")
def cancelar_enriquecimento(job_id: str) -> dict:
    """Cancela um job em execução; 409 se ele já terminou."""
    job = _enrich_job_ou_404(job_id)
    if not _enrich().cancelar(job_id):
        raise HTTPException(
            status_code=409,
            detail={"code": "job_terminal", "msg": f"job já terminou: {job.status}"},
        )
    return {"ok": True, "jobId": job_id, "status": job.status}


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
        "emails": list(rec.get("emails") or []),
        "email_principal": rec.get("email_principal"),
        "email_status": rec.get("email_status"),
        "telefones": list(rec.get("telefones") or []),
        "redes": list(rec.get("redes") or []),
        "instagram": rec.get("instagram"),
        "facebook": rec.get("facebook"),
        "linkedin": rec.get("linkedin"),
        "tiktok": rec.get("tiktok"),
        "youtube": rec.get("youtube"),
        "twitter": rec.get("twitter"),
        "site_status": rec.get("site_status"),
        "site_final": rec.get("site_final"),
        "site_titulo": rec.get("site_titulo"),
        "contato_score": rec.get("contato_score"),
        "fontes": list(rec.get("fontes") or []),
        "enriquecido_em": rec.get("enriquecido_em"),
        "erro_contato": rec.get("erro_contato"),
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
