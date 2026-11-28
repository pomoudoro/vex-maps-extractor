import { useEffect, useState } from "react";
import { api } from "@/api/client";
import { useJob, useJobLogs } from "@/hooks/queries";
import { useColetaStore } from "@/state/jobs";
import { JobStatusBadge } from "./JobStatusBadge";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { dataHora } from "@/lib/format";
import { Clock, RefreshCw, ExternalLink, StopCircle } from "lucide-react";
import { cn } from "@/lib/utils";
import { ehStatusTerminal, rotuloFase } from "./jobStatus";

interface Props {
  jobId: string;
  onVoltarHistorico: () => void;
}

export function ExecucaoColeta({ jobId, onVoltarHistorico }: Props) {
  const { setJobAcompanhado, setAviso } = useColetaStore();
  const { data: job, isLoading, refetch } = useJob(jobId);
  const { data: logs } = useJobLogs(jobId);
  const [auto, setAuto] = useState(true);

  useEffect(() => {
    if (!job) return;
    if (ehStatusTerminal(job.status)) {
      setJobAcompanhado(null);
      setAviso(null);
    }
  }, [job]);

  const executando =
    job?.status === "executando" ||
    job?.status === "preparando" ||
    job?.status === "finalizando" ||
    job?.status === "aguardando";
  const final = job ? ehStatusTerminal(job.status) : false;
  const iniciado = !!job?.startedAt;

  useEffect(() => {
    if (!auto || !executando) return;
    const t = setInterval(() => refetch(), 5_000);
    return () => clearInterval(t);
  }, [auto, executando, refetch]);

  if (isLoading) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center">
        <Clock className="size-12 text-ink-3 mb-3 animate-spin" />
        <p className="text-[13px] text-ink-3">Carregando coleta…</p>
      </div>
    );
  }
  if (!job) {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center">
        <p className="text-[13px] text-ink-3">Coleta não encontrada.</p>
      </div>
    );
  }

  const proximoJobId = job.proximoJobId;

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-surface">
      <header className="flex shrink-0 border-b border-line bg-chrome px-4 py-3 md:px-6 justify-between items-center">
        <div className="flex items-center gap-3">
          <div className="grid size-8 place-items-center rounded-lg bg-accent text-white">
            <Clock className="size-5" />
          </div>
          <div>
            <span className="block text-[13px] font-semibold text-ink">{job.termo}</span>
            <span className="block text-[12px] text-ink-3">
              {job.engine.toUpperCase()} · {job.uf}{job.cidade ? ` · ${job.cidade}` : ""}
              {job.engine === "v2" ? ` · ${rotuloFase(job.fase)}` : ""}
            </span>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <JobStatusBadge status={job.status} />
          {final && (
            <Button size="sm" variant="ghost" onClick={onVoltarHistorico}>
              Ver histórico <ExternalLink className="ml-1 size-3.5" />
            </Button>
          )}
        </div>
      </header>

      <main className="flex-1 overflow-y-auto p-4 md:p-6 space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
          <Metrica label="Estado" valor={job.status.charAt(0).toUpperCase() + job.status.slice(1)} />
          <Metrica label="Início" valor={iniciado ? dataHora(job.startedAt) : "—"} />
          <Metrica label="Duração" valor={job.startedAt ? tempoDecorrido(job.startedAt, job.finishedAt) : "—"} />
          <Metrica label="Coletados" valor={job.placeCount !== null ? String(job.placeCount) : "—"} />
        </div>

        <Separator />

        <section className="rounded-lg border border-line bg-surface p-0">
          <div className="flex items-center justify-between border-b border-line bg-subtle px-3 py-2">
            <span className="text-[12px] font-medium text-ink-2">Registro da coleta</span>
            <div className="flex items-center gap-2">
              <Button size="sm" variant="ghost" onClick={() => refetch()}>
                <RefreshCw className="size-3.5" />
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setAuto(!auto)}>
                {auto ? "Pausar atualização" : "Atualizar automaticamente"}
              </Button>
            </div>
          </div>
          <div className="p-3 font-mono text-[11px] leading-relaxed overflow-y-auto max-h-[300px] text-ink-2">
            {logs?.logs ?? "Sem logs ainda."}
          </div>
        </section>

        {final && (
          <section className="rounded-lg border border-line bg-surface p-4">
            <div className="flex items-center gap-2 mb-2">
              <span className={cn("size-4 rounded-full", job.status === "concluida" ? "bg-ok" : "bg-danger")} />
              <span className="font-medium text-ink">
                {job.status === "concluida"
                  ? "Coleta concluída com sucesso"
                  : job.status === "falhou"
                    ? "Coleta falhou"
                    : job.status === "cancelada"
                      ? "Coleta cancelada"
                      : job.status === "interrompida"
                        ? "Coleta interrompida"
                        : "Estado da coleta desconhecido"}
              </span>
            </div>
            {job.exitCode !== null && <p className="text-[12px] text-ink-3">Código de saída: {job.exitCode}</p>}
            {job.error && <p className="text-[12px] text-danger">Erro: {job.error}</p>}
            {job.outDir && <p className="text-[12px] text-ink-3 truncate max-w-full">Saída: {job.outDir}</p>}
            {job.enriquecer && <p className="text-[12px] text-ink-3">Ao terminar, busca e-mails e redes sociais</p>}
            <Button size="sm" variant="ghost" onClick={onVoltarHistorico}>
              Abrir histórico
            </Button>
          </section>
        )}

        {job.status === "concluida" && proximoJobId && (
          <section className="rounded-lg border border-accent/30 bg-accent-soft/20 p-3">
            <span className="font-medium text-ink">Completar cidades grandes em seguida</span>
            <p className="text-[12px] text-ink-2 mt-1">
              A busca principal terminou e uma segunda etapa vai completar as cidades com muitos lugares.
            </p>
            <Button size="sm" variant="ghost" onClick={() => setJobAcompanhado(proximoJobId)}>
              Acompanhar a segunda etapa
            </Button>
          </section>
        )}

        {!final && executando && (
          <section className="rounded-lg border border-warn bg-warn-soft p-3">
            <span className="font-medium text-warn">Coleta em andamento</span>
            <p className="text-[12px] text-warn mt-1">
              A página atualiza os logs e o status automaticamente a cada 5 segundos.
            </p>
          </section>
        )}
      </main>

      {executando && !final && (
        <footer className="flex shrink-0 border-t border-line bg-surface px-4 py-3 md:px-6 justify-end gap-2">
          <Button size="sm" variant="danger" onClick={cancelar}>
            <StopCircle className="mr-1 size-3.5" /> Cancelar coleta
          </Button>
        </footer>
      )}
    </div>
  );

  async function cancelar() {
    try {
      const resp = await api.cancelarJob(jobId);
      setAviso(resp.ok ? "Solicitação de cancelamento enviada." : "Não foi possível cancelar.");
    } catch (e: any) {
      setAviso(`Erro ao cancelar: ${e?.message ?? "desconhecido"}`);
    }
  }

  function tempoDecorrido(inicio: string | null, fim: string | null): string {
    if (!inicio) return "—";
    const d1 = new Date(inicio).getTime();
    const d2 = fim ? new Date(fim).getTime() : Date.now();
    const ms = Math.max(0, d2 - d1);
    const s = Math.floor(ms / 1000) % 60;
    const m = Math.floor(ms / 60000) % 60;
    const h = Math.floor(ms / 3600000);
    return h > 0 ? `${h}h ${m}m ${s}s` : `${m}m ${s}s`;
  }

  function Metrica({ label, valor }: { label: string; valor: string | number }) {
    return (
      <div className="rounded-lg border border-line bg-chrome-2 p-3">
        <span className="block text-[11px] text-ink-3">{label}</span>
        <span className="block text-[13px] font-mono font-medium text-ink">{valor}</span>
      </div>
    );
  }
}
