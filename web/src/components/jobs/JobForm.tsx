import { useEffect, useMemo, useState, type ReactNode } from "react";
import {
  AlertCircle, Check, ChevronDown, ChevronLeft, ChevronRight, HelpCircle,
  Loader2, Play, RotateCcw, Search, X,
} from "lucide-react";
import { api } from "@/api/client";
import type { Job, JobCreate, OpcoesAvancadas } from "@/api/types";
import { useCatalogo, useDatasets, useEstados, useMunicipios } from "@/hooks/queries";
import { useColetaStore } from "@/state/jobs";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Tip } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { rotuloColeta } from "@/lib/coleta";
import { aplicarRegiao, alternarUf, regioesDe, rotuloUfs } from "./ufs";
import { estimarComPreparo, formatarEstimativa } from "./estimativa";
import { dividirTermos, validarTermos, MAX_TERMOS } from "./termos";
import { buscarNoCatalogo, rotuloCategoria, totalTermos } from "./catalogo";

type Engine = "v1" | "v2";
type Etapa = "oque" | "onde" | "opcoes" | "revisar";

const ETAPAS: { id: Etapa; label: string; curto: string }[] = [
  { id: "oque", label: "O que buscar", curto: "O que" },
  { id: "onde", label: "Onde buscar", curto: "Onde" },
  { id: "opcoes", label: "Opções", curto: "Opções" },
  { id: "revisar", label: "Revisar e iniciar", curto: "Revisar" },
];

/** Campos de texto das opções avançadas (vazio = padrão do motor). */
const AVANCADO_VAZIO = {
  tiling_min: "",
  tile_km: "",
  tile_min_km: "",
  tile_split: "",
  tiling_max_req: "",
  max_erros_seguidos: "",
  chrome: "",
};
type CamposAvancados = typeof AVANCADO_VAZIO;

const VAZIO = {
  engine: "v2" as Engine,
  ufs: [] as string[],
  termo: "",
  cidade: "",
  cidadesSel: [] as string[],
  scrolls: "",
  detalhes: "",
  semDetalhes: false,
  limite: "",
  workers: "",
  concurrency: "",
  rate: "",
  maxMinutos: "",
  extras: "",
  refazer: false,
  completarTiling: false,
  enriquecer: false,
  baseline: "",
  alertaMinimo: "",
  avancado: AVANCADO_VAZIO as CamposAvancados,
  tilingReabrir: false,
  manterChrome: false,
};
type Campos = typeof VAZIO;

const num = (s: string) => (s.trim() === "" ? undefined : Number(s.replace(",", ".")));
const txt = (v: unknown) => (v === null || v === undefined ? "" : String(v));

/** Preenche o formulário a partir de um job do Histórico ("Repetir esta coleta"). */
export function camposDoJob(job: Job, baselineId: string | null): Campos {
  const av = job.avancado ?? {};
  return {
    ...VAZIO,
    engine: job.engine,
    ufs: job.ufs?.length ? [...job.ufs] : job.uf.split(",").map((u) => u.trim()).filter(Boolean),
    termo: job.termo,
    cidade: job.cidade ?? "",
    cidadesSel: (job.cidades ?? "").split(",").map((c) => c.trim()).filter(Boolean),
    scrolls: txt(job.scrolls),
    detalhes: txt(job.detalhes),
    semDetalhes: job.semDetalhes,
    limite: txt(job.limite),
    workers: txt(job.workers),
    concurrency: txt(job.concurrency),
    rate: txt(job.rate),
    maxMinutos: txt(job.maxMinutos),
    extras: job.extras ?? "",
    refazer: false,
    completarTiling: job.completarTiling,
    enriquecer: job.enriquecer,
    baseline: baselineId ?? "",
    alertaMinimo: txt(job.alertaMinimo),
    avancado: {
      tiling_min: txt(av.tiling_min),
      tile_km: txt(av.tile_km),
      tile_min_km: txt(av.tile_min_km),
      tile_split: txt(av.tile_split),
      tiling_max_req: txt(av.tiling_max_req),
      max_erros_seguidos: txt(av.max_erros_seguidos),
      chrome: txt(av.chrome),
    },
    tilingReabrir: !!av.tiling_reabrir,
    manterChrome: !!av.manter_chrome,
  };
}

/** Monta o corpo de POST /api/jobs; opções vazias ficam de fora (usa o padrão). */
export function corpoDoJob(c: Campos): JobCreate {
  const ehV1 = c.engine === "v1";
  const termos = dividirTermos(c.termo);
  const avancado: OpcoesAvancadas = {};
  for (const [chave, valor] of Object.entries(c.avancado) as [keyof CamposAvancados, string][]) {
    if (!valor.trim()) continue;
    if (chave === "chrome") avancado.chrome = valor.trim();
    else (avancado as Record<string, number>)[chave] = Number(valor.replace(",", "."));
  }
  if (c.tilingReabrir) avancado.tiling_reabrir = true;
  if (c.manterChrome) avancado.manter_chrome = true;
  const body: JobCreate = {
    engine: c.engine,
    uf: c.ufs.join(",").toUpperCase(),
    termo: termos.join(", "),
    enriquecer: c.enriquecer,
  };
  if (Object.keys(avancado).length) body.avancado = avancado;
  if (ehV1) {
    body.cidade = c.cidade.trim() || undefined;
    body.scrolls = num(c.scrolls);
    body.detalhes = num(c.detalhes);
    body.sem_detalhes = c.semDetalhes;
    return body;
  }
  body.cidades = c.cidadesSel.length ? c.cidadesSel.join(", ") : undefined;
  body.limite = num(c.limite);
  body.workers = num(c.workers);
  body.concurrency = num(c.concurrency);
  body.rate = num(c.rate);
  body.max_minutos = num(c.maxMinutos);
  body.extras = c.extras.trim() || undefined;
  body.refazer = c.refazer;
  body.completar_tiling = c.completarTiling && termos.length === 1;
  if (c.baseline) {
    body.baseline = c.baseline;
    body.alerta_minimo = num(c.alertaMinimo);
  }
  return body;
}

