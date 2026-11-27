import type { Job } from "@/api/types";
import { fmtInt } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { JobStatusBadge } from "./JobStatusBadge";
import { ehStatusTerminal, podeContinuar, rotuloFase } from "./jobStatus";

export function JobCard({
  job,
  onCancel,
  onAcompanhar,
  onContinuar,
}: {
  job: Job;
  onCancel?: (id: string) => void;
  onAcompanhar?: (id: string) => void;
  onContinuar?: (id: string) => void;
}) {
  const concluida = job.status === "concluida";
  const final = ehStatusTerminal(job.status);

  return (
    <article className="border border-line rounded-lg p-3 bg-surface">
      <div className="flex flex-wrap items-start gap-3 mb-2">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <span className="font-medium text-[13px] text-ink">{job.termo}</span>
            <span className="text-[11px] font-mono text-ink-3">
              {job.engine === "v2" ? `v2 · varredura UF · ${rotuloFase(job.fase)}` : "v1 · cidade única"}
            </span>
          </div>
          <div className="flex items-center gap-2 text-[11.5px] text-ink-3">
            <span>{job.uf}</span>
            {job.cidade && <span>· {job.cidade}</span>}
            {job.createdAt && <span>· {new Date(job.createdAt).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" })}</span>}
          </div>
        </div>
        <JobStatusBadge status={job.status} />
      </div>

      {concluida && job.placeCount !== null && (
        <div className="flex items-center gap-2 text-[12px] text-ink-2 mb-2">
          <span className="font-medium">{fmtInt(job.placeCount)} lugar(es)</span>
          <span className="text-xs">coletados</span>
        </div>
      )}

      <div className="flex items-center justify-between gap-2">
        {job.exitCode !== null && !final && <span className="text-[11px] text-ink-3">código {job.exitCode}</span>}
        {job.error && <span className="text-[11px] text-danger font-medium">{job.error}</span>}
        <div className="flex items-center gap-2">
          {onContinuar && podeContinuar(job) && (
            <Button size="sm" variant="ghost" onClick={() => onContinuar(job.id)}>
              Continuar
            </Button>
          )}
          {onAcompanhar && job.status !== "aguardando" && (
            <Button size="sm" variant="ghost" onClick={() => onAcompanhar(job.id)}>
              Acompanhar
            </Button>
          )}
          {onCancel && !final && (
            <Button size="sm" variant="danger" onClick={() => onCancel(job.id)}>
              Cancelar
            </Button>
          )}
        </div>
      </div>
    </article>
  );
}
