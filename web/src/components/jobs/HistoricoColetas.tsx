import { useMemo } from "react";
import { History, RefreshCw } from "lucide-react";
import { useDatasets, useJobs } from "@/hooks/queries";
import { api } from "@/api/client";
import type { Job } from "@/api/types";
import { JobList } from "./JobList";
import { Button } from "@/components/ui/button";
import { useColetaStore } from "@/state/jobs";
import { useAppStore } from "@/state/store";
import { idColetaExistente } from "./jobStatus";

export function HistoricoColetas() {
  const { data, isLoading, refetch } = useJobs();
  const datasets = useDatasets();
  const setAba = useColetaStore((s) => s.setAba);
  const setView = useColetaStore((s) => s.setView);
  const setJobAcompanhado = useColetaStore((s) => s.setJobAcompanhado);
  const setAviso = useColetaStore((s) => s.setAviso);
  const repetirColeta = useColetaStore((s) => s.repetirColeta);
  const setVerificando = useColetaStore((s) => s.setVerificando);
  const setDataset = useAppStore((s) => s.setDataset);

  const jobs = data?.jobs ?? [];
  const porId = useMemo(() => new Map(jobs.map((j) => [j.id, j])), [jobs]);
  const idsColetas = useMemo(() => new Set((datasets.data ?? []).map((d) => d.id)), [datasets.data]);
  const coleta = (job: Job) => idColetaExistente(job, porId, idsColetas);

  if (isLoading) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center">
        <RefreshCw className="mb-3 size-12 animate-spin text-ink-3" />
        <p className="text-[13px] text-ink-3">Carregando histórico…</p>
      </div>
    );
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-surface">
      <header className="flex shrink-0 items-center justify-between border-b border-line bg-surface px-4 py-3 md:px-6">
        <div className="flex items-center gap-3">
          <div className="grid size-8 place-items-center rounded-lg bg-accent-soft text-accent">
            <History className="size-4.5" />
          </div>
          <div>
            <h2 className="text-[13.5px] font-semibold text-ink">Histórico de coletas</h2>
            <p className="text-[12px] text-ink-2">
              {jobs.length} {jobs.length === 1 ? "coleta" : "coletas"}
            </p>
          </div>
        </div>
        <Button size="sm" variant="ghost" onClick={() => refetch()}>
          <RefreshCw className="mr-1 size-3.5" /> Atualizar
        </Button>
      </header>
      <main className="flex-1 overflow-y-auto p-4 md:p-6">
        <JobList
          jobs={jobs}
          datasets={datasets.data ?? []}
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
              setAviso("Coleta retomada de onde parou.");
            } catch (e: any) {
              setAviso(`Não foi possível continuar: ${e?.message ?? "erro desconhecido"}`);
            }
          }}
          onAbrir={(job) => {
            const id = coleta(job);
            if (!id) return;
            setDataset(id);
            setView("explorar");
          }}
          onRepetir={(job) => repetirColeta(job, job.engine === "v2" ? coleta(job) : null)}
          onVerificar={(job) => {
            const id = coleta(job);
            if (id) setVerificando(id);
          }}
        />
      </main>
    </div>
  );
}
