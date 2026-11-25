/**
 * Sincronização URL ↔ store. Consultas compartilháveis por querystring.
 *
 * Formato (contrato de URL — docs/DESIGN.md):
 *   d = datasetId          cat = categorias ","
 *   q = busca livre        mun = municípios ","
 *   uf = estados (repetível) bai = bairros ","
 *   site|tel|wa|email|social = sim|nao  (só quando filtrado)
 *   sstat  = ativo|parado|erro (só quando filtrado)
 *   smin   = score de contato mínimo 0–100 (só quando filtrado)
 *   nmin|nmax = nota       amin|amax = avaliações
 *   sort   = campo (só se ≠ "avaliacoes")
 *   dir    = asc|desc (só se ≠ "desc")
 *   page   = nº (só se ≠ 1)
 *   view   = 1 quando "só área visível" está ativo
 *   bbox   = minLng,minLat,maxLng,maxLat (só quando view=1)
 *   sel    = placeId selecionado (abre o painel de detalhe)
 *
 * Sempre replaceState (não polui histórico) + suporte a popstate (voltar).
 */

import { create } from "zustand";
import type { Direcao, OrdenarCampo, Presenca, SiteStatus } from "@/api/types";
import { estadoInicial, type QueryState } from "./store";

const CAMPOS_SORT: OrdenarCampo[] = [
  "relevancia", "nome", "nota", "avaliacoes", "endereco", "cidade", "distancia",
  "contato_score",
];

/** --------------------------------------------------------------- */
/** Store de hidratação: controla quando a store aceita a URL.       */
/** --------------------------------------------------------------- */

interface UrlSyncState {
  /** URL já aplicada uma vez — evita que a primeira sincronização apague a URL. */
  hidratado: boolean;
  marcarHidratado: () => void;
}

export const useUrlSync = create<UrlSyncState>()((set) => ({
  hidratado: false,
  marcarHidratado: () => set({ hidratado: true }),
}));

/** --------------------------------------------------------------- */
/** store → URL                                                      */
/** --------------------------------------------------------------- */

const PADRAO_SORT: OrdenarCampo = "avaliacoes";
const PADRAO_DIR: Direcao = "desc";

export function stateToParams(s: QueryState): URLSearchParams {
  const p = new URLSearchParams();
  if (s.datasetId) p.set("d", s.datasetId);
  if (s.q.trim()) p.set("q", s.q.trim());
  if (s.categorias.length) p.set("cat", s.categorias.join(","));
  if (s.municipios.length) p.set("mun", s.municipios.join(","));
  if (s.bairros.length) p.set("bai", s.bairros.join(","));
  for (const uf of s.estados) p.append("uf", uf);
  if (s.hasSite) p.set("site", s.hasSite);
  if (s.hasTelefone) p.set("tel", s.hasTelefone);
  if (s.hasWhatsapp) p.set("wa", s.hasWhatsapp);
  if (s.hasEmail) p.set("email", s.hasEmail);
  if (s.hasSocial) p.set("social", s.hasSocial);
  if (s.siteStatus) p.set("sstat", s.siteStatus);
  if (s.contatoScoreMin !== null) p.set("smin", String(s.contatoScoreMin));
  if (s.notaMin !== null) p.set("nmin", String(s.notaMin));
  if (s.notaMax !== null) p.set("nmax", String(s.notaMax));
  if (s.avMin !== null) p.set("amin", String(s.avMin));
  if (s.avMax !== null) p.set("amax", String(s.avMax));
  if (s.sortCampo !== PADRAO_SORT) p.set("sort", s.sortCampo);
  if (s.sortDir !== PADRAO_DIR) p.set("dir", s.sortDir);
  if (s.page > 1) p.set("page", String(s.page));
  if (s.selPlaceId) p.set("sel", s.selPlaceId);
  if (s.inview) {
    p.set("view", "1");
    if (s.bbox) p.set("bbox", s.bbox);
  }
  return p;
}

export function applyStateToUrl(s: QueryState): void {
  const url = new URL(window.location.href);
  const params = stateToParams(s);
  const qs = params.toString();
  const proximo = `${url.pathname}${qs ? `?${qs}` : ""}${url.hash || ""}`;
  if ((url.search.replace(/^\?/, "") || "") !== (qs || "")) {
    window.history.replaceState(null, "", proximo);
  }
}

/** --------------------------------------------------------------- */
/** URL → store (validação: valor inválido = valor padrão, nunca erro) */
/** --------------------------------------------------------------- */

function lista(v: string | null): string[] {
  if (!v) return [];
  return v.split(",").map((x) => x.trim()).filter(Boolean);
}

function presenca(v: string | null): Presenca | null {
  return v === "sim" || v === "nao" ? v : null;
}

function statusSite(v: string | null): SiteStatus | null {
  return v === "ativo" || v === "parado" || v === "erro" ? v : null;
}

function numero(v: string | null, min: number, max: number | null, inteiro = false): number | null {
  if (v === null || v.trim() === "") return null;
  const n = inteiro ? Number.parseInt(v, 10) : Number.parseFloat(v);
  if (!Number.isFinite(n)) return null;
  if (n < min) return null;
  if (max !== null && n > max) return null;
  return n;
}

function parseBbox(v: string | null): string {
  const partes = (v ?? "").split(",").map((x) => Number.parseFloat(x.trim()));
  if (partes.length !== 4 || partes.some((x) => !Number.isFinite(x))) return "";
  return partes.join(",");
}

export function paramsToState(p: URLSearchParams): QueryState {
  const st: QueryState = { ...estadoInicial };

  const d = p.get("d");
  if (d && d.trim()) st.datasetId = d.trim();

  st.q = p.get("q") ?? "";
  st.categorias = lista(p.get("cat"));
  st.municipios = lista(p.get("mun"));
  st.bairros = lista(p.get("bai"));
  st.estados = [...new Set(p.getAll("uf").flatMap((v) => v.split(",")).map((x) => x.trim().toUpperCase()).filter(Boolean))];

  const sort = p.get("sort") as OrdenarCampo | null;
  st.sortCampo = sort && CAMPOS_SORT.includes(sort) ? sort : PADRAO_SORT;
  const dir = p.get("dir") as Direcao | null;
  st.sortDir = dir === "asc" ? "asc" : PADRAO_DIR;

  st.hasSite = presenca(p.get("site"));
  st.hasTelefone = presenca(p.get("tel"));
  st.hasWhatsapp = presenca(p.get("wa"));
  st.hasEmail = presenca(p.get("email"));
  st.hasSocial = presenca(p.get("social"));
  st.siteStatus = statusSite(p.get("sstat"));
  st.contatoScoreMin = numero(p.get("smin"), 0, 100, true);

  st.notaMin = numero(p.get("nmin"), 0, 5);
  st.notaMax = numero(p.get("nmax"), 0, 5);
  st.avMin = numero(p.get("amin"), 0, null, true);
  st.avMax = numero(p.get("amax"), 0, null, true);

  const page = numero(p.get("page"), 1, null, true);
  st.page = page && page >= 1 ? page : 1;
  st.selPlaceId = p.get("sel") || null;

  const view = p.get("view");
  st.inview = view === "1" || view === "true";
  const bbox = parseBbox(p.get("bbox"));
  st.bbox = st.inview && bbox ? bbox : "";

  return st;
}

/** Popula a store com a URL corrente (chamado no boot da App). */
export function hidratarDaUrl(): QueryState {
  const params = new URLSearchParams(window.location.search);
  const st = paramsToState(params);
  useUrlSync.getState().marcarHidratado();
  return st;
}
