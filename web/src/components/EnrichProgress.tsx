import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ScrollText, Sparkles } from "lucide-react";
import { api } from "@/api/client";
import type { EnrichJob } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Dialog, DialogCenter } from "@/components/ui/dialog";
import { Tip } from "@/components/ui/tooltip";
import { enrichQk } from "@/hooks/useEnrichJob";
import { fmtInt } from "@/lib/format";
import { cn } from "@/lib/utils";

function etaRestante(job: EnrichJob): string | null {
  const { feitos, total } = job.progresso;
  if (!job.iniciadoEm || feitos <= 0 || total <= feitos) return null;
  const decorrido = Date.now() - new Date(job.iniciadoEm).getTime();
  if (!Number.isFinite(decorrido) || decorrido <= 0) return null;
  const minutos = Math.ceil((decorrido / feitos) * (total - feitos) / 60_000);
  if (!Number.isFinite(minutos)) return null;
  return minutos < 1 ? "falta menos de 1 min" : `faltam ~${minutos} min`;
}

/** Faixa persistente do enriquecimento em execução (ou que falhou). */
export function EnrichProgress({
  job,
  datasetIdAtual,
  onCancelar,
  onTentarNovamente,
}: {
  job: EnrichJob | null;
  datasetIdAtual: string | null;
  onCancelar: () => Promise<void>;
  onTentarNovamente: () => void;
}) {
  const [logAberto, setLogAberto] = useState(false);
  const [cancelando, setCancelando] = useState(false);

  if (!job || (job.status !== "executando" && job.status !== "falhou")) return null;

  const executando = job.status === "executando";
  const outroDataset = job.datasetId !== datasetIdAtual;
  const { feitos, total } = job.progresso;
  const pct = total > 0 ? Math.min(100, Math.round((feitos / total) * 100)) : 0;
  const restante = executando ? etaRestante(job) : null;
  const resumo = job.resumo;

  const cancelar = async () => {
    setCancelando(true);
    try {
      await onCancelar();
    } finally {
      setCancelando(false);
    }
  };

  return (
    <section
      aria-live="polite"
      aria-atomic="false"
      aria-label="Enriquecimento de contatos"
      className={cn(
        "flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1.5 border-b px-3 py-2",
        executando ? "border-accent-line bg-accent-soft/60" : "border-warn-line bg-warn-soft",
      )}
    >
      {executando ? (
        <Sparkles className="size-4 shrink-0 text-accent" aria-hidden />
      ) : (
        <AlertTriangle className="size-4 shrink-0 text-warn" aria-hidden />
      )}

      <span className="text-[12.5px] font-medium text-ink">
        {executando ? "Enriquecendo contatos" : "Enriquecimento falhou"}
      </span>

      <span
        className="max-w-40 truncate text-[11.5px] text-ink-3 tnum"
        title={`Dataset do job: ${job.datasetId}`}
      >
        {job.datasetId}
      </span>

      {executando && (
        <>
          <span className="text-[12px] text-ink-2 tnum">
            {total > 0
              ? `${fmtInt(feitos)} de ${fmtInt(total)} sites`
              : "Preparando sites…"}
          </span>
          <div
            role="progressbar"
            aria-label="Sites enriquecidos"
            aria-valuemin={0}
            aria-valuemax={Math.max(total, 1)}
            aria-valuenow={total > 0 ? Math.min(feitos, total) : 0}
            className="h-1.5 min-w-24 max-w-64 flex-1 overflow-hidden rounded-full bg-line"
          >
            <div
              className="h-full rounded-full bg-accent transition-[width] duration-300"
              style={{ width: `${pct}%` }}
            />
          </div>
          <span className="text-[11.5px] text-ink-3 tnum">{pct}%</span>
          {restante && <span className="text-[11.5px] text-ink-3">{restante}</span>}
        </>
      )}

      {!executando && (
        <span className="min-w-0 text-[12px] text-warn">
          {job.erro ?? "O processo terminou sem concluir."}
        </span>
      )}

      {resumo && (
        <span className="text-[11.5px] text-ink-2 tnum">
          {fmtInt(resumo.com_email ?? 0)} e-mails · {fmtInt(resumo.com_rede ?? 0)} redes ·{" "}
          {fmtInt(resumo.sites_com_erro ?? 0)} falhas
        </span>
      )}

      <div className="ml-auto flex items-center gap-1">
        <Button variant="outline" size="xs" onClick={() => setLogAberto(true)}>
          <ScrollText /> Ver log
        </Button>
        {executando ? (
          <Button variant="danger" size="xs" onClick={cancelar} disabled={cancelando}>
            {cancelando ? "Cancelando…" : "Cancelar"}
          </Button>
        ) : outroDataset ? (
          <Tip
            label={`Este job pertence ao dataset ${job.datasetId}. Selecione esse dataset para tentar novamente.`}
          >
            <span className="inline-flex">
              <Button variant="secondary" size="xs" disabled>
                Tentar novamente
              </Button>
            </span>
          </Tip>
        ) : (
          <Button variant="secondary" size="xs" onClick={onTentarNovamente}>
            Tentar novamente
          </Button>
        )}
      </div>

      <Dialog open={logAberto} onOpenChange={setLogAberto}>
        {logAberto && <LogDialog job={job} />}
      </Dialog>
    </section>
  );
}

function LogDialog({ job }: { job: EnrichJob }) {
  const preRef = useRef<HTMLPreElement>(null);
  const log = useQuery({
    queryKey: enrichQk.log(job.id),
    queryFn: ({ signal }) => api.logEnriquecimento(job.id, 0, 5000, signal),
    refetchInterval: job.status === "executando" ? 1500 : false,
  });

  useEffect(() => {
    const el = preRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [log.data]);

  return (
    <DialogCenter
      title="Log do enriquecimento"
      description="Linhas registradas pelo processo, da mais antiga para a mais recente."
      className="max-w-3xl"
    >
      <div className="min-h-0 flex-1 p-3">
        <pre
          ref={preRef}
          className="max-h-[60vh] min-h-40 overflow-auto rounded-md bg-chrome px-3 py-2 font-mono text-[11px] leading-relaxed whitespace-pre-wrap text-chrome-ink"
        >
          {log.isError
            ? `Erro ao carregar o log: ${log.error.message}`
            : (log.data ?? "Carregando…")}
        </pre>
      </div>
    </DialogCenter>
  );
}
