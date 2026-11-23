import { useEffect, useState } from "react";

/** matchMedia reativo (sem listener enxiguado: alvo fixo por chamada). */
export function useMedia(query: string): boolean {
  const [match, setMatch] = useState(() =>
    typeof window !== "undefined" ? window.matchMedia(query).matches : false,
  );
  useEffect(() => {
    const mql = window.matchMedia(query);
    setMatch(mql.matches);
    const fn = (e: MediaQueryListEvent) => setMatch(e.matches);
    mql.addEventListener("change", fn);
    return () => mql.removeEventListener("change", fn);
  }, [query]);
  return match;
}

export const isXlQ = "(min-width: 1280px)";
export const isLgQ = "(min-width: 1024px)";
