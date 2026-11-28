import { useMemo, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Mail } from "lucide-react";
import { api, type FiltrosQuery } from "@/api/client";
import type { EnriquecerInicio, EnriquecerRequest, EscopoEnriquecimento } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogCenter } from "@/components/ui/dialog";
import { formatarEstimativa } from "@/components/jobs/estimativa";
import { useAppStore } from "@/state/store";
import { consultaVazia, toMarksQuery } from "@/state/queryBuilder";
import { fmtInt } from "@/lib/format";
import { cn } from "@/lib/utils";

/** "filtrados" não é um escopo do servidor: vira escopo "todos" + somenteFiltrados. */
type Escolha = "filtrados" | EscopoEnriquecimento;

export type IniciarEnriquecimento = (
  datasetId: string,
  body: EnriquecerRequest,
  filtros?: FiltrosQuery,
) => Promise<EnriquecerInicio | null>;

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
  onIniciar: IniciarEnriquecimento;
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
  onIniciar: IniciarEnriquecimento;
  onFechar: () => void;
  carregando: boolean;
  erro: string | null;
}) {
  const st = useAppStore();
  const filtros = useMemo<FiltrosQuery>(() => toMarksQuery(st), [st]);
  const temFiltro = !consultaVazia(st);

  const [escolha, setEscolha] = useState<Escolha>(temFiltro ? "filtrados" : "todos");
  const [workers, setWorkers] = useState("8");
  const [maxSites, setMaxSites] = useState("0");
  const [ttlDias, setTtlDias] = useState("90");
  const [maxPaginas, setMaxPaginas] = useState("5");
  const [erroLocal, setErroLocal] = useState<string | null>(null);

  const somenteFiltrados = escolha === "filtrados";
  const w = Number(workers);
  const previa = useQuery({
    queryKey: ["enrich-previa", datasetId, somenteFiltrados, somenteFiltrados ? filtros : null, w],
    queryFn: ({ signal }) =>
      api.previaEnriquecimento(
        datasetId,
        { somenteFiltrados, workers: Number.isInteger(w) && w >= 1 && w <= 32 ? w : 8, filtros },
        signal,
      ),
    staleTime: 30_000,
  });
  const previaFiltrados = useQuery({
    queryKey: ["enrich-previa", datasetId, true, filtros, 8],
    queryFn: ({ signal }) => api.previaEnriquecimento(datasetId, { somenteFiltrados: true, filtros }, signal),
    enabled: temFiltro,
    staleTime: 30_000,
  });

  const opcoes: { v: Escolha; t: string; d: string }[] = [
    ...(temFiltro
      ? [{
          v: "filtrados" as const,
          t: `Só os ${previaFiltrados.data ? fmtInt(previaFiltrados.data.lugares) : "…"} lugares filtrados agora`,
          d: "Usa os filtros que estão aplicados na lista.",
        }]
      : []),
    { v: "todos", t: "Todos os lugares da coleta", d: "Visita o site de cada lugar que tem site." },
    { v: "sem_email", t: "Só quem ainda não tem e-mail", d: "Pula quem já tem e-mail de uma busca anterior." },
    {
      v: "desatualizados",
      t: "Só os desatualizados",
      d: "Busca de novo só o que foi buscado há mais tempo que a validade (padrão: 90 dias).",
    },
  ];

  const enviar = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!Number.isInteger(w) || w < 1 || w > 32) {
      setErroLocal("Sites ao mesmo tempo: use um número inteiro entre 1 e 32.");
      return;
    }
    const m = Number(maxSites === "" ? "0" : maxSites);
    if (!Number.isInteger(m) || m < 0) {
      setErroLocal("Máximo de sites: use 0 para todos ou um número positivo.");
      return;
    }
    const ttl = Number(ttlDias);
    if (!Number.isInteger(ttl) || ttl < 1 || ttl > 3650) {
      setErroLocal("Validade: use um número de dias entre 1 e 3650.");
      return;
    }
    const pags = Number(maxPaginas);
    if (!Number.isInteger(pags) || pags < 1 || pags > 20) {
      setErroLocal("Páginas por site: use um número entre 1 e 20.");
      return;
    }
    setErroLocal(null);
    const body: EnriquecerRequest = {
      escopo: somenteFiltrados ? "todos" : escolha,
      workers: w,
      maxSites: m,
      ttlDias: ttl,
      maxPaginas: pags,
      somenteFiltrados,
    };
    const resp = await onIniciar(datasetId, body, somenteFiltrados ? filtros : undefined);
    if (resp) onFechar();
  };

  const mensagem = erroLocal ?? erro;
  const p = previa.data;
  const semSites = p !== undefined && p.sites === 0;

  return (
    <DialogCenter
      title="Buscar e-mails e redes sociais"
      description="Visita o site de cada empresa e procura e-mail, telefone, WhatsApp e redes sociais. Os dados da coleta não mudam: os contatos ficam num arquivo à parte."
    >
      <form className="flex min-h-0 flex-1 flex-col" onSubmit={enviar}>
        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-3">
          <fieldset className="space-y-1.5">
            <legend className="mb-1 text-[12.5px] font-medium text-ink-2">De quais lugares?</legend>
            {opcoes.map((o, i) => (
              <label
                key={o.v}
                className={cn(
                  "flex cursor-pointer items-start gap-2 rounded-md border px-2.5 py-2 transition-colors",
                  escolha === o.v ? "border-accent bg-accent-soft/40" : "border-line hover:bg-subtle/60",
                )}
              >
                <input
                  type="radio"
                  name="escopo-enriquecimento"
                  value={o.v}
                  checked={escolha === o.v}
                  onChange={() => setEscolha(o.v)}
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

          <div
            data-testid="previa-enriquecimento"
            aria-live="polite"
            className="rounded-md border border-line bg-subtle/40 px-2.5 py-2 text-[12px] text-ink-2"
          >
            {previa.isLoading && "Calculando…"}
            {previa.isError && "Não foi possível estimar agora."}
            {p &&
              (semSites
                ? "Nenhum desses lugares tem site: não há o que buscar."
                : `${fmtInt(p.sites)} site(s) de ${fmtInt(p.comSite)} lugar(es) com site · leva ${formatarEstimativa(p.segundosEstimados)}`)}
            {p && !semSites && (escolha === "sem_email" || escolha === "desatualizados") && (
              <span className="block text-[11px] text-ink-3">
                Pode ser menos: quem já foi buscado é pulado.
              </span>
            )}
          </div>

          <details className="rounded-md border border-line">
            <summary className="cursor-pointer px-2.5 py-2 text-[12px] font-medium text-ink-2 hover:text-ink">
              Opções avançadas
            </summary>
            <div className="grid grid-cols-2 gap-2 border-t border-line p-2.5">
              <Campo id="enrich-workers" rotulo="Sites ao mesmo tempo (1–32)" dica="padrão 8">
                <Input id="enrich-workers" type="number" min={1} max={32} value={workers} onChange={(e) => setWorkers(e.target.value)} />
              </Campo>
              <Campo id="enrich-max-sites" rotulo="Máximo de sites" dica="0 = todos">
                <Input id="enrich-max-sites" type="number" min={0} value={maxSites} onChange={(e) => setMaxSites(e.target.value)} />
              </Campo>
              <Campo id="enrich-ttl" rotulo="Validade da busca (dias)" dica="padrão 90">
                <Input id="enrich-ttl" type="number" min={1} max={3650} value={ttlDias} onChange={(e) => setTtlDias(e.target.value)} />
              </Campo>
              <Campo id="enrich-paginas" rotulo="Páginas por site" dica="padrão 5, com a inicial">
                <Input id="enrich-paginas" type="number" min={1} max={20} value={maxPaginas} onChange={(e) => setMaxPaginas(e.target.value)} />
              </Campo>
            </div>
          </details>

          {mensagem && (
            <p role="alert" className="rounded-md border border-danger/30 bg-danger-soft px-2.5 py-1.5 text-[12px] text-danger">
              {mensagem}
            </p>
          )}
        </div>

        <footer className="flex shrink-0 justify-end gap-2 border-t border-line px-4 py-3">
          <Button variant="outline" onClick={onFechar}>
            Cancelar
          </Button>
          <Button type="submit" disabled={carregando || semSites}>
            <Mail />
            {carregando ? "Iniciando…" : "Buscar e-mails"}
          </Button>
        </footer>
      </form>
    </DialogCenter>
  );
}

function Campo({ id, rotulo, dica, children }: { id: string; rotulo: string; dica: string; children: React.ReactNode }) {
  return (
    <div>
      <label htmlFor={id} className="mb-1 block text-[11.5px] text-ink-3">
        {rotulo}
      </label>
      {children}
      <p className="mt-0.5 text-[11px] text-ink-3">{dica}</p>
    </div>
  );
}
