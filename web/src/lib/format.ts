/**
 * Formatação pt-BR — números exatos (plataforma de consulta, sem arredondar
 * o que o dataset já diz). null nunca vira zero: vira "—".
 */

const intFmt = new Intl.NumberFormat("pt-BR");

export function fmtInt(n: number | null | undefined): string {
  return n === null || n === undefined ? "—" : intFmt.format(n);
}

/** Nota no formato exibido pelo Google: 4,9 ( vírgula). */
export function fmtNota(n: number | null | undefined): string {
  return n === null || n === undefined ? "—" : n.toFixed(1).replace(".", ",");
}

/** 12.3 → "12,3 km", null → "—". */
export function fmtKm(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  const v = n >= 100 ? Math.round(n) : Math.round(n * 10) / 10;
  return `${intFmt.format(v).replace(".", ",")} km`;
}

export function fmtCoord(n: number | null | undefined): string {
  return n === null || n === undefined ? "—" : n.toFixed(6);
}

/** Trunca com reticências preservando o fim (endereços longos). */
export function truncFim(s: string | null | undefined, max = 60): string {
  if (!s) return "—";
  if (s.length <= max) return s;
  return `…${s.slice(s.length - max)}`;
}

export function dataHora(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
}

/** Normaliza texto p/ comparação local (espelha server.datasource.norm: NFKD, casefold). */
export function normLocal(s: string): string {
  return s
    .normalize("NFKD")
    .replace(/\p{Diacritic}/gu, "")
    .toLowerCase()
    .trim();
}
