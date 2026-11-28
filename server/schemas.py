#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Contrato tipado servidor/frontend (fonte da verdade pydantic).

Espelho TypeScript: web/src/api/types.ts. Documentado em docs/DATA_CONTRACT.md.
Nenhum campo é inventado: o que a coleta não trouxe sai como None/[].
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


def _camel(s: str) -> str:
    head, *rest = s.split("_")
    return head + "".join(p.capitalize() for p in rest)


def _m() -> ConfigDict:
    # camelCase no wire (contrato com o frontend), snake_case no Python.
    return ConfigDict(populate_by_name=True, alias_generator=_camel)


class Origem(BaseModel):
    model_config = _m()
    pasta: Optional[str] = None
    engine: Optional[str] = None
    consulta: Optional[int] = None
    tile: Optional[str] = None


class Rede(BaseModel):
    """Rede social descoberta no enriquecimento (sidecar _contatos.jsonl)."""

    model_config = _m()
    tipo: Optional[str] = None
    url: Optional[str] = None
    handle: Optional[str] = None


class Fonte(BaseModel):
    """De onde o campo de contato foi extraído."""

    model_config = _m()
    campo: Optional[str] = None
    url: Optional[str] = None
    metodo: Optional[str] = None


class Place(BaseModel):
    model_config = _m()
    place_id: str
    place_id_url: Optional[str] = None
    nome: str
    categoria: Optional[str] = None
    categorias: Optional[list[str]] = None
    nota: Optional[float] = None
    avaliacoes: Optional[int] = None
    endereco: Optional[str] = None
    bairro: Optional[str] = None
    cep: Optional[str] = None
    cidade: Optional[str] = None
    cidade_principal: Optional[str] = None
    cidade_endereco: Optional[str] = None
    uf: Optional[str] = None
    uf_endereco: Optional[str] = None
    telefone: Optional[str] = None
    whatsapp: Optional[str] = None
    whatsapp_url: Optional[str] = None
    site: Optional[str] = None
    foto: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    url_maps: Optional[str] = None
    url_detalhe: Optional[str] = None
    dist_centro_km: Optional[float] = None
    has_coordenadas: bool = False
    has_site: bool = False
    has_telefone: bool = False
    # contatos (sidecar _contatos.jsonl; vazio/None quando não enriquecido)
    emails: list[str] = Field(default_factory=list)
    email_principal: Optional[str] = None
    email_status: Optional[str] = None
    telefones: list[str] = Field(default_factory=list)
    redes: list[Rede] = Field(default_factory=list)
    instagram: Optional[str] = None
    facebook: Optional[str] = None
    linkedin: Optional[str] = None
    tiktok: Optional[str] = None
    youtube: Optional[str] = None
    twitter: Optional[str] = None
    site_status: Optional[int] = None
    site_final: Optional[str] = None
    site_titulo: Optional[str] = None
    contato_score: Optional[int] = None
    fontes: list[Fonte] = Field(default_factory=list)
    enriquecido_em: Optional[str] = None
    erro_contato: Optional[str] = None
    origem: Origem = Field(default_factory=Origem)


class PlaceDetail(Place):
    model_config = _m()
    detalhe: Optional[str] = None
    cidades_origem: list[str] = Field(default_factory=list)
    paginas_run: Optional[int] = None
    parada_run: Optional[str] = None
    saturado_run: Optional[bool] = None


class Metricas(BaseModel):
    model_config = _m()
    requisicoes: Optional[int] = None
    erros: Optional[int] = None
    p50_ms: Optional[float] = None
    p95_ms: Optional[float] = None
    media_ms: Optional[float] = None


class Bbox(BaseModel):
    model_config = _m()
    min_lng: float
    min_lat: float
    max_lng: float
    max_lat: float


class AlertaDataset(BaseModel):
    """Sidecar `_alertas.json` gerado por `run_parallel.py --baseline`."""

    model_config = _m()
    baseline: str
    gerado_em: Optional[str] = None
    minimo: int
    resumo: dict[str, int]
    total: int
    disparado: bool


