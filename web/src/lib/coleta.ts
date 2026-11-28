/**
 * Nome legível de uma coleta, o mesmo em todas as telas.
 * "Pizzarias · SP · 645 cidades · 01/11/2026 15:37" (o id fica só nos detalhes).
 * A hora entra porque duas coletas do mesmo termo no mesmo dia são comuns.
 */
import type { Dataset } from "@/api/types";

function data(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return `${d.toLocaleDateString("pt-BR")} ${d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })}`;
}

/** O que foi buscado: termo único, termos juntos ou "(sem termo)". */
export function termoDaColeta(d: Pick<Dataset, "termo" | "termos">): string {
  if (d.termos && d.termos.length > 1) return d.termos.join(", ");
  return d.termo?.trim() || d.termos?.[0] || "(sem termo)";
}

/** "Termo · UF · N cidades · data". */
export function rotuloColeta(
  d: Pick<Dataset, "termo" | "termos" | "uf" | "cidades" | "geradoEm">,
): string {
  const partes = [termoDaColeta(d)];
  if (d.uf) partes.push(d.uf);
  if (d.cidades) partes.push(d.cidades === 1 ? "1 cidade" : `${d.cidades.toLocaleString("pt-BR")} cidades`);
  const quando = data(d.geradoEm);
  if (quando) partes.push(quando);
  return partes.join(" · ");
}

/** Detalhe secundário: total de lugares e o id técnico. */
export function detalheColeta(d: Pick<Dataset, "id" | "total">): string {
  return `${d.total.toLocaleString("pt-BR")} lugares · id ${d.id}`;
}
