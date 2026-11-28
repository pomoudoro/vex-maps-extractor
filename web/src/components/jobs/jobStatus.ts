import type { Job, JobStatus } from "@/api/types";

/** Status em que o processo já terminou (não há mais progresso a acompanhar). */
const STATUS_TERMINAIS: readonly JobStatus[] = [
  "concluida",
  "falhou",
  "cancelada",
  "interrompida",
  "desconhecido",
];

/** Status terminais: concluída, falhou, cancelada, interrompida ou desconhecido. */
export function ehStatusTerminal(status: JobStatus): boolean {
  return STATUS_TERMINAIS.includes(status);
}

/** Status em que o V2 pode encadear o tiling (varredura encerrada sem sucesso pleno). */
const STATUS_CONTINUAVEIS: readonly JobStatus[] = [
  "falhou",
  "cancelada",
  "interrompida",
  "desconhecido",
];

/** V2 encerrado (falhou/cancelada/interrompida/desconhecido) pode continuar em tiling. */
export function podeContinuar(job: Pick<Job, "engine" | "status">): boolean {
  return job.engine === "v2" && STATUS_CONTINUAVEIS.includes(job.status);
}

const ROTULO_FASE: Record<Job["fase"], string> = {
  varredura: "Busca principal",
  tiling: "Completando cidades grandes",
};

/** Rótulo legível da fase do job. */
export function rotuloFase(fase: Job["fase"]): string {
  return ROTULO_FASE[fase] ?? fase;
}

/**
 * Id da coleta que um job gerou. Continuar e o tiling encadeado gravam na pasta
 * do primeiro job da cadeia, então sobe por `origemId` até a raiz.
 */
export function coletaDoJob(job: Pick<Job, "id" | "origemId">, porId: Map<string, Pick<Job, "id" | "origemId">>): string {
  let atual = job;
  const vistos = new Set<string>();
  while (atual.origemId && !vistos.has(atual.id)) {
    vistos.add(atual.id);
    const pai = porId.get(atual.origemId);
    if (!pai) return atual.origemId;
    atual = pai;
  }
  return atual.id;
}

/** Descrição curta do escopo: "Estado inteiro", "3 cidades", "Campinas"... */
export function escopoDoJob(job: Pick<Job, "engine" | "cidade" | "cidades" | "ufs" | "uf">): string {
  if (job.engine === "v1") return job.cidade ? `${job.cidade} (busca detalhada)` : "1 cidade (busca detalhada)";
  const cidades = (job.cidades ?? "").split(",").map((c) => c.trim()).filter(Boolean);
  if (cidades.length === 1) return cidades[0]!;
  if (cidades.length > 1) return `${cidades.length} cidades`;
  const ufs = job.ufs?.length ? job.ufs : job.uf.split(",");
  if (ufs.length >= 27) return "Brasil inteiro";
  return ufs.length > 1 ? `${ufs.length} estados inteiros` : "Estado inteiro";
}

/**
 * Id da coleta que aparece no Explorar para este job: a raiz da cadeia
 * (busca completa grava em _runs/<job>) ou, na busca detalhada, o nome da
 * pasta de saída (_runs/<job>/<UF-cidade-data>). `null` se nenhuma existe.
 */
export function idColetaExistente(
  job: Pick<Job, "id" | "origemId" | "outDir">,
  porId: Map<string, Pick<Job, "id" | "origemId">>,
  existentes: Set<string>,
): string | null {
  const raiz = coletaDoJob(job, porId);
  if (existentes.has(raiz)) return raiz;
  const pasta = (job.outDir ?? "").split(/[\\/]/).filter(Boolean).pop();
  if (pasta && existentes.has(pasta)) return pasta;
  return null;
}
