import { useEffect, useMemo } from "react";
import {
  ArrowDown,
  ArrowUp,
  ChevronLeft,
  ChevronRight,
  ChevronsLeft,
  ChevronsRight,
  Globe,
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
import { PaletaCarregando, PainelErro, PainelVazio } from "@/components/states";
import { usePlaces } from "@/hooks/queries";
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
  return (
    <button
      type="button"
      data-place-id={p.placeId}
      onClick={() => onSelect(p.placeId)}
      aria-current={ativo ? "true" : undefined}
      className={cn(
        "group flex w-full flex-col gap-0.5 border-b border-line/70 px-3 py-2 text-left outline-none",
        "hover:bg-subtle/70",
        ativo && "row-select-fade bg-accent-soft/50 hover:bg-accent-soft/50",
        ativo && "relative",
      )}
    >
      {ativo && <span aria-hidden className="absolute inset-y-0 left-0 w-0.5 bg-accent" />}
      <span className="flex items-center gap-1.5">
        <span className={cn("min-w-0 flex-1 truncate text-[13px] font-medium", ativo ? "text-accent" : "text-ink")}>
          {p.nome || p.placeId}
        </span>
        {p.hasSite && <Globe className="size-3 shrink-0 text-ink-3 group-hover:text-accent" aria-label="tem site" />}
        {p.hasTelefone && <Phone className="size-3 shrink-0 text-ink-3 group-hover:text-accent" aria-label="tem telefone" />}
        {p.whatsappUrl && <MessageCircle className="size-3 shrink-0 text-ink-3 group-hover:text-accent" aria-label="tem WhatsApp" />}
        {!p.hasCoordenadas && (
          <span
            className="inline-flex shrink-0 items-center gap-0.5 rounded border border-warn-line bg-warn-soft px-1 py-px text-xs font-medium text-warn"
            title="Sem coordenadas — não aparece no mapa"
          >
            <MapPinOff className="size-2.5" /> sem ponto
          </span>
        )}
      </span>
      <span className="flex min-w-0 items-center gap-2 text-xs text-ink-2 tnum">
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
      </span>
    </button>
  );
}

export function ListaResultados({ onAbrirFiltros }: { onAbrirFiltros: () => void }) {
  const st = useAppStore();
  const isXl = useMedia(isXlQ);
  const query = useMemo(() => toPlacesQuery(st), [st]);
  const places = usePlaces(st.datasetId, query);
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
          <Select value={st.sortCampo} onValueChange={(v) => st.setSort(v as OrdenarCampo)}>
            <SelectTrigger compact aria-label="Ordenar por" className="w-36">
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
            hint="Combine menos filtros ou limpe a busca para ver o dataset inteiro."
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
