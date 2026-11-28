/**
 * Cliente HTTP da API (contrato: docs/DATA_CONTRACT.md).
 * Toda requisição aceita AbortSignal — diagnóstico/anti-respostas-antigas
 * fica por conta do TanStack Query, que cancela requisições obsoletas.
 */

import {
  type Dataset,
  type DatasetDetalhe,
  type DiffResponse,
  type EnrichJob,
  type EnriquecerCancelamento,
  type EnriquecerInicio,
  type EnriquecerRequest,
  type EnriquecerPrevia,
  type Verificacao,
  type Facets,
  type Job,
  type JobCancel,
  type JobCreate,
  type JobList,
  type JobLogs,
  type MarksResponse,
  type MergeResultado,
  type Municipio,
  type MunicipiosResponse,
  type EstadosResponse,
  type PlacesResponse,
  type SiteStatus,
} from "./types";

export interface PlacesQuery {
  q?: string;
  categoria?: string[];
  municipio?: string[];
  cidade?: string[];
  estado?: string[];
  bairro?: string[];
  has_site?: PresencaQuery;
  has_telefone?: PresencaQuery;
  has_whatsapp?: PresencaQuery;
  has_coordenadas?: PresencaQuery;
  has_email?: PresencaQuery;
  has_social?: PresencaQuery;
  site_status?: SiteStatus;
  contato_score_min?: number;
  nota_min?: number;
  nota_max?: number;
  av_min?: number;
  av_max?: number;
  bbox?: string;
  ordenar?: string;
  dir?: string;
  page?: number;
  page_size?: number;
}

type PresencaQuery = "sim" | "nao";

function qs(params: Record<string, unknown>): string {
  const usp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "" || v === false) continue;
    if (Array.isArray(v)) {
      for (const item of v) if (item !== undefined && item !== null) usp.append(k, String(item));
    } else if (v !== undefined) {
      usp.set(k, String(v));
    }
  }
  const s = usp.toString();
  return s ? `?${s}` : "";
}

export type FormatoExport = "csv" | "jsonl" | "geojson" | "xlsx";

/**
 * URL de export do conjunto filtrado (`GET /api/datasets/{id}/export`).
 * Reaproveita os filtros de /places, mas remove a paginação: o servidor
 * exporta o `total` inteiro da visão atual. `colunas` restringe as colunas
 * de CSV/XLSX (lista separada por vírgula); vazio = colunas padrão.
 */
export function exportUrl(
  id: string,
  query: PlacesQuery,
  formato: FormatoExport,
  colunas?: string[],
): string {
  const params: Record<string, unknown> = { ...query, formato };
  delete params.page;
  delete params.page_size;
  if (colunas?.length) params.colunas = colunas.join(",");
  return `/api/datasets/${encodeURIComponent(id)}/export${qs(params)}`;
}

export class ApiErrorServer extends Error {
  code: string;
  /** Presente quando o servidor devolve 409 de job já ativo. */
  jobId?: string;
  constructor(code: string, msg: string, jobId?: string) {
    super(msg);
    this.code = code;
    this.jobId = jobId;
  }
}

/** 409 ao iniciar enriquecimento com outro job rodando para o dataset. */
export class EnrichJobAtivoError extends ApiErrorServer {
  declare jobId: string;
  constructor(msg: string, jobId: string) {
    super("job_ativo", msg, jobId);
    this.jobId = jobId;
  }
}

async function request<T>(path: string, signal?: AbortSignal): Promise<T> {
  const resp = await fetch(path, { signal, headers: { Accept: "application/json" } });
  if (!resp.ok) {
    let code = "internal";
    let msg = `HTTP ${resp.status}`;
    try {
      const body = await resp.json();
      msg = body?.detail?.msg ?? msg;
      code = body?.detail?.code ?? code;
    } catch {
      /* corpo não-JSON: mantém o fallback */
    }
    throw new ApiErrorServer(code, msg);
  }
  return (await resp.json()) as T;
}

async function postJson<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  const resp = await fetch(path, {
    signal,
    method: "POST",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!resp.ok) {
    let code = "internal";
    let msg = `HTTP ${resp.status}`;
    let jobId: string | undefined;
    try {
      const err = await resp.json();
      msg = err?.detail?.msg ?? msg;
      code = err?.detail?.code ?? code;
      if (typeof err?.detail?.jobId === "string") jobId = err.detail.jobId;
    } catch {
      /* corpo não-JSON: mantém o fallback */
    }
    throw new ApiErrorServer(code, msg, jobId);
  }
  return (await resp.json()) as T;
}

/** Texto puro (log de enriquecimento) com o mesmo erro tipado do JSON. */
async function requestText(path: string, signal?: AbortSignal): Promise<string> {
  const resp = await fetch(path, { signal, headers: { Accept: "text/plain" } });
  if (!resp.ok) {
    let code = "internal";
    let msg = `HTTP ${resp.status}`;
    try {
      const body = await resp.json();
      msg = body?.detail?.msg ?? msg;
      code = body?.detail?.code ?? code;
    } catch {
      /* corpo não-JSON: mantém o fallback */
    }
    throw new ApiErrorServer(code, msg);
  }
  return resp.text();
}

/** Filtros da visão atual (sem paginação/ordem) para restringir o enriquecimento. */
export type FiltrosQuery = Omit<PlacesQuery, "ordenar" | "dir" | "page" | "page_size">;

