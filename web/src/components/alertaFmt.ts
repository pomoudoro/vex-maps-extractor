/**
 * Formatação pura do alerta pós-coleta — sem React/DOM (testável em node).
 * Alerta ausente, não disparado ou sem mudanças não vira texto: vira null.
 */

import type { AlertasDataset } from "@/api/types";
import { fmtInt } from "@/lib/format";

function contar(n: number, singular: string, plural: string): string {
  return `${fmtInt(n)} ${n === 1 ? singular : plural}`;
}

/** "3 novos · 1 removido"; null quando ausente, não disparado ou sem mudanças. */
export function rotuloAlerta(a?: AlertasDataset | null): string | null {
  if (!a?.disparado) return null;
  const partes: string[] = [];
  if (a.resumo.novos > 0) partes.push(contar(a.resumo.novos, "novo", "novos"));
  if (a.resumo.removidos > 0) {
    partes.push(contar(a.resumo.removidos, "removido", "removidos"));
  }
  return partes.length ? partes.join(" · ") : null;
}

/** "Comparado com batch-SP-a-v2 (mínimo 1)" */
export function tituloAlerta(a: AlertasDataset): string {
  return `Comparado com ${a.baseline} (mínimo ${fmtInt(a.minimo)})`;
}
