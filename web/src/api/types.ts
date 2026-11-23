/**
 * Contrato tipado servidor/frontend — espelho de docs/DATA_CONTRACT.md
 * (fonte da verdade server: server/schemas.py pydantic, camelCase no wire).
 */

export type Presenca = "sim" | "nao";

export interface Origem {
  pasta: string | null;
  engine: string | null;
  consulta: number | null;
  tile: string | null;
}

export interface Place {
  placeId: string;
  placeIdUrl: string | null;
  nome: string;
  categoria: string | null;
  categorias: string[] | null;
  nota: number | null;
  avaliacoes: number | null;
  endereco: string | null;
  bairro: string | null;
  cep: string | null;
  cidade: string | null;
  cidadePrincipal: string | null;
  cidadeEndereco: string | null;
  uf: string | null;
  ufEndereco: string | null;
  telefone: string | null;
  whatsapp: string | null;
  whatsappUrl: string | null;
  site: string | null;
  foto: string | null;
  lat: number | null;
  lng: number | null;
  urlMaps: string | null;
  urlDetalhe: string | null;
  distCentroKm: number | null;
  hasCoordenadas: boolean;
  hasSite: boolean;
  hasTelefone: boolean;
  origem: Origem;
}

export interface Bbox {
  minLng: number;
  minLat: number;
  maxLng: number;
  maxLat: number;
}

export interface Metricas {
  requisicoes?: number | null;
  erros?: number | null;
  p50Ms?: number | null;
  p95Ms?: number | null;
  mediaMs?: number | null;
}

export interface Dataset {
  id: string;
  tipo: "v1" | "v2" | null;
  consolidado: boolean;
  uf: string | null;
  termo: string | null;
  geradoEm: string | null;
  cidades: number | null;
  totalOcorrencias: number | null;
  total: number;
  semCoordenadas: number;
  comSite: number;
  comTelefone: number;
  comNota: number;
  comAvaliacoes: number;
  bbox: Bbox | null;
  cobertura: Record<string, { n: number; pct: number }> | null;
  metricas: Metricas | null;
}

export interface ValorContagem {
  valor: string;
  n: number;
}

export interface Intervalo {
  min: number | null;
  max: number | null;
  com: number;
}

export interface Facets {
  total: number;
  categorias: ValorContagem[];
  municipios: ValorContagem[];
  estados: ValorContagem[];
  bairros: ValorContagem[];
  cidadesBusca: ValorContagem[];
  nota: Intervalo;
  avaliacoes: Intervalo;
  comSite: number;
  semSite: number;
  comTelefone: number;
  semTelefone: number;
  comWhatsapp: number;
  comCoordenadas: number;
  semCoordenadas: number;
}

export interface PlacesResponse {
  total: number;
  pages: number;
  page: number;
  pageSize: number;
  itens: Place[];
}

export interface Ponto {
  placeId: string;
  lat: number;
  lng: number;
}

export interface MarksResponse {
  total: number;
  exibidos: number;
  cap: number;
  pontos: Ponto[];
}

export interface Municipio {
  id: number;
  nome: string;
  uf: string;
  lat: number;
  lng: number;
  raioKm: number | null;
}

export interface MunicipiosResponse {
  total: number;
  itens: Municipio[];
}

export interface DatasetDetalhe {
  datasetId: string;
  place: PlaceDetail;
}

export interface PlaceDetail extends Place {
  detalhe: string | null;
  cidadesOrigem: string[];
  paginasRun: number | null;
  paradaRun: string | null;
  saturadoRun: boolean | null;
}

export interface ApiError {
  detail?: { code: string; msg: string };
}

export type OrdenarCampo =
  | "relevancia"
  | "nome"
  | "nota"
  | "avaliacoes"
  | "endereco"
  | "cidade"
  | "distancia";

export type Direcao = "asc" | "desc";

// --------------------------------------------------------------------------- #
// Tipos de jobs de coleta (contrato: server/jobs.py, server/schemas.py)
// --------------------------------------------------------------------------- #

export type JobEngine = "v1" | "v2";

export type JobStatus =
  | "aguardando"
  | "preparando"
  | "executando"
  | "finalizando"
  | "concluida"
  | "falhou"
  | "cancelada";

export interface JobCreate {
  engine?: JobEngine;
  uf: string;
  termo: string;
  /** v1 — cidade única */
  cidade?: string | null;
  scrolls?: number | null;
  detalhes?: number | null;
  sem_detalhes?: boolean;
  /** v2 — varredura por UF */
  cidades?: string | null;
  limite?: number | null;
  workers?: number | null;
  concurrency?: number | null;
  rate?: number | null;
  max_minutos?: number | null;
  extras?: string | null;
  refazer?: boolean;
  consolidar?: boolean;
}

export interface Job {
  id: string;
  engine: JobEngine;
  uf: string;
  termo: string;
  status: JobStatus;
  createdAt: string | null;
  startedAt: string | null;
  finishedAt: string | null;
  exitCode: number | null;
  error: string | null;
  logFile: string | null;
  outDir: string | null;
  placeCount: number | null;
  params: Record<string, unknown>;
  cidade: string | null;
  scrolls: number | null;
  detalhes: number | null;
  semDetalhes: boolean;
  cidades: string | null;
  limite: number | null;
  workers: number | null;
  concurrency: number | null;
  rate: number | null;
  maxMinutos: number | null;
  extras: string | null;
  refazer: boolean;
  consolidar: boolean;
}

export interface JobList {
  jobs: Job[];
  total: number;
  executando: boolean;
}

export interface JobLogs {
  job_id: string;
  logs: string;
  total_lines: number;
  offset: number;
  limit: number;
}

export interface JobCancel {
  ok: boolean;
  job_id: string;
  status: string;
}

// --------------------------------------------------------------------------- #
// Catálogo de estados (contrato: GET /api/estados)
// --------------------------------------------------------------------------- #

export interface Estado {
  sigla: string;
  nome: string;
}

export interface EstadosResponse {
  total: number;
  itens: Estado[];
}
