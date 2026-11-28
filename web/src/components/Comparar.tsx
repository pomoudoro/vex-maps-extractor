import { useState, type ReactNode } from "react";
import { ArrowLeftRight, GitCompare } from "lucide-react";
import type { Dataset, DiffAlterado, DiffLugar, DiffResponse } from "@/api/types";
import { CombinarDatasets } from "@/components/CombinarDatasets";
import { PaletaCarregando, PainelErro, PainelVazio } from "@/components/states";
import { Button } from "@/components/ui/button";
import { useDatasets, useDiff } from "@/hooks/queries";
import { useAppStore } from "@/state/store";
import { fmtInt } from "@/lib/format";
import { cn } from "@/lib/utils";
import { formatarValor, linhasVisiveis, rotuloLado } from "@/components/diffFmt";
import { rotuloColeta } from "@/lib/coleta";

type Par = { antes: string; depois: string };

const ABAS = [
  { id: "novos", t: "Novos" },
  { id: "removidos", t: "Removidos" },
  { id: "alterados", t: "Alterados" },
] as const;

type Aba = (typeof ABAS)[number]["id"];

const COLUNAS_LUGAR = ["Nome", "Endereço", "Telefone", "Site", "Nota", "Avaliações"] as const;

function rotuloDataset(d: Dataset): string {
  return rotuloColeta(d);
}

function SeletorDataset({
  id,
  rotulo,
  valor,
  onChange,
  itens,
}: {
  id: string;
  rotulo: string;
  valor: string;
  onChange: (v: string) => void;
  itens: Dataset[];
}) {
  return (
    <div className="flex min-w-0 flex-1 flex-col gap-1">
      <label htmlFor={id} className="text-[11px] font-medium uppercase tracking-wide text-ink-3">
        {rotulo}
      </label>
      <select
        id={id}
        value={valor}
        onChange={(e) => onChange(e.target.value)}
        className="h-8 w-full rounded-md border border-line bg-surface px-2 text-[12.5px] text-ink outline-none focus:border-accent"
      >
        <option value="">Selecione uma coleta…</option>
        {itens.map((d) => (
          <option key={d.id} value={d.id}>
            {rotuloDataset(d)}
          </option>
        ))}
      </select>
    </div>
  );
}

function CartaoResumo({ rotulo, n, cor }: { rotulo: string; n: number; cor: string }) {
  return (
    <div className="rounded-lg border border-line bg-surface p-3">
      <span className="block text-[11px] font-medium uppercase tracking-wide text-ink-3">{rotulo}</span>
      <span className={cn("mt-1 block text-[20px] font-semibold tnum", cor)}>{fmtInt(n)}</span>
    </div>
  );
}

