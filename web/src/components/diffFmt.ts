/**
 * Formatação pura do diff entre datasets — sem React/DOM (testável em node).
 * null nunca vira texto vazio: vira "—".
 */

import type { DiffLado } from "@/api/types";
import { fmtInt, fmtNota } from "@/lib/format";

/** Linhas renderizadas por aba antes de resumir o restante. */
export const LIMITE_LINHAS = 200;

/** "batch-SP-a-v2 · 120 lugares" */
export function rotuloLado(lado: DiffLado): string {
  return `${lado.id} · ${fmtInt(lado.total)} lugares`;
}

/** Valor de campo → texto legível (números pt-BR, listas separadas por vírgula). */
export function formatarValor(v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "string") return v.trim() === "" ? "—" : v;
  if (typeof v === "number") {
    if (!Number.isFinite(v)) return "—";
    return Number.isInteger(v) ? fmtInt(v) : fmtNota(v);
  }
  if (typeof v === "boolean") return v ? "sim" : "não";
  if (Array.isArray(v)) {
    const itens = v.map(formatarValor).filter((s) => s !== "—");
    return itens.length ? itens.join(", ") : "—";
  }
  try {
    return JSON.stringify(v) ?? "—";
  } catch {
    return "—";
  }
}

/** Quantas linhas desenhar e, se houver corte, a nota "mostrando 200 de N". */
export function linhasVisiveis(
  total: number,
  limite = LIMITE_LINHAS,
): { visiveis: number; nota: string | null } {
  const n = Math.max(0, Math.trunc(total));
  const max = Math.max(0, Math.trunc(limite));
  const visiveis = Math.min(n, max);
  const nota = n > max ? `mostrando ${fmtInt(max)} de ${fmtInt(n)}` : null;
  return { visiveis, nota };
}