class Dataset(BaseModel):
    model_config = _m()
    id: str
    tipo: Optional[Literal["v1", "v2"]] = None
    consolidado: bool = False
    uf: Optional[str] = None
    termo: Optional[str] = None
    termos: list[str] = Field(default_factory=list)
    gerado_em: Optional[str] = None
    cidades: Optional[int] = None
    total_ocorrencias: Optional[int] = None
    total: int = 0
    sem_coordenadas: int = 0
    com_site: int = 0
    com_telefone: int = 0
    com_nota: int = 0
    com_avaliacoes: int = 0
    enriquecido: bool = False
    enriquecido_em: Optional[str] = None
    com_email: int = 0
    sem_email: int = 0
    com_social: int = 0
    com_instagram: int = 0
    sites_mortos: int = 0
    score_medio: Optional[float] = None
    bbox: Optional[Bbox] = None
    cobertura: Optional[dict[str, dict[str, float]]] = None
    metricas: Optional[Metricas] = None
    alertas: Optional[AlertaDataset] = None


class ValorContagem(BaseModel):
    model_config = _m()
    valor: str
    n: int


class Intervalo(BaseModel):
    model_config = _m()
    min: Optional[float] = None
    max: Optional[float] = None
    com: int = 0


class Facets(BaseModel):
    model_config = _m()
    total: int = 0
    categorias: list[ValorContagem] = Field(default_factory=list)
    municipios: list[ValorContagem] = Field(default_factory=list)
    estados: list[ValorContagem] = Field(default_factory=list)
    bairros: list[ValorContagem] = Field(default_factory=list)
    cidades_busca: list[ValorContagem] = Field(default_factory=list)
    nota: Intervalo = Field(default_factory=Intervalo)
    avaliacoes: Intervalo = Field(default_factory=Intervalo)
    com_site: int = 0
    sem_site: int = 0
    com_telefone: int = 0
    sem_telefone: int = 0
    com_whatsapp: int = 0
    com_email: int = 0
    sem_email: int = 0
    com_social: int = 0
    com_instagram: int = 0
    sites_mortos: int = 0
    com_coordenadas: int = 0
    sem_coordenadas: int = 0


class PlacesResponse(BaseModel):
    model_config = _m()
    total: int
    pages: int
    page: int
    page_size: int
    itens: list[Place]


class Ponto(BaseModel):
    model_config = _m()
    place_id: str
    lat: float
    lng: float


class MarksResponse(BaseModel):
    model_config = _m()
    total: int
    exibidos: int
    cap: int
    pontos: list[Ponto]


class Municipio(BaseModel):
    model_config = _m()
    id: int
    nome: str
    uf: str
    lat: float
    lng: float
    raio_km: Optional[float] = None


class MunicipiosResponse(BaseModel):
    model_config = _m()
    total: int
    itens: list[Municipio]


class Regiao(BaseModel):
    model_config = _m()
    sigla: str
    nome: str


class Estado(BaseModel):
    model_config = _m()
    sigla: str
    nome: str
    regiao: Optional[Regiao] = None
    municipios: int = 0


class EstadosResponse(BaseModel):
    model_config = _m()
    total: int
    itens: list[Estado]


class DatasetDetalhe(BaseModel):
    """Dataset + id, para o frontend saber de onde veio o registro."""

    model_config = _m()
    dataset_id: str
    place: PlaceDetail


# --------------------------------------------------------------------------- #
# Diff entre dois datasets (Fase 2C; motor em maps_v2.diff)
# --------------------------------------------------------------------------- #

class DiffLado(BaseModel):
    """Identidade resumida de um lado do diff — nunca expõe o caminho."""

    model_config = _m()
    id: str
    total: int


class DiffResumo(BaseModel):
    model_config = _m()
    novos: int
    removidos: int
    alterados: int
    iguais: int


class DiffAlterado(BaseModel):
    model_config = _m()
    chave: str
    nome: str
    campos: dict[str, dict[str, Any]]


