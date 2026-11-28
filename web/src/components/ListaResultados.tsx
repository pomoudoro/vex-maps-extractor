import { useEffect, useMemo } from "react";
import {
  ArrowDown,
  ArrowUp,
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  Globe,
  Info,
  MapPinOff,
  MessageCircle,
  Phone,
  SlidersHorizontal,
  Star,
} from "lucide-react";
import type { OrdenarCampo, Place } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ChipsFiltros } from "@/components/ChipsFiltros";
import { ContactBadges, temBadgeDeSite, urlWhatsapp } from "@/components/ContactBadges";
import { ExportMenu } from "@/components/ExportMenu";
import { PaletaCarregando, PainelErro, PainelVazio } from "@/components/states";
import { useDataset, usePlaces } from "@/hooks/queries";
import { toPlacesQuery } from "@/state/queryBuilder";
import { useAppStore } from "@/state/store";
import { fmtInt, fmtNota } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useMedia, isXlQ } from "@/hooks/useMedia";

const ORDENS: { v: OrdenarCampo; t: string }[] = [
  { v: "relevancia", t: "Relevância" },
  { v: "nome", t: "Nome" },
  { v: "nota", t: "Nota" },
  { v: "avaliacoes", t: "Avaliações" },
  { v: "endereco", t: "Endereço" },
  { v: "cidade", t: "Cidade" },
  { v: "distancia", t: "Distância" },
  { v: "contato_score", t: "Score de contato" },
];

function LinhaResultado({
  p,
  ativo,
  onSelect,
}: {
  p: Place;
  ativo: boolean;
  onSelect: (id: string) => void;
}) {
  const enriquecido = p.enriquecidoEm !== null || p.contatoScore !== null;
  return (
    <div
      data-place-id={p.placeId}
      role="button"
      tabIndex={0}
      onClick={() => onSelect(p.placeId)}
      onKeyDown={(e) => {
        if (e.target !== e.currentTarget) return;
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onSelect(p.placeId);
        }
      }}
      aria-current={ativo ? "true" : undefined}
      className={cn(
        "group relative flex w-full cursor-pointer flex-col gap-0.5 border-b border-line/70 px-3 py-2 text-left",
        "hover:bg-subtle/70",
        ativo && "row-select-fade bg-accent-soft/50 hover:bg-accent-soft/50",
      )}
    >
      {ativo && <span aria-hidden className="absolute inset-y-0 left-0 w-0.5 bg-accent" />}
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          tabIndex={-1}
          onClick={(e) => {
            e.stopPropagation();
            onSelect(p.placeId);
          }}
          className={cn(
            "min-w-0 flex-1 truncate text-left text-[13px] font-medium",
            ativo ? "text-accent" : "text-ink",
          )}
        >
          {p.nome || p.placeId}
        </button>
        {/* slot fixo: os badges não deslocam o nome quando aparecem */}
        <span className="flex min-w-8 shrink-0 items-center justify-end">
          <ContactBadges place={p} />
        </span>
        {p.hasSite && !temBadgeDeSite(p) && (
          <span title="Tem site" className="inline-flex shrink-0">
            <Globe className="size-3 text-ink-3 group-hover:text-accent" aria-label="Tem site" />
          </span>
        )}
        {p.hasTelefone && (
          <span title="Tem telefone" className="inline-flex shrink-0">
            <Phone className="size-3 text-ink-3 group-hover:text-accent" aria-label="Tem telefone" />
          </span>
        )}
        {!enriquecido && p.whatsappUrl && !urlWhatsapp(p) && (
          <span title="Tem WhatsApp" className="inline-flex shrink-0">
            <MessageCircle className="size-3 text-ink-3 group-hover:text-accent" aria-label="Tem WhatsApp" />
          </span>
        )}
        {!p.hasCoordenadas && (
          <span
            className="inline-flex shrink-0 items-center gap-0.5 rounded border border-warn-line bg-warn-soft px-1 py-px text-xs font-medium text-warn"
            title="Sem localização: não aparece no mapa"
          >
            <MapPinOff className="size-2.5" /> sem ponto
          </span>
        )}
      </div>
      <div className="flex min-w-0 items-center gap-2 text-xs text-ink-2 tnum">
        <span className="flex items-center gap-0.5 shrink-0">
          {p.nota !== null ? (
            <>
              <Star className="size-3 fill-warn text-warn" />
              <span className="font-medium text-ink">{fmtNota(p.nota)}</span>
              <span className="text-ink-3">
                ({p.avaliacoes !== null ? fmtInt(p.avaliacoes) : "—"})
              </span>
            </>
          ) : (
            <span className="text-ink-3">sem nota</span>
          )}
        </span>
        {(p.cidade || p.cidadePrincipal) && (
          <span className="truncate">
            {p.cidade ?? p.cidadePrincipal}
            {p.uf ? `, ${p.uf}` : ""}
          </span>
        )}
        {p.bairro && <span className="truncate text-ink-3">{p.bairro}</span>}
      </div>
    </div>
  );
}

