import { useMemo, useState } from "react";
import { Check, ChevronsUpDown, Search } from "lucide-react";
import type { ValorContagem } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { fmtInt, normLocal } from "@/lib/format";
import { cn } from "@/lib/utils";

/**
 * Multi-seleção facetada: opções do dataset com contagens do universo inteiro
 * (/facets — não muda com os filtros, medida estável). Busca local pelo texto.
 * Multi-valores do MESMO grupo combinam com OU (server: dentro do grupo é OR).
 */
export function FacetMulti({
  label,
  opcoes,
  selecionados,
  onToggle,
  onLimpar,
  dedupeCase = true,
}: {
  label: string;
  opcoes: ValorContagem[];
  selecionados: string[];
  onToggle: (valor: string) => void;
  onLimpar: () => void;
  /**_faceta costuma repetir valores que diferem só em caixa — dedupica mantendo maior contagem */
  dedupeCase?: boolean;
}) {
  const [aberto, setAberto] = useState(false);
  const [busca, setBusca] = useState("");

  const lista = useMemo(() => {
    let base = opcoes;
    if (dedupeCase) {
      const byNorm = new Map<string, ValorContagem>();
      for (const o of opcoes) {
        const k = normLocal(o.valor);
        const prev = byNorm.get(k);
        if (!prev || prev.n < o.n) byNorm.set(k, o);
      }
      base = [...byNorm.values()];
    }
    const t = normLocal(busca);
    const filtrada = t ? base.filter((o) => normLocal(o.valor).includes(t)) : base;
    // selecionados sempre na frente
    const sel = new Set(selecionados);
    return filtrada.sort((a, b) => {
      const as = sel.has(a.valor) ? 0 : 1;
      const bs = sel.has(b.valor) ? 0 : 1;
      return as - bs || b.n - a.n;
    });
  }, [opcoes, busca, selecionados, dedupeCase]);

  const totalSel = selecionados.length;

  return (
    <Popover open={aberto} onOpenChange={setAberto}>
      <PopoverTrigger asChild>
        <Button variant="outline" className="h-8 w-full justify-between font-normal">
          <span className="flex min-w-0 items-center gap-1.5">
            <span className="text-ink-2">{label}</span>
            {totalSel > 0 && (
              <span className="rounded bg-accent-soft px-1.5 text-xs font-semibold text-accent tnum">
                {totalSel}
              </span>
            )}
          </span>
          <ChevronsUpDown className="size-3.5 shrink-0 text-ink-3" />
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-72 p-0">
        <div className="border-b border-line p-2">
          <div className="relative">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-ink-3" />
            <Input
              value={busca}
              onChange={(e) => setBusca(e.target.value)}
              placeholder={`Buscar em ${label.toLowerCase()}…`}
              className="h-7 pl-7.5"
              autoFocus
            />
          </div>
        </div>
        <ScrollArea className="max-h-64">
          <ul className="py-1">
            {lista.map((o) => {
              const ativo = selecionados.includes(o.valor);
              return (
                <li key={o.valor}>
                  <button
                    type="button"
                    onClick={() => onToggle(o.valor)}
                    className={cn(
                      "flex w-full items-center gap-2 px-2.5 py-1.5 text-left hover:bg-subtle",
                      ativo && "bg-accent-soft/60",
                    )}
                  >
                    <Check
                      className={cn(
                        "size-3.5 shrink-0",
                        ativo ? "text-accent" : "opacity-0",
                      )}
                    />
                    <span className="min-w-0 flex-1 truncate text-[12.5px] text-ink">{o.valor}</span>
                    <span className="tnum text-xs text-ink-3">{fmtInt(o.n)}</span>
                  </button>
                </li>
              );
            })}
            {!lista.length && (
              <li className="px-3 py-2 text-[12px] text-ink-3">Sem opções para a busca.</li>
            )}
          </ul>
        </ScrollArea>
        {totalSel > 0 && (
          <div className="flex items-center justify-between border-t border-line px-2.5 py-1.5">
            <span className="text-xs text-ink-3 tnum">{totalSel} selecionado(s)</span>
            <button
              type="button"
              onClick={onLimpar}
              className="text-xs font-medium text-accent hover:underline"
            >
              limpar
            </button>
          </div>
        )}
      </PopoverContent>
    </Popover>
  );
}