async function iniciarEnriquecimento(
  datasetId: string,
  body: EnriquecerRequest,
  signal?: AbortSignal,
  filtros?: FiltrosQuery,
): Promise<EnriquecerInicio> {
  try {
    return await postJson<EnriquecerInicio>(
      `/api/datasets/${encodeURIComponent(datasetId)}/enriquecer${body.somenteFiltrados ? qs({ ...(filtros ?? {}) }) : ""}`,
      body,
      signal,
    );
  } catch (e) {
    if (e instanceof ApiErrorServer && e.code === "job_ativo" && e.jobId) {
      throw new EnrichJobAtivoError(e.message, e.jobId);
    }
    throw e;
  }
}

export const api = {
  health: (signal?: AbortSignal) => request<{ ok: boolean; versao: string; datasets: number }>("/api/health", signal),

  datasets: (signal?: AbortSignal) => request<Dataset[]>("/api/datasets", signal),

  dataset: (id: string, signal?: AbortSignal) =>
    request<Dataset>(`/api/datasets/${encodeURIComponent(id)}`, signal),

  facets: (id: string, signal?: AbortSignal) =>
    request<Facets>(`/api/datasets/${encodeURIComponent(id)}/facets?top_n=1000`, signal),

  places: (id: string, query: PlacesQuery, signal?: AbortSignal) =>
    request<PlacesResponse>(
      `/api/datasets/${encodeURIComponent(id)}/places${qs(query as Record<string, unknown>)}`,
      signal,
    ),

  marks: (id: string, query: PlacesQuery & { cap?: number }, signal?: AbortSignal) =>
    request<MarksResponse>(
      `/api/datasets/${encodeURIComponent(id)}/marks${qs(query as Record<string, unknown>)}`,
      signal,
    ),

  place: (id: string, placeId: string, signal?: AbortSignal) =>
    request<DatasetDetalhe>(
      `/api/datasets/${encodeURIComponent(id)}/places/${encodeURIComponent(placeId)}`,
      signal,
    ),

  municipios: (q: string, uf?: string, signal?: AbortSignal) =>
    request<MunicipiosResponse>(`/api/municipios${qs({ q, uf })}`, signal),

  estados: (signal?: AbortSignal) => request<EstadosResponse>("/api/estados", signal),

  catalogo: (signal?: AbortSignal) => request<Record<string, Record<string, string[]>>>("/api/catalogo", signal),

  // --- comparação de datasets ----------------------------------------------- #
  compararDatasets: (antes: string, depois: string, signal?: AbortSignal) =>
    request<DiffResponse>(
      `/api/diff?antes=${encodeURIComponent(antes)}&depois=${encodeURIComponent(depois)}`,
      signal,
    ),

  /** Cria um dataset mesclado a partir de dois ou mais ids existentes. */
  mesclarDatasets: (
    dados: { datasets: string[]; saida: string; preferir?: "mais-completo" | "ultima" },
    signal?: AbortSignal,
  ) => postJson<MergeResultado>("/api/merge", dados, signal),

  // --- jobs de coleta ------------------------------------------------------- #
  jobs: (signal?: AbortSignal) => request<JobList>("/api/jobs", signal),
  job: (id: string, signal?: AbortSignal) => request<Job>(`/api/jobs/${encodeURIComponent(id)}`, signal),
  jobLogs: (id: string, signal?: AbortSignal) =>
    request<JobLogs>(`/api/jobs/${encodeURIComponent(id)}/logs`, signal),
  criarJob: (body: JobCreate, signal?: AbortSignal) => postJson<Job>("/api/jobs", body, signal),
  cancelarJob: (id: string, signal?: AbortSignal) =>
    postJson<JobCancel>(`/api/jobs/${encodeURIComponent(id)}/cancel`, {}, signal),
  /** Cria o job de tiling encadeado a uma varredura v2 encerrada sem conclusão. */
  continuarJob: (id: string, signal?: AbortSignal) =>
    postJson<Job>(`/api/jobs/${encodeURIComponent(id)}/continuar`, {}, signal),

  // --- enriquecimento de contatos ------------------------------------------ #
  iniciarEnriquecimento,
  statusEnriquecimento: (id: string, signal?: AbortSignal) =>
    request<EnrichJob>(`/api/enriquecer/jobs/${encodeURIComponent(id)}`, signal),
  logEnriquecimento: (id: string, offset = 0, limit = 5000, signal?: AbortSignal) =>
    requestText(`/api/enriquecer/jobs/${encodeURIComponent(id)}/log${qs({ offset, limit })}`, signal),
  cancelarEnriquecimento: (id: string, signal?: AbortSignal) =>
    postJson<EnriquecerCancelamento>(`/api/enriquecer/jobs/${encodeURIComponent(id)}/cancelar`, {}, signal),
  /** Quantos lugares/sites o enriquecimento visitaria e quanto tempo deve levar. */
  previaEnriquecimento: (
    datasetId: string,
    opcoes: { somenteFiltrados: boolean; workers?: number; filtros?: FiltrosQuery },
    signal?: AbortSignal,
  ) =>
    request<EnriquecerPrevia>(
      `/api/datasets/${encodeURIComponent(datasetId)}/enriquecer/previa${qs({
        ...(opcoes.somenteFiltrados ? opcoes.filtros ?? {} : {}),
        somente_filtrados: opcoes.somenteFiltrados,
        workers: opcoes.workers,
      })}`,
      signal,
    ),

  // --- auditoria ------------------------------------------------------------ #
  verificarDataset: (datasetId: string, signal?: AbortSignal) =>
    request<Verificacao>(`/api/datasets/${encodeURIComponent(datasetId)}/verificar`, signal),
};

export type { Municipio };
