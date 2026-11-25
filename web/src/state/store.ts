/**
 * Fonte única de estado de consulta (lista, filtros e mapa).
 * Sincronizado com a URL por `url.ts` — consultas ficam compartilháveis.
 */

import { create } from "zustand";
import type { Direcao, OrdenarCampo, Presenca, SiteStatus } from "@/api/types";

export const PAGE_SIZE = 50;

export interface QueryState {
  datasetId: string;
  q: string;
  categorias: string[];
  municipios: string[];
  bairros: string[];
  estados: string[];
  hasSite: Presenca | null;
  hasTelefone: Presenca | null;
  hasWhatsapp: Presenca | null;
  hasEmail: Presenca | null;
  hasSocial: Presenca | null;
  siteStatus: SiteStatus | null;
  contatoScoreMin: number | null;
  notaMin: number | null;
  notaMax: number | null;
  avMin: number | null;
  avMax: number | null;
  sortCampo: OrdenarCampo;
  sortDir: Direcao;
  page: number;
  /** "somente área visível": aplica o bbox do mapa como filtro */
  inview: boolean;
  /** bbox corrente do mapa ("&lt;minLng&gt;,&lt;minLat&gt;,&lt;maxLng&gt;,&lt;maxLat&gt;") — alimentado pelo moveend */
  bbox: string;
  selPlaceId: string | null;
}

interface Actions {
  setDataset: (id: string) => void;
  setQ: (q: string) => void;
  toggleCategoria: (valor: string) => void;
  toggleMunicipio: (valor: string) => void;
  toggleBairro: (valor: string) => void;
  toggleEstado: (uf: string) => void;
  setPresenca: (
    campo: "hasSite" | "hasTelefone" | "hasWhatsapp" | "hasEmail" | "hasSocial",
    valor: Presenca | null,
  ) => void;
  setSiteStatus: (status: SiteStatus | null) => void;
  setContatoScoreMin: (min: number | null) => void;
  setNota: (min: number | null, max: number | null) => void;
  setAv: (min: number | null, max: number | null) => void;
  setSort: (campo: OrdenarCampo, dir?: Direcao) => void;
  setPage: (page: number) => void;
  setInview: (on: boolean) => void;
  setBbox: (bbox: string) => void;
  select: (placeId: string | null) => void;
  limparFiltros: () => void;
}

export type AppStore = QueryState & Actions;

/** Estado de consulta padrão — exportado para boot da URL e para os testes. */
export const estadoInicial: QueryState = {
  datasetId: "",
  q: "",
  categorias: [],
  municipios: [],
  bairros: [],
  estados: [],
  hasSite: null,
  hasTelefone: null,
  hasWhatsapp: null,
  hasEmail: null,
  hasSocial: null,
  siteStatus: null,
  contatoScoreMin: null,
  notaMin: null,
  notaMax: null,
  avMin: null,
  avMax: null,
  sortCampo: "avaliacoes",
  sortDir: "desc",
  page: 1,
  inview: false,
  bbox: "",
  selPlaceId: null,
};

export const useAppStore = create<AppStore>((set, get) => ({
  ...estadoInicial,
  setDataset: (id) => {
    const atual = get().datasetId;
    if (atual === id) return;
    set({ ...estadoInicial, datasetId: id });
  },
  setQ: (q) => set({ q, page: 1 }),
  toggleCategoria: (valor) =>
    set((s) => ({
      categorias: s.categorias.includes(valor)
        ? s.categorias.filter((x) => x !== valor)
        : [...s.categorias, valor],
      page: 1,
    })),
  toggleMunicipio: (valor) =>
    set((s) => ({
      municipios: s.municipios.includes(valor)
        ? s.municipios.filter((x) => x !== valor)
        : [...s.municipios, valor],
      page: 1,
    })),
  toggleBairro: (valor) =>
    set((s) => ({
      bairros: s.bairros.includes(valor)
        ? s.bairros.filter((x) => x !== valor)
        : [...s.bairros, valor],
      page: 1,
    })),
  setPresenca: (campo, valor) => set({ [campo]: valor, page: 1 } as Partial<AppStore>),
  setSiteStatus: (status) => set({ siteStatus: status, page: 1 }),
  setContatoScoreMin: (min) => set({ contatoScoreMin: min, page: 1 }),
  setNota: (min, max) => set({ notaMin: min, notaMax: max, page: 1 }),
  setAv: (min, max) => set({ avMin: min, avMax: max, page: 1 }),
  setSort: (campo, dir) =>
    set((s) => ({
      sortCampo: campo,
      sortDir: dir ?? (campo === s.sortCampo ? (s.sortDir === "asc" ? "desc" : "asc") : "desc"),
      page: 1,
    })),
  setPage: (page) => set({ page: Math.max(1, page) }),
  setInview: (on) => set({ inview: on, page: 1 }),
  setBbox: (bbox) => set({ bbox }),
  select: (placeId) => set({ selPlaceId: placeId }),
  toggleEstado: (uf) =>
    set((s) => {
      const v = uf.trim().toUpperCase();
      if (!v) return {};
      const tem = s.estados.includes(v);
      return {
        estados: tem ? s.estados.filter((x) => x !== v) : [...s.estados, v],
        page: 1,
      };
    }),
  limparFiltros: () =>
    set({
      q: "",
      categorias: [],
      municipios: [],
      bairros: [],
      estados: [],
      hasSite: null,
      hasTelefone: null,
      hasWhatsapp: null,
      hasEmail: null,
      hasSocial: null,
      siteStatus: null,
      contatoScoreMin: null,
      notaMin: null,
      notaMax: null,
      avMin: null,
      avMax: null,
      page: 1,
    }),
}));

