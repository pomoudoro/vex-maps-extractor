import { useState, useCallback, useMemo } from "react";
import { api } from "@/api/client";
import { useEstados, useMunicipios, useCatalogo } from "@/hooks/queries";
import { useColetaStore } from "@/state/jobs";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tip } from "@/components/ui/tooltip";
import { 
  MapPin, Search, Cpu, AlertCircle, ChevronLeft, ChevronRight, HelpCircle,
  Loader2, CheckCircle2, Sparkles, Map, Database, Zap, Settings, X,
  Building2, FileText, Eye, Layers,
  BookOpen, ChevronDown, ChevronUp,
  Info, Target, Globe
} from "lucide-react";
import { cn } from "@/lib/utils";
import { Separator } from "@/components/ui/separator";
import { aplicarRegiao, alternarUf, regioesDe, rotuloUfs } from "./ufs";
import { estimarSegundos, formatarEstimativa } from "./estimativa";
import { dividirTermos, validarTermos, MAX_TERMOS } from "./termos";

type Engine = "v1" | "v2";
type Etapa = "descoberta" | "motor" | "localizacao" | "pesquisa" | "config" | "revisao";

const ETAPAS: { id: Etapa; label: string; icon: any; description: string }[] = [
  { id: "descoberta", label: "Descoberta", icon: Sparkles, description: "Explorar segmentos e sugestões" },
  { id: "motor", label: "Motor", icon: Cpu, description: "Escolha do mecanismo de coleta" },
  { id: "localizacao", label: "Localização", icon: MapPin, description: "Estado e municípios" },
  { id: "pesquisa", label: "Pesquisa", icon: Search, description: "Termo de busca" },
  { id: "config", label: "Configurações", icon: Settings, description: "Parâmetros avançados" },
  { id: "revisao", label: "Revisão & Execução", icon: FileText, description: "Validar e iniciar" },
];


interface JobFormProps {
  onConcluido: (jobId: string) => void;
}

