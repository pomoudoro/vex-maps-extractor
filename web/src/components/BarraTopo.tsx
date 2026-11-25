import { Compass } from "lucide-react";
import { DatasetPicker } from "@/components/DatasetPicker";
import { BuscaLivre } from "@/components/BuscaLivre";
import { Tip } from "@/components/ui/tooltip";
import { useDatasets, useHealth } from "@/hooks/queries";
import { useAppStore } from "@/state/store";
import { cn } from "@/lib/utils";

/** Barra escura: marca + dataset + busca livre + indicadores. */
export function BarraTopo({ onEnriquecer }: { onEnriquecer?: () => void }) {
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
          <span className="hidden text-xs text-chrome-muted sm:block">exploração e coletas</span>
        </span>
      </div>

      <div className="mx-1 hidden h-6 w-px shrink-0 bg-chrome-3/60 md:block" />

      <DatasetPicker
        datasets={datasets.data ?? []}
        atual={datasetId}
        onSelect={setDataset}
        onEnriquecer={onEnriquecer}
      />

      <div className="mx-1 hidden h-6 w-px shrink-0 bg-chrome-3/60 md:block" />

      <div className="flex min-w-0 flex-[1_1_100%] items-center gap-2 md:flex-1 md:basis-0">
        <BuscaLivre />

        {/* indicadores */}
        <div className="flex shrink-0 items-center gap-2.5 md:pl-2">
          <Tip
            label={
              health.isError
                ? "API offline — o mapa/lista não vão atualizar"
                : `API no ar · ${health.data?.datasets ?? "?"} dataset(s) · ${health.data?.versao ?? ""}`
            }
          >
            <span className="flex items-center gap-1.5" data-testid="saude-api" aria-live="polite" aria-label="Status da API">
              <span
                className={cn(
                  "size-2 rounded-full",
                  health.isError ? "bg-danger" : health.isFetching ? "bg-warn" : "bg-ok",
                )}
              />
              <span className="sr-only sm:not-sr-only sm:text-xs sm:text-chrome-muted">API</span>
            </span>
          </Tip>
          <a
            href="/docs"
            target="_blank"
            rel="noreferrer"
            className="hidden rounded-md px-1.5 py-1 text-xs text-chrome-muted hover:bg-chrome-2 hover:text-chrome-ink sm:inline-flex"
          >
            API docs
          </a>
        </div>
      </div>
    </header>
  );
}
