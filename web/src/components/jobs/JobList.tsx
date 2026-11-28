import { useMemo, useState } from "react";
import type { Dataset, Job } from "@/api/types";
import { JobCard, type AcoesColeta } from "./JobCard";
import { Input } from "@/components/ui/input";
import { idColetaExistente } from "./jobStatus";

export function JobList({
  jobs,
  datasets,
  ...acoes
}: { jobs: Job[]; datasets: Dataset[] } & AcoesColeta) {
  const [busca, setBusca] = useState("");
  const porId = useMemo(() => new Map(jobs.map((j) => [j.id, j])), [jobs]);
  const totais = useMemo(() => new Map(datasets.map((d) => [d.id, d.total])), [datasets]);
  const idsExistentes = useMemo(() => new Set(totais.keys()), [totais]);
  const filtrados = useMemo(() => {
    const t = busca.trim().toLowerCase();
    if (!t) return jobs;
    return jobs.filter(
      (j) =>
        j.termo.toLowerCase().includes(t) ||
        j.uf.toLowerCase().includes(t) ||
        (j.cidades ?? j.cidade ?? "").toLowerCase().includes(t),
    );
  }, [busca, jobs]);

  return (
    <div className="space-y-2">
      <Input
        value={busca}
        onChange={(e) => setBusca(e.target.value)}
        placeholder="Buscar por termo, estado ou cidade…"
        className="max-w-md"
        aria-label="Buscar no histórico"
      />
      {filtrados.length === 0 ? (
        <p className="py-12 text-center text-[13px] text-ink-3">Nenhuma coleta encontrada.</p>
      ) : (
        filtrados.map((job) => {
          const coletaId = idColetaExistente(job, porId, idsExistentes);
          return (
            <JobCard
              key={job.id}
              job={job}
              temColeta={coletaId !== null}
              // Etapa com continuação (busca principal → cidades grandes): mostra o
              // número da própria etapa; o total da coleta fica na última etapa.
              totalColeta={coletaId && !job.proximoJobId ? totais.get(coletaId) ?? null : null}
              {...acoes}
            />
          );
        })
      )}
    </div>
  );
}
