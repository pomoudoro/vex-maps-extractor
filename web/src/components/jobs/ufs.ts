/**
 * Regras de seleção de UFs no formulário de coleta.
 * V1 aceita apenas uma UF; V2 aceita várias (inclusive todas as 27).
 */

/** Alterna a UF selecionada. Sem múltiplo (v1) sempre substitui pela sigla. */
export function alternarUf(atual: string[], sigla: string, multiplo: boolean): string[] {
  if (!multiplo) return [sigla];
  return atual.includes(sigla) ? atual.filter((u) => u !== sigla) : [...atual, sigla];
}

/** Rótulo curto: vazio → "", sigla única, "SP + RJ" ou "BR (27 UFs)" com todas. */
export function rotuloUfs(ufs: string[], total = 27): string {
  if (ufs.length === 0) return "";
  if (ufs.length === 1) return ufs[0]!;
  if (ufs.length === total) return `BR (${total} UFs)`;
  return ufs.join(" + ");
}
