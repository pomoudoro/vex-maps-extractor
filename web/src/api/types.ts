/**
 * Contrato tipado servidor/frontend — espelho de docs/DATA_CONTRACT.md
 * (fonte da verdade server: server/schemas.py pydantic, camelCase no wire).
 */

export type Presenca = "sim" | "nao";

export type SiteStatus = "ativo" | "parado" | "erro";

export interface Origem {
  pasta: string | null;
  engine: string | null;
  consulta: number | null;
  tile: string | null;
}

export interface Rede {
  tipo: string | null;
  url: string | null;
  handle: string | null;
}

export interface Fonte {
  campo: string | null;
  url: string | null;
  metodo: string | null;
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
  // contatos (sidecar _contatos.jsonl; null/[] quando não enriquecido)
  emails: string[];
  emailPrincipal: string | null;
  emailStatus: "publicado" | "mx_ok" | "sem_mx" | "invalido" | null;
  telefones: string[];
  redes: Rede[];
  instagram: string | null;
  facebook: string | null;
  linkedin: string | null;
  tiktok: string | null;
  youtube: string | null;
  twitter: string | null;
  siteStatus: number | null;
  siteFinal: string | null;
  siteTitulo: string | null;
  contatoScore: number | null;
  fontes: Fonte[];
  enriquecidoEm: string | null;
  erroContato: string | null;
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

/** Sidecar `_alertas.json` (run_parallel.py --baseline), espelhado pela API. */
export interface AlertasDataset {
  baseline: string;
  geradoEm?: string | null;
  minimo: number;
  resumo: {
    novos: number;
    removidos: number;
    alterados: number;
    iguais: number;
  };
  total: number;
  disparado: boolean;
}

export interface Dataset {
  id: string;
  tipo: "v1" | "v2" | null;
  consolidado: boolean;
  uf: string | null;
  termo: string | null;
  termos?: string[] | null;
  geradoEm: string | null;
  cidades: number | null;
  totalOcorrencias: number | null;
  total: number;
  semCoordenadas: number;
  comSite: number;
  comTelefone: number;
  comNota: number;
  comAvaliacoes: number;
  enriquecido: boolean;
  enriquecidoEm: string | null;
  comEmail: number;
  semEmail: number;
  comSocial: number;
  comInstagram: number;
  sitesMortos: number;
  scoreMedio: number | null;
  bbox: Bbox | null;
  cobertura: Record<string, { n: number; pct: number }> | null;
  metricas: Metricas | null;
  alertas?: AlertasDataset | null;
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
  comEmail: number;
  semEmail: number;
  comSocial: number;
  comInstagram: number;
  sitesMortos: number;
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
  | "distancia"
  | "contato_score";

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
  | "cancelada"
  | "interrompida"
  | "desconhecido";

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
  /** v2 — divide cidades grandes em tiles do IBGE após a varredura */
  completar_tiling?: boolean;
  /** Enriquece contatos automaticamente após a coleta */
  enriquecer?: boolean;
  /** Opções avançadas (chaves em snake_case, validadas no servidor). */
  avancado?: OpcoesAvancadas;
  /** Id de uma coleta anterior: ao terminar, grava o alerta do que mudou. */
  baseline?: string | null;
  /** Mínimo de novos+removidos para o alerta disparar. */
  alerta_minimo?: number | null;
}

/** Ajustes finos da coleta (seção "Opções avançadas"). */
export interface OpcoesAvancadas {
  tiling_min?: number;
  tile_km?: number;
  tile_min_km?: number;
  tile_split?: number;
  tiling_max_req?: number;
  tiling_reabrir?: boolean;
  max_erros_seguidos?: number;
  manter_chrome?: boolean;
  chrome?: string;
}

export interface Job {
  id: string;
  engine: JobEngine;
  uf: string;
  ufs: string[];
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
  completarTiling: boolean;
  fase: "varredura" | "tiling";
  origemId: string | null;
  proximoJobId: string | null;
  enriquecer: boolean;
  avancado?: OpcoesAvancadas;
  baselineId?: string | null;
  alertaMinimo?: number | null;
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
// Enriquecimento de contatos (contrato: server/enrich_jobs.py `to_api`)
// --------------------------------------------------------------------------- #

export type EscopoEnriquecimento = "todos" | "sem_email" | "desatualizados";

export type EnrichJobStatus = "executando" | "concluido" | "falhou" | "cancelado";

export interface EnriquecerRequest {
  escopo?: EscopoEnriquecimento;
  /** Threads simultâneas (1–32). */
  workers?: number;
  /** Limite de sites distintos; 0 = todos. */
  maxSites?: number;
  refazer?: boolean;
  /** Validade do cache em dias (1–3650, padrão 90). */
  ttlDias?: number;
  /** Páginas por site, incluindo a inicial (1–20, padrão 5). */
  maxPaginas?: number;
  /** Só os lugares que batem com os filtros atuais (vão na query string). */
  somenteFiltrados?: boolean;
}

export interface EnriquecerPrevia {
  lugares: number;
  comSite: number;
  sites: number;
  segundosEstimados: number;
}

export type NivelChecagem = "ok" | "aviso" | "erro";

export interface Checagem {
  nivel: NivelChecagem;
  titulo: string;
  detalhe: string;
}

export interface Verificacao {
  checagens: Checagem[];
  numeros: {
    cidades?: number;
    lugares?: number;
    unicos?: number;
    requisicoes?: number;
    duracao_s?: number;
    resultado?: NivelChecagem;
  };
}

export interface EnriquecerInicio {
  jobId: string;
  status: EnrichJobStatus;
}

export interface EnriquecerCancelamento {
  ok: boolean;
  jobId: string;
  status: EnrichJobStatus;
}

/** Resumo gravado em `_enriquecimento_resumo.json` ao concluir. */
export interface EnrichResumo {
  gerado_em?: string;
  dataset?: string;
  lugares_com_site?: number;
  sites_processados?: number;
  sites_em_cache?: number;
  com_email?: number;
  com_rede?: number;
  sites_com_erro?: number;
  sites_sociais?: number;
  ttl_dias?: number;
}

export interface EnrichProgresso {
  feitos: number;
  total: number;
}

export interface EnrichJob {
  id: string;
  datasetId: string;
  datasetDir: string;
  escopo: EscopoEnriquecimento;
  status: EnrichJobStatus;
  pid: number | null;
  iniciadoEm: string | null;
  terminadoEm: string | null;
  exitCode: number | null;
  erro: string | null;
  logFile: string | null;
  progresso: EnrichProgresso;
  resumo: EnrichResumo | null;
  workers: number;
  maxSites: number;
  refazer: boolean;
  ttlDias?: number;
  maxPaginas?: number;
  somenteFiltrados?: number;
}

export interface EnrichJobList {
  jobs: EnrichJob[];
  total: number;
}

// --------------------------------------------------------------------------- #
// Catálogo de estados (contrato: GET /api/estados)
// --------------------------------------------------------------------------- #

export interface Regiao {
  sigla: string;
  nome: string;
}

export interface Estado {
  sigla: string;
  nome: string;
  regiao: Regiao | null;
  municipios: number;
}

export interface EstadosResponse {
  total: number;
  itens: Estado[];
}

// --------------------------------------------------------------------------- #
// Comparação de datasets (contrato: GET /api/diff)
// --------------------------------------------------------------------------- #

/** Metadados de um dos lados da comparação. */
export interface DiffLado {
  id: string;
  total: number;
}

export interface DiffResumo {
  novos: number;
  removidos: number;
  alterados: number;
  iguais: number;
}

/** Lugar presente em apenas um dos lados (novos/removidos). */
export interface DiffLugar {
  place_id?: string | null;
  nome?: string | null;
  endereco?: string | null;
  telefone?: string | null;
  site?: string | null;
  nota?: number | null;
  avaliacoes?: number | null;
}

export interface DiffCampo {
  antes: unknown;
  depois: unknown;
}

/** Lugar presente nos dois lados com ao menos um campo diferente. */
export interface DiffAlterado {
  chave: string;
  nome: string;
  campos: Record<string, DiffCampo>;
}

export interface DiffResponse {
  antes: DiffLado;
  depois: DiffLado;
  resumo: DiffResumo;
  novos: DiffLugar[];
  removidos: DiffLugar[];
  alterados: DiffAlterado[];
}

// --------------------------------------------------------------------------- #
// Merge de datasets (contrato: POST /api/merge)
// --------------------------------------------------------------------------- #

/** Resumo do dataset mesclado criado pela API. */
export interface MergeResultado {
  id: string;
  total: number;
  unicos: number;
  duplicados: number;
  fontes: string[];
}
