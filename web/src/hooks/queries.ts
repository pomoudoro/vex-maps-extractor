import { useQuery, keepPreviousData, type UseQueryResult } from "@tanstack/react-query";
import { api, type PlacesQuery } from "@/api/client";
import type {
  Dataset,
  DatasetDetalhe,
  DiffResponse,
  EstadosResponse,
  Facets,
  Job,
  JobList,
  JobLogs,
  MarksResponse,
  MunicipiosResponse,
  PlacesResponse,
} from "@/api/types";

/** Chaves de cache centralizadas — invalidação previsível. */
export const qk = {
  datasets: () => ["datasets"] as const,
  dataset: (id: string) => ["dataset", id] as const,
  facets: (id: string) => ["facets", id] as const,
  places: (id: string, q: PlacesQuery) => ["places", id, q] as const,
  marks: (id: string, q: PlacesQuery) => ["marks", id, q] as const,
  place: (id: string, placeId: string) => ["place", id, placeId] as const,
  municipios: (q: string, uf?: string) => ["municipios", q, uf ?? ""] as const,
  // --- jobs de coleta ------------------------------------------------------- #
  jobs: () => ["jobs"] as const,
  job: (id: string) => ["job", id] as const,
  jobLogs: (id: string) => ["jobLogs", id] as const,
  estados: () => ["estados"] as const,
  catalogo: () => ["catalogo"] as const,
  diff: (antes: string, depois: string) => ["diff", antes, depois] as const,
};

/** Todos os datasets (usado pelo seletor e pela hidratação da URL). */
export function useDatasets(): UseQueryResult<Dataset[]> {
  return useQuery({
    queryKey: qk.datasets(),
    queryFn: ({ signal }) => api.datasets(signal),
    staleTime: 30_000,
  });
}

export function useDataset(id: string | null): UseQueryResult<Dataset> {
  return useQuery({
    queryKey: qk.dataset(id ?? ""),
    queryFn: ({ signal }) => api.dataset(id as string, signal),
    enabled: !!id,
    retry: (count, err) => err instanceof Error && err.message.includes("dataset_") ? false : count < 2,
  });
}

/** Facetas do dataset (universo inteiro — contagens por opção). */
export function useFacets(id: string | null): UseQueryResult<Facets> {
  return useQuery({
    queryKey: qk.facets(id ?? ""),
    queryFn: ({ signal }) => api.facets(id as string, signal),
    enabled: !!id,
    staleTime: 60_000,
  });
}

/**
 * Lista paginada. `placeholderData: keepPreviousData` mantém a página anterior
 * visível (esmaecida) enquanto a nova chega — troca de página sem "piscar".
 */
export function usePlaces(id: string | null, query: PlacesQuery | null): UseQueryResult<PlacesResponse> {
  return useQuery({
    queryKey: qk.places(id ?? "", query ?? ({} as PlacesQuery)),
    queryFn: ({ signal }) => api.places(id as string, query as PlacesQuery, signal),
    enabled: !!id && query !== null,
    placeholderData: keepPreviousData,
  });
}

/** Pontos do mapa (los mesmos filtros da lista; server aplica cap). */
export function useMarks(id: string | null, query: PlacesQuery | null): UseQueryResult<MarksResponse> {
  return useQuery({
    queryKey: qk.marks(id ?? "", query ?? ({} as PlacesQuery)),
    queryFn: ({ signal }) => api.marks(id as string, query as PlacesQuery, signal),
    enabled: !!id && query !== null,
    placeholderData: keepPreviousData,
    staleTime: 15_000,
  });
}

export function usePlaceDetail(id: string | null, placeId: string | null): UseQueryResult<DatasetDetalhe> {
  return useQuery({
    queryKey: qk.place(id ?? "", placeId ?? ""),
    queryFn: ({ signal }) => api.place(id as string, placeId as string, signal),
    enabled: !!id && !!placeId,
  });
}

/** Healthcheck (usado no indicador da barra). */
export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: ({ signal }) => api.health(signal),
    refetchInterval: 60_000,
    retry: false,
  });
}

/** Autocomplete IBGE para "ir para" no mapa (mín. 2 caracteres). */
export function useMunicipios(q: string, uf?: string): UseQueryResult<MunicipiosResponse> {
  const t = q.trim();
  return useQuery({
    queryKey: qk.municipios(t, uf),
    queryFn: ({ signal }) => api.municipios(t, uf, signal),
    enabled: t.length >= 2,
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
  });
}

// --------------------------------------------------------------------------- #
// Hooks de jobs de coleta
// --------------------------------------------------------------------------- #

export function useJobs(): UseQueryResult<JobList> {
  return useQuery({
    queryKey: qk.jobs(),
    queryFn: ({ signal }) => api.jobs(signal),
    refetchInterval: 5_000,
  });
}

export function useJob(id: string): UseQueryResult<Job> {
  return useQuery({
    queryKey: qk.job(id),
    queryFn: ({ signal }) => api.job(id, signal),
    enabled: !!id,
    refetchInterval: 5_000,
  });
}

export function useJobLogs(id: string): UseQueryResult<JobLogs> {
  return useQuery({
    queryKey: qk.jobLogs(id),
    queryFn: ({ signal }) => api.jobLogs(id, signal),
    enabled: !!id,
    refetchInterval: 5_000,
  });
}

export function useEstados(): UseQueryResult<EstadosResponse> {
  return useQuery({
    queryKey: qk.estados(),
    queryFn: ({ signal }) => api.estados(signal),
    staleTime: 24 * 60_000,
  });
}

export function useCatalogo(): UseQueryResult<Record<string, Record<string, string[]>>> {
  return useQuery({
    queryKey: qk.catalogo(),
    queryFn: ({ signal }) => api.catalogo(signal),
    staleTime: 60 * 60_000,
  });
}

/** Comparação entre dois datasets (novos / removidos / alterados). */
export function useDiff(antes: string, depois: string): UseQueryResult<DiffResponse> {
  return useQuery({
    queryKey: qk.diff(antes, depois),
    queryFn: ({ signal }) => api.compararDatasets(antes, depois, signal),
    enabled: Boolean(antes && depois),
    staleTime: 60_000,
  });
}
