import { useEffect, useState } from "react";

/** Valor defasado com debounce (busca livre: 350ms evita requisição por tecla). */
export function useDebounced<T>(value: T, delayMs = 350): T {
  const [atual, setAtual] = useState(value);
  useEffect(() => {
    const t = window.setTimeout(() => setAtual(value), delayMs);
    return () => window.clearTimeout(t);
  }, [value, delayMs]);
  return atual;
}
