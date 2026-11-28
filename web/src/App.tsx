import { useEffect, useState, type ReactNode } from "react";
import { GitCompare, Map as MapIcon, ScrollText } from "lucide-react";
import { BarraTopo } from "@/components/BarraTopo";
import { PainelFiltros } from "@/components/PainelFiltros";
import { ListaResultados } from "@/components/ListaResultados";
import { Mapa } from "@/components/Mapa";
import { DetalheLugar } from "@/components/DetalheLugar";
import { EnrichDialog } from "@/components/EnrichDialog";
import { EnrichProgress } from "@/components/EnrichProgress";
import { Dialog, DialogPanel } from "@/components/ui/dialog";
import { Toaster } from "@/components/ui/toast";
import { Button } from "@/components/ui/button";
import { useDatasets } from "@/hooks/queries";
import { useEnrichJob } from "@/hooks/useEnrichJob";
import { isLgQ, isXlQ, useMedia } from "@/hooks/useMedia";
import {
  applyStateToUrl,
  hidratarDaUrl,
  paramsToState,
} from "@/state/url";
import { useAppStore } from "@/state/store";
import { cn } from "@/lib/utils";
import { CentralColetas } from "@/components/jobs/CentralColetas";
import { Comparar } from "@/components/Comparar";
import { useColetaStore } from "@/state/jobs";
import { VerificarDialog } from "@/components/VerificarDialog";

type Aba = "lista" | "mapa";