function TabelaLugares({ itens, vazio }: { itens: DiffLugar[]; vazio: string }) {
  if (!itens.length) return <PainelVazio titulo={vazio} />;
  const { visiveis, nota } = linhasVisiveis(itens.length);
  return (
    <div>
      <div className="overflow-x-auto rounded-lg border border-line">
        <table className="w-full min-w-[680px] border-collapse text-left text-[12.5px]">
          <thead className="bg-subtle/60 text-[11px] uppercase tracking-wide text-ink-3">
            <tr>
              {COLUNAS_LUGAR.map((c) => (
                <th key={c} className="whitespace-nowrap px-3 py-2 font-medium">
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {itens.slice(0, visiveis).map((p, i) => (
              <tr key={p.place_id ?? `${i}`} className="border-t border-line/70">
                <td className="px-3 py-2 font-medium text-ink">{formatarValor(p.nome)}</td>
                <td className="px-3 py-2 text-ink-2">{formatarValor(p.endereco)}</td>
                <td className="whitespace-nowrap px-3 py-2 text-ink-2 tnum">
                  {formatarValor(p.telefone)}
                </td>
                <td className="px-3 py-2 text-ink-2">
                  <span className="block max-w-[240px] truncate" title={p.site ?? undefined}>
                    {formatarValor(p.site)}
                  </span>
                </td>
                <td className="px-3 py-2 text-ink tnum">{formatarValor(p.nota)}</td>
                <td className="px-3 py-2 text-ink-2 tnum">{formatarValor(p.avaliacoes)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {nota && <p className="mt-2 text-[11.5px] text-ink-3 tnum">{nota}</p>}
    </div>
  );
}

function TabelaAlterados({ itens }: { itens: DiffAlterado[] }) {
  if (!itens.length) return <PainelVazio titulo="Nenhum lugar alterado" />;
  const { visiveis, nota } = linhasVisiveis(itens.length);
  return (
    <div>
      <div className="overflow-x-auto rounded-lg border border-line">
        <table className="w-full min-w-[560px] border-collapse text-left text-[12.5px]">
          <thead className="bg-subtle/60 text-[11px] uppercase tracking-wide text-ink-3">
            <tr>
              <th className="whitespace-nowrap px-3 py-2 font-medium">Nome</th>
              <th className="px-3 py-2 font-medium">Campos alterados</th>
            </tr>
          </thead>
          <tbody>
            {itens.slice(0, visiveis).map((a) => (
              <tr key={a.chave} className="border-t border-line/70 align-top">
                <td className="px-3 py-2 font-medium text-ink">{formatarValor(a.nome)}</td>
                <td className="px-3 py-2">
                  <ul className="space-y-0.5">
                    {Object.entries(a.campos).map(([campo, c]) => (
                      <li key={campo} className="text-[12px] text-ink-2">
                        <span className="font-medium text-ink">{campo}</span>:{" "}
                        <span className="text-danger">{formatarValor(c.antes)}</span> →{" "}
                        <span className="text-accent">{formatarValor(c.depois)}</span>
                      </li>
                    ))}
                  </ul>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {nota && <p className="mt-2 text-[11.5px] text-ink-3 tnum">{nota}</p>}
    </div>
  );
}

function ResultadoDiff({ data }: { data: DiffResponse }) {
  const [aba, setAba] = useState<Aba>("novos");
  const datasets = useDatasets();
  const nomeLado = (lado: DiffResponse["antes"]) => {
    const d = datasets.data?.find((x) => x.id === lado.id);
    return d ? `${rotuloColeta(d)} (${fmtInt(lado.total)} lugares)` : rotuloLado(lado);
  };
  const r = data.resumo;
  const semDiferencas = r.novos === 0 && r.removidos === 0 && r.alterados === 0;

  return (
    <div className="flex flex-col gap-4">
      <p className="text-[12px] text-ink-3">
        <span className="font-medium text-ink-2">Antes:</span> {nomeLado(data.antes)}
        <span className="mx-2">→</span>
        <span className="font-medium text-ink-2">Depois:</span> {nomeLado(data.depois)}
      </p>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <CartaoResumo rotulo="Novos" n={r.novos} cor="text-accent" />
        <CartaoResumo rotulo="Removidos" n={r.removidos} cor="text-danger" />
        <CartaoResumo rotulo="Alterados" n={r.alterados} cor="text-warn" />
        <CartaoResumo rotulo="Iguais" n={r.iguais} cor="text-ink-2" />
      </div>

      {semDiferencas ? (
        <PainelVazio
          titulo="Nenhuma diferença"
          hint="As duas coletas têm os mesmos lugares, com os mesmos dados."
        />
      ) : (
        <>
          <div
            role="tablist"
            aria-label="Categoria da diferença"
            className="flex gap-1 border-b border-line"
          >
            {ABAS.map(({ id, t }) => (
              <button
                key={id}
                type="button"
                role="tab"
                id={`diff-tab-${id}`}
                aria-selected={aba === id}
                aria-controls="diff-painel"
                onClick={() => setAba(id)}
                className={cn(
                  "-mb-px border-b-2 px-3 py-2 text-[12.5px] font-medium transition-colors",
                  aba === id
                    ? "border-accent text-accent"
                    : "border-transparent text-ink-2 hover:text-ink",
                )}
              >
                {t} <span className="tnum text-ink-3">{fmtInt(r[id])}</span>
              </button>
            ))}
          </div>

          <div role="tabpanel" id="diff-painel" aria-labelledby={`diff-tab-${aba}`}>
            {aba === "novos" && <TabelaLugares itens={data.novos} vazio="Nenhum lugar novo" />}
            {aba === "removidos" && (
              <TabelaLugares itens={data.removidos} vazio="Nenhum lugar removido" />
            )}
            {aba === "alterados" && <TabelaAlterados itens={data.alterados} />}
          </div>
        </>
      )}
    </div>
  );
}

export function Comparar() {
  const datasets = useDatasets();
  const setDataset = useAppStore((s) => s.setDataset);
  const [antes, setAntes] = useState("");
  const [depois, setDepois] = useState("");
  const [par, setPar] = useState<Par | null>(null);
  const diff = useDiff(par?.antes ?? "", par?.depois ?? "");

  const podeComparar = Boolean(antes && depois && antes !== depois);
  const podeInverter = Boolean(antes && depois);

  const comparar = () => {
    if (!podeComparar) return;
    setPar({ antes, depois });
  };

  const inverter = () => {
    if (!podeInverter) return;
    setAntes(depois);
    setDepois(antes);
    if (par) setPar({ antes: par.depois, depois: par.antes });
  };

  // "Abrir" = tornar o dataset mesclado o atual (a lista já foi invalidada
  // pelo combinador). Não há rota para trocar a view; a barra do topo reflete.
  const abrirCombinado = (id: string) => setDataset(id);

  let resultado: ReactNode;
  if (!par) {
    resultado = (
      <div className="flex justify-center rounded-lg border border-line bg-subtle/30 px-4 py-10">
        <p className="max-w-md text-center text-[13px] text-ink-2">
          Escolha uma coleta “antes” e outra “depois” para ver o que entrou, saiu ou mudou.
        </p>
      </div>
    );
  } else if (diff.isLoading) {
    resultado = <PaletaCarregando />;
  } else if (diff.isError) {
    resultado = (
      <PainelErro
        titulo="Falha ao comparar"
        msg={diff.error instanceof Error ? diff.error.message : undefined}
        retry={() => void diff.refetch()}
      />
    );
  } else if (diff.data) {
    resultado = <ResultadoDiff data={diff.data} />;
  } else {
    resultado = null;
  }

  return (
    <div className="flex h-full min-h-0 flex-col bg-surface">
      <header className="flex shrink-0 items-center gap-3 border-b border-line px-4 py-3 md:px-6">
        <div className="grid size-8 place-items-center rounded-lg bg-accent text-white">
          <GitCompare className="size-5" />
        </div>
        <div>
          <h1 className="text-[13px] font-semibold text-ink">Comparar coletas</h1>
          <p className="text-[12px] text-ink-3">
            Veja o que abriu, fechou ou mudou entre duas coletas, ou junte várias numa só.
          </p>
        </div>
      </header>

      {datasets.isError ? (
        <main className="min-h-0 flex-1 overflow-y-auto p-4 md:p-6">
          <PainelErro
            titulo="Falha ao carregar as coletas"
            msg={datasets.error instanceof Error ? datasets.error.message : undefined}
            retry={() => void datasets.refetch()}
          />
        </main>
      ) : (
        <>
          <div className="shrink-0 border-b border-line px-4 py-3 md:px-6">
            <div className="flex flex-col gap-3 md:flex-row md:items-end">
              <SeletorDataset
                id="diff-antes"
                rotulo="Antes"
                valor={antes}
                onChange={setAntes}
                itens={datasets.data ?? []}
              />
              <Button
                variant="outline"
                size="md"
                onClick={inverter}
                disabled={!podeInverter}
                title="Inverter antes e depois"
              >
                <ArrowLeftRight /> Inverter
              </Button>
              <SeletorDataset
                id="diff-depois"
                rotulo="Depois"
                valor={depois}
                onChange={setDepois}
                itens={datasets.data ?? []}
              />
              <Button size="md" onClick={comparar} disabled={!podeComparar}>
                <GitCompare /> Comparar
              </Button>
            </div>
            {antes !== "" && antes === depois && (
              <p className="mt-2 text-[11.5px] text-warn">Escolha duas coletas diferentes.</p>
            )}
          </div>

          <main className="min-h-0 flex-1 overflow-y-auto p-4 md:p-6">
            {datasets.isLoading ? <PaletaCarregando /> : resultado}
            {!datasets.isLoading && (
              <div className="mt-6">
                <CombinarDatasets
                  antes={antes}
                  depois={depois}
                  onCombinado={abrirCombinado}
                />
              </div>
            )}
          </main>
        </>
      )}
    </div>
  );
}
