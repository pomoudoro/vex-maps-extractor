import { useState, type FormEvent } from "react";
import { Sparkles } from "lucide-react";
import type { EnriquecerInicio, EnriquecerRequest, EscopoEnriquecimento } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogCenter } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";

const ESCOPOS: { v: EscopoEnriquecimento; t: string; d: string }[] = [
  { v: "todos", t: "Todos com site", d: "Visita todos os sites do dataset." },
  { v: "sem_email", t: "Só quem ainda não tem e-mail", d: "Pula quem já tem e-mail no cache." },
  {
    v: "desatualizados",
    t: "Só desatualizados há 90+ dias",
    d: "Revisita apenas o que venceu o cache de 90 dias.",
  },
];

export function EnrichDialog({
  open,
  onOpenChange,
  datasetId,
  onIniciar,
  carregando,
  erro,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  datasetId: string | null;
  onIniciar: (datasetId: string, body: EnriquecerRequest) => Promise<EnriquecerInicio | null>;
  carregando: boolean;
  erro: string | null;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      {open && datasetId && (
        <Formulario
          datasetId={datasetId}
          onIniciar={onIniciar}
          onFechar={() => onOpenChange(false)}
          carregando={carregando}
          erro={erro}
        />
      )}
    </Dialog>
  );
}

function Formulario({
  datasetId,
  onIniciar,
  onFechar,
  carregando,
  erro,
}: {
  datasetId: string;
  onIniciar: (datasetId: string, body: EnriquecerRequest) => Promise<EnriquecerInicio | null>;
  onFechar: () => void;
  carregando: boolean;
  erro: string | null;
}) {
  const [escopo, setEscopo] = useState<EscopoEnriquecimento>("todos");
  const [workers, setWorkers] = useState("8");
  const [maxSites, setMaxSites] = useState("0");
  const [erroLocal, setErroLocal] = useState<string | null>(null);

  const enviar = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const w = Number(workers);
    if (!Number.isInteger(w) || w < 1 || w > 32) {
      setErroLocal("Processos paralelos deve ser um número inteiro entre 1 e 32.");
      return;
    }
    const m = Number(maxSites === "" ? "0" : maxSites);
    if (!Number.isInteger(m) || m < 0) {
      setErroLocal("Informe 0 para todos os sites ou um número positivo.");
      return;
    }
    setErroLocal(null);
    const resp = await onIniciar(datasetId, { escopo, workers: w, maxSites: m });
    if (resp) onFechar();
  };

  const mensagem = erroLocal ?? erro;

  return (
    <DialogCenter
      title="Enriquecer contatos"
      description="Visita os sites dos lugares e busca e-mail, redes sociais e status do site. O dataset bruto não é alterado."
    >
      <form className="flex min-h-0 flex-1 flex-col" onSubmit={enviar}>
        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-3">
          <fieldset className="space-y-1.5">
            <legend className="mb-1 text-[12.5px] font-medium text-ink-2">Abrangência</legend>
            {ESCOPOS.map((o, i) => (
              <label
                key={o.v}
                className={cn(
                  "flex cursor-pointer items-start gap-2 rounded-md border px-2.5 py-2 transition-colors",
                  escopo === o.v
                    ? "border-accent bg-accent-soft/40"
                    : "border-line hover:bg-subtle/60",
                )}
              >
                <input
                  type="radio"
                  name="escopo-enriquecimento"
                  value={o.v}
                  checked={escopo === o.v}
                  onChange={() => setEscopo(o.v)}
                  autoFocus={i === 0}
                  className="mt-0.5 size-3.5 shrink-0 accent-accent"
                />
                <span className="min-w-0">
                  <span className="block text-[12.5px] font-medium text-ink">{o.t}</span>
                  <span className="block text-[11.5px] text-ink-3">{o.d}</span>
                </span>
              </label>
            ))}
          </fieldset>

          <details className="rounded-md border border-line">
            <summary className="cursor-pointer px-2.5 py-2 text-[12px] font-medium text-ink-2 hover:text-ink">
              Avançado
            </summary>
            <div className="grid grid-cols-2 gap-2 border-t border-line p-2.5">
              <div>
                <label
                  htmlFor="enrich-workers"
                  className="mb-1 block text-[11.5px] text-ink-3"
                >
                  Processos paralelos (1–32)
                </label>
                <Input
                  id="enrich-workers"
                  type="number"
                  min={1}
                  max={32}
                  value={workers}
                  onChange={(e) => setWorkers(e.target.value)}
                />
              </div>
              <div>
                <label
                  htmlFor="enrich-max-sites"
                  className="mb-1 block text-[11.5px] text-ink-3"
                >
                  Máximo de sites
                </label>
                <Input
                  id="enrich-max-sites"
                  type="number"
                  min={0}
                  value={maxSites}
                  onChange={(e) => setMaxSites(e.target.value)}
                />
                <p className="mt-0.5 text-[11px] text-ink-3">0 = todos</p>
              </div>
            </div>
          </details>

          {mensagem && (
            <p
              role="alert"
              className="rounded-md border border-danger/30 bg-danger-soft px-2.5 py-1.5 text-[12px] text-danger"
            >
              {mensagem}
            </p>
          )}
        </div>

        <footer className="flex shrink-0 justify-end gap-2 border-t border-line px-4 py-3">
          <Button variant="outline" onClick={onFechar}>
            Cancelar
          </Button>
          <Button type="submit" disabled={carregando}>
            <Sparkles />
            {carregando ? "Iniciando…" : "Iniciar enriquecimento"}
          </Button>
        </footer>
      </form>
    </DialogCenter>
  );
}