class DiffResponse(BaseModel):
    model_config = _m()
    antes: DiffLado
    depois: DiffLado
    resumo: DiffResumo
    novos: list[dict[str, Any]]
    removidos: list[dict[str, Any]]
    alterados: list[DiffAlterado]


# --------------------------------------------------------------------------- #
# Merge de coletas (Fase 3; motor em maps_v2.merge)
# --------------------------------------------------------------------------- #

class MergeCreate(BaseModel):
    """Corpo de POST /api/merge."""

    model_config = _m()
    datasets: list[str]
    saida: str
    preferir: str = "mais-completo"
    preencher_vazios: bool = True


class MergeResponse(BaseModel):
    """Resumo do dataset mesclado — nunca expõe caminho de filesystem."""

    model_config = _m()
    id: str
    total: int
    unicos: int
    duplicados: int
    fontes: list[str]


class Health(BaseModel):
    model_config = _m()
    ok: bool = True
    versao: str = "1.0"
    datasets: int = 0


Health.model_rebuild()


# --------------------------------------------------------------------------- #
# Schemas de gerenciamento de jobs de coleta
# --------------------------------------------------------------------------- #

class JobCreate(BaseModel):
    model_config = _m()
    engine: Literal["v1", "v2"] = "v2"
    uf: str = Field(..., min_length=1, max_length=120)
    # A validação por termo (1–8, cada 1–100) fica em jobs.criar
    termo: str = Field(..., min_length=1)
    # v1 — cidade única
    cidade: Optional[str] = None
    scrolls: Optional[int] = Field(None, ge=0)
    detalhes: Optional[int] = None
    sem_detalhes: bool = False
    # v2 — varredura por UF
    cidades: Optional[str] = None
    limite: Optional[int] = Field(None, ge=1)
    workers: Optional[int] = Field(None, ge=1)
    concurrency: Optional[int] = Field(None, ge=1)
    rate: Optional[float] = Field(None, ge=0.1)
    max_minutos: Optional[float] = Field(None, ge=1.0)
    extras: Optional[str] = None
    refazer: bool = False
    completar_tiling: bool = False
    enriquecer: bool = False
    # Opções avançadas (validadas em jobs.validar_avancado) e alerta por baseline
    avancado: dict = Field(default_factory=dict)
    baseline: Optional[str] = Field(None, description="id da coleta anterior para o alerta")
    alerta_minimo: Optional[int] = Field(None, ge=1)


class Job(BaseModel):
    model_config = _m()
    id: str
    engine: str
    uf: str
    termo: str
    status: str
    created_at: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    exit_code: Optional[int] = None
    error: Optional[str] = None
    log_file: Optional[str] = None
    out_dir: Optional[str] = None
    place_count: Optional[int] = None
    params: dict = Field(default_factory=dict)
    cidade: Optional[str] = None
    scrolls: Optional[int] = None
    detalhes: Optional[int] = None
    sem_detalhes: bool = False
    cidades: Optional[str] = None
    limite: Optional[int] = None
    workers: Optional[int] = None
    concurrency: Optional[int] = None
    rate: Optional[float] = None
    max_minutos: Optional[float] = None
    extras: Optional[str] = None
    refazer: bool = False
    completar_tiling: bool = False
    fase: str = "varredura"
    origem_id: Optional[str] = None
    proximo_job_id: Optional[str] = None
    ufs: list[str] = Field(default_factory=list)
    enriquecer: bool = False
    avancado: dict = Field(default_factory=dict)
    baseline_id: Optional[str] = None
    alerta_minimo: Optional[int] = None


class JobList(BaseModel):
    model_config = _m()
    jobs: list[Job] = Field(default_factory=list)
    total: int = 0
    executando: bool = False


class JobLogs(BaseModel):
    model_config = _m()
    job_id: str
    logs: str
    total_lines: int = 0
    offset: int = 0
    limit: int = 0


class JobCancel(BaseModel):
    model_config = _m()
    ok: bool
    job_id: str
    status: str
