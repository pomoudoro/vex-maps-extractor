import { JobForm } from "./JobForm";
import { ExecucaoColeta } from "./ExecucaoColeta";
import { HistoricoColetas } from "./HistoricoColetas";
import { useColetaStore } from "@/state/jobs";
import { PlusCircle, History, Activity } from "lucide-react";
import { cn } from "@/lib/utils";

export function CentralColetas() {
  const aba = useColetaStore((s) => s.aba);
  const jobAcompanhado = useColetaStore((s) => s.jobAcompanhado);
  const setAba = useColetaStore((s) => s.setAba);
  const setJobAcompanhado = useColetaStore((s) => s.setJobAcompanhado);

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-surface">
      {/* Navegação da área de coletas */}
      <nav className="flex shrink-0 border-b border-line bg-chrome-2/30 px-4 gap-1" aria-label="Coletas">
        <button
          type="button"
          onClick={() => setAba("nova")}
          className={cn(
            "flex items-center gap-2 px-4 py-2.5 text-[12.5px] font-medium transition-all relative",
            aba === "nova"
              ? "text-ink after:absolute after:bottom-0 after:left-0 after:right-0 after:h-0.5 after:bg-accent"
              : "text-ink-2 hover:text-ink"
          )}
        >
          <PlusCircle className="size-4" />
          Nova pesquisa
        </button>
        <button
          type="button"
          onClick={() => { setJobAcompanhado(null); setAba("historico"); }}
          className={cn(
            "flex items-center gap-2 px-4 py-2.5 text-[12.5px] font-medium transition-all relative",
            aba === "historico" || (aba === "execucao" && !jobAcompanhado)
              ? "text-ink after:absolute after:bottom-0 after:left-0 after:right-0 after:h-0.5 after:bg-accent"
              : "text-ink-2 hover:text-ink"
          )}
        >
          <History className="size-4" />
          Histórico
        </button>
        {jobAcompanhado && (
          <button
            type="button"
            onClick={() => setAba("execucao")}
            className={cn(
              "flex items-center gap-2 px-4 py-2.5 text-[12.5px] font-medium transition-all relative",
              aba === "execucao"
                ? "text-ink after:absolute after:bottom-0 after:left-0 after:right-0 after:h-0.5 after:bg-accent"
                : "text-ink-2 hover:text-ink"
            )}
          >
            <Activity className="size-4" />
            Execução
          </button>
        )}
      </nav>

      {aba === "nova" ? (
        <JobForm
          onConcluido={(jobId) => {
            setJobAcompanhado(jobId);
            setAba("execucao");
          }}
        />
      ) : aba === "execucao" && jobAcompanhado ? (
        <ExecucaoColeta
          jobId={jobAcompanhado}
          onVoltarHistorico={() => {
            setJobAcompanhado(null);
            setAba("historico");
          }}
        />
      ) : (
        <HistoricoColetas />
      )}
    </div>
  );
}
