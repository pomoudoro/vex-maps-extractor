import { useJobs } from "@/hooks/queries";
import { api } from "@/api/client";
import { JobList } from "./JobList";
import { Button } from "@/components/ui/button";
import { RefreshCw } from "lucide-react";
import { useColetaStore } from "@/state/jobs";

export function HistoricoColetas() {
  const { data, isLoading, refetch } = useJobs();
  const setAba = useColetaStore((s) => s.setAba);
  const setJobAcompanhado = useColetaStore((s) => s.setJobAcompanhado);
  const setAviso = useColetaStore((s) => s.setAviso);

  if (isLoading) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center">
        <RefreshCw className="size-12 text-ink-3 mb-3 animate-spin" />
        <p className="text-[13px] text-ink-3">Carregando histórico…</p>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col bg-surface">
      <header className="flex shrink-0 border-b border-line bg-chrome px-4 py-3 md:px-6 justify-between items-center">
        <div className="flex items-center gap-3">
          <div className="grid size-8 place-items-center rounded-lg bg-accent text-white">
            <RefreshCw className="size-5" />
          </div>
          <div>
            <span className="block text-[13px] font-semibold text-ink">Histórico de coletas</span>
            <span className="block text-[12px] text-ink-3">
              {data?.jobs.length ?? 0} coleta(s) registrada(s)
            </span>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Button size="sm" variant="ghost" onClick={() => refetch()}>
            <RefreshCw className="mr-1 size-3.5" /> Atualizar
          </Button>
        </div>
      </header>
      <main className="flex-1 overflow-y-auto p-4 md:p-6">
        {data ? (
          <JobList
            jobs={data.jobs}
            onCancel={async (id) => {
              try {
                await api.cancelarJob(id);
              } catch {
                /* erro silencioso; o refetch abaixo atualiza o estado */
              }
              refetch();
            }}
            onAcompanhar={(id) => {
              setJobAcompanhado(id);
              setAba("execucao");
            }}
            onContinuar={async (id) => {
              try {
                const novo = await api.continuarJob(id);
                setJobAcompanhado(novo.id);
                setAba("execucao");
                setAviso(`Tiling iniciado a partir da coleta ${id} — acompanhando na execução.`);
              } catch (e: any) {
                setAviso(`Não foi possível continuar: ${e?.message ?? "erro desconhecido"}`);
              }
            }}
          />
        ) : null}
      </main>
    </div>
  );
}
