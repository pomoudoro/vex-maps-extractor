import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, XCircle } from "lucide-react";
import { api } from "@/api/client";
import type { NivelChecagem } from "@/api/types";
import { Dialog, DialogCenter } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { useDatasets } from "@/hooks/queries";
import { rotuloColeta } from "@/lib/coleta";
import { fmtInt } from "@/lib/format";
import { useColetaStore } from "@/state/jobs";
import { cn } from "@/lib/utils";

const ESTILO: Record<NivelChecagem, { Icone: typeof CheckCircle2; cor: string; rotulo: string }> = {
  ok: { Icone: CheckCircle2, cor: "text-ok", rotulo: "ok" },
  aviso: { Icone: AlertTriangle, cor: "text-warn", rotulo: "atenção" },
  erro: { Icone: XCircle, cor: "text-danger", rotulo: "problema" },
};

const RESUMO: Record<NivelChecagem, string> = {
  ok: "Tudo certo com esta coleta.",
  aviso: "A coleta está utilizável, mas tem pontos de atenção.",
  erro: "A coleta tem problemas. Veja abaixo como resolver.",
};

/** "Verificar esta coleta": checagens só de leitura (GET /api/datasets/{id}/verificar). */
export function VerificarDialog() {
  const id = useColetaStore((s) => s.verificando);
  const fechar = useColetaStore((s) => s.setVerificando);
  return (
    <Dialog open={!!id} onOpenChange={(o) => !o && fechar(null)}>
      {id && <Conteudo id={id} onFechar={() => fechar(null)} />}
    </Dialog>
  );
}

function Conteudo({ id, onFechar }: { id: string; onFechar: () => void }) {
  const datasets = useDatasets();
  const ds = datasets.data?.find((d) => d.id === id);
  const q = useQuery({
    queryKey: ["verificar", id],
    queryFn: ({ signal }) => api.verificarDataset(id, signal),
  });
  const v = q.data;
  const resultado = v?.numeros.resultado;

  return (
    <DialogCenter title="Verificar coleta" description={ds ? rotuloColeta(ds) : id}>
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-3" aria-live="polite">
        {q.isLoading && <p className="text-[12.5px] text-ink-3">Verificando…</p>}
        {q.isError && (
          <p role="alert" className="text-[12.5px] text-danger">
            {q.error instanceof Error ? q.error.message : "Não foi possível verificar agora."}
          </p>
        )}
        {v && (
          <>
            {resultado && (
              <p className={cn("text-[13px] font-medium", ESTILO[resultado].cor)}>{RESUMO[resultado]}</p>
            )}
            <dl className="grid grid-cols-2 gap-2 text-[12px] sm:grid-cols-4">
              {[
                ["Cidades", v.numeros.cidades],
                ["Lugares", v.numeros.lugares],
                ["Únicos", v.numeros.unicos],
                ["Buscas", v.numeros.requisicoes],
              ].map(([rotulo, valor]) => (
                <div key={rotulo as string} className="rounded-md border border-line px-2 py-1.5">
                  <dt className="text-ink-3">{rotulo}</dt>
                  <dd className="tnum font-medium text-ink">{valor == null ? "—" : fmtInt(valor as number)}</dd>
                </div>
              ))}
            </dl>
            <ul className="space-y-1.5">
              {v.checagens.map((c, i) => {
                const { Icone, cor, rotulo } = ESTILO[c.nivel];
                return (
                  <li key={i} className="flex gap-2 rounded-md border border-line px-2.5 py-2">
                    <Icone className={cn("mt-0.5 size-4 shrink-0", cor)} aria-label={rotulo} />
                    <div className="min-w-0">
                      <p className="text-[12.5px] font-medium text-ink">{c.titulo}</p>
                      {c.detalhe && <p className="text-[11.5px] break-words text-ink-3">{c.detalhe}</p>}
                    </div>
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </div>
      <footer className="flex shrink-0 justify-end border-t border-line px-4 py-3">
        <Button variant="outline" onClick={onFechar}>
          Fechar
        </Button>
      </footer>
    </DialogCenter>
  );
}