export function ListaResultados({
  onAbrirFiltros,
  onEnriquecer,
}: {
  onAbrirFiltros: () => void;
  /** opcional: só exibe "Buscar e-mails" quando o host fornece a ação */
  onEnriquecer?: () => void;
}) {
  const st = useAppStore();
  const isXl = useMedia(isXlQ);
  const query = useMemo(() => toPlacesQuery(st), [st]);
  const places = usePlaces(st.datasetId, query);
  const dataset = useDataset(st.datasetId);
  const data = places.data;

  // Guarda: página além do fim → volta para a última válida.
  useEffect(() => {
    if (data && data.pages > 0 && data.page > data.pages) st.setPage(data.pages);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data?.page, data?.pages]);

  return (
    <div className="flex h-full min-h-0 flex-col bg-surface">
      {/* header */}
      <header className="flex h-10 shrink-0 items-center gap-2 border-b border-line px-3">
        {!isXl && (
          <Button variant="outline" size="iconSm" aria-label="Abrir filtros" onClick={onAbrirFiltros} title="Abrir filtros">
            <SlidersHorizontal />
          </Button>
        )}
        <span className="text-[12.5px] font-semibold text-ink tnum" title="Total de lugares no filtro atual">
          {data ? `${fmtInt(data.total)} lugares` : "…"}
        </span>
        <div className="ml-auto flex items-center gap-1">
          <ExportMenu datasetId={st.datasetId} query={query} total={data?.total ?? null} />
          <Select value={st.sortCampo} onValueChange={(v) => st.setSort(v as OrdenarCampo)}>
            <SelectTrigger compact aria-label="Ordenar por" className="w-32">
              <SelectValue />
            </SelectTrigger>
            <SelectContent align="end">
              {ORDENS.map((o) => (
                <SelectItem key={o.v} value={o.v}>
                  {o.t}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button
            variant="outline"
            size="iconSm"
            aria-label={st.sortDir === "asc" ? "Ordem crescente" : "Ordem decrescente"}
            onClick={() => st.setSort(st.sortCampo)}
            title="Inverter direção"
          >
            {st.sortDir === "asc" ? <ArrowUp className="size-3.5" /> : <ArrowDown className="size-3.5" />}
          </Button>
        </div>
      </header>

      <ChipsFiltros />

      {dataset.data?.enriquecido === false && (
        <div className="flex shrink-0 items-center gap-2 border-b border-line bg-subtle/50 px-3 py-1.5">
          <Info className="size-3.5 shrink-0 text-ink-3" aria-hidden />
          <span className="min-w-0 flex-1 text-xs text-ink-2">
            Esta coleta ainda não tem e-mails nem redes sociais.
          </span>
          {onEnriquecer && (
            <Button variant="secondary" size="xs" onClick={onEnriquecer}>
              Buscar e-mails
            </Button>
          )}
        </div>
      )}

      {/* corpo */}
      <div className={cn("min-h-0 flex-1 overflow-y-auto", places.isFetching && data && "opacity-65 transition-opacity")}>
        {places.isError && !data ? (
          <PainelErro
            msg={places.error?.message}
            retry={() => places.refetch()}
          />
        ) : !data && places.isFetching ? (
          <PaletaCarregando />
        ) : data && data.itens.length === 0 ? (
          <PainelVazio
            titulo="Nenhum lugar com esses filtros"
            hint="Use menos filtros ou limpe a busca para ver a coleta inteira."
            acao={{ label: "Limpar filtros", onClick: st.limparFiltros }}
          />
        ) : data ? (
          <div>
            {data.itens.map((p) => (
              <LinhaResultado
                key={p.placeId}
                p={p}
                ativo={p.placeId === st.selPlaceId}
                onSelect={st.select}
              />
            ))}
          </div>
        ) : null}
      </div>

      {/* paginação */}
      {data && data.total > 0 && (
        <footer className="flex h-10 shrink-0 items-center justify-between gap-2 border-t border-line px-3">
          <span className="text-xs text-ink-3 tnum">
            pág. {fmtInt(data.page)} de {fmtInt(data.pages)}
            <span className="ml-2 hidden sm:inline">· 50/pág.</span>
          </span>
          <div className="flex items-center gap-0.5">
            <Button
              variant="ghost"
              size="iconSm"
              aria-label="Primeira página"
              disabled={data.page <= 1}
              onClick={() => st.setPage(1)}
            >
              <ChevronsLeft />
            </Button>
            <Button
              variant="ghost"
              size="iconSm"
              aria-label="Página anterior"
              disabled={data.page <= 1}
              onClick={() => st.setPage(data.page - 1)}
            >
              <ChevronLeft />
            </Button>
            <Button
              variant="ghost"
              size="iconSm"
              aria-label="Próxima página"
              disabled={data.page >= data.pages}
              onClick={() => st.setPage(data.page + 1)}
            >
              <ChevronRight />
            </Button>
            <Button
              variant="ghost"
              size="iconSm"
              aria-label="Última página"
              disabled={data.page >= data.pages}
              onClick={() => st.setPage(data.pages)}
            >
              <ChevronsRight />
            </Button>
          </div>
        </footer>
      )}
    </div>
  );
}
