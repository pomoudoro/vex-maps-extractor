import { BookOpen, Compass } from "lucide-react";
import { DatasetPicker } from "@/components/DatasetPicker";
import { BuscaLivre } from "@/components/BuscaLivre";
import { Tip } from "@/components/ui/tooltip";
import { useDatasets, useHealth } from "@/hooks/queries";
import { useAppStore } from "@/state/store";
import { cn } from "@/lib/utils";
import { useColetaStore } from "@/state/jobs";

/** Barra escura: marca + coleta + busca livre (só no Explorar) + indicadores. */
export function BarraTopo({
  onEnriquecer,
  mostrarBusca = true,
}: {
  onEnriquecer?: () => void;
  /** A busca livre só filtra a lista do Explorar; nas outras áreas fica oculta. */
  mostrarBusca?: boolean;
}) {
  const setVerificando = useColetaStore((s) => s.setVerificando);
  const datasets = useDatasets();
  const health = useHealth();
  const datasetId = useAppStore((s) => s.datasetId);
  const setDataset = useAppStore((s) => s.setDataset);

  return (
    <header
      data-testid="barra-topo"
      className="flex h-auto min-h-12 shrink-0 flex-wrap items-center gap-x-2 gap-y-1 border-b border-black/40 bg-chrome px-3 py-1 md:h-12 md:flex-nowrap md:gap-y-0 md:py-0"
    >
      {/* marca */}
      <div className="flex shrink-0 items-center gap-2 pr-1">
        <span className="grid size-6.5 place-items-center rounded-sm bg-accent">
          <Compass className="size-4 text-white" />
        </span>
        <span className="leading-none">
          <span className="block text-[13px] leading-tight font-semibold tracking-tight text-chrome-ink">
            VEX Maps Extractor
          </span>
          <span className="hidden text-xs text-chrome-muted sm:block">empresas do Google Maps</span>
        </span>
      </div>

      <div className="mx-1 hidden h-6 w-px shrink-0 bg-chrome-3/60 md:block" />

      <DatasetPicker
        datasets={datasets.data ?? []}
        atual={datasetId}
        onSelect={setDataset}
        onEnriquecer={onEnriquecer}
        onVerificar={setVerificando}
      />

      <div className="mx-1 hidden h-6 w-px shrink-0 bg-chrome-3/60 md:block" />

      <div className="flex min-w-0 flex-[1_1_100%] items-center gap-2 md:flex-1 md:basis-0">
        {mostrarBusca ? <BuscaLivre /> : <div className="flex-1" />}

        {/* indicadores */}
        <div className="flex shrink-0 items-center gap-2.5 md:pl-2">
          <Tip
            label={
              health.isError
                ? "Servidor fora do ar: a lista e o mapa não vão atualizar. Rode iniciar.bat de novo."
                : `Servidor conectado · ${health.data?.datasets ?? "?"} coleta(s)`
            }
          >
            <span className="flex items-center gap-1.5" data-testid="saude-api" aria-live="polite" aria-label={health.isError ? "Servidor fora do ar" : "Servidor conectado"}>
              <span
                className={cn(
                  "size-2 rounded-full",
                  health.isError ? "bg-danger" : health.isFetching ? "bg-warn" : "bg-ok",
                )}
              />
              <span className="sr-only sm:not-sr-only sm:text-xs sm:text-chrome-muted">
                {health.isError ? "Desconectado" : "Conectado"}
              </span>
            </span>
          </Tip>
          <Tip label="Documentação da API (para desenvolvedores)">
            <a
              href="/docs"
              target="_blank"
              rel="noreferrer"
              aria-label="Documentação da API (para desenvolvedores)"
              className="hidden rounded-md p-1 text-chrome-muted hover:bg-chrome-2 hover:text-chrome-ink sm:inline-flex"
            >
              <BookOpen className="size-3.5" />
            </a>
          </Tip>
        </div>
      </div>
    </header>
  );
}