/** Patches de um chip: mudança de filtro volta para a página 1. */
function patch(partial: Partial<AppStore>) {
  useAppStore.setState({ ...partial, page: 1 });
}

/** Lista de filtros ativos, para chips individuais. */
export interface FiltroChip {
  id: string;
  label: string;
  limpar: () => void;
}

export function chipsAtivos(s: QueryState): FiltroChip[] {
  const chips: FiltroChip[] = [];
  if (s.q) chips.push({
    id: "q", label: `"${s.q}"`,
    limpar: () => useAppStore.setState({ q: "", page: 1 }),
  });
  for (const c of s.categorias) chips.push({
    id: `cat:${c}`, label: c, limpar: () => patch({ categorias: remove(s.categorias, c) }),
  });
  for (const m of s.municipios) chips.push({
    id: `mun:${m}`, label: m, limpar: () => patch({ municipios: remove(s.municipios, m) }),
  });
  for (const b of s.bairros) chips.push({
    id: `bai:${b}`, label: b, limpar: () => patch({ bairros: remove(s.bairros, b) }),
  });
  for (const uf of s.estados) chips.push({
    id: `uf:${uf}`, label: `UF ${uf}`, limpar: () => patch({ estados: remove(s.estados, uf) }),
  });
  if (s.hasSite) chips.push({ id: "site", label: s.hasSite === "sim" ? "Com site" : "Sem site", limpar: () => patch({ hasSite: null }) });
  if (s.hasTelefone) chips.push({ id: "tel", label: s.hasTelefone === "sim" ? "Com telefone" : "Sem telefone", limpar: () => patch({ hasTelefone: null }) });
  if (s.hasWhatsapp) chips.push({ id: "wa", label: s.hasWhatsapp === "sim" ? "Com WhatsApp" : "Sem WhatsApp", limpar: () => patch({ hasWhatsapp: null }) });
  if (s.hasEmail) chips.push({ id: "email", label: s.hasEmail === "sim" ? "Com e-mail" : "Sem e-mail", limpar: () => patch({ hasEmail: null }) });
  if (s.hasSocial) chips.push({ id: "social", label: s.hasSocial === "sim" ? "Com rede social" : "Sem rede social", limpar: () => patch({ hasSocial: null }) });
  if (s.siteStatus) chips.push({ id: "sstat", label: `Site ${s.siteStatus}`, limpar: () => patch({ siteStatus: null }) });
  if (s.contatoScoreMin !== null) chips.push({ id: "smin", label: `Score ≥ ${s.contatoScoreMin}`, limpar: () => patch({ contatoScoreMin: null }) });
  if (s.notaMin !== null || s.notaMax !== null) chips.push({
    id: "nota",
    label: `Nota ${s.notaMin ?? "0"}–${s.notaMax ?? "5"}`,
    limpar: () => patch({ notaMin: null, notaMax: null }),
  });
  if (s.avMin !== null || s.avMax !== null) chips.push({
    id: "av",
    label: `Avaliações ${s.avMin ?? "0"}–${s.avMax ?? "∞"}`,
    limpar: () => patch({ avMin: null, avMax: null }),
  });
  if (s.inview) chips.push({ id: "inview", label: "Só área visível", limpar: () => patch({ inview: false }) });
  return chips;
}

function remove(arr: string[], x: string): string[] {
  return arr.filter((v) => v !== x);
}

export const semFiltroAtivo = (s: QueryState): boolean =>
  !s.q && !s.categorias.length && !s.municipios.length && !s.bairros.length &&
  !s.estados.length &&
  !s.hasSite && !s.hasTelefone && !s.hasWhatsapp && !s.hasEmail && !s.hasSocial &&
  !s.siteStatus && s.contatoScoreMin === null &&
  s.notaMin === null && s.notaMax === null && s.avMin === null && s.avMax === null && !s.inview;
