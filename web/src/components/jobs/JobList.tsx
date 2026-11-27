import { useMemo, useState } from "react";
import type { Job } from "@/api/types";
import { JobCard } from "./JobCard";
import { Input } from "@/components/ui/input";

export function JobList({ jobs, onCancel, onAcompanhar, onContinuar }: { jobs: Job[]; onCancel: (id: string) => void; onAcompanhar: (id: string) => void; onContinuar?: (id: string) => void }) {
  const [busca, setBusca] = useState("");

  const filtrados = useMemo(() => {
    const t = busca.trim().toLowerCase();
    if (!t) return jobs;
    return jobs.filter((j) => j.termo.toLowerCase().includes(t) || j.uf.toLowerCase().includes(t));
  }, [busca, jobs]);

  if (filtrados.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center py-12 text-center">
        <p className="text-[13px] text-ink-3">Nenhuma coleta encontrada.</p>
      </div>
    );
  }

  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        <Input
          value={busca}
          onChange={(e) => setBusca(e.target.value)}
          placeholder="Buscar por termo ou UF…"
          className="max-w-md"
        />
      </div>
      {filtrados.map((job) => (
        <JobCard key={job.id} job={job} onCancel={onCancel} onAcompanhar={onAcompanhar} onContinuar={onContinuar} />
      ))}
    </div>
  );
}