interface JobFormProps {
  onConcluido: (jobId: string) => void;
}

export function JobForm({ onConcluido }: JobFormProps) {
  const setAviso = useColetaStore((s) => s.setAviso);
  const repetir = useColetaStore((s) => s.repetir);
  const limparRepetir = useColetaStore((s) => s.limparRepetir);
  const { data: estados } = useEstados();
  const { data: catalogo } = useCatalogo();
  const datasets = useDatasets();

  const [etapa, setEtapa] = useState<Etapa>("oque");
  const [c, setC] = useState<Campos>(VAZIO);
  const [loading, setLoading] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [buscaCatalogo, setBuscaCatalogo] = useState("");
  const [categoriaAberta, setCategoriaAberta] = useState<string | null>(null);
  const [cidadeBusca, setCidadeBusca] = useState("");
  const [avancadoAberto, setAvancadoAberto] = useState(false);
  const [origem, setOrigem] = useState<string | null>(null);

  const set = <K extends keyof Campos>(k: K, v: Campos[K]) => setC((atual) => ({ ...atual, [k]: v }));
  const setAv = (k: keyof CamposAvancados, v: string) =>
    setC((atual) => ({ ...atual, avancado: { ...atual.avancado, [k]: v } }));

  /* "Repetir esta coleta": preenche tudo e vai direto para a revisão */
  useEffect(() => {
    if (!repetir) return;
    setC(camposDoJob(repetir.job, repetir.baselineId));
    setOrigem(repetir.job.termo);
    setEtapa("revisar");
    setAvancadoAberto(false);
    limparRepetir();
  }, [repetir, limparRepetir]);

  const ehV1 = c.engine === "v1";
  const ufsCatalogo = estados?.itens ?? [];
  const regioes = useMemo(() => regioesDe(estados?.itens ?? []), [estados]);
  const termos = dividirTermos(c.termo);
  const erroTermos = validarTermos(c.termo, ehV1 ? 1 : MAX_TERMOS);
  const resultadosCatalogo = useMemo(() => buscarNoCatalogo(catalogo, buscaCatalogo), [catalogo, buscaCatalogo]);
  const ufUnica = c.ufs.length === 1 ? c.ufs[0]! : "";
  const munResp = useMunicipios(cidadeBusca || "", (ehV1 ? ufUnica : c.ufs.join(",")) || undefined);
  const muns = munResp.data?.itens ?? [];

  const municipiosCobertos = useMemo(() => {
    if (ehV1) return c.cidade.trim() ? 1 : 0;
    if (c.cidadesSel.length > 0) return c.cidadesSel.length;
    const porSigla = new Map(ufsCatalogo.map((e) => [e.sigla, e.municipios]));
    const total = c.ufs.reduce((t, sigla) => t + (porSigla.get(sigla) ?? 0), 0);
    const limite = num(c.limite);
    return limite && limite > 0 ? Math.min(total, limite) : total;
  }, [ehV1, c.cidade, c.cidadesSel, c.ufs, c.limite, ufsCatalogo]);
  const estimativa = formatarEstimativa(
    estimarComPreparo(municipiosCobertos, Math.max(1, termos.length), num(c.rate) ?? 2.5),
  );

  const localizacaoValida = c.ufs.length > 0 && (!ehV1 || (c.ufs.length === 1 && !!c.cidade.trim()));
  const podeAvancar = (e: Etapa) =>
    e === "oque" ? erroTermos === null : e === "onde" ? localizacaoValida : true;
  const idx = ETAPAS.findIndex((e) => e.id === etapa);
  const vaiPara = (e: Etapa) => {
    const alvo = ETAPAS.findIndex((x) => x.id === e);
    if (ETAPAS.slice(0, alvo).every((x) => podeAvancar(x.id))) setEtapa(e);
  };

  const adicionarTermo = (novo: string) => {
    if (ehV1) return set("termo", novo);
    if (termos.some((t) => t.toLowerCase() === novo.toLowerCase())) {
      set("termo", termos.filter((t) => t.toLowerCase() !== novo.toLowerCase()).join(", "));
    } else {
      set("termo", [...termos, novo].join(", "));
    }
  };
  const removerTermo = (t: string) => set("termo", termos.filter((x) => x !== t).join(", "));

  const trocarUfs = (ufs: string[]) =>
    setC((atual) => ({ ...atual, ufs, cidadesSel: [], cidade: "" }));
  const adicionarCidade = (nome: string, uf?: string) => {
    const rotulo = uf && c.ufs.length > 1 ? `${nome} (${uf})` : nome;
    if (!c.cidadesSel.includes(rotulo)) set("cidadesSel", [...c.cidadesSel, rotulo]);
    setCidadeBusca("");
  };

  const trocarMotor = (engine: Engine) =>
    setC((atual) => ({
      ...atual,
      engine,
      ufs: engine === "v1" ? atual.ufs.slice(0, 1) : atual.ufs,
      termo: engine === "v1" ? dividirTermos(atual.termo).slice(0, 1).join(", ") : atual.termo,
      cidade: engine === "v1" ? atual.cidade || atual.cidadesSel[0]?.replace(/\s*\([A-Z]{2}\)$/, "") || "" : atual.cidade,
    }));

  const alteradasAvancadas = [
    c.engine === "v1",
    !!c.rate, !!c.concurrency, !!c.workers, !!c.extras.trim(), c.refazer,
    ...Object.values(c.avancado).map((v) => !!v.trim()),
    c.tilingReabrir, c.manterChrome,
  ].filter(Boolean).length;

  const limpar = () => {
    setC(VAZIO);
    setOrigem(null);
    setEtapa("oque");
    setErro(null);
    setBuscaCatalogo("");
    setCidadeBusca("");
  };

  const iniciar = async () => {
    setErro(null);
    if (erroTermos) return setErro(erroTermos);
    if (!localizacaoValida) return setErro("Escolha onde buscar antes de iniciar.");
    setLoading(true);
    try {
      const job = await api.criarJob(corpoDoJob(c));
      setAviso(`Coleta "${job.termo}" iniciada.`);
      onConcluido(job.id);
    } catch (e: any) {
      setErro(e?.message ?? "Não foi possível iniciar a coleta.");
    } finally {
      setLoading(false);
    }
  };

  const coletasBase = (datasets.data ?? []).filter((d) => d.total > 0);

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-surface">
      {/* cabeçalho + etapas */}
      <header className="flex shrink-0 flex-col border-b border-line bg-surface">
        <div className="flex items-center justify-between gap-3 px-4 pt-3 md:px-6">
          <div className="min-w-0">
            <h1 className="text-[15px] font-semibold text-ink">Nova coleta</h1>
            <p className="text-[12px] text-ink-2">
              {origem
                ? `Repetindo a coleta "${origem}". Confira e inicie.`
                : "Escolha o que buscar e onde. O resto já vem pronto."}
            </p>
          </div>
          <Button variant="ghost" size="sm" onClick={limpar}>
            <X className="size-3.5" />
            Limpar
          </Button>
        </div>
        <nav aria-label="Etapas da coleta" className="flex gap-1 px-2 pt-2 md:px-5">
          {ETAPAS.map((e, i) => {
            const ativo = e.id === etapa;
            const liberada = ETAPAS.slice(0, i).every((x) => podeAvancar(x.id));
            return (
              <button
                key={e.id}
                type="button"
                disabled={!liberada}
                aria-current={ativo ? "step" : undefined}
                onClick={() => vaiPara(e.id)}
                className={cn(
                  "relative flex min-w-0 flex-1 items-center justify-center gap-1.5 px-2 py-2 text-[12px] font-medium transition-colors md:flex-none md:px-4",
                  ativo ? "text-accent" : liberada ? "text-ink-2 hover:text-ink" : "cursor-not-allowed text-ink-3/60",
                )}
              >
                <span className={cn("grid size-5 shrink-0 place-items-center rounded-full text-[11px]", ativo ? "bg-accent text-white" : "bg-subtle text-ink-2")}>
                  {i < idx ? <Check className="size-3" /> : i + 1}
                </span>
                <span className="truncate md:hidden">{e.curto}</span>
                <span className="hidden md:inline">{e.label}</span>
                {ativo && <span className="absolute inset-x-1 bottom-0 h-0.5 rounded bg-accent" />}
              </button>
            );
          })}
        </nav>
      </header>

      <main className="min-h-0 flex-1 overflow-y-auto">
        {erro && (
          <div role="alert" className="mx-4 mt-4 flex items-start gap-2 rounded-lg border border-danger/30 bg-danger-soft p-3 text-danger md:mx-6">
            <AlertCircle className="mt-0.5 size-4 shrink-0" />
            <span className="text-[12.5px] leading-relaxed">{erro}</span>
          </div>
        )}

        {/* ---------------------------------------------------------- 1. O que */}
        {etapa === "oque" && (
          <div className="mx-auto max-w-4xl space-y-5 p-4 md:p-6">
            <Titulo
              titulo="O que você quer buscar?"
              texto="Digite o tipo de lugar, como você buscaria no Google Maps, ou escolha um dos segmentos prontos."
            />

            <section className="space-y-2">
              <label htmlFor="termo" className="flex items-center gap-1.5 text-[13px] font-semibold text-ink">
                Termo de busca
                <Ajuda texto={ehV1 ? "A busca detalhada aceita um termo só." : "Até 8 termos, separados por vírgula. Cada um é buscado em cada cidade, e o resultado sai junto, sem repetidos."} />
              </label>
              <Input
                id="termo"
                value={c.termo}
                onChange={(e) => set("termo", e.target.value)}
                placeholder="Ex.: pet shop, clínica veterinária"
                className="h-10 text-[14px]"
                aria-invalid={c.termo !== "" && erroTermos !== null}
                aria-describedby="termo-ajuda"
                autoFocus
              />
              <div id="termo-ajuda" aria-live="polite" className="min-h-5">
                {c.termo !== "" && erroTermos ? (
                  <p className="flex items-center gap-1 text-[11.5px] text-danger">
                    <AlertCircle className="size-3" /> {erroTermos}
                  </p>
                ) : termos.length > 0 ? (
                  <div className="flex flex-wrap gap-1.5">
                    {termos.map((t) => (
                      <span key={t} className="inline-flex items-center gap-1 rounded-md bg-accent-soft px-2 py-0.5 text-[12px] font-medium text-accent">
                        {t}
                        <button type="button" aria-label={`Tirar ${t}`} onClick={() => removerTermo(t)} className="rounded p-0.5 hover:bg-accent/15">
                          <X className="size-3" />
                        </button>
                      </span>
                    ))}
                  </div>
                ) : null}
              </div>
            </section>

            <section className="space-y-3">
              <div className="relative max-w-lg">
                <Search className="absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3" />
                <Input
                  value={buscaCatalogo}
                  onChange={(e) => setBuscaCatalogo(e.target.value)}
                  placeholder={`Procurar entre ${totalTermos(catalogo).toLocaleString("pt-BR")} segmentos prontos…`}
                  className="h-9 pl-10"
                  aria-label="Procurar segmento pronto"
                />
              </div>

              {buscaCatalogo.trim() ? (
                resultadosCatalogo.length === 0 ? (
                  <p className="text-[12.5px] text-ink-3">
                    Nenhum segmento pronto com esse nome. Sem problema: digite o termo no campo acima.
                  </p>
                ) : (
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
                    {resultadosCatalogo.map((item) => (
                      <BotaoTermo key={item.termo} termo={item.termo} categoria={rotuloCategoria(item.grupo)} ativo={termos.some((t) => t.toLowerCase() === item.termo.toLowerCase())} onClick={() => adicionarTermo(item.termo)} />
                    ))}
                  </div>
                )
              ) : (
                <div className="space-y-2">
                  {Object.entries(catalogo ?? {}).map(([top, grupos]) => (
                    <div key={top} className="space-y-1.5">
                      <p className="text-[11px] font-semibold tracking-wide text-ink-3 uppercase">{rotuloCategoria(top)}</p>
                      <div className="flex flex-wrap gap-1.5">
                        {Object.keys(grupos).map((g) => {
                          const chave = `${top}::${g}`;
                          const aberto = categoriaAberta === chave;
                          return (
                            <button
                              key={chave}
                              type="button"
                              aria-expanded={aberto}
                              onClick={() => setCategoriaAberta(aberto ? null : chave)}
                              className={cn("rounded-md border px-2.5 py-1 text-[12px] transition-colors", aberto ? "border-accent bg-accent-soft text-accent" : "border-line text-ink-2 hover:bg-subtle")}
                            >
                              {rotuloCategoria(g)}
                            </button>
                          );
                        })}
                      </div>
                      {Object.keys(grupos).map((g) =>
                        categoriaAberta === `${top}::${g}` ? (
                          <div key={g} className="grid max-h-[40vh] grid-cols-1 gap-2 overflow-y-auto rounded-lg border border-line p-2 sm:grid-cols-2 lg:grid-cols-3">
                            {(grupos[g] ?? []).map((t) => (
                              <BotaoTermo key={t} termo={t} ativo={termos.some((x) => x.toLowerCase() === t.toLowerCase())} onClick={() => adicionarTermo(t)} />
                            ))}
                          </div>
                        ) : null,
                      )}
                    </div>
                  ))}
                  {!catalogo && <p className="text-[12.5px] text-ink-3">Carregando segmentos…</p>}
                </div>
              )}
            </section>

            <Dica>
              Use o nome do tipo de lugar (<b>dentista</b>, <b>pet shop</b>), sem "melhor" ou "barato". Termo genérico traz mais resultados; específico traz menos e mais certeiros.
            </Dica>
          </div>
        )}

        {/* ---------------------------------------------------------- 2. Onde */}
        {etapa === "onde" && (
          <div className="mx-auto max-w-5xl space-y-5 p-4 md:p-6">
            <Titulo
              titulo="Onde buscar?"
              texto={ehV1 ? "A busca detalhada é feita em uma cidade só." : "Um estado inteiro, vários estados, o Brasil inteiro ou só algumas cidades."}
            />

            <section className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-[13px] font-semibold text-ink">{ehV1 ? "Estado" : "Estados"}</h3>
                <div className="flex flex-wrap items-center gap-1">
                  {!ehV1 && (
                    <Button variant="ghost" size="xs" onClick={() => trocarUfs(ufsCatalogo.map((x) => x.sigla))} disabled={!ufsCatalogo.length}>
                      Brasil inteiro
                    </Button>
                  )}
                  <Button variant="ghost" size="xs" onClick={() => trocarUfs([])} disabled={!c.ufs.length}>
                    <X className="size-3" /> Limpar
                  </Button>
                </div>
              </div>
              {!ehV1 && regioes.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-[12px] text-ink-3">Regiões:</span>
                  {regioes.map((r) => {
                    const ativa = r.ufs.every((s) => c.ufs.includes(s));
                    return (
                      <button
                        key={r.sigla}
                        type="button"
                        aria-pressed={ativa}
                        title={`${r.nome}: ${r.ufs.join(", ")}`}
                        onClick={() => trocarUfs(aplicarRegiao(c.ufs, r.ufs, true))}
                        className={cn("rounded-md border px-2.5 py-1 text-[12px] font-medium transition-colors", ativa ? "border-accent bg-accent-soft text-accent" : "border-line text-ink-2 hover:bg-subtle")}
                      >
                        {r.nome}
                      </button>
                    );
                  })}
                </div>
              )}
              <div className="grid grid-cols-3 gap-1.5 sm:grid-cols-5 md:grid-cols-7 lg:grid-cols-9">
                {ufsCatalogo.map((uf) => {
                  const ativo = c.ufs.includes(uf.sigla);
                  return (
                    <button
                      key={uf.sigla}
                      type="button"
                      aria-pressed={ativo}
                      title={uf.nome}
                      onClick={() => trocarUfs(alternarUf(c.ufs, uf.sigla, !ehV1))}
                      className={cn("flex flex-col items-center rounded-lg border px-1 py-2 transition-colors", ativo ? "border-accent bg-accent-soft text-accent" : "border-line text-ink-2 hover:bg-subtle")}
                    >
                      <span className="text-[13px] font-bold">{uf.sigla}</span>
                      <span className="w-full truncate text-center text-[10px] opacity-80">{uf.nome}</span>
                    </button>
                  );
                })}
              </div>
            </section>

            {c.ufs.length > 0 && (
              <section className="space-y-3 border-t border-line pt-4">
                <h3 className="text-[13px] font-semibold text-ink">{ehV1 ? "Cidade" : "Cidades (opcional)"}</h3>
                {ehV1 ? (
                  <div className="max-w-md">
                    <Input
                      value={c.cidade}
                      onChange={(e) => set("cidade", e.target.value)}
                      placeholder="Digite o nome da cidade…"
                      list="cidades-v1"
                      aria-label="Cidade"
                    />
                    <datalist id="cidades-v1">
                      {muns.map((m) => <option key={m.id} value={m.nome} />)}
                    </datalist>
                  </div>
                ) : (
                  <>
                    <p className="text-[12px] text-ink-2">
                      Deixe vazio para buscar em <b>todas as cidades</b> {c.ufs.length === 1 ? `de ${c.ufs[0]}` : "dos estados escolhidos"}, ou adicione só as que quer.
                    </p>
                    <div className="relative max-w-md">
                      <Search className="absolute top-1/2 left-3 size-4 -translate-y-1/2 text-ink-3" />
                      <Input value={cidadeBusca} onChange={(e) => setCidadeBusca(e.target.value)} placeholder="Adicionar cidade…" className="pl-10" aria-label="Adicionar cidade" />
                    </div>
                    {cidadeBusca && muns.length > 0 && (
                      <div className="max-h-48 max-w-md overflow-y-auto rounded-lg border border-line bg-surface">
                        {muns
                          .filter((m) => !c.cidadesSel.includes(c.ufs.length > 1 ? `${m.nome} (${m.uf})` : m.nome))
                          .slice(0, 10)
                          .map((m) => (
                            <button key={m.id} type="button" onClick={() => adicionarCidade(m.nome, m.uf)} className="w-full border-b border-line px-3 py-2 text-left text-[12.5px] last:border-0 hover:bg-subtle">
                              {m.nome} <span className="ml-1 text-[11px] text-ink-3">{m.uf}</span>
                            </button>
                          ))}
                      </div>
                    )}
                    {c.cidadesSel.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5">
                        {c.cidadesSel.map((nome) => (
                          <span key={nome} className="inline-flex items-center gap-1 rounded-md bg-accent-soft px-2 py-0.5 text-[12px] font-medium text-accent">
                            {nome}
                            <button type="button" aria-label={`Tirar ${nome}`} onClick={() => set("cidadesSel", c.cidadesSel.filter((x) => x !== nome))} className="rounded p-0.5 hover:bg-accent/15">
                              <X className="size-3" />
                            </button>
                          </span>
                        ))}
                        <Button variant="ghost" size="xs" onClick={() => set("cidadesSel", [])}>Limpar cidades</Button>
                      </div>
                    )}
                  </>
                )}
              </section>
            )}

            {c.ufs.length > 0 && (
              <Dica>
                {ehV1
                  ? "Busca detalhada em uma cidade."
                  : `Vai buscar em ${municipiosCobertos.toLocaleString("pt-BR")} ${municipiosCobertos === 1 ? "cidade" : "cidades"} (${rotuloUfs(c.ufs)}). Primeira vez? Em Opções, teste antes com poucas cidades.`}
              </Dica>
            )}
          </div>
        )}

        {/* -------------------------------------------------------- 3. Opções */}
        {etapa === "opcoes" && (
          <div className="mx-auto max-w-3xl space-y-4 p-4 md:p-6">
            <Titulo titulo="Opções" texto="Tudo já vem no padrão recomendado. Mude só se precisar." />

            {!ehV1 && (
              <div className="grid gap-3 sm:grid-cols-2">
                <CampoNumero id="limite" rotulo="Testar com poucas cidades" ajuda="Coleta só as primeiras N cidades. Vazio = todas. Bom para testar antes de um estado grande." valor={c.limite} placeholder="todas" onChange={(v) => set("limite", v)} min={1} />
                <CampoNumero id="max-minutos" rotulo="Parar depois de N minutos" ajuda="Para de começar cidades novas depois desse tempo. Dá para continuar depois pelo Histórico." valor={c.maxMinutos} placeholder="sem limite" onChange={(v) => set("maxMinutos", v)} min={1} />
              </div>
            )}

            {!ehV1 && (
              <Caixa
                id="completar-tiling"
                marcado={c.completarTiling && termos.length === 1}
                desabilitado={termos.length > 1}
                onChange={(v) => set("completarTiling", v)}
                titulo="Completar cidades grandes"
                texto="Depois da busca principal, divide as cidades com 100 ou mais lugares em pedaços do mapa para achar os que faltaram. Leva mais tempo."
                aviso={termos.length > 1 ? "Disponível só com um termo de busca." : undefined}
              />
            )}

            <Caixa
              id="enriquecer"
              marcado={c.enriquecer}
              onChange={(v) => set("enriquecer", v)}
              titulo="Buscar e-mails e redes sociais ao terminar"
              texto="Visita o site de cada empresa encontrada. Pode levar de minutos a horas, dependendo de quantas têm site."
            />

            {!ehV1 && (
              <div className="space-y-2 rounded-lg border border-line p-3">
                <label htmlFor="baseline" className="flex items-center gap-1.5 text-[12.5px] font-medium text-ink">
                  Avisar o que mudou desde uma coleta anterior
                  <Ajuda texto="Ao terminar, compara com a coleta escolhida e mostra quantos lugares são novos ou sumiram. Bom para quem coleta todo mês." />
                </label>
                <select
                  id="baseline"
                  value={c.baseline}
                  onChange={(e) => set("baseline", e.target.value)}
                  className="h-9 w-full rounded-md border border-line bg-surface px-2 text-[12.5px] text-ink"
                >
                  <option value="">Não comparar</option>
                  {coletasBase.map((d) => (
                    <option key={d.id} value={d.id}>{rotuloColeta(d)}</option>
                  ))}
                </select>
                {c.baseline && (
                  <CampoNumero id="alerta-minimo" rotulo="Avisar a partir de quantas mudanças" ajuda="Novos + sumidos. Padrão: 1 (qualquer mudança)." valor={c.alertaMinimo} placeholder="1" onChange={(v) => set("alertaMinimo", v)} min={1} />
                )}
              </div>
            )}

            {/* avançadas */}
            <section className="rounded-lg border border-line">
              <button
                type="button"
                aria-expanded={avancadoAberto}
                onClick={() => setAvancadoAberto(!avancadoAberto)}
                className="flex w-full items-center justify-between px-3 py-2.5 text-left text-[12.5px] font-medium text-ink-2 hover:text-ink"
              >
                <span>
                  Opções avançadas
                  {alteradasAvancadas > 0 && <span className="ml-2 rounded bg-accent-soft px-1.5 py-0.5 text-[11px] text-accent">{alteradasAvancadas} alterada(s)</span>}
                </span>
                <ChevronDown className={cn("size-4 transition-transform", avancadoAberto && "rotate-180")} />
              </button>
              {avancadoAberto && (
                <div className="space-y-4 border-t border-line p-3">
                  <Grupo titulo="Tipo de busca">
                    <div className="grid gap-2 sm:grid-cols-2">
                      <Opcao ativo={!ehV1} onClick={() => trocarMotor("v2")} titulo="Busca completa (recomendado)" texto="Pagina até acabarem os resultados, em quantas cidades quiser." />
                      <Opcao ativo={ehV1} onClick={() => trocarMotor("v1")} titulo="Busca detalhada" texto="Uma cidade só; abre a página de cada lugar, mas traz no máximo ~120." />
                    </div>
                    {ehV1 && (
                      <div className="grid gap-3 sm:grid-cols-2">
                        <CampoNumero id="scrolls" rotulo="Rolagens da lista" ajuda="0 = rolar até o fim (recomendado)." valor={c.scrolls} placeholder="0" onChange={(v) => set("scrolls", v)} min={0} />
                        <CampoNumero id="detalhes" rotulo="Páginas de detalhe a abrir" ajuda="Vazio = padrão." valor={c.detalhes} placeholder="padrão" onChange={(v) => set("detalhes", v)} min={0} />
                        <Caixa id="sem-detalhes" marcado={c.semDetalhes} onChange={(v) => set("semDetalhes", v)} titulo="Rápida, sem páginas de detalhe" texto="Só os dados da lista." />
                      </div>
                    )}
                  </Grupo>

                  {!ehV1 && (
                    <Grupo titulo="Ritmo">
                      <div className="grid gap-3 sm:grid-cols-3">
                        <CampoNumero id="rate" rotulo="Velocidade (buscas por segundo)" ajuda="Mais rápido aumenta o risco de o Google bloquear. Se foi bloqueado, use 1,5." valor={c.rate} placeholder="2,5" onChange={(v) => set("rate", v)} min={0.1} passo={0.1} />
                        <CampoNumero id="concurrency" rotulo="Buscas simultâneas" ajuda="Quantas buscas o navegador faz de uma vez. Quem limita de verdade é a Velocidade." valor={c.concurrency} placeholder="4" onChange={(v) => set("concurrency", v)} min={1} />
                        <CampoNumero id="workers" rotulo="Navegadores ao mesmo tempo" ajuda="Só ajuda com mais de uma conexão de internet. Deixe 1." valor={c.workers} placeholder="1" onChange={(v) => set("workers", v)} min={1} />
                      </div>
                      <CampoNumero id="max-erros" rotulo="Parar depois de N cidades seguidas com erro" ajuda="Protege contra insistir quando o Chrome fechou ou a internet caiu. 0 desliga." valor={c.avancado.max_erros_seguidos} placeholder="10" onChange={(v) => setAv("max_erros_seguidos", v)} min={0} />
                    </Grupo>
                  )}

                  {!ehV1 && (
                    <Grupo titulo="Busca">
                      <div className="space-y-1">
                        <label htmlFor="extras" className="flex items-center gap-1.5 text-[12px] font-medium text-ink">
                          Buscas extras em cidades pequenas
                          <Ajuda texto="Quando uma cidade traz menos de 40 lugares, tenta outras formas de busca. Vazio = padrão do termo. Separe por ponto e vírgula; use {cidade} e {uf}." />
                        </label>
                        <Input id="extras" value={c.extras} onChange={(e) => set("extras", e.target.value)} placeholder="padrão do termo" className="font-mono text-[11.5px]" />
                      </div>
                      <Caixa id="refazer" marcado={c.refazer} onChange={(v) => set("refazer", v)} titulo="Coletar de novo as cidades já feitas" texto="Ignora o que já foi coletado e busca tudo de novo." />
                    </Grupo>
                  )}

                  {!ehV1 && (
                    <Grupo titulo="Cidades grandes" nota={c.completarTiling ? undefined : "Valem quando \"Completar cidades grandes\" está marcado."}>
                      <div className="grid gap-3 sm:grid-cols-3">
                        <CampoNumero id="tiling-min" rotulo="Entrar a partir de N lugares" ajuda="Cidades com pelo menos esse número de lugares são completadas." valor={c.avancado.tiling_min} placeholder="100" onChange={(v) => setAv("tiling_min", v)} min={1} />
                        <CampoNumero id="tile-km" rotulo="Tamanho inicial do pedaço (km)" ajuda="O mapa da cidade é coberto com quadrados desse tamanho." valor={c.avancado.tile_km} placeholder="12" onChange={(v) => setAv("tile_km", v)} min={0.5} passo={0.5} />
                        <CampoNumero id="tile-min-km" rotulo="Menor pedaço (km)" ajuda="Quadrados não são divididos abaixo desse tamanho." valor={c.avancado.tile_min_km} placeholder="1,5" onChange={(v) => setAv("tile_min_km", v)} min={0.2} passo={0.1} />
                        <CampoNumero id="tile-split" rotulo="Dividir com N lugares" ajuda="Um pedaço que traz esse número de lugares é dividido em 4." valor={c.avancado.tile_split} placeholder="100" onChange={(v) => setAv("tile_split", v)} min={20} />
                        <CampoNumero id="tiling-max-req" rotulo="Máximo de buscas por cidade" ajuda="Limite de segurança por cidade." valor={c.avancado.tiling_max_req} placeholder="1500" onChange={(v) => setAv("tiling_max_req", v)} min={10} />
                      </div>
                      <Caixa id="tiling-reabrir" marcado={c.tilingReabrir} onChange={(v) => set("tilingReabrir", v)} titulo="Reabrir pedaços que ficaram cheios" texto="Divide de novo pedaços já feitos que bateram no limite." />
                    </Grupo>
                  )}

                  <Grupo titulo="Navegador">
                    <div className="space-y-1">
                      <label htmlFor="chrome" className="flex items-center gap-1.5 text-[12px] font-medium text-ink">
                        Caminho do navegador
                        <Ajuda texto="Vazio = o Chrome instalado. Aceita chrome.exe, msedge.exe, brave.exe ou chromium.exe." />
                      </label>
                      <Input id="chrome" value={c.avancado.chrome} onChange={(e) => setAv("chrome", e.target.value)} placeholder="Chrome instalado" className="font-mono text-[11.5px]" />
                    </div>
                    {!ehV1 && (
                      <Caixa id="manter-chrome" marcado={c.manterChrome} onChange={(v) => set("manterChrome", v)} titulo="Manter o navegador aberto no fim" texto="Útil para conferir o que aconteceu. Feche-o você depois." />
                    )}
                  </Grupo>

                  <div className="flex justify-end">
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() =>
                        setC((atual) => ({
                          ...atual,
                          engine: "v2",
                          rate: "",
                          concurrency: "",
                          workers: "",
                          extras: "",
                          refazer: false,
                          scrolls: "",
                          detalhes: "",
                          semDetalhes: false,
                          avancado: AVANCADO_VAZIO,
                          tilingReabrir: false,
                          manterChrome: false,
                        }))
                      }
                    >
                      <RotateCcw className="size-3.5" /> Voltar tudo ao padrão
                    </Button>
                  </div>
                </div>
              )}
            </section>
          </div>
        )}

        {/* ------------------------------------------------------- 4. Revisar */}
        {etapa === "revisar" && (
          <div className="mx-auto max-w-3xl space-y-4 p-4 md:p-6">
            <Titulo titulo="Revisar e iniciar" texto="Confira antes de começar. Você pode voltar e mudar qualquer etapa." />
            <dl className="divide-y divide-line rounded-lg border border-line">
              <Linha rotulo="O que" valor={termos.join(", ") || "—"} onEditar={() => setEtapa("oque")} />
              <Linha
                rotulo="Onde"
                valor={
                  ehV1
                    ? `${c.cidade || "—"} (${c.ufs[0] ?? "—"})`
                    : c.cidadesSel.length
                      ? c.cidadesSel.join(", ")
                      : c.ufs.length >= 27
                        ? "Brasil inteiro"
                        : `${c.ufs.length > 1 ? "Estados inteiros" : "Estado inteiro"}: ${rotuloUfs(c.ufs) || "—"}`
                }
                onEditar={() => setEtapa("onde")}
              />
              <Linha rotulo="Tipo de busca" valor={ehV1 ? "Busca detalhada (1 cidade, até ~120 lugares)" : "Busca completa"} onEditar={() => setEtapa("opcoes")} />
              {!ehV1 && c.limite && <Linha rotulo="Testar com" valor={`as primeiras ${c.limite} cidades`} onEditar={() => setEtapa("opcoes")} />}
              {!ehV1 && c.maxMinutos && <Linha rotulo="Parar depois de" valor={`${c.maxMinutos} minutos`} onEditar={() => setEtapa("opcoes")} />}
              {!ehV1 && <Linha rotulo="Cidades grandes" valor={c.completarTiling && termos.length === 1 ? "Completar depois da busca principal" : "Não completar"} onEditar={() => setEtapa("opcoes")} />}
              <Linha rotulo="E-mails e redes" valor={c.enriquecer ? "Buscar ao terminar" : "Não buscar"} onEditar={() => setEtapa("opcoes")} />
              {!ehV1 && c.baseline && (
                <Linha
                  rotulo="Avisar mudanças desde"
                  valor={(() => {
                    const d = coletasBase.find((x) => x.id === c.baseline);
                    return `${d ? rotuloColeta(d) : c.baseline}${c.alertaMinimo ? ` (a partir de ${c.alertaMinimo})` : ""}`;
                  })()}
                  onEditar={() => setEtapa("opcoes")}
                />
              )}
              {alteradasAvancadas > 0 && <Linha rotulo="Opções avançadas" valor={`${alteradasAvancadas} alterada(s)`} onEditar={() => { setEtapa("opcoes"); setAvancadoAberto(true); }} />}
              <Linha
                rotulo="Tempo estimado"
                valor={`${estimativa}${c.enriquecer ? " + a busca de e-mails" : ""}${c.completarTiling && termos.length === 1 ? " + completar cidades grandes" : ""}`}
              />
            </dl>
            <Dica>
              A coleta roda em segundo plano e aparece no Histórico. Deixe o computador ligado e a janela do iniciar.bat aberta até terminar. Os resultados aparecem em Explorar empresas.
            </Dica>
          </div>
        )}
      </main>

      {/* navegação: sempre visível no rodapé */}
      <footer className="flex shrink-0 items-center justify-between gap-2 border-t border-line bg-surface px-4 py-3 md:px-6">
        <Button variant="ghost" size="sm" onClick={() => setEtapa(ETAPAS[Math.max(0, idx - 1)]!.id)} disabled={idx === 0}>
          <ChevronLeft className="size-4" /> Voltar
        </Button>
        <span className="text-[11.5px] text-ink-3">
          Etapa {idx + 1} de {ETAPAS.length}
          <span className="hidden sm:inline">: {ETAPAS[idx]!.label}</span>
        </span>
        {etapa === "revisar" ? (
          <Button size="sm" onClick={iniciar} disabled={loading || erroTermos !== null || !localizacaoValida}>
            {loading ? <Loader2 className="size-4 animate-spin" /> : <Play className="size-4" />}
            {loading ? "Iniciando…" : "Iniciar coleta"}
          </Button>
        ) : (
          <Button size="sm" onClick={() => setEtapa(ETAPAS[idx + 1]!.id)} disabled={!podeAvancar(etapa)}>
            Próximo <ChevronRight className="size-4" />
          </Button>
        )}
      </footer>
    </div>
  );
}

