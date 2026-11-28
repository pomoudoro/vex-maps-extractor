import { useEffect, useState } from "react";
import { Search, X } from "lucide-react";
import { InputChrome } from "@/components/ui/input";
import { useDebounced } from "@/hooks/useDebounced";
import { useAppStore } from "@/state/store";

/**
 * Busca livre (tokens AND no server). Debounce 300ms; Enter força; X limpa.
 * Sincroniza quando a store muda por fora (URL, limpar filtros).
 */
export function BuscaLivre() {
  const storeQ = useAppStore((s) => s.q);
  const setQ = useAppStore((s) => s.setQ);
  const [local, setLocal] = useState(storeQ);
  const debounced = useDebounced(local, 300);

  useEffect(() => setLocal(storeQ), [storeQ]);
  useEffect(() => {
    if (debounced !== storeQ) setQ(debounced);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debounced]);

  return (
    <div className="relative w-full min-w-0 max-w-2xl flex-1">
      <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-chrome-muted" />
      <InputChrome
        value={local}
        onChange={(e) => setLocal(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") setQ(local);
          if (e.key === "Escape") {
            setLocal("");
            setQ("");
          }
        }}
        placeholder="Buscar por nome, endereço, bairro… (Enter aplica)"
        aria-label="Buscar na coleta por nome, endereço, bairro ou categoria"
        spellCheck={false}
        className="pr-8 pl-8"
      />
      {local && (
        <button
          type="button"
          onClick={() => {
            setLocal("");
            setQ("");
          }}
          className="absolute top-1/2 right-1.5 -translate-y-1/2 rounded-md p-0.5 text-chrome-muted hover:bg-chrome-3/60 hover:text-chrome-ink"
          aria-label="Limpar busca"
        >
          <X className="size-3.5" />
        </button>
      )}
    </div>
  );
}