export default function App() {
  const isXl = useMedia(isXlQ);
  const isLg = useMedia(isLgQ);
  const [aba, setAba] = useState<Aba>("lista");
  const [filtrosSheet, setFiltrosSheet] = useState(false);
  const view = useColetaStore((s) => s.view);
  const setView = useColetaStore((s) => s.setView);
  const [enrichAberto, setEnrichAberto] = useState(false);
  const datasets = useDatasets();
  const enrich = useEnrichJob();

  const abrirEnriquecimento = () => {
    enrich.limparErro();
    setEnrichAberto(true);
  };

  /* boot: URL → store, popstate (voltar/avançar), store → URL */
  useEffect(() => {
    useAppStore.setState(hidratarDaUrl());
    const pop = () =>
      useAppStore.setState(paramsToState(new URLSearchParams(window.location.search)));
    window.addEventListener("popstate", pop);
    return () => window.removeEventListener("popstate", pop);
  }, []);

  useEffect(() => useAppStore.subscribe((s) => applyStateToUrl(s)), []);

  /* dataset inicial: URL `d` > consolidado > primeiro.
     (trocar dataset pelo seletor já reseta selPlaceId dentro de setDataset) */
  const datasetId = useAppStore((s) => s.datasetId);
  useEffect(() => {
    if (!datasets.data) return;
    const ids = new Set(datasets.data.map((d) => d.id));
    if (datasetId && !ids.has(datasetId)) {
      useAppStore.getState().setDataset("");
      return;
    }
    if (!datasetId && datasets.data.length) {
      const pref = datasets.data.find((d) => d.consolidado) ?? datasets.data[0];
      if (pref) useAppStore.getState().setDataset(pref.id);
    }
  }, [datasetId, datasets.data]);

  const semDesktop = !isXl && !isLg;

  let conteudo: ReactNode;
  if (view === "coletas") {
    conteudo = (
      <div className="flex min-h-0 flex-1 flex-col">
        <CentralColetas />
      </div>
    );
  } else if (view === "comparar") {
    conteudo = (
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto">
        <Comparar />
      </div>
    );
  } else if (datasets.isLoading) {
    conteudo = (
      <div className="flex min-h-0 flex-1 items-center justify-center text-ink-3">Carregando...</div>
    );
  } else if (datasetId && !(datasets.data?.some((d) => d.id === datasetId))) {
    conteudo = (
      <div className="flex min-h-0 flex-1 items-center justify-center text-ink-3">Carregando...</div>
    );
  } else if ((datasets.data?.length ?? 0) === 0) {
    conteudo = (
      <div className="flex min-h-0 flex-1 items-center justify-center p-6">
        <div className="max-w-md text-center space-y-3">
          <h2 className="text-[18px] font-semibold text-ink">Nenhuma coleta disponível</h2>
          <p className="text-[13px] text-ink-2">
            Ainda não há nenhuma coleta neste computador. Comece pela Nova pesquisa: escolha o que buscar e onde.
          </p>
          <Button
            onClick={() => {
              setView("coletas");
              useColetaStore.getState().setAba("nova");
            }}
          >
            Nova pesquisa
          </Button>
        </div>
      </div>
    );
  } else {
    conteudo = (
      <main className="relative min-h-0 flex-1 overflow-hidden">
        <div className="absolute inset-0 flex">
          {/* coluna filtros — só xl */}
          <aside
            data-testid="painel-filtros"
            className={cn(
              "min-h-0 shrink-0 border-r border-line bg-surface",
              isXl ? "flex w-[292px]" : "hidden",
            )}
          >
            <PainelFiltros />
          </aside>

          {/* coluna lista — xl/lg larguras fixas, mobile 100% ou oculta */}
          <section
            data-testid="painel-lista"
            className={cn(
              "relative min-h-0 shrink-0 border-r border-line bg-surface",
              isXl ? "w-[368px]" : isLg ? "w-[400px]" : "w-full",
              semDesktop && aba !== "lista" && "hidden",
            )}
          >
            <ListaResultados
              onAbrirFiltros={() => setFiltrosSheet(true)}
              onEnriquecer={abrirEnriquecimento}
            />
          </section>

          {/* mapa — resto */}
          <section
            data-testid="painel-mapa"
            className={cn("relative min-h-0 flex-1", semDesktop && aba !== "mapa" && "hidden")}
          >
            <Mapa hidden={semDesktop && aba !== "mapa"} />
          </section>
        </div>
      </main>
    );
  }

  return (
    <div className="flex h-full flex-col">
      <BarraTopo onEnriquecer={abrirEnriquecimento} mostrarBusca={view === "explorar"} />

      {/* seletor de funcionalidade: Pesquisar / Explorar */}
      <nav
        data-testid="nav-funcao"
        className="flex h-10 shrink-0 border-b border-line bg-surface items-center px-3 gap-4"
        aria-label="Funcionalidade"
      >
        {(
          [
            { id: "explorar", t: "Explorar empresas", Ic: MapIcon },
            { id: "coletas", t: "Nova pesquisa", Ic: ScrollText },
            { id: "comparar", t: "Comparar", Ic: GitCompare },
          ] as const
        ).map(({ id, t, Ic }) => (
          <button
            key={id}
            type="button"
            aria-current={view === id ? "true" : undefined}
            onClick={() => {
              setView(id);
              if (id === "coletas") useColetaStore.getState().setAba("nova");
            }}
            className={cn(
              "flex items-center gap-1.5 rounded-md px-3 py-1.5 text-[12.5px] font-medium transition-colors",
              view === id ? "bg-accent text-accent-foreground" : "text-ink-2 hover:bg-subtle",
            )}
          >
            <Ic className="size-4" /> {t}
          </button>
        ))}
      </nav>

      {/* faixa persistente do enriquecimento (se houver job em execução/falho) */}
      <EnrichProgress
        job={enrich.job}
        datasetIdAtual={datasetId || null}
        onCancelar={enrich.cancelar}
        onTentarNovamente={abrirEnriquecimento}
      />

      {conteudo}

      {/* abas mobile (só quando explorando) */}
      {view === "explorar" && (
        <nav
          className={cn(
            "flex h-11 shrink-0 items-stretch border-t border-line bg-surface lg:hidden",
          )}
          aria-label="Alternar lista e mapa"
        >
          {(
            [
              { id: "lista", t: "Lista", Ic: ScrollText },
              { id: "mapa", t: "Mapa", Ic: MapIcon },
            ] as const
          ).map(({ id, t, Ic }) => (
            <button
              key={id}
              type="button"
              aria-current={aba === id ? "true" : undefined}
              onClick={() => setAba(id)}
              className={cn(
                "flex flex-1 items-center justify-center gap-1.5 text-[12.5px] font-medium transition-colors",
                aba === id ? "bg-accent-soft text-accent" : "text-ink-2 hover:bg-subtle",
              )}
            >
              <Ic className="size-4" /> {t}
            </button>
          ))}
        </nav>
      )}

      {/* detalhe do lugar (drawer global) */}
      <DetalheLugar onEnriquecer={abrirEnriquecimento} />

      {/* enriquecimento de contatos (dataset inteiro) */}
      <EnrichDialog
        open={enrichAberto}
        onOpenChange={(o) => {
          enrich.limparErro();
          setEnrichAberto(o);
        }}
        datasetId={datasetId || null}
        onIniciar={enrich.iniciar}
        carregando={enrich.carregando}
        erro={enrich.erro}
      />

      {/* verificar coleta (do seletor do topo ou do Histórico) */}
      <VerificarDialog />

      {/* filtros em telas menores (sheet) */}
      <Dialog open={filtrosSheet} onOpenChange={setFiltrosSheet}>
        {filtrosSheet && (
          <DialogPanel side="left" title="Filtros" className="max-w-[340px]">
            <div className="flex min-h-0 flex-1 flex-col pt-10">
              <PainelFiltros />
            </div>
          </DialogPanel>
        )}
      </Dialog>

      {/* toasts globais: enriquecimento, exportação, cópia */}
      <Toaster />
    </div>
  );
}