/* ------------------------------------------------------------------ peças */

function Titulo({ titulo, texto }: { titulo: string; texto: string }) {
  return (
    <header>
      <h2 className="text-[17px] font-semibold text-ink">{titulo}</h2>
      <p className="mt-1 text-[13px] text-ink-2">{texto}</p>
    </header>
  );
}

function Ajuda({ texto }: { texto: string }) {
  return (
    <Tip label={texto}>
      <button type="button" aria-label={texto} className="rounded text-ink-3 hover:text-ink">
        <HelpCircle className="size-3.5" />
      </button>
    </Tip>
  );
}

function Dica({ children }: { children: ReactNode }) {
  return <p className="rounded-lg border border-line bg-subtle/50 px-3 py-2 text-[12px] leading-relaxed text-ink-2">{children}</p>;
}

function BotaoTermo({ termo, categoria, ativo, onClick }: { termo: string; categoria?: string; ativo: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      aria-pressed={ativo}
      onClick={onClick}
      className={cn("flex items-center gap-2 rounded-lg border p-2.5 text-left transition-colors", ativo ? "border-accent bg-accent-soft/50" : "border-line hover:border-accent/40 hover:bg-subtle")}
    >
      <span className="min-w-0 flex-1">
        <span className="block text-[12.5px] font-medium text-ink">{termo}</span>
        {categoria && <span className="block truncate text-[11px] text-ink-3">{categoria}</span>}
      </span>
      {ativo ? <Check className="size-3.5 shrink-0 text-accent" /> : <span className="text-[11px] text-ink-3">adicionar</span>}
    </button>
  );
}

