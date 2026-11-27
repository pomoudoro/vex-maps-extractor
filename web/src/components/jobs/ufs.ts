/**
 * Regras de seleção de UFs no formulário de coleta.
 * V1 aceita apenas uma UF; V2 aceita várias (inclusive todas as 27).
 */

import type { Estado } from "@/api/types";

/** Ordem oficial das regiões brasileiras. */
const ORDEM_REGIOES = ["N", "NE", "SE", "S", "CO"];

export interface RegiaoUfs {
  sigla: string;
  nome: string;
  ufs: string[];
}

/** Agrupa as UFs por região (N, NE, SE, S, CO), ignorando UFs sem região. */
export function regioesDe(estados: Estado[]): RegiaoUfs[] {
  const mapa = new Map<string, RegiaoUfs>();
  for (const estado of estados) {
    const regiao = estado.regiao;
    if (!regiao) continue;
    let grupo = mapa.get(regiao.sigla);
    if (!grupo) {
      grupo = { sigla: regiao.sigla, nome: regiao.nome, ufs: [] };
      mapa.set(regiao.sigla, grupo);
    }
    grupo.ufs.push(estado.sigla);
  }
  const posicao = (sigla: string) => {
    const i = ORDEM_REGIOES.indexOf(sigla);
    return i === -1 ? ORDEM_REGIOES.length : i;
  };
  return [...mapa.values()].sort((a, b) => posicao(a.sigla) - posicao(b.sigla));
}

/** Alterna a UF selecionada. Sem múltiplo (v1) sempre substitui pela sigla. */
export function alternarUf(atual: string[], sigla: string, multiplo: boolean): string[] {
  if (!multiplo) return [sigla];
  return atual.includes(sigla) ? atual.filter((u) => u !== sigla) : [...atual, sigla];
}

/**
 * Aplica uma região à seleção de UFs.
 * v1 usa apenas a primeira UF; v2 adiciona as que faltam ou remove todas
 * quando a região já está completamente selecionada (toggle).
 */
export function aplicarRegiao(atual: string[], siglas: string[], multiplo: boolean): string[] {
  if (!multiplo) return siglas.slice(0, 1);
  const completa = siglas.length > 0 && siglas.every((s) => atual.includes(s));
  if (completa) return atual.filter((u) => !siglas.includes(u));
  const faltam = siglas.filter((s) => !atual.includes(s));
  return [...atual, ...faltam];
}

/** Rótulo curto: vazio → "", sigla única, "SP + RJ" ou "BR (27 UFs)" com todas. */
export function rotuloUfs(ufs: string[], total = 27): string {
  if (ufs.length === 0) return "";
  if (ufs.length === 1) return ufs[0]!;
  if (ufs.length === total) return `BR (${total} UFs)`;
  return ufs.join(" + ");
}
