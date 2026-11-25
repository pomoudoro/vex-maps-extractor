/**
 * Constrói as queries da API (client.ts, snake_case) a partir do estado da
 * store — única fonte da verdade para lista e mapa, garantindo que os dois
 * lados consultem o MESMO subconjunto de dados.
 *
 * Regras: nulls/defaults saem da query; bbox só entra quando "só área
 * visível" está ativo (marks nunca pagina; places remete paginação ao server).
 */

import { type PlacesQuery } from "@/api/client";
import { PAGE_SIZE, type QueryState } from "./store";

export function toPlacesQuery(s: QueryState): PlacesQuery {
  return {
    q: s.q.trim() || undefined,
    categoria: s.categorias.length ? s.categorias : undefined,
    municipio: s.municipios.length ? s.municipios : undefined,
    bairro: s.bairros.length ? s.bairros : undefined,
    estado: s.estados.length ? s.estados : undefined,
    has_site: s.hasSite ?? undefined,
    has_telefone: s.hasTelefone ?? undefined,
    has_whatsapp: s.hasWhatsapp ?? undefined,
    has_email: s.hasEmail ?? undefined,
    has_social: s.hasSocial ?? undefined,
    site_status: s.siteStatus ?? undefined,
    contato_score_min: s.contatoScoreMin ?? undefined,
    nota_min: s.notaMin ?? undefined,
    nota_max: s.notaMax ?? undefined,
    av_min: s.avMin ?? undefined,
    av_max: s.avMax ?? undefined,
    bbox: s.inview && s.bbox ? s.bbox : undefined,
    ordenar: s.sortCampo,
    dir: s.sortDir,
    page: s.page,
    page_size: PAGE_SIZE,
  };
}

/** Mapa: mesmos filtros, sem paginação/ordenação (server aplica cap). */
export function toMarksQuery(s: QueryState): PlacesQuery {
  return {
    q: s.q.trim() || undefined,
    categoria: s.categorias.length ? s.categorias : undefined,
    municipio: s.municipios.length ? s.municipios : undefined,
    bairro: s.bairros.length ? s.bairros : undefined,
    estado: s.estados.length ? s.estados : undefined,
    has_site: s.hasSite ?? undefined,
    has_telefone: s.hasTelefone ?? undefined,
    has_whatsapp: s.hasWhatsapp ?? undefined,
    has_email: s.hasEmail ?? undefined,
    has_social: s.hasSocial ?? undefined,
    site_status: s.siteStatus ?? undefined,
    contato_score_min: s.contatoScoreMin ?? undefined,
    nota_min: s.notaMin ?? undefined,
    nota_max: s.notaMax ?? undefined,
    av_min: s.avMin ?? undefined,
    av_max: s.avMax ?? undefined,
    bbox: s.inview && s.bbox ? s.bbox : undefined,
  };
}

/**
 * Estado vazio de consulta? Usado para saber se o dataset é visto "do zero".
 */
export function consultaVazia(s: QueryState): boolean {
  return (
    !s.q.trim() &&
    !s.categorias.length &&
    !s.municipios.length &&
    !s.bairros.length &&
    !s.estados.length &&
    s.hasSite === null &&
    s.hasTelefone === null &&
    s.hasWhatsapp === null &&
    s.hasEmail === null &&
    s.hasSocial === null &&
    s.siteStatus === null &&
    s.contatoScoreMin === null &&
    s.notaMin === null &&
    s.notaMax === null &&
    s.avMin === null &&
    s.avMax === null &&
    !(s.inview && s.bbox)
  );
}
