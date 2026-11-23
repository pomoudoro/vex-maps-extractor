import { useEffect, useState, type ReactNode } from "react";
import {
  Copy,
  Check,
  ExternalLink,
  Globe,
  MessageCircle,
  Phone,
  MapPin,
  MapPinOff,
  TextQuote,
} from "lucide-react";
import { Dialog, DialogPanel } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { PaletaCarregando, PainelErro } from "@/components/states";
import { usePlaceDetail } from "@/hooks/queries";
import { useAppStore } from "@/state/store";
import { fmtCoord, fmtInt, fmtKm, fmtNota, truncFim } from "@/lib/format";

function hostDe(url: string): string {
  try {
    return new URL(url).host.replace(/^www\./, "");
  } catch {
    return truncFim(url, 40);
  }
}

function Campo({ dt, children }: { dt: string; children: ReactNode }) {
  return (
    <>
      <dt className="pt-0.5 text-[12px] text-ink-3">{dt}</dt>
      <dd className="min-w-0 break-words text-[12.5px] text-ink">{children}</dd>
    </>
  );
}

function Secao({ t }: { t: string }) {
  return (
    <>
      <dt className="pt-1 text-xs font-semibold text-ink-3">{t}</dt>
      <dd />
    </>
  );
}

export function DetalheLugar() {
  const datasetId = useAppStore((s) => s.datasetId);
  const placeId = useAppStore((s) => s.selPlaceId);
  const select = useAppStore((s) => s.select);
  const q = usePlaceDetail(datasetId, placeId);
  const detail = q.data?.place;
  const [copiado, setCopiado] = useState(false);
  const open = !!placeId;

  useEffect(() => setCopiado(false), [placeId]);

  const copiar = (txt: string) => {
    void navigator.clipboard.writeText(txt);
    setCopiado(true);
    window.setTimeout(() => setCopiado(false), 1400);
  };

  const telefoneTel = detail?.telefone ? detail.telefone.replace(/\D/g, "") : "";

  return (
    <Dialog open={open} onOpenChange={(o) => !o && select(null)}>
      {placeId && (
        <DialogPanel side="right" title="Detalhes do lugar" data-testid="painel-detalhe">
          <header className="shrink-0 border-b border-line px-4 pt-4 pb-3 pr-11">
            <p className="mb-1 text-xs font-semibold text-ink-3">
              Detalhe do lugar
            </p>
            {detail ? (
              <>
                <h2 className="text-[15px] leading-snug font-semibold text-ink">{detail.nome}</h2>
                <div className="mt-1 flex flex-wrap items-center gap-1.5">
                  {detail.categoria && <Badge tone="accent">{detail.categoria}</Badge>}
                  {detail.nota !== null && (
                    <Badge tone="outline" className="tnum">
                      ★ {fmtNota(detail.nota)}
                      {detail.avaliacoes !== null ? ` · ${fmtInt(detail.avaliacoes)} av.` : ""}
                    </Badge>
                  )}
                  {detail.hasCoordenadas ? (
                    <Badge tone="subtle" className="gap-1">
                      <MapPin className="size-3" /> com ponto
                    </Badge>
                  ) : (
                    <Badge tone="warn" className="gap-1">
                      <MapPinOff className="size-3" /> sem coordenadas
                    </Badge>
                  )}
                </div>
              </>
            ) : (
              <div className="h-4 w-2/3 rounded bg-subtle" />
            )}
          </header>

          {q.isError && <PainelErro compact msg={q.error?.message} retry={() => q.refetch()} />}
          {!q.data && q.isFetching && <PaletaCarregando n={5} />}

          {detail && (
            <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
              {/* ações — só links derivados dos dados reais */}
              <div className="mb-3 flex flex-wrap gap-1.5">
                {(detail.urlMaps || detail.placeIdUrl) && (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() =>
                      window.open(detail.urlMaps ?? detail.placeIdUrl ?? "", "_blank", "noreferrer")
                    }
                  >
                    <ExternalLink /> Abrir no Google Maps
                  </Button>
                )}
                {detail.hasCoordenadas && detail.lat !== null && detail.lng !== null && (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() =>
                      window.open(`https://www.google.com/maps/?q=${detail.lat},${detail.lng}`, "_blank", "noreferrer")
                    }
                  >
                    <MapPin /> pelo ponto
                  </Button>
                )}
                {detail.site && (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => window.open(detail.site ?? "", "_blank", "noreferrer")}
                  >
                    <Globe /> {hostDe(detail.site)}
                  </Button>
                )}
                {detail.whatsappUrl && (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => window.open(detail.whatsappUrl ?? "", "_blank", "noreferrer")}
                  >
                    <MessageCircle /> WhatsApp
                  </Button>
                )}
                {telefoneTel && (
                  <Button variant="outline" size="sm" onClick={() => window.open(`tel:${telefoneTel}`)}>
                    <Phone /> {detail.telefone}
                  </Button>
                )}
              </div>

              <dl className="grid min-w-0 grid-cols-[122px_minmax(0,1fr)] gap-x-3 gap-y-1.5">
                <dt className="text-[12px] text-ink-3">place_id</dt>
                <dd className="flex items-center gap-1 font-mono text-xs text-ink">
                  <span className="min-w-0 break-all">{detail.placeId}</span>
                  <button
                    type="button"
                    onClick={() => copiar(detail.placeId)}
                    className="shrink-0 rounded p-0.5 text-ink-3 hover:bg-subtle hover:text-ink"
                    aria-label="Copiar place_id"
                  >
                    {copiado ? <Check className="size-3 text-ok" /> : <Copy className="size-3" />}
                  </button>
                </dd>

                {detail.placeIdUrl && (
                  <>
                    <dt className="text-[12px] text-ink-3">URL do lugar</dt>
                    <dd className="break-all text-[12px]">
                      <a
                        className="text-accent hover:underline"
                        href={detail.placeIdUrl}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {truncFim(detail.placeIdUrl, 74)}
                      </a>
                    </dd>
                  </>
                )}

                <dt className="text-[12px] text-ink-3">Avaliação</dt>
                <dd className="tnum">
                  {fmtNota(detail.nota)}{" "}
                  <span className="text-ink-3">
                    (
                    {detail.avaliacoes !== null
                      ? `${fmtInt(detail.avaliacoes)} avaliações`
                      : "sem nº de avaliações"}
                    )
                  </span>
                </dd>

                {detail.telefone && (
                  <>
                    <dt className="text-[12px] text-ink-3">Telefone</dt>
                    <dd className="font-mono text-[12px]">{detail.telefone}</dd>
                  </>
                )}

                {detail.site && (
                  <>
                    <dt className="text-[12px] text-ink-3">Site (bruto)</dt>
                    <dd className="break-all text-[12px]">
                      <a href={detail.site} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                        {truncFim(detail.site, 84)}
                      </a>
                    </dd>
                  </>
                )}

                <Secao t="Endereço" />
                <Campo dt="Endereço">{detail.endereco ?? "—"}</Campo>
                <Campo dt="Bairro">{detail.bairro ?? "—"}</Campo>
                <Campo dt="CEP">{detail.cep ?? "—"}</Campo>
                <Campo dt="Cidade (endereço)">{detail.cidadeEndereco ?? detail.cidade ?? "—"}</Campo>
                <Campo dt="Cidade (busca)">{detail.cidadePrincipal ?? "—"}</Campo>
                <Campo dt="UF">{detail.ufEndereco ?? detail.uf ?? "—"}</Campo>
                {detail.distCentroKm !== null && <Campo dt="Dist. centro">{fmtKm(detail.distCentroKm)}</Campo>}

                <Secao t="Geo" />
                {detail.hasCoordenadas ? (
                  <>
                    <dt className="text-[12px] text-ink-3">lat, lng</dt>
                    <dd className="font-mono text-xs tnum">
                      {fmtCoord(detail.lat)}, {fmtCoord(detail.lng)}
                    </dd>
                  </>
                ) : (
                  <>
                    <dt className="text-[12px] text-ink-3">Coordenadas</dt>
                    <dd className="text-[12px] text-warn">
                      ausentes — não aparece no mapa (mantido na lista)
                    </dd>
                  </>
                )}

                {(detail.origem.pasta ?? detail.origem.engine) && (
                  <>
                    <Secao t="Procedência" />
                    {detail.origem.pasta && (
                      <Campo dt="Pasta (out/)">
                        <span className="font-mono text-xs">{detail.origem.pasta}</span>
                      </Campo>
                    )}
                    {detail.origem.engine && (
                      <Campo dt="Engine">
                        <span className="font-mono text-xs">{detail.origem.engine}</span>
                      </Campo>
                    )}
                    {detail.origem.consulta !== null && (
                      <Campo dt="Consulta #">{fmtInt(detail.origem.consulta)}</Campo>
                    )}
                    {detail.origem.tile && (
                      <Campo dt="Tile">
                        <span className="font-mono text-xs">{detail.origem.tile}</span>
                      </Campo>
                    )}
                    {detail.cidadesOrigem.length > 0 && (
                      <Campo dt="Cidades origem">{detail.cidadesOrigem.join(", ")}</Campo>
                    )}
                    {detail.paginasRun !== null && (
                      <Campo dt="Páginas (run)">{fmtInt(detail.paginasRun)}</Campo>
                    )}
                    {detail.paradaRun && <Campo dt="Motivo parada">{detail.paradaRun}</Campo>}
                    {detail.saturadoRun !== null && (
                      <Campo dt="Saturado?">{detail.saturadoRun ? "sim" : "não"}</Campo>
                    )}
                  </>
                )}
              </dl>

              {detail.detalhe && (
                <div className="mt-4">
                  <p className="mb-1 flex items-center gap-1 text-xs font-semibold text-ink-3">
                    <TextQuote className="size-3" /> Detalhe capturado (texto)
                  </p>
                  <pre className="max-h-52 overflow-y-auto rounded-md border border-line bg-subtle/60 p-2.5 text-xs leading-relaxed whitespace-pre-wrap text-ink-2">
                    {detail.detalhe}
                  </pre>
                </div>
              )}
            </div>
          )}
        </DialogPanel>
      )}
    </Dialog>
  );
}
