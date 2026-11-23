/**
 * Cliente HTTP da API (contrato: docs/DATA_CONTRACT.md).
 * Toda requisição aceita AbortSignal — diagnóstico/anti-respostas-antigas
 * fica por conta do TanStack Query, que cancela requisições obsoletas.
 */

import {
  type Dataset,
  type DatasetDetalhe,
  type Facets,
  type Job,
  type JobCancel,
  type JobCreate,
  type JobList,
  type JobLogs,
  type MarksResponse,
  type Municipio,
  type MunicipiosResponse,
  type EstadosResponse,
  type PlacesResponse,
} from "./types";

export interface PlacesQuery {
  q?: string;
  categoria?: string[];
  municipio?: string[];
  cidade?: string[];
  estado?: string;
  bairro?: string[];
  has_site?: PresencaQuery;
  has_telefone?: PresencaQuery;
  has_whatsapp?: PresencaQuery;
  has_coordenadas?: PresencaQuery;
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

export class ApiErrorServer extends Error {
  code: string;
  constructor(code: string, msg: string) {
    super(msg);
    this.code = code;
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
    try {
      const err = await resp.json();
      msg = err?.detail?.msg ?? msg;
      code = err?.detail?.code ?? code;
    } catch {
      /* corpo não-JSON: mantém o fallback */
    }
    throw new ApiErrorServer(code, msg);
  }
  return (await resp.json()) as T;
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

  // --- jobs de coleta ------------------------------------------------------- #
  jobs: (signal?: AbortSignal) => request<JobList>("/api/jobs", signal),
  job: (id: string, signal?: AbortSignal) => request<Job>(`/api/jobs/${encodeURIComponent(id)}`, signal),
  jobLogs: (id: string, signal?: AbortSignal) =>
    request<JobLogs>(`/api/jobs/${encodeURIComponent(id)}/logs`, signal),
  criarJob: (body: JobCreate, signal?: AbortSignal) => postJson<Job>("/api/jobs", body, signal),
  cancelarJob: (id: string, signal?: AbortSignal) =>
    postJson<JobCancel>(`/api/jobs/${encodeURIComponent(id)}/cancel`, {}, signal),
};

export type { Municipio };
