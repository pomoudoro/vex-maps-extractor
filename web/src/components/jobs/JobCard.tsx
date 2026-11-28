import type { Job } from "@/api/types";
import { fmtInt } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { JobStatusBadge } from "./JobStatusBadge";
import { ehStatusTerminal, escopoDoJob, podeContinuar, rotuloFase } from "./jobStatus";

export interface AcoesColeta {
  onCancel?: (id: string) => void;
  onAcompanhar?: (id: string) => void;
  onContinuar?: (id: string) => void;
  onAbrir?: (job: Job) => void;
  onRepetir?: (job: Job) => void;
  onVerificar?: (job: Job) => void;
}

export function JobCard({
  job,
  totalColeta,
  temColeta,
  onCancel,
  onAcompanhar,
  onContinuar,
  onAbrir,
  onRepetir,
  onVerificar,
}: {
  job: Job;
  /** Total de lugares da coleta que o job gerou (lido da coleta, não do registro do job). */
  totalColeta?: number | null;
  /** A coleta deste job existe e pode ser aberta. */
  temColeta?: boolean;
} & AcoesColeta) {
  const final = ehStatusTerminal(job.status);
  const total = totalColeta ?? (job.status === "concluida" ? job.placeCount : null);
  const tipo = job.engine === "v2" ? rotuloFase(job.fase) : "Busca detalhada";
  return (
    <article className="rounded-lg border border-line bg-surface p-3">
      <div className="mb-2 flex flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <div className="mb-1 flex flex-wrap items-center gap-x-2 gap-y-0.5">
            <span className="text-[13px] font-medium text-ink">{job.termo}</span>
            <span className="text-[11px] text-ink-3">{tipo}</span>
          </div>
          <div className="flex flex-wrap items-center gap-x-2 text-[11.5px] text-ink-3">
            <span>{job.uf}</span>
            <span>· {escopoDoJob(job)}</span>
            {job.createdAt && (
              <span>
                · {new Date(job.createdAt).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" })}
              </span>
            )}
            {job.baselineId && <span>· compara com a coleta anterior</span>}
          </div>
        </div>
        <JobStatusBadge status={job.status} />
      </div>
      {total != null && (
        <p className="mb-2 text-[12px] text-ink-2">
          <span className="tnum font-medium">{fmtInt(total)}</span> {total === 1 ? "lugar" : "lugares"}
        </p>
      )}
      {job.error && <p className="mb-2 text-[11.5px] font-medium text-danger">{job.error}</p>}
      <div className="flex flex-wrap items-center justify-end gap-1.5">
        {onAbrir && temColeta && (
          <Button size="sm" variant="secondary" onClick={() => onAbrir(job)}>
            Abrir resultados
          </Button>
        )}
        {onContinuar && podeContinuar(job) && (
          <Button size="sm" variant="secondary" onClick={() => onContinuar(job.id)}>
            Continuar
          </Button>
        )}
        {onRepetir && final && (
          <Button size="sm" variant="ghost" onClick={() => onRepetir(job)}>
            Repetir esta coleta
          </Button>
        )}
        {onVerificar && temColeta && (
          <Button size="sm" variant="ghost" onClick={() => onVerificar(job)}>
            Verificar
          </Button>
        )}
        {onAcompanhar && job.status !== "aguardando" && (
          <Button size="sm" variant="ghost" onClick={() => onAcompanhar(job.id)}>
            {final ? "Ver registro" : "Acompanhar"}
          </Button>
        )}
        {onCancel && !final && (
          <Button size="sm" variant="danger" onClick={() => onCancel(job.id)}>
            Cancelar
          </Button>
        )}
      </div>
    </article>
  );
}
