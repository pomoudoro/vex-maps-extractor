/**
 * Estado de navegação e controle de jobs de coleta.
 * Separo do store de consulta (AppStore) pois jobs são um domínio distinto.
 */

import { create } from "zustand";
import type { Job } from "@/api/types";

/** Área do app: explorar coletas, nova pesquisa (coletas) ou comparar. */
export type View = "explorar" | "coletas" | "comparar";

export interface ColetaState {
  /** Área ativa do app (barra "Explorar empresas · Nova pesquisa · Comparar"). */
  view: View;
  setView: (view: View) => void;
  /** Página ativa da área de coletas: "nova" | "historico" | "execucao" */
  aba: "nova" | "historico" | "execucao";
  setAba: (aba: "nova" | "historico" | "execucao") => void;
  /** ID do job em execução/acompanhamento (null quando não há) */
  jobAcompanhado: string | null;
  setJobAcompanhado: (id: string | null) => void;
  /** Toast/avisos temporários da área de coletas */
  aviso: string | null;
  setAviso: (msg: string | null) => void;
  /** "Repetir esta coleta": job de origem e a coleta que ele gerou (para o alerta). */
  repetir: { job: Job; baselineId: string | null } | null;
  /** Abre a Nova pesquisa preenchida com os dados de `job`. */
  repetirColeta: (job: Job, baselineId: string | null) => void;
  limparRepetir: () => void;
  /** Coleta (dataset id) aberta no diálogo "Verificar esta coleta". */
  verificando: string | null;
  setVerificando: (id: string | null) => void;
}

export const inicial = {
  view: "explorar" as View,
  aba: "nova" as const,
  jobAcompanhado: null as string | null,
  aviso: null as string | null,
  repetir: null as { job: Job; baselineId: string | null } | null,
  verificando: null as string | null,
};

export const useColetaStore = create<ColetaState>()((set) => ({
  ...inicial,
  setView: (view) => set({ view }),
  setAba: (aba) => set({ aba }),
  setJobAcompanhado: (id) => set({ jobAcompanhado: id }),
  setAviso: (msg) => set({ aviso: msg }),
  repetirColeta: (job, baselineId) => set({ repetir: { job, baselineId }, view: "coletas", aba: "nova" }),
  limparRepetir: () => set({ repetir: null }),
  setVerificando: (id) => set({ verificando: id }),
}));