function CampoNumero({
  id, rotulo, ajuda, valor, placeholder, onChange, min, passo = 1,
}: {
  id: string; rotulo: string; ajuda: string; valor: string; placeholder: string;
  onChange: (v: string) => void; min?: number; passo?: number;
}) {
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="flex items-center gap-1.5 text-[12px] font-medium text-ink">
        {rotulo}
        <Ajuda texto={ajuda} />
      </label>
      <Input id={id} type="number" inputMode="decimal" min={min} step={passo} value={valor} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
      <p className="text-[11px] text-ink-3">Padrão: {placeholder}</p>
    </div>
  );
}

function Caixa({
  id, marcado, desabilitado, onChange, titulo, texto, aviso,
}: {
  id: string; marcado: boolean; desabilitado?: boolean; onChange: (v: boolean) => void;
  titulo: string; texto: string; aviso?: string;
}) {
  return (
    <label htmlFor={id} className={cn("flex items-start gap-3 rounded-lg border border-line p-3 transition-colors", desabilitado ? "cursor-not-allowed opacity-60" : "cursor-pointer hover:bg-subtle")}>
      <input id={id} type="checkbox" checked={marcado} disabled={desabilitado} onChange={(e) => onChange(e.target.checked)} className="mt-0.5 size-4 rounded accent-accent" />
      <span>
        <span className="block text-[12.5px] font-medium text-ink">{titulo}</span>
        <span className="mt-0.5 block text-[11.5px] text-ink-3">{texto}</span>
        {aviso && <span className="mt-1 block text-[11px] text-warn">{aviso}</span>}
      </span>
    </label>
  );
}

