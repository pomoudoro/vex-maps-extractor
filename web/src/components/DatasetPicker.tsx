import { useMemo, useState } from "react";
import { Database, Check, Mail, ShieldCheck } from "lucide-react";
import type { Dataset } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Badge } from "@/components/ui/badge";
import { rotuloAlerta, tituloAlerta } from "@/components/alertaFmt";
import { fmtInt, normLocal } from "@/lib/format";
import { detalheColeta, rotuloColeta, termoDaColeta } from "@/lib/coleta";
import { cn } from "@/lib/utils";

/** Seletor de coleta: nome legível (termo · UF · cidades · data), busca por nome ou id. */
export function DatasetPicker({
  datasets,
  atual,
  onSelect,
  onEnriquecer,
  onVerificar,
}: {
  datasets: Dataset[];
  atual: string;
  onSelect: (id: string) => void;
  onEnriquecer?: () => void;
  onVerificar?: (id: string) => void;
}) {
  const [aberto, setAberto] = useState(false);
  const [busca, setBusca] = useState("");

  const filtrados = useMemo(() => {
    const t = normLocal(busca);
    if (!t) return datasets;
    return datasets.filter((d) => normLocal(`${rotuloColeta(d)} ${d.id}`).includes(t));
  }, [busca, datasets]);

  const atualDs = datasets.find((d) => d.id === atual);

  return (
    <Popover open={aberto} onOpenChange={setAberto}>
      <PopoverTrigger asChild>
        <Button
          variant="chrome"
          className="max-w-[13rem] justify-start gap-2 sm:max-w-60"
          title={atualDs ? `${rotuloColeta(atualDs)} (${detalheColeta(atualDs)})` : "Escolher coleta"}
          aria-label={atualDs ? `Coleta: ${rotuloColeta(atualDs)}. Trocar coleta` : "Escolher coleta"}
        >
          <Database className="size-3.5 text-chrome-muted" />
          <span className="truncate text-[12.5px]">
            {atualDs ? termoDaColeta(atualDs) : atual || "…"}
          </span>
          {atualDs && (
            <Badge tone="dark" size="sm" className="shrink-0">
              {fmtInt(atualDs.total)}
            </Badge>
          )}
        </Button>
      </PopoverTrigger>
      <PopoverContent side="bottom" align="start" className="w-90 p-0">
        <div className="border-b border-line p-2">
          <Input
            value={busca}
            onChange={(e) => setBusca(e.target.value)}
            placeholder="Buscar coleta por termo, estado ou data…"
            autoFocus
          />
        </div>
        <ScrollArea className="max-h-72">
          <ul className="py-1">
            {filtrados.map((d) => {
              const ativo = d.id === atual;
              const alerta = d.alertas?.disparado ? d.alertas : null;
              const rotulo = rotuloAlerta(alerta);
              return (
                <li key={d.id}>
                  <button
                    type="button"
                    onClick={() => {
                      onSelect(d.id);
                      setAberto(false);
                    }}
                    className={cn(
                      "flex w-full items-center gap-2 px-2.5 py-1.5 text-left hover:bg-subtle",
                      ativo && "bg-accent-soft hover:bg-accent-soft",
                    )}
                  >
                    <Check className={cn("size-3.5 shrink-0", ativo ? "text-accent" : "opacity-0")} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[12.5px] font-medium text-ink">
                        {alerta && rotulo && (
                          <span
                            role="img"
                            aria-label={`Alerta: ${rotulo}`}
                            title={tituloAlerta(alerta)}
                            className="mr-1 text-warn"
                          >
                            ⚠
                          </span>
                        )}
                        {termoDaColeta(d)}
                      </span>
                      <span className="block truncate text-xs text-ink-3">
                        {rotuloColeta(d).split(" · ").slice(1).join(" · ") || "—"}
                        <span className="ml-1 font-mono text-[10.5px] opacity-70">{d.id}</span>
                      </span>
                    </span>
                    <Badge tone={ativo ? "accent" : "subtle"} size="sm" className="tnum shrink-0">
                      {fmtInt(d.total)}
                    </Badge>

                  </button>
                </li>
              );
            })}
            {!filtrados.length && (
              <li className="px-3 py-2 text-[12px] text-ink-3">Nenhuma coleta encontrada.</li>
            )}
          </ul>
        </ScrollArea>
        {atual && (onEnriquecer || onVerificar) && (
          <div className="flex flex-col gap-1 border-t border-line p-2">
            {onEnriquecer && (
              <Button
                variant="secondary"
                size="xs"
                className="w-full justify-start gap-2"
                onClick={() => {
                  setAberto(false);
                  onEnriquecer();
                }}
              >
                <Mail />
                Buscar e-mails desta coleta
              </Button>
            )}
            {onVerificar && (
              <Button
                variant="secondary"
                size="xs"
                className="w-full justify-start gap-2"
                onClick={() => {
                  setAberto(false);
                  onVerificar(atual);
                }}
              >
                <ShieldCheck />
                Verificar esta coleta
              </Button>
            )}
          </div>
        )}
        <div className="border-t border-line px-2.5 py-1.5 text-xs text-ink-3">
          {fmtInt(datasets.length)} {datasets.length === 1 ? "coleta salva" : "coletas salvas"} neste computador.
        </div>
      </PopoverContent>
    </Popover>
  );
}
