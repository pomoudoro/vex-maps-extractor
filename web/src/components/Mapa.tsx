import { useEffect, useMemo, useRef, useState } from "react";
import maplibregl, { type GeoJSONSource, type Map as MlMap } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { Crosshair, Layers, RefreshCw, Target } from "lucide-react";
import type { Dataset } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PainelErro } from "@/components/states";
import { useDataset, useMarks, useMunicipios } from "@/hooks/queries";
import { useDebounced } from "@/hooks/useDebounced";
import { toMarksQuery } from "@/state/queryBuilder";
import { useAppStore } from "@/state/store";
import { fmtInt } from "@/lib/format";
import { motionDuration } from "@/lib/motion";
import { cn } from "@/lib/utils";

/* Fonte de tiles: configurável sem mudar código (VITE_MAP_TILE_URL).
   Padrão: OpenStreetMap raster. Documentado em web/docs/DESIGN.md. */
const TILE_URL = import.meta.env.VITE_MAP_TILE_URL || "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const TILE_ATTR =
  import.meta.env.VITE_MAP_TILE_ATTR ||
  '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a>';

const GLYPHS = "https://demotiles.maplibre.org/font/{fontstack}/{range}.pbf";

const EMPTY_FC = { type: "FeatureCollection", features: [] } as GeoJSON.FeatureCollection;

