/**
 * Estado de navegação e controle de jobs de coleta.
 * Separo do store de consulta (AppStore) pois jobs são um domínio distinto.
 */

import { create } from "zustand";

export interface ColetaState {
  /** Página ativa da área de coletas: "nova" | "historico" | "execucao" */
  aba: "nova" | "historico" | "execucao";
  setAba: (aba: "nova" | "historico" | "execucao") => void;
  /** ID do job em execução/acompanhamento (null quando não há) */
  jobAcompanhado: string | null;
  setJobAcompanhado: (id: string | null) => void;
  /** Toast/avisos temporários da área de coletas */
  aviso: string | null;
  setAviso: (msg: string | null) => void;
}

export const inicial = {
  aba: "nova" as const,
  jobAcompanhado: null as string | null,
  aviso: null as string | null,
};

export const useColetaStore = create<ColetaState>()((set) => ({
  ...inicial,
  setAba: (aba) => set({ aba }),
  setJobAcompanhado: (id) => set({ jobAcompanhado: id }),
  setAviso: (msg) => set({ aviso: msg }),
}));
