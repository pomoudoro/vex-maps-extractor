import { Badge } from "@/components/ui/badge";

const CORES_STATUS: Record<string, { tone: "subtle" | "accent" | "warn" | "danger" }> = {
  aguardando: { tone: "subtle" },
  preparando: { tone: "subtle" },
  executando: { tone: "accent" },
  finalizando: { tone: "accent" },
  concluida: { tone: "accent" },
  falhou: { tone: "danger" },
  cancelada: { tone: "danger" },
};

const LABEL_STATUS: Record<string, string> = {
  aguardando: "Aguardando",
  preparando: "Preparando",
  executando: "Executando",
  finalizando: "Finalizando",
  concluida: "Concluída",
  falhou: "Falhou",
  cancelada: "Cancelada",
};

export function JobStatusBadge({ status }: { status: string }) {
  const cfg = CORES_STATUS[status];
  return (
    <Badge size="sm" tone={cfg ? cfg.tone : "subtle"}>
      {LABEL_STATUS[status] ?? status}
    </Badge>
  );
}