function colorToken(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function estiloBase(): maplibregl.StyleSpecification {
  return {
    version: 8,
    glyphs: GLYPHS,
    sources: {
      base: { type: "raster", tiles: [TILE_URL], tileSize: 256, attribution: TILE_ATTR, maxzoom: 19 },
    },
    layers: [{ id: "base", type: "raster", source: "base" }],
  };
}

/* ------------------------------------------------------------------ */
/* Overlay "Ir para" (autocomplete IBGE) + vários controles compactos  */
/* ------------------------------------------------------------------ */
function IrPara({ irPara }: { irPara: (lng: number, lat: number, zoom?: number) => void }) {
  const [busca, setBusca] = useState("");
  const t = useDebounced(busca, 250);
  const mun = useMunicipios(t, "");
  const resultados = (mun.data?.itens ?? []).slice(0, 6);

  return (
    <div className="relative rounded-md border border-line bg-surface p-1.5 shadow-sm">
      <div className="flex items-center gap-1.5">
        <Crosshair className="size-3.5 shrink-0 text-ink-3" />
        <Input
          value={busca}
          onChange={(e) => setBusca(e.target.value)}
          placeholder="Ir para uma cidade…"
          className="h-6 border-0 bg-transparent px-1 text-[12px] focus:ring-0"
          aria-label="Ir para cidade"
        />
        {busca && (
          <button
            type="button"
            className="rounded p-0.5 text-ink-3 hover:bg-subtle hover:text-ink"
            onClick={() => setBusca("")}
            aria-label="Limpar busca de cidade"
          >
            ✕
          </button>
        )}
      </div>
      {t.trim().length >= 2 && resultados.length > 0 && (
        <ul className="absolute inset-x-0 top-full mt-1 max-h-52 overflow-y-auto rounded-md border border-line bg-surface py-1 shadow-lg">
          {resultados.map((m) => (
            <li key={m.id}>
              <button
                type="button"
                onClick={() => {
                  irPara(m.lng, m.lat, 11.5);
                  setBusca("");
                }}
                className="flex w-full items-center justify-between gap-2 px-2.5 py-1 text-left hover:bg-subtle"
              >
                <span className="truncate text-[12px]">{m.nome}</span>
                <span className="text-xs text-ink-3">{m.uf}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* MapPanel                                                           */
/* ------------------------------------------------------------------ */
export function Mapa({ hidden = false }: { hidden?: boolean }) {
  const st = useAppStore();
  const dataset = useDataset(st.datasetId);
  const marksQuery = useMemo(() => toMarksQuery(st), [st]);
  const marks = useMarks(st.datasetId, marksQuery);
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MlMap | null>(null);
  const ptsById = useRef(new Map<string, { lng: number; lat: number }>());
  const pending = useRef<GeoJSON.FeatureCollection | null>(null);
  const fitAte = useRef<string>("");
  const irParaRef = useRef<((lng: number, lat: number, zoom?: number) => void) | null>(null);
  const [pronto, setPronto] = useState(false);

  /* -------- init (uma vez) -------- */
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = new maplibregl.Map({
      container: containerRef.current,
      style: estiloBase(),
      center: [-52, -12],
      zoom: 3.4,
      attributionControl: { compact: true },
    });
    mapRef.current = map;

    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    map.addControl(new maplibregl.ScaleControl({ maxWidth: 110, unit: "metric" }), "bottom-left");

    map.on("moveend", () => {
      const b = map.getBounds();
      const r = (x: number) => Math.round(x * 1e5) / 1e5;
      useAppStore.getState().setBbox(
        `${r(b.getWest())},${r(b.getSouth())},${r(b.getEast())},${r(b.getNorth())}`,
      );
    });

    map.on("load", () => {
      // fonte de pontos + camadas (cluster → contagem → ponto → seleção)
      map.addSource("pts", {
        type: "geojson",
        data: pending.current ?? EMPTY_FC,
        cluster: true,
        clusterRadius: 55,
        clusterMaxZoom: 14,
      });
      pending.current = null;

      map.addLayer({
        id: "pts-cluster",
        type: "circle",
        source: "pts",
        filter: ["has", "point_count"],
        paint: {
          "circle-color": colorToken("--color-accent"),
          "circle-opacity": 0.82,
          "circle-radius": ["step", ["get", "point_count"], 13, 25, 17, 100, 22, 500, 27],
          "circle-stroke-color": colorToken("--color-surface"),
          "circle-stroke-width": 2,
        },
      });
      map.addLayer({
        id: "pts-cluster-count",
        type: "symbol",
        source: "pts",
        filter: ["has", "point_count"],
        layout: {
          "text-field": ["get", "point_count_abbreviated"],
          "text-font": ["Noto Sans Bold"],
          "text-size": 11,
        },
        paint: { "text-color": colorToken("--color-surface") },
      });
      map.addLayer({
        id: "pts-place",
        type: "circle",
        source: "pts",
        filter: ["!", ["has", "point_count"]],
        paint: {
          "circle-color": colorToken("--color-accent"),
          "circle-opacity": 0.92,
          "circle-radius": 5.5,
          "circle-stroke-color": colorToken("--color-surface"),
          "circle-stroke-width": 1.6,
        },
      });
      map.addLayer({
        id: "pts-place-selected",
        type: "circle",
        source: "pts",
        filter: ["==", ["get", "placeId"], useAppStore.getState().selPlaceId ?? ""],
        paint: {
          "circle-color": colorToken("--color-surface"),
          "circle-radius": 8,
          "circle-stroke-color": colorToken("--color-accent"),
          "circle-stroke-width": 3.2,
        },
      });

      const src = map.getSource("pts") as GeoJSONSource | undefined;
      if (src && pending.current) {
        src.setData(pending.current);
        pending.current = null;
      }
      map.resize();
    });

    // marker → lista/detalhe
    map.on("click", "pts-place", (e) => {
      const f = e.features?.[0];
      const id = f?.properties?.placeId;
      if (typeof id === "string") useAppStore.getState().select(id);
    });

    // cluster → zoom de expansão
    map.on("click", "pts-cluster", (e) => {
      const f = e.features?.[0];
      const props = f?.properties;
      const src = map.getSource("pts") as GeoJSONSource | undefined;
      if (!f || !src || !props) return;
      const cid = props.cluster_id as number;
      const coords = (f.geometry as GeoJSON.Point).coordinates as [number, number];
      src.getClusterExpansionZoom(cid).then((z) => {
        map.easeTo({ center: coords, zoom: Math.max(z, map.getZoom() + 0.2) });
      }).catch(() => undefined);
    });

    for (const l of ["pts-place", "pts-cluster"]) {
      map.on("mouseenter", l, () => (map.getCanvas().style.cursor = "pointer"));
      map.on("mouseleave", l, () => (map.getCanvas().style.cursor = ""));
    }

    irParaRef.current = (lng, lat, zoom) => map.easeTo({ center: [lng, lat], zoom: zoom ?? 11.5 });
    setPronto(true);
    return () => {
      irParaRef.current = null;
      map.remove();
      mapRef.current = null;
    };
  }, []);

  /* -------- filtro da camada de seleção -------- */
  const selPlaceId = st.selPlaceId;
  useEffect(() => {
    const map = mapRef.current;
    if (map && map.isStyleLoaded()) {
      map.setFilter("pts-place-selected", ["==", ["get", "placeId"], selPlaceId ?? ""]);
    }
  }, [selPlaceId, marks.data]);

  /* -------- dados -------- */
  useEffect(() => {
    const map = mapRef.current;
    const fc = marks.data?.pontos
      ? ({
          type: "FeatureCollection",
          features: marks.data.pontos.map((p) => ({
            type: "Feature",
            id: p.placeId,
            properties: { placeId: p.placeId },
            geometry: { type: "Point", coordinates: [p.lng, p.lat] },
          })),
        } as GeoJSON.FeatureCollection)
      : null;

    ptsById.current = new Map(
      (marks.data?.pontos ?? []).map((p) => [p.placeId, { lng: p.lng, lat: p.lat }]),
    );

    if (!map) return;
    const src = map.getSource("pts") as GeoJSONSource | undefined;
    if (!src) {
      if (fc) pending.current = fc;
      return;
    }
    src.setData(fc ?? EMPTY_FC);
  }, [marks.data]);

  /* -------- seleção lista/mapa ↔ ponto -------- */
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !selPlaceId) return;
    const pt = ptsById.current.get(selPlaceId);
    if (!pt) return; // sem coordenadas ou fora do cap
    map.easeTo({
      center: [pt.lng, pt.lat],
      zoom: Math.max(map.getZoom(), 13),
      duration: motionDuration("map"),
      padding: window.innerWidth >= 1280 ? { right: 230 } : undefined,
    });
  }, [selPlaceId]);

  /* -------- enquadra o bbox do dataset (uma vez por dataset) -------- */
  useEffect(() => {
    const map = mapRef.current;
    const bbox = dataset.data?.bbox;
    if (!map || !bbox || fitAte.current === st.datasetId) return;
    fitAte.current = st.datasetId;
    const d: Dataset | undefined = dataset.data;
    if (d?.bbox) {
      map.fitBounds(
        [
          [d.bbox.minLng, d.bbox.minLat],
          [d.bbox.maxLng, d.bbox.maxLat],
        ],
        { padding: 36, maxZoom: 12.5, duration: motionDuration("map-fit") },
      );
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dataset.data?.id, dataset.data?.bbox]);

  /* -------- fonte vetorial existe? (estilo carregado) -------- */
  useEffect(() => {
    if (!hidden && mapRef.current) {
      requestAnimationFrame(() => mapRef.current?.resize());
    }
  }, [hidden]);

  const total = marks.data?.total ?? 0;
  const exibidos = marks.data?.exibidos ?? 0;

  return (
    <div className="relative h-full min-h-0 bg-paper">
      {/* wrapper separado: o div do MapLibre NÃO deve carregar posicionamento próprio
          (o CSS do maplibre sobrepõe utilitários Tailwind em cascata) */}
      <div className="absolute inset-0" data-testid="mapa-wrapper">
        <div ref={containerRef} className="h-full w-full" aria-label="Mapa de lugares" />
      </div>

      {/* overlay: controles */}
      <div className="pointer-events-none absolute inset-x-3 top-3 z-10 flex flex-col items-start gap-2">
        <div className="pointer-events-auto w-56">
          {pronto && (
            <IrPara
              irPara={(lng, lat, zoom) => {
                const fn = irParaRef.current;
                if (fn) fn(lng, lat, zoom);
              }}
            />
          )}
        </div>
        <div className="pointer-events-auto flex flex-col gap-1.5 rounded-md border border-line bg-surface p-1.5 shadow-sm">
          <button
            type="button"
            role="switch"
            aria-checked={st.inview}
            onClick={() => useAppStore.setState({ inview: !st.inview, page: 1 })}
            className={cn(
              "flex items-center gap-1.5 rounded px-1.5 py-1 text-xs font-medium transition-colors",
              st.inview ? "bg-accent-soft text-accent" : "text-ink-2 hover:bg-subtle",
            )}
          >
            <Layers className="size-3.5" />
            Listar só o que está no mapa
          </button>
          <div className="px-1.5 pb-0.5 text-xs leading-tight text-ink-3 tnum" title="Pontos no mapa com os filtros atuais (lugares sem localização ficam só na lista)">
            {marks.isFetching && !marks.data ? (
              "Carregando pontos…"
            ) : marks.isError ? (
              <span className="text-danger">
                Não foi possível carregar os pontos.
                <button type="button" className="ml-1 underline" onClick={() => marks.refetch()}>
                  Tentar de novo
                </button>
              </span>
            ) : (
              <>
                {fmtInt(exibidos)}
                {total > exibidos ? ` de ${fmtInt(total)} (limite do mapa)` : ""} pontos
              </>
            )}
          </div>
        </div>
      </div>

      {/* centro: estados */}
      {marks.isError && marks.error && !marks.data && (
        <div className="absolute inset-0 z-10 grid place-items-center">
          <div className="rounded-lg border border-line bg-surface p-3 shadow-lg">
            <PainelErro
              compact
              titulo="Falha ao carregar marcadores"
              msg={marks.error.message}
              retry={() => marks.refetch()}
            />
          </div>
        </div>
      )}
      {marks.data && total === 0 && (
        <div className="absolute inset-0 z-10 grid place-items-center">
          <div className="flex items-center gap-2 rounded-md border border-line bg-surface/95 px-3 py-2 text-[12px] text-ink-2 shadow-sm">
            <Target className="size-3.5 text-ink-3" />
            Nenhum ponto de mapa com os filtros atuais
            <Button variant="ghost" size="xs" onClick={st.limparFiltros}>
              <RefreshCw /> limpar filtros
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
