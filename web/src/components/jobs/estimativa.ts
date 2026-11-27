/**
 * Estimativa de tempo da coleta V2 na Revisão.
 * Conta simples: municípios × segundos por município, ajustada pelo rate e termos.
 */

export const SEGUNDOS_POR_MUNICIPIO = 1.6;
export const RATE_BASE = 2.5;

/** Segundos estimados; sem municípios/termos → 0 e rate inválido usa RATE_BASE. */
export function estimarSegundos(municipios: number, termos: number, rate: number): number {
  if (!(municipios > 0) || !(termos > 0)) return 0;
  const taxa = Number.isFinite(rate) && rate > 0 ? rate : RATE_BASE;
  return municipios * SEGUNDOS_POR_MUNICIPIO * (RATE_BASE / taxa) * termos;
}

/** Formata segundos como "—", "~30 s", "~3 min" ou "~1 h 30 min". */
export function formatarEstimativa(segundos: number): string {
  if (!Number.isFinite(segundos) || segundos <= 0) return "—";
  if (segundos < 60) return `~${Math.max(1, Math.round(segundos))} s`;
  const totalMin = Math.round(segundos / 60);
  if (totalMin < 60) return `~${totalMin} min`;
  const horas = Math.floor(totalMin / 60);
  const minutos = totalMin % 60;
  return minutos === 0 ? `~${horas} h` : `~${horas} h ${minutos} min`;
}