export function JobForm({ onConcluido }: JobFormProps) {
  const { setAviso } = useColetaStore();
  const { data: estados } = useEstados();
  const { data: catalogo } = useCatalogo();
  const [etapa, setEtapa] = useState<Etapa>("descoberta");
  const [loading, setLoading] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [buscaCategoria, setBuscaCategoria] = useState("");
  const [topExpandido, setTopExpandido] = useState<string | null>(null);
  const [grupoExpandido, setGrupoExpandido] = useState<string | null>(null);
  const [cidadeBusca, setCidadeBusca] = useState("");
  const [cidadesSelecionadas, setCidadesSelecionadas] = useState<string[]>([]);
  const [showConfigAvancada, setShowConfigAvancada] = useState(false);

  const [engine, setEngine] = useState<Engine>("v2");
  const [ufs, setUfs] = useState<string[]>([]);
  const [termo, setTermo] = useState("");
  const [cidade, setCidade] = useState<string | null>(null);
  const [cidades, setCidades] = useState<string | null>(null);
  const [scrolls, setScrolls] = useState("");
  const [detalhes, setDetalhes] = useState("");
  const [sem_detalhes, setSemDetalhes] = useState(false);
  const [limite, setLimite] = useState("");
  const [workers, setWorkers] = useState("");
  const [concurrency, setConcurrency] = useState("");
  const [rate, setRate] = useState("");
  const [max_minutos, setMaxMinutos] = useState("");
  const [extras, setExtras] = useState("");
  const [refazer, setRefazer] = useState(false);
  const [completar_tiling, setCompletarTiling] = useState(false);
  const [enriquecer, setEnriquecer] = useState(true);

  const ufsCatalogo = estados?.itens ?? [];
  const regioes = useMemo(() => regioesDe(estados?.itens ?? []), [estados]);
  const ehV1 = engine === "v1";
  const multiplo = !ehV1;
  const ufUnica = ufs.length === 1 ? ufs[0] ?? "" : "";
  const erroTermos = validarTermos(termo, ehV1 ? 1 : MAX_TERMOS);
  const termosDigitados = dividirTermos(termo);
  const ehUltima = etapa === "revisao";
  const ehPrimeira = etapa === "descoberta";

  const ufBusca = ehV1 ? ufUnica : ufs.join(",");
  const munResp = useMunicipios(cidadeBusca || "", ufBusca || undefined);
  const muns = munResp.data?.itens ?? [];

  const municipiosCobertos = useMemo(() => {
    if (cidadesSelecionadas.length > 0) return cidadesSelecionadas.length;
    const porSigla = ufsCatalogo.reduce<Record<string, number>>((acc, e) => {
      acc[e.sigla] = e.municipios;
      return acc;
    }, {});
    return ufs.reduce((total, sigla) => total + (porSigla[sigla] ?? 0), 0);
  }, [cidadesSelecionadas, ufs, ufsCatalogo]);

  const termosCount = Math.max(1, termosDigitados.length);
  const taxa = parseFloat(rate) || 2.5;
  const estimativa = formatarEstimativa(estimarSegundos(municipiosCobertos, termosCount, taxa));

  const catalogoTopKeys = useMemo(() => (catalogo ? Object.keys(catalogo) : []), [catalogo]);

  const totalTermosCatalogo = useMemo(() => {
    if (!catalogo) return 0;
    let n = 0;
    for (const top of Object.keys(catalogo)) {
      for (const g of Object.keys(catalogo[top] ?? {})) {
        n += (catalogo[top]?.[g] ?? []).length;
      }
    }
    return n;
  }, [catalogo]);

  const termosFiltrados = useMemo(() => {
    const busca = buscaCategoria.trim().toLowerCase();
    if (!catalogo) return [] as { top: string; grupo: string; termo: string }[];
    const out: { top: string; grupo: string; termo: string }[] = [];
    for (const top of Object.keys(catalogo)) {
      for (const grupo of Object.keys(catalogo[top] ?? {})) {
        for (const termo of catalogo[top]?.[grupo] ?? []) {
          if (!busca || termo.toLowerCase().includes(busca) || grupo.toLowerCase().includes(busca) || top.toLowerCase().includes(busca)) {
            out.push({ top, grupo, termo });
          }
        }
      }
    }
    return out;
  }, [catalogo, buscaCategoria]);

  const gruposPorTop = useMemo(() => {
    if (!catalogo) return {} as Record<string, string[]>;
    const out: Record<string, string[]> = {};
    for (const top of Object.keys(catalogo)) {
      out[top] = Object.keys(catalogo[top] ?? {});
    }
    return out;
  }, [catalogo]);

  const localizacaoValida =
    ufs.length > 0 && (!ehV1 || (ufs.length === 1 && !!cidade?.trim()));

  const podeAvancar = useCallback(() => {
    switch (etapa) {
      case "descoberta":
        return true;
      case "motor":
        return true;
      case "localizacao":
        return localizacaoValida;
      case "pesquisa":
        return erroTermos === null;
      case "config":
        return true;
      case "revisao":
        return erroTermos === null && localizacaoValida;
      default:
        return false;
    }
  }, [etapa, erroTermos, localizacaoValida]);

  const vaiProxima = () => {
    if (!podeAvancar()) return;
    const idx = ETAPAS.findIndex((e) => e.id === etapa);
    if (idx < ETAPAS.length - 1) setEtapa(ETAPAS[idx + 1]!.id);
  };

  const vaiAnterior = () => {
    const idx = ETAPAS.findIndex((e) => e.id === etapa);
    if (idx > 0) setEtapa(ETAPAS[idx - 1]!.id);
  };

  const selecionarCategoria = (termoCat: string) => {
    setTermo(termoCat);
    vaiProxima();
  };

  const adicionarTermo = (novo: string) => {
    const atuais = dividirTermos(termo);
    if (atuais.some((t) => t.toLowerCase() === novo.toLowerCase())) return;
    setTermo([...atuais, novo].join(", "));
  };

  const selecionarSugestao = (novo: string) => {
    if (ehV1) {
      setTermo(novo);
      return;
    }
    adicionarTermo(novo);
  };

  const adicionarCidade = (nomeCidade: string, uf?: string) => {
    const rotulo = uf && ufs.length > 1 ? `${nomeCidade} (${uf})` : nomeCidade;
    if (!cidadesSelecionadas.includes(rotulo)) {
      const novas = [...cidadesSelecionadas, rotulo];
      setCidadesSelecionadas(novas);
      setCidades(novas.join(", "));
    }
    setCidadeBusca("");
  };

  const removerCidade = (nomeCidade: string) => {
    const novas = cidadesSelecionadas.filter(c => c !== nomeCidade);
    setCidadesSelecionadas(novas);
    setCidades(novas.length > 0 ? novas.join(", ") : null);
  };

  const limparCidades = () => {
    setCidadesSelecionadas([]);
    setCidades(null);
  };

  const onSubmit = async () => {
    setErro(null);
    if (erroTermos) {
      setErro(erroTermos);
      return;
    }
    setLoading(true);
    try {
      const body: Parameters<typeof api.criarJob>[0] = {
        engine,
        uf: ufs.join(",").toUpperCase(),
        termo: dividirTermos(termo).join(", "),
        enriquecer,
        ...(ehV1
          ? {
              cidade: cidade ?? undefined,
              scrolls: scrolls ? parseInt(scrolls, 10) || undefined : undefined,
              detalhes: detalhes ? parseInt(detalhes, 10) || undefined : undefined,
              sem_detalhes,
            }
          : {}),
        ...(!ehV1
          ? {
              cidades: cidades ?? undefined,
              limite: limite ? parseInt(limite, 10) || undefined : undefined,
              workers: workers ? parseInt(workers, 10) || undefined : undefined,
              concurrency: concurrency ? parseInt(concurrency, 10) || undefined : undefined,
              rate: rate ? parseFloat(rate) || undefined : undefined,
              max_minutos: max_minutos ? parseFloat(max_minutos) || undefined : undefined,
              extras: extras.trim() || undefined,
              refazer,
              completar_tiling: completar_tiling && termosDigitados.length === 1,
            }
          : {}),
      };
      const job = await api.criarJob(body);
      setAviso(`Coleta "${job.termo}" iniciada (${job.engine.toUpperCase()}) — acompanhando na execução.`);
      onConcluido(job.id);
    } catch (e: any) {
      setErro(e?.message ?? "Falha ao iniciar coleta.");
    } finally {
      setLoading(false);
    }
  };

  const limparFormulario = () => {
    setEngine("v2");
    setUfs([]);
    setTermo("");
    setCidade(null);
    setCidades(null);
    setCidadesSelecionadas([]);
    setScrolls("");
    setDetalhes("");
    setSemDetalhes(false);
    setLimite("");
    setWorkers("");
    setConcurrency("");
    setRate("");
    setMaxMinutos("");
    setExtras("");
    setRefazer(false);
    setCompletarTiling(false);
    setEnriquecer(true);
    setEtapa("descoberta");
    setErro(null);
  };

  return (
    <div className="flex h-full flex-col bg-surface">
      {/* Header com progresso */}
      <header className="flex shrink-0 flex-col border-b border-line bg-gradient-to-r from-chrome to-chrome-2">
        <div className="flex items-center justify-between px-4 py-3 md:px-6">
          <div className="flex items-center gap-3">
            <div className="grid size-10 place-items-center rounded-xl bg-accent text-white shadow-lg shadow-accent/20">
              <Globe className="size-5" />
            </div>
            <div>
              <h1 className="text-[15px] font-semibold text-chrome-ink">Criar nova pesquisa comercial</h1>
              <p className="text-[12px] text-chrome-muted">Descubra, configure e colete empresas com Google Maps</p>
            </div>
          </div>
          <Button variant="ghost" size="sm" onClick={limparFormulario} className="text-chrome-muted hover:text-chrome-ink hover:bg-chrome-3">
            <X className="size-3.5" />
            Limpar
          </Button>
        </div>
        
        {/* Barra de etapas */}
        <div className="flex px-4 md:px-6 gap-1 overflow-x-auto no-scrollbar pb-1">
          {ETAPAS.map((e, idx) => {
            const ativo = e.id === etapa;
            const idxAtual = ETAPAS.findIndex((x) => x.id === etapa);
            const concluida = idxAtual >= 0 && idx < idxAtual;
            const Icon = e.icon;
            return (
              <button
                key={e.id}
                type="button"
                disabled={!ativo && !concluida}
                onClick={() => { if (concluida) setEtapa(e.id); }}
                className={cn(
                  "flex shrink-0 items-center gap-2 rounded-t-lg px-4 py-2.5 text-xs font-medium transition-all duration-200 relative",
                  ativo
                    ? "bg-surface text-ink shadow-sm"
                    : concluida
                      ? "text-chrome-ink hover:bg-chrome-3 cursor-pointer"
                      : "text-chrome-muted cursor-not-allowed"
                )}
                title={e.description}
              >
                <Icon className={cn("size-4 shrink-0", ativo ? "text-accent" : concluida ? "text-chrome-ink" : "text-chrome-muted")} />
                <span className="leading-none hidden md:inline">{e.label}</span>
                {concluida && <CheckCircle2 className="size-3 text-ok hidden lg:block" />}
                {ativo && <div className="absolute bottom-0 left-0 right-0 h-0.5 bg-accent" />}
              </button>
            );
          })}
        </div>
      </header>

      <main className="flex-1 overflow-y-auto">
        {erro && (
          <div className="mx-4 md:mx-6 mt-4 rounded-lg border border-danger/30 bg-danger/5 p-3 text-danger flex items-start gap-2">
            <AlertCircle className="size-4 shrink-0 mt-0.5" />
            <span className="text-[12.5px] leading-relaxed">{erro}</span>
          </div>
        )}

        {/* ETAPA 1: DESCOBERTA */}
        {etapa === "descoberta" && (
          <div className="p-4 md:p-6 space-y-6 max-w-6xl mx-auto">
            <header>
              <h2 className="text-[18px] font-semibold text-ink flex items-center gap-2">
                <Sparkles className="size-5 text-accent" />
                Explorador de Segmentos Empresariais
              </h2>
              <p className="text-[13px] text-ink-2 mt-1">
                Catalogo real carregado de lista.json ({totalTermosCatalogo} termos)
              </p>
            </header>

            {/* Busca global */}
            <div className="relative max-w-lg">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 size-4 text-ink-3" />
              <Input
                value={buscaCategoria}
                onChange={(e) => setBuscaCategoria(e.target.value)}
                placeholder="Buscar categoria ou segmento..."
                className="pl-10 h-9"
              />
              {buscaCategoria && (
                <Button
                  variant="ghost"
                  size="iconSm"
                  onClick={() => setBuscaCategoria("")}
                  className="absolute right-1 top-1/2 -translate-y-1/2"
                >
                  <X className="size-3.5" />
                </Button>
              )}
            </div>

            {/* Resultado da busca global */}
            {buscaCategoria.trim() !== "" && (
              <div className="space-y-2">
                <p className="text-[12px] text-ink-3">
                  {termosFiltrados.length} termo(s) encontrado(s)
                </p>
                {termosFiltrados.length === 0 && (
                  <p className="text-[13px] text-ink-3">Nenhum termo encontrado.</p>
                )}
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2 max-h-[60vh] overflow-y-auto">
                  {termosFiltrados.map((item, idx) => (
                    <button
                      key={item.termo + idx}
                      type="button"
                      onClick={() => selecionarCategoria(item.termo)}
                      className={cn(
                        "flex items-center gap-2.5 p-3 rounded-lg border text-left transition-all",
                        termo === item.termo
                          ? "border-accent bg-accent-soft/40"
                          : "border-line hover:border-accent/40 hover:bg-accent-soft/30",
                      )}
                    >
                      <div className="flex-1 min-w-0">
                        <div className="text-[13px] font-medium text-ink">{item.termo}</div>
                        <div className="text-[11px] text-ink-3 truncate">
                          {item.top} / {item.grupo}
                        </div>
                      </div>
                      <ChevronRight className="size-3.5 text-ink-3 shrink-0" />
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* Navegacao hierarquica */}
            {buscaCategoria.trim() === "" && (
              <div className="space-y-4">
                {catalogoTopKeys.map((top) => {
                  const grupos = gruposPorTop[top] ?? [];
                  const totalTop = grupos.reduce((acc, g) => acc + (catalogo?.[top]?.[g]?.length ?? 0), 0);
                  const expandido = topExpandido === top;
                  return (
                    <div key={top} className="rounded-xl border border-line bg-surface overflow-hidden">
                      <button
                        type="button"
                        onClick={() => {
                          setTopExpandido(expandido ? null : top);
                          setGrupoExpandido(null);
                        }}
                        className="w-full flex items-center justify-between p-4 hover:bg-subtle transition-colors"
                      >
                        <div className="flex items-center gap-3">
                          <div className="size-9 rounded-lg bg-accent-soft flex items-center justify-center">
                            <Building2 className="size-4 text-accent" />
                          </div>
                          <div className="text-left">
                            <h3 className="text-[14px] font-medium text-ink capitalize">{top.replace(/_/g, " ")}</h3>
                            <p className="text-[12px] text-ink-3">{totalTop} termos - {grupos.length} grupos</p>
                          </div>
                        </div>
                        {expandido ? <ChevronUp className="size-4 text-ink-3" /> : <ChevronDown className="size-4 text-ink-3" />}
                      </button>

                      {expandido && (
                        <div className="px-4 pb-4 pt-2 space-y-2">
                          {grupos.map((grupo) => {
                            const termos = catalogo?.[top]?.[grupo] ?? [];
                            const gExp = grupoExpandido === top + "::" + grupo;
                            return (
                              <div key={grupo} className="rounded-lg border border-line bg-surface overflow-hidden">
                                <button
                                  type="button"
                                  onClick={() => setGrupoExpandido(gExp ? null : top + "::" + grupo)}
                                  className="w-full flex items-center justify-between p-3 hover:bg-subtle transition-colors"
                                >
                                  <div className="text-left">
                                    <h4 className="text-[13px] font-medium text-ink">{grupo.replace(/_/g, " ")}</h4>
                                    <p className="text-[11px] text-ink-3">{termos.length} termos</p>
                                  </div>
                                  {gExp ? <ChevronUp className="size-3.5 text-ink-3" /> : <ChevronDown className="size-3.5 text-ink-3" />}
                                </button>
                                {gExp && (
                                  <div className="px-3 pb-3 pt-1 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2 max-h-[40vh] overflow-y-auto">
                                    {termos.map((t, idx) => (
                                      <button
                                        key={t + idx}
                                        type="button"
                                        onClick={() => selecionarCategoria(t)}
                                        className={cn(
                                          "flex items-center gap-2 p-2.5 rounded-lg border text-left transition-all",
                                          termo === t
                                            ? "border-accent bg-accent-soft/40"
                                            : "border-line hover:border-accent/40 hover:bg-accent-soft/30",
                                        )}
                                      >
                                        <div className="flex-1 min-w-0">
                                          <div className="text-[12.5px] font-medium text-ink">{t}</div>
                                        </div>
                                        <ChevronRight className="size-3 text-ink-3 shrink-0" />
                                      </button>
                                    ))}
                                    {termos.length === 0 && (
                                      <p className="text-[12px] text-ink-3 col-span-full">Grupo vazio.</p>
                                    )}
                                  </div>
                                )}
                              </div>
                            );
                          })}
                          {grupos.length === 0 && (
                            <p className="text-[12px] text-ink-3">Nenhum grupo.</p>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
                {catalogoTopKeys.length === 0 && (
                  <p className="text-[13px] text-ink-3">Carregando catalogo...</p>
                )}
              </div>
            )}

            {/* Sugestao para continuar manualmente */}
            <div className="rounded-xl border border-dashed border-line p-4 text-center">
              <p className="text-[13px] text-ink-2 mb-3">Nao encontrou o que procura?</p>
              <Button variant="outline" onClick={() => setEtapa("motor")}>
                <Search className="size-4" />
                Definir termo manualmente
              </Button>
            </div>
          </div>
        )}

        {/* ETAPA 2: MOTOR */}
        {etapa === "motor" && (
          <div className="p-4 md:p-6 space-y-6 max-w-5xl mx-auto">
            <header>
              <h2 className="text-[18px] font-semibold text-ink flex items-center gap-2">
                <Cpu className="size-5 text-accent" />
                Configuração do Motor de Coleta
              </h2>
              <p className="text-[13px] text-ink-2 mt-1">
                Escolha a estratégia de varredura mais adequada para sua pesquisa
              </p>
            </header>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              {/* Motor V1 */}
              <button
                type="button"
                onClick={() => { setEngine("v1"); setUfs(prev => prev.slice(0, 1)); }}
                className={cn(
                  "relative p-5 rounded-xl border-2 transition-all duration-200 text-left",
                  engine === "v1"
                    ? "border-accent bg-accent-soft/30 shadow-lg shadow-accent/10"
                    : "border-line bg-surface hover:border-accent/40 hover:shadow-md"
                )}
              >
                <div className="flex items-start gap-4 mb-4">
                  <div className={cn(
                    "shrink-0 size-12 rounded-xl flex items-center justify-center",
                    engine === "v1" ? "bg-accent text-white" : "bg-subtle text-ink-2"
                  )}>
                    <Database className="size-6" />
                  </div>
                  <div className="flex-1">
                    <div className="flex items-center gap-2 mb-1">
                      <h3 className="text-[16px] font-semibold text-ink">Motor V1</h3>
                      <span className={cn("px-2 py-0.5 rounded-full text-[10px] font-medium",
                        engine === "v1" ? "bg-accent text-white" : "bg-subtle text-ink-2"
                      )}>Cidade única</span>
                    </div>
                    <p className="text-[12.5px] text-ink-2 leading-relaxed">
                      Coleta detalhada em um único município usando automação DOM completa no navegador
                    </p>
                  </div>
                  {engine === "v1" && <CheckCircle2 className="absolute top-4 right-4 size-6 text-accent" />}
                </div>

                <div className="space-y-3">
                  <div>
                    <h4 className="text-[12px] font-medium text-ink mb-2">Características</h4>
                    <ul className="space-y-1.5 text-[11.5px] text-ink-2">
                      <li className="flex items-center gap-2"><CheckCircle2 className="size-3 text-ok" /> Automação completa do Google Maps</li>
                      <li className="flex items-center gap-2"><CheckCircle2 className="size-3 text-ok" /> Dados detalhados (páginas de detalhe)</li>
                      <li className="flex items-center gap-2"><CheckCircle2 className="size-3 text-ok" /> Controle total de rolagem</li>
                      <li className="flex items-center gap-2"><CheckCircle2 className="size-3 text-ok" /> Ideal para análise profunda</li>
                    </ul>
                  </div>
                  <Separator />
                  <div>
                    <h4 className="text-[12px] font-medium text-ink mb-2">Melhor para</h4>
                    <p className="text-[11.5px] text-ink-2">Pesquisa focada em uma cidade específica com necessidade de dados completos</p>
                  </div>
                </div>
              </button>

              {/* Motor V2 */}
              <button
                type="button"
                onClick={() => setEngine("v2")}
                className={cn(
                  "relative p-5 rounded-xl border-2 transition-all duration-200 text-left",
                  engine === "v2"
                    ? "border-accent bg-accent-soft/30 shadow-lg shadow-accent/10"
                    : "border-line bg-surface hover:border-accent/40 hover:shadow-md"
                )}
              >
                <div className="flex items-start gap-4 mb-4">
                  <div className={cn(
                    "shrink-0 size-12 rounded-xl flex items-center justify-center",
                    engine === "v2" ? "bg-accent text-white" : "bg-subtle text-ink-2"
                  )}>
                    <Zap className="size-6" />
                  </div>
                  <div className="flex-1">
                    <div className="flex items-center gap-2 mb-1">
                      <h3 className="text-[16px] font-semibold text-ink">Motor V2</h3>
                      <span className={cn("px-2 py-0.5 rounded-full text-[10px] font-medium",
                        engine === "v2" ? "bg-accent text-white" : "bg-subtle text-ink-2"
                      )}>Varredura em escala</span>
                    </div>
                    <p className="text-[12.5px] text-ink-2 leading-relaxed">
                      Varredura paralela em todo o estado via endpoint JSON com checkpoint e retomável
                    </p>
                  </div>
                  {engine === "v2" && <CheckCircle2 className="absolute top-4 right-4 size-6 text-accent" />}
                </div>

                <div className="space-y-3">
                  <div>
                    <h4 className="text-[12px] font-medium text-ink mb-2">Características</h4>
                    <ul className="space-y-1.5 text-[11.5px] text-ink-2">
                      <li className="flex items-center gap-2"><CheckCircle2 className="size-3 text-ok" /> Múltiplas cidades simultâneas</li>
                      <li className="flex items-center gap-2"><CheckCircle2 className="size-3 text-ok" /> Paralelismo configurável</li>
                      <li className="flex items-center gap-2"><CheckCircle2 className="size-3 text-ok" /> Sistema de checkpoint/retomada</li>
                      <li className="flex items-center gap-2"><CheckCircle2 className="size-3 text-ok" /> Ideal para cobertura estadual</li>
                    </ul>
                  </div>
                  <Separator />
                  <div>
                    <h4 className="text-[12px] font-medium text-ink mb-2">Melhor para</h4>
                    <p className="text-[11.5px] text-ink-2">Pesquisa em todo um estado ou múltiplos municípios com alta eficiência</p>
                  </div>
                </div>
              </button>
            </div>

            <div className="rounded-lg bg-chrome-2/30 border border-line p-3 flex items-start gap-2">
              <Info className="size-4 text-accent shrink-0 mt-0.5" />
              <p className="text-[11.5px] text-ink-2 leading-relaxed">
                <strong className="text-ink">Dica:</strong> Use V1 para análise detalhada de uma cidade. Use V2 para prospecção em escala estadual com maior produtividade.
              </p>
            </div>
          </div>
        )}

        {/* ETAPA 3: LOCALIZAÇÃO */}
        {etapa === "localizacao" && (
          <div className="p-4 md:p-6 space-y-6 max-w-6xl mx-auto">
            <header>
              <h2 className="text-[18px] font-semibold text-ink flex items-center gap-2">
                <MapPin className="size-5 text-accent" />
                Navegador Geográfico
              </h2>
              <p className="text-[13px] text-ink-2 mt-1">
                Selecione o estado e defina os municípios para sua pesquisa
              </p>
            </header>

            {/* Seleção de Estados */}
            <section className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Label className="text-[14px] font-semibold text-ink flex items-center gap-2">
                  <Globe className="size-4" />
                  {multiplo ? "Estados (UFs)" : "Estado (UF)"}
                </Label>
                <div className="flex items-center gap-1">
                  {multiplo && (
                    <Button
                      variant="ghost"
                      size="xs"
                      onClick={() => {
                        setUfs(ufsCatalogo.map((x) => x.sigla));
                        setCidadesSelecionadas([]);
                        setCidades(null);
                        setCidade(null);
                        setCidadeBusca("");
                      }}
                      disabled={ufsCatalogo.length === 0}
                    >
                      Todos os 27
                    </Button>
                  )}
                  <Button
                    variant="ghost"
                    size="xs"
                    onClick={() => {
                      setUfs([]);
                      setCidadesSelecionadas([]);
                      setCidades(null);
                      setCidade(null);
                      setCidadeBusca("");
                    }}
                    disabled={ufs.length === 0}
                  >
                    <X className="size-3" />
                    Limpar
                  </Button>
                </div>
              </div>
              <p className="text-[12px] text-ink-3">
                {multiplo
                  ? "Selecione uma ou mais UFs onde deseja realizar a coleta"
                  : "Escolha o estado onde deseja realizar a coleta"}
              </p>
              {ufs.length > 0 && (
                <span className="text-[12px] text-accent font-medium">Selecionado: {rotuloUfs(ufs)}</span>
              )}
              <div className="grid grid-cols-3 sm:grid-cols-5 md:grid-cols-7 lg:grid-cols-9 xl:grid-cols-12 gap-2">
                {ufsCatalogo.map((ufItem) => {
                  const ativo = ufs.includes(ufItem.sigla);
                  return (
                    <button
                      key={ufItem.sigla}
                      type="button"
                      aria-pressed={ativo}
                      onClick={() => {
                        setUfs(prev => alternarUf(prev, ufItem.sigla, multiplo));
                        setCidadesSelecionadas([]);
                        setCidades(null);
                        setCidade(null);
                        setCidadeBusca("");
                      }}
                      className={cn(
                        "flex flex-col items-center gap-1 border-2 rounded-lg px-2 py-3 transition-all duration-150",
                        ativo
                          ? "border-accent bg-accent-soft text-accent shadow-md shadow-accent/10"
                          : "border-line bg-surface text-ink-2 hover:border-accent/40 hover:bg-subtle"
                      )}
                    >
                      <span className="font-bold text-[13px]">{ufItem.sigla}</span>
                      <span className="text-[9px] leading-tight text-center truncate w-full opacity-80">{ufItem.nome}</span>
                    </button>
                  );
                })}
              </div>
              {multiplo && regioes.length > 0 && (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-[12px] text-ink-3">Regiões:</span>
                  {regioes.map((regiao) => {
                    const ativa = regiao.ufs.every((sigla) => ufs.includes(sigla));
                    return (
                      <button
                        key={regiao.sigla}
                        type="button"
                        aria-pressed={ativa}
                        aria-label={`Selecionar região ${regiao.nome}`}
                        title={`${regiao.nome} — ${regiao.ufs.length} UF(s)`}
                        onClick={() => {
                          setUfs(prev => aplicarRegiao(prev, regiao.ufs, multiplo));
                          setCidadesSelecionadas([]);
                          setCidades(null);
                          setCidade(null);
                          setCidadeBusca("");
                        }}
                        className={cn(
                          "px-2.5 py-1 rounded-lg border text-[11.5px] font-medium transition-colors",
                          ativa
                            ? "border-accent bg-accent-soft text-accent"
                            : "border-line bg-surface text-ink-2 hover:border-accent/40 hover:bg-subtle"
                        )}
                      >
                        {regiao.sigla}
                      </button>
                    );
                  })}
                </div>
              )}
              {multiplo && ufs.length > 1 && (
                <p className="text-[12px] text-ink-3 flex items-center gap-1.5">
                  <Info className="size-3.5 shrink-0" />
                  A busca abrange as UFs selecionadas; selecione pelo nome e UF
                </p>
              )}
            </section>

            {/* Seleção de Municípios */}
            {(ehV1 ? !!ufUnica : ufs.length > 0) && (
              <section className="space-y-4 pt-4 border-t border-line">
                <div className="flex items-center justify-between">
                  <Label className="text-[14px] font-semibold text-ink flex items-center gap-2">
                    <Map className="size-4" />
                    Municípios
                  </Label>
                  {ehV1 ? (
                    <span className="text-[11px] text-ink-3 bg-subtle px-2 py-0.5 rounded">Motor V1: 1 cidade</span>
                  ) : (
                    <span className="text-[11px] text-ink-3 bg-subtle px-2 py-0.5 rounded">Motor V2: Múltiplas cidades</span>
                  )}
                </div>
                
                {ehV1 ? (
                  <div className="space-y-3">
                    <p className="text-[12px] text-ink-2">Selecione uma cidade para coleta detalhada</p>
                    <div className="relative max-w-md">
                      <Search className="absolute left-3 top-1/2 -translate-y-1/2 size-4 text-ink-3" />
                      <Input
                        value={cidade ?? ""}
                        onChange={(e) => setCidade(e.target.value || null)}
                        placeholder="Digite o nome da cidade..."
                        className="pl-10"
                        list="cidades-list"
                      />
                      <datalist id="cidades-list">
                        {muns.map((m) => (
                          <option key={m.id} value={m.nome} />
                        ))}
                      </datalist>
                    </div>
                    {muns.length > 0 && (
                      <p className="text-[11px] text-ink-3">~{muns.length} municípios disponíveis em {ufUnica}</p>
                    )}
                  </div>
                ) : (
                  <div className="space-y-4">
                    <p className="text-[12px] text-ink-2">
                      Busque e adicione municípios. <strong>Deixe vazio</strong> para varrer todo o estado automaticamente.
                    </p>
                    
                    {/* Busca de cidades */}
                    <div className="relative max-w-md">
                      <Search className="absolute left-3 top-1/2 -translate-y-1/2 size-4 text-ink-3" />
                      <Input
                        value={cidadeBusca}
                        onChange={(e) => setCidadeBusca(e.target.value)}
                        placeholder="Buscar município..."
                        className="pl-10"
                      />
                    </div>

                    {/* Lista de sugestões */}
                    {cidadeBusca && muns.length > 0 && (
                      <div className="max-w-md border border-line rounded-lg bg-surface overflow-hidden max-h-48 overflow-y-auto">
                        {muns
                          .filter(m => {
                            const rotulo = ufs.length > 1 ? `${m.nome} (${m.uf})` : m.nome;
                            return m.nome.toLowerCase().includes(cidadeBusca.toLowerCase()) && !cidadesSelecionadas.includes(rotulo);
                          })
                          .slice(0, 10)
                          .map((m) => (
                            <button
                              key={m.id}
                              type="button"
                              onClick={() => adicionarCidade(m.nome, m.uf)}
                              className="w-full text-left px-3 py-2 text-[12.5px] hover:bg-subtle border-b border-line last:border-0"
                            >
                              {m.nome}
                              <span className="text-[10px] text-ink-3 ml-1">{m.uf}</span>
                            </button>
                          ))}
                      </div>
                    )}

                    {/* Cidades selecionadas */}
                    {cidadesSelecionadas.length > 0 && (
                      <div className="space-y-2">
                        <div className="flex items-center justify-between">
                          <span className="text-[12px] font-medium text-ink">
                            {cidadesSelecionadas.length} município(s) selecionado(s)
                          </span>
                          <Button variant="ghost" size="xs" onClick={limparCidades}>
                            <X className="size-3" />
                            Limpar todos
                          </Button>
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {cidadesSelecionadas.map((cidadeNome) => (
                            <span
                              key={cidadeNome}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-accent-soft text-accent text-[11.5px] font-medium"
                            >
                              {cidadeNome}
                              <button
                                type="button"
                                onClick={() => removerCidade(cidadeNome)}
                                className="hover:bg-accent/20 rounded p-0.5"
                              >
                                <X className="size-3" />
                              </button>
                            </span>
                          ))}
                        </div>
                      </div>
                    )}

                    {cidadesSelecionadas.length === 0 && (
                      <div className="rounded-lg bg-chrome-2/20 border border-line p-3 text-center">
                        <Map className="size-8 text-ink-3 mx-auto mb-2" />
                        <p className="text-[12px] text-ink-2">Nenhum município selecionado</p>
                        <p className="text-[11px] text-ink-3">
                          {ufs.length === 1
                            ? `Varredura cobrirá todo o estado ${ufs[0]}`
                            : "Varredura cobrirá todos os municípios das UFs selecionadas"}
                        </p>
                      </div>
                    )}
                  </div>
                )}
              </section>
            )}
          </div>
        )}

        {/* ETAPA 4: PESQUISA */}
        {etapa === "pesquisa" && (
          <div className="p-4 md:p-6 space-y-6 max-w-4xl mx-auto">
            <header>
              <h2 className="text-[18px] font-semibold text-ink flex items-center gap-2">
                <Search className="size-5 text-accent" />
                Termo de Pesquisa
              </h2>
              <p className="text-[13px] text-ink-2 mt-1">
                Defina o que você deseja buscar no Google Maps
              </p>
            </header>

            <section className="space-y-4">
              <div>
                <Label className="text-[14px] font-semibold text-ink mb-2 flex items-center gap-2">
                  Termo(s) de busca
                  <Tip label="Separe vários termos por vírgula. Cada termo é buscado em cada cidade.">
                    <HelpCircle className="size-3.5 text-ink-3" />
                  </Tip>
                </Label>
                <div className="relative">
                  <Search className="absolute left-3 top-1/2 -translate-y-1/2 size-4 text-ink-3" />
                  <Input
                    value={termo}
                    onChange={(e) => setTermo(e.target.value)}
                    placeholder="Ex: pizzaria, hamburgueria, clínica veterinária..."
                    className="pl-10 h-10 text-[14px]"
                    aria-invalid={erroTermos !== null}
                    aria-describedby={erroTermos ? "termos-erro" : undefined}
                    autoFocus
                  />
                  {termo && (
                    <Button
                      variant="ghost"
                      size="iconSm"
                      onClick={() => setTermo("")}
                      className="absolute right-2 top-1/2 -translate-y-1/2"
                    >
                      <X className="size-3.5" />
                    </Button>
                  )}
                </div>
                {erroTermos ? (
                  <p id="termos-erro" role="alert" className="text-[11.5px] text-danger flex items-center gap-1 mt-1.5">
                    <AlertCircle className="size-3" />
                    {erroTermos}
                  </p>
                ) : termosDigitados.length > 1 ? (
                  <p aria-live="polite" className="text-[11.5px] text-ink-3 mt-1.5">
                    {termosDigitados.length} termos serão buscados em cada cidade
                  </p>
                ) : null}
              </div>

              <div>
                <Label className="text-[13px] font-medium text-ink mb-2">Sugestões rápidas</Label>
                <div className="flex flex-wrap gap-2">
                  {termosFiltrados.slice(0, 12).map((item, idx) => {
                    const selecionado = termosDigitados.some(
                      (t) => t.toLowerCase() === item.termo.toLowerCase(),
                    );
                    return (
                      <button
                        key={item.termo + idx}
                        type="button"
                        onClick={() => selecionarSugestao(item.termo)}
                        className={cn(
                          "flex items-center gap-1.5 px-3 py-2 rounded-lg border transition-all",
                          selecionado
                            ? "border-accent bg-accent-soft text-accent"
                            : "border-line text-ink-2 hover:bg-subtle hover:border-accent/40"
                        )}
                      >
                        <span className="text-[12px] font-medium">{item.termo}</span>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="rounded-lg bg-chrome-2/20 border border-line p-3 flex items-start gap-2">
                <Info className="size-4 text-accent shrink-0 mt-0.5" />
                <div className="text-[11.5px] text-ink-2 leading-relaxed">
                  <strong className="text-ink">Dicas para melhores resultados:</strong>
                  <ul className="mt-1 space-y-0.5 ml-3">
                    <li>• Use termos genéricos (ex: "restaurante") ou específicos conforme necessário</li>
                    <li>• Para serviços profissionais, inclua a especialidade (ex: "advogado trabalhista")</li>
                    <li>• Evite marcações como "melhor" ou "preço" - foque no tipo de estabelecimento</li>
                  </ul>
                </div>
              </div>
            </section>
          </div>
        )}

        {/* ETAPA 5: CONFIGURAÇÕES */}
        {etapa === "config" && (
          <div className="p-4 md:p-6 space-y-6 max-w-5xl mx-auto">
            <header>
              <h2 className="text-[18px] font-semibold text-ink flex items-center gap-2">
                <Settings className="size-5 text-accent" />
                Configurações da Coleta
              </h2>
              <p className="text-[13px] text-ink-2 mt-1">
                Ajuste parâmetros conforme suas necessidades. Valores vazios usam padrões otimizados
              </p>
            </header>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
              {/* Configurações básicas */}
              <section className="lg:col-span-2 space-y-4">
                <div className="rounded-xl border border-line bg-surface overflow-hidden">
                  <div className="px-4 py-3 bg-subtle/50 border-b border-line">
                    <h3 className="text-[14px] font-semibold text-ink flex items-center gap-2">
                      <Layers className="size-4 text-accent" />
                      Configurações {ehV1 ? "V1" : "V2"}
                    </h3>
                  </div>
                  <div className="p-4 space-y-4">
                    {ehV1 ? (
                      <>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                          <div>
                            <Label className="text-[12px] font-medium text-ink mb-1.5 flex items-center gap-1.5">
                              Scrolls
                              <Tip label="Quantas vezes rolar a lista. 0 = rolar até o fim (recomendado)">
                                <HelpCircle className="size-3 text-ink-3" />
                              </Tip>
                            </Label>
                            <Input type="number" min="0" value={scrolls} onChange={(e) => setScrolls(e.target.value)} placeholder="0 (padrão)" />
                          </div>
                          <div>
                            <Label className="text-[12px] font-medium text-ink mb-1.5 flex items-center gap-1.5">
                              Detalhes por lugar
                              <Tip label="Páginas de detalhe a abrir. Vazio = padrão do scraper">
                                <HelpCircle className="size-3 text-ink-3" />
                              </Tip>
                            </Label>
                            <Input type="number" min="0" value={detalhes} onChange={(e) => setDetalhes(e.target.value)} placeholder="padrão" />
                          </div>
                        </div>
                        <label className="flex items-start gap-3 p-3 rounded-lg border border-line hover:bg-subtle cursor-pointer transition-colors">
                          <input
                            type="checkbox"
                            checked={sem_detalhes}
                            onChange={(e) => setSemDetalhes(e.target.checked)}
                            className="size-4 rounded border-accent text-accent focus:ring-accent mt-0.5"
                          />
                          <div>
                            <span className="text-[12.5px] font-medium text-ink">Coleta rápida (sem detalhes)</span>
                            <p className="text-[11px] text-ink-3 mt-0.5">Apenas dados da lista principal - mais rápido, menos detalhado</p>
                          </div>
                        </label>
                      </>
                    ) : (
                      <>
                        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                          <div>
                            <Label className="text-[12px] font-medium text-ink mb-1.5 flex items-center gap-1.5">
                              Workers (processos Chrome)
                              <Tip label="Número de instâncias Chrome paralelas">
                                <HelpCircle className="size-3 text-ink-3" />
                              </Tip>
                            </Label>
                            <Input type="number" min="1" value={workers} onChange={(e) => setWorkers(e.target.value)} placeholder="1" />
                          </div>
                          <div>
                            <Label className="text-[12px] font-medium text-ink mb-1.5 flex items-center gap-1.5">
                              Concorrência por worker
                              <Tip label="Requisições simultâneas por worker">
                                <HelpCircle className="size-3 text-ink-3" />
                              </Tip>
                            </Label>
                            <Input type="number" min="1" value={concurrency} onChange={(e) => setConcurrency(e.target.value)} placeholder="4" />
                          </div>
                          <div>
                            <Label className="text-[12px] font-medium text-ink mb-1.5 flex items-center gap-1.5">
                              Taxa (req/s)
                              <Tip label="Limite global de requisições por segundo">
                                <HelpCircle className="size-3 text-ink-3" />
                              </Tip>
                            </Label>
                            <Input type="number" step="0.1" min="0.1" value={rate} onChange={(e) => setRate(e.target.value)} placeholder="2.5" />
                          </div>
                          <div>
                            <Label className="text-[12px] font-medium text-ink mb-1.5 flex items-center gap-1.5">
                              Limite de municípios
                              <Tip label="Máximo de cidades. Vazio = todas">
                                <HelpCircle className="size-3 text-ink-3" />
                              </Tip>
                            </Label>
                            <Input type="number" min="1" value={limite} onChange={(e) => setLimite(e.target.value)} placeholder="todas" />
                          </div>
                        </div>

                        <button
                          type="button"
                          onClick={() => setShowConfigAvancada(!showConfigAvancada)}
                          className="flex items-center gap-2 text-[12px] text-accent hover:text-accent-hover font-medium"
                        >
                          <Settings className="size-3.5" />
                          Configurações avançadas
                          {showConfigAvancada ? <ChevronUp className="size-3.5" /> : <ChevronDown className="size-3.5" />}
                        </button>

                        {showConfigAvancada && (
                          <div className="space-y-4 p-3 rounded-lg bg-chrome-2/20 border border-line">
                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                              <div>
                                <Label className="text-[12px] font-medium text-ink mb-1.5">Máx. minutos</Label>
                                <Input type="number" step="1" min="1" value={max_minutos} onChange={(e) => setMaxMinutos(e.target.value)} placeholder="sem limite" />
                              </div>
                              <div>
                                <Label className="text-[12px] font-medium text-ink mb-1.5">Consultas extras</Label>
                                <Input value={extras} onChange={(e) => setExtras(e.target.value)} placeholder="padrão" className="font-mono text-[11px]" />
                              </div>
                            </div>
                            <div className="space-y-2">
                              <label className="flex items-start gap-3 p-2 rounded hover:bg-subtle cursor-pointer">
                                <input type="checkbox" checked={refazer} onChange={(e) => setRefazer(e.target.checked)} className="size-4 rounded border-accent text-accent focus:ring-accent mt-0.5" />
                                <div>
                                  <span className="text-[12px] font-medium text-ink">Refazer municípios já coletados</span>
                                  <p className="text-[11px] text-ink-3">Ignora checkpoint e reprocessa tudo</p>
                                </div>
                              </label>
                            </div>
                          </div>
                        )}

                        <label
                          className={cn(
                            "flex items-start gap-3 p-3 rounded-lg border border-line transition-colors",
                            termosDigitados.length > 1
                              ? "opacity-60 cursor-not-allowed"
                              : "hover:bg-subtle cursor-pointer",
                          )}
                        >
                          <input
                            type="checkbox"
                            checked={completar_tiling}
                            onChange={(e) => setCompletarTiling(e.target.checked)}
                            disabled={termosDigitados.length > 1}
                            className="size-4 rounded border-accent text-accent focus:ring-accent mt-0.5"
                          />
                          <div>
                            <span className="text-[12.5px] font-medium text-ink">Completar cidades grandes (tiling)</span>
                            <p className="text-[11px] text-ink-3 mt-0.5">
                              Divide as cidades com 100+ lugares em quadrados do IBGE, depois da varredura, no mesmo out
                            </p>
                            {termosDigitados.length > 1 && (
                              <p className="text-[11px] text-warn mt-1">Não disponível com múltiplos termos</p>
                            )}
                          </div>
                        </label>
                      </>
                    )}

                    <label className="flex items-start gap-3 p-3 rounded-lg border border-line hover:bg-subtle cursor-pointer transition-colors">
                      <input
                        type="checkbox"
                        checked={enriquecer}
                        onChange={(e) => setEnriquecer(e.target.checked)}
                        className="size-4 rounded border-accent text-accent focus:ring-accent mt-0.5"
                      />
                      <div>
                        <span className="text-[12.5px] font-medium text-ink">Enriquecer contatos automaticamente ao concluir</span>
                        <p className="text-[11px] text-ink-3 mt-0.5">Roda após a coleta: busca site, e-mail, WhatsApp e redes sociais dos lugares coletados</p>
                      </div>
                    </label>
                  </div>
                </div>
              </section>

              {/* Painel informativo */}
              <section className="space-y-4">
                <div className="rounded-xl border border-line bg-surface overflow-hidden">
                  <div className="px-4 py-3 bg-subtle/50 border-b border-line">
                    <h3 className="text-[13px] font-semibold text-ink flex items-center gap-2">
                      <BookOpen className="size-4 text-accent" />
                      Guia Rápido
                    </h3>
                  </div>
                  <div className="p-4 space-y-3 text-[11.5px] text-ink-2">
                    <div>
                      <h4 className="font-medium text-ink mb-1">Recomendações</h4>
                      <ul className="space-y-1">
                        <li>• V1: Melhor para 1 cidade com dados detalhados</li>
                        <li>• V2: Melhor para múltiplas cidades/estado</li>
                        <li>• Manter valores padrão se não tiver certeza</li>
                      </ul>
                    </div>
                    <Separator />
                    <div>
                      <h4 className="font-medium text-ink mb-1">Dicas</h4>
                      <ul className="space-y-1">
                        <li>• Rate baixo evita bloqueios</li>
                        <li>• Checkpoint permite retomar se interrompido</li>
                        <li>• Tiling completa cidades com 100+ lugares</li>
                      </ul>
                    </div>
                  </div>
                </div>
              </section>
            </div>
          </div>
        )}

        {/* ETAPA 6: REVISÃO */}
        {etapa === "revisao" && (
          <div className="p-4 md:p-6 space-y-6 max-w-5xl mx-auto">
            <header>
              <h2 className="text-[18px] font-semibold text-ink flex items-center gap-2">
                <FileText className="size-5 text-accent" />
                Revisão e Execução
              </h2>
              <p className="text-[13px] text-ink-2 mt-1">
                Confira todos os parâmetros antes de iniciar a coleta
              </p>
            </header>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
              {/* Resumo da pesquisa */}
              <section className="lg:col-span-2 space-y-4">
                <div className="rounded-xl border border-line bg-surface overflow-hidden">
                  <div className="px-4 py-3 bg-gradient-to-r from-accent-soft/50 to-transparent border-b border-line">
                    <h3 className="text-[14px] font-semibold text-ink flex items-center gap-2">
                      <Eye className="size-4 text-accent" />
                      Pré-visualização da Pesquisa
                    </h3>
                  </div>
                  <div className="p-4 space-y-4">
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                      <div className="p-3 rounded-lg bg-subtle/50 border border-line">
                        <div className="text-[11px] text-ink-3 mb-1">Motor</div>
                        <div className="text-[13px] font-medium text-ink flex items-center gap-2">
                          {ehV1 ? <Database className="size-4 text-accent" /> : <Zap className="size-4 text-accent" />}
                          {ehV1 ? "V1 - Cidade única" : "V2 - Varredura em escala"}
                        </div>
                      </div>
                      <div className="p-3 rounded-lg bg-subtle/50 border border-line">
                        <div className="text-[11px] text-ink-3 mb-1">{ufs.length > 1 ? "Estados" : "Estado"}</div>
                        <div className="text-[13px] font-medium text-ink">{rotuloUfs(ufs) || "—"}</div>
                      </div>
                      <div className="p-3 rounded-lg bg-subtle/50 border border-line sm:col-span-2">
                        <div className="text-[11px] text-ink-3 mb-1">Termo de busca</div>
                        <div className="text-[13px] font-medium text-ink">{termo || "—"}</div>
                      </div>
                      <div className="p-3 rounded-lg bg-subtle/50 border border-line sm:col-span-2">
                        <div className="text-[11px] text-ink-3 mb-1">Localização</div>
                        <div className="text-[13px] text-ink">
                          {ehV1
                            ? (cidade || "Não selecionada")
                            : cidadesSelecionadas.length > 0
                              ? cidadesSelecionadas.join(", ")
                              : ufs.length > 1
                                ? "Todos os municípios das UFs selecionadas"
                                : "Todo o estado"}
                        </div>
                        {!ehV1 && (ufs.length === 1 || cidadesSelecionadas.length > 0) && (
                          <div className="text-[11px] text-ink-3 mt-1">
                            {cidadesSelecionadas.length > 0 ? `${cidadesSelecionadas.length} município(s) selecionado(s)` : "Cobertura estadual completa"}
                          </div>
                        )}
                      </div>
                    </div>

                    {ehV1 ? (
                      <div className="pt-3 border-t border-line">
                        <h4 className="text-[12px] font-medium text-ink mb-2">Parâmetros V1</h4>
                        <div className="grid grid-cols-2 gap-2 text-[11.5px]">
                          <div className="flex justify-between p-2 bg-subtle/30 rounded"><span className="text-ink-3">Scrolls:</span><span className="text-ink">{scrolls || "padrão"}</span></div>
                          <div className="flex justify-between p-2 bg-subtle/30 rounded"><span className="text-ink-3">Detalhes:</span><span className="text-ink">{detalhes || "padrão"}</span></div>
                          <div className="flex justify-between p-2 bg-subtle/30 rounded col-span-2"><span className="text-ink-3">Sem detalhes:</span><span className="text-ink">{sem_detalhes ? "Sim" : "Não"}</span></div>
                        </div>
                      </div>
                    ) : (
                      <div className="pt-3 border-t border-line">
                        <h4 className="text-[12px] font-medium text-ink mb-2">Parâmetros V2</h4>
                        <div className="grid grid-cols-2 gap-2 text-[11.5px]">
                          <div className="flex justify-between p-2 bg-subtle/30 rounded"><span className="text-ink-3">Workers:</span><span className="text-ink">{workers || "1"}</span></div>
                          <div className="flex justify-between p-2 bg-subtle/30 rounded"><span className="text-ink-3">Concorrência:</span><span className="text-ink">{concurrency || "4"}</span></div>
                          <div className="flex justify-between p-2 bg-subtle/30 rounded"><span className="text-ink-3">Rate:</span><span className="text-ink">{rate || "2.5"} req/s</span></div>
                          <div className="flex justify-between p-2 bg-subtle/30 rounded"><span className="text-ink-3">Limite:</span><span className="text-ink">{limite || "todos"}</span></div>
                          <div className="flex justify-between p-2 bg-subtle/30 rounded"><span className="text-ink-3">Tiling:</span><span className="text-ink">{termosDigitados.length > 1 ? "Não (termo único)" : completar_tiling ? "Sim" : "Não"}</span></div>
                          <div className="flex justify-between p-2 bg-subtle/30 rounded"><span className="text-ink-3">Refazer:</span><span className="text-ink">{refazer ? "Sim" : "Não"}</span></div>
                          <div
                            className="flex justify-between p-2 bg-subtle/30 rounded col-span-2"
                            title={`Estimativa: ${municipiosCobertos} município(s) × 1,6 s × (2,5 / rate) × ${termosCount} termo(s)`}
                          >
                            <span className="text-ink-3">Estimativa:</span>
                            <span className="text-ink">{estimativa}</span>
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              </section>

              {/* Painel de ação */}
              <section className="space-y-4">
                <div className="rounded-xl border border-accent/30 bg-gradient-to-b from-accent-soft/20 to-surface overflow-hidden">
                  <div className="px-4 py-3 border-b border-accent/20">
                    <h3 className="text-[14px] font-semibold text-ink flex items-center gap-2">
                      <Sparkles className="size-4 text-accent" />
                      Iniciar Coleta
                    </h3>
                  </div>
                  <div className="p-4 space-y-4">
                    <div className="text-center">
                      <div className="size-12 rounded-full bg-accent/10 flex items-center justify-center mx-auto mb-2">
                        <Target className="size-6 text-accent" />
                      </div>
                      <p className="text-[12.5px] text-ink-2 leading-relaxed">
                        A coleta será executada em segundo plano. Você poderá acompanhar o progresso na aba "Execução".
                      </p>
                    </div>

                    {(erroTermos !== null || !localizacaoValida) && (
                      <div className="p-2 rounded-lg bg-danger/5 border border-danger/20">
                        <p role="alert" className="text-[11px] text-danger flex items-center gap-1">
                          <AlertCircle className="size-3" />
                          Preencha termo e localização para iniciar
                        </p>
                      </div>
                    )}

                    <Button
                      onClick={onSubmit}
                      disabled={loading || erroTermos !== null || !localizacaoValida}
                      className="w-full h-10 bg-accent hover:bg-accent-hover text-white shadow-lg shadow-accent/20"
                      size="md"
                    >
                      {loading ? (
                        <>
                          <Loader2 className="size-4 animate-spin" />
                          <span>Iniciando...</span>
                        </>
                      ) : (
                        <>
                          <Sparkles className="size-4" />
                          <span>Iniciar Coleta</span>
                        </>
                      )}
                    </Button>

                    <Button variant="ghost" size="sm" onClick={() => setEtapa("config")} className="w-full">
                      <Settings className="size-3.5" />
                      Ajustar configurações
                    </Button>
                  </div>
                </div>

                <div className="rounded-lg bg-chrome-2/20 border border-line p-3">
                  <div className="flex items-start gap-2">
                    <Info className="size-4 text-ink-3 shrink-0 mt-0.5" />
                    <p className="text-[11px] text-ink-3 leading-relaxed">
                      Os resultados aparecerão na aba "Explorar empresas" após a consolidação dos dados.
                    </p>
                  </div>
                </div>
              </section>
            </div>
          </div>
        )}
      </main>

      {/* Navegação inferior */}
      {!ehUltima && (
        <footer className="flex shrink-0 border-t border-line bg-surface px-4 py-3 md:px-6 justify-between items-center">
          <Button variant="ghost" size="sm" onClick={vaiAnterior} disabled={ehPrimeira}>
            <ChevronLeft className="size-4" />
            Voltar
          </Button>
          <div className="text-[11px] text-ink-3">
            Etapa {ETAPAS.findIndex(e => e.id === etapa) + 1} de {ETAPAS.length}
          </div>
          <Button variant="default" size="sm" onClick={vaiProxima} disabled={!podeAvancar()}>
            Próximo
            <ChevronRight className="size-4" />
          </Button>
        </footer>
      )}
    </div>
  );
}