function Grupo({ titulo, nota, children }: { titulo: string; nota?: string; children: ReactNode }) {
  return (
    <fieldset className="space-y-3">
      <legend className="text-[11.5px] font-semibold tracking-wide text-ink-3 uppercase">{titulo}</legend>
      {nota && <p className="text-[11.5px] text-ink-3">{nota}</p>}
      {children}
    </fieldset>
  );
}

function Opcao({ ativo, onClick, titulo, texto }: { ativo: boolean; onClick: () => void; titulo: string; texto: string }) {
  return (
    <button type="button" aria-pressed={ativo} onClick={onClick} className={cn("rounded-lg border p-3 text-left transition-colors", ativo ? "border-accent bg-accent-soft/50" : "border-line hover:bg-subtle")}>
      <span className="block text-[12.5px] font-medium text-ink">{titulo}</span>
      <span className="mt-0.5 block text-[11.5px] text-ink-3">{texto}</span>
    </button>
  );
}

function Linha({ rotulo, valor, onEditar }: { rotulo: string; valor: string; onEditar?: () => void }) {
  return (
    <div className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 px-3 py-2.5">
      <dt className="w-40 shrink-0 text-[12px] text-ink-3">{rotulo}</dt>
      <dd className="min-w-0 flex-1 text-[12.5px] break-words text-ink">{valor}</dd>
      {onEditar && (
        <button type="button" onClick={onEditar} className="text-[11.5px] text-accent hover:underline">
          mudar
        </button>
      )}
    </div>
  );
}
