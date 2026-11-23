import { X } from "lucide-react";
import { chipsAtivos, useAppStore } from "@/state/store";
import { cn } from "@/lib/utils";

/** Chips dos filtros ativos + "limpar". Fica acima da lista. */
export function ChipsFiltros() {
  const st = useAppStore();
  const chips = chipsAtivos(st);
  if (!chips.length) return null;

  return (
    <div
      data-testid="chips-filtros"
      className="flex flex-wrap items-center gap-1.5 border-b border-line bg-subtle/60 px-3 py-1.5"
    >
      <span className="mr-0.5 text-xs font-medium tracking-wide text-ink-3 uppercase">
        Filtros
      </span>
      {chips.map((c) => (
        <button
          key={c.id}
          type="button"
          onClick={c.limpar}
          className={cn(
            "inline-flex h-5 items-center gap-1 rounded-md border border-accent-line bg-accent-soft pr-1 pl-1.5",
            "text-xs font-medium text-accent hover:border-accent hover:bg-white",
          )}
          title={`Remover filtro: ${c.label}`}
        >
          {c.label}
          <X className="size-3 opacity-70" />
        </button>
      ))}
      <button
        type="button"
        onClick={st.limparFiltros}
        className={cn(
          "ml-0.5 inline-flex h-5 items-center gap-0.5 rounded-md px-1.5",
          "text-xs font-medium text-ink-3 hover:bg-line/60 hover:text-ink-2",
        )}
      >
        <X className="size-3" /> limpar
      </button>
    </div>
  );
}
