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
  varredura: "Varredura",
  tiling: "Tiling",
};

/** Rótulo legível da fase do job. */
export function rotuloFase(fase: Job["fase"]): string {
  return ROTULO_FASE[fase] ?? fase;
}
