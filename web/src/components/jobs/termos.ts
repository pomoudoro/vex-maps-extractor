/**
 * Regras de múltiplos termos de busca no formulário de coleta.
 * V2 aceita até 8 termos separados por vírgula; v1 aceita apenas um.
 */

export const MAX_TERMOS = 8;
export const MAX_TERMO_CHARS = 100;

/** Divide por vírgula, apara espaços, descarta vazios e deduplica (case-insensitive). */
export function dividirTermos(raw: string): string[] {
  const vistos = new Set<string>();
  const termos: string[] = [];
  for (const parte of raw.split(",")) {
    const termo = parte.trim();
    if (!termo) continue;
    const chave = termo.toLowerCase();
    if (vistos.has(chave)) continue;
    vistos.add(chave);
    termos.push(termo);
  }
  return termos;
}

/** Erro de validação dos termos, ou `null` quando a lista está válida. */
export function validarTermos(raw: string, maxTermos = MAX_TERMOS): string | null {
  const termos = dividirTermos(raw);
  if (termos.length === 0) return "Informe um termo de busca para continuar";
  if (termos.length > maxTermos) {
    return maxTermos === 1
      ? "O motor v1 aceita um único termo de busca"
      : `Use no máximo ${maxTermos} termos de busca`;
  }
  if (termos.some((termo) => termo.length > MAX_TERMO_CHARS)) {
    return `Cada termo deve ter no máximo ${MAX_TERMO_CHARS} caracteres`;
  }
  return null;
}

/** Rótulo curto: vazio → "", um termo → o próprio termo, vários → "3 termos". */
export function rotuloTermos(raw: string): string {
  const termos = dividirTermos(raw);
  if (termos.length === 0) return "";
  if (termos.length === 1) return termos[0]!;
  return `${termos.length} termos`;
}
