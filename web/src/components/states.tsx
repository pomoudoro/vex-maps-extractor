import { RefreshCw, SearchX } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** Linha esqueleto da lista (mesma densidade da linha real). */
export function LinhaSkeleton({ className }: { className?: string }) {
  return (
    <div className={cn("flex flex-col gap-1.5 px-3 py-2.5", className)}>
      <div className="h-3.5 w-3/5 rounded bg-subtle" />
      <div className="flex gap-2">
        <div className="h-3 w-24 rounded bg-subtle/80" />
        <div className="h-3 w-32 rounded bg-subtle/80" />
      </div>
    </div>
  );
}

export function PaletaCarregando({ n = 10 }: { n?: number }) {
  return (
    <div aria-busy="true" aria-label="Carregando resultados">
      {Array.from({ length: n }, (_, i) => (
        <div key={i} className="border-b border-line/70 last:border-0">
          <LinhaSkeleton />
        </div>
      ))}
    </div>
  );
}

export function PainelErro({
  titulo = "Falha na consulta",
  msg,
  retry,
  compact = false,
}: {
  titulo?: string;
  msg?: string;
  retry?: () => void;
  compact?: boolean;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center gap-2 text-center",
        compact ? "p-4" : "p-8",
      )}
      role="alert"
    >
      <div className="flex size-9 items-center justify-center rounded-full bg-danger-soft">
        <span className="text-[16px] font-bold text-danger">!</span>
      </div>
      <p className="text-[13.5px] font-semibold text-ink">{titulo}</p>
      {msg && <p className="max-w-80 text-[12px] text-ink-2">{msg}</p>}
      {retry && (
        <Button variant="outline" size="sm" className="mt-1" onClick={retry}>
          <RefreshCw /> Tentar de novo
        </Button>
      )}
    </div>
  );
}

export function PainelVazio({
  titulo,
  hint,
  acao,
}: {
  titulo: string;
  hint?: string;
  acao?: { label: string; onClick: () => void };
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 p-8 text-center">
      <div className="flex size-10 items-center justify-center rounded-full bg-subtle">
        <SearchX className="size-5 text-ink-3" />
      </div>
      <p className="text-[13.5px] font-semibold text-ink">{titulo}</p>
      {hint && <p className="max-w-80 text-[12px] text-ink-2">{hint}</p>}
      {acao && (
        <Button variant="secondary" size="sm" className="mt-1" onClick={acao.onClick}>
          {acao.label}
        </Button>
      )}
    </div>
  );
}
