import { useEffect, useState, type ReactNode } from "react";
import {
  Check,
  Copy,
  ExternalLink,
  Facebook,
  Globe,
  Instagram,
  Linkedin,
  Mail,
  MessageCircle,
  Phone,
  MapPin,
  MapPinOff,
  Sparkles,
  TextQuote,
} from "lucide-react";
import type { PlaceDetail } from "@/api/types";
import { Dialog, DialogPanel } from "@/components/ui/dialog";
import { Button, buttonVariants } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Tip } from "@/components/ui/tooltip";
import { toast } from "@/components/ui/toast";
import { emailDeContato, urlDaRede } from "@/components/ContactBadges";
import { PaletaCarregando, PainelErro } from "@/components/states";
import { usePlaceDetail } from "@/hooks/queries";
import { useAppStore } from "@/state/store";
import { dataHora, fmtCoord, fmtInt, fmtKm, fmtNota, truncFim } from "@/lib/format";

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

function copiarComAviso(texto: string, aviso: string) {
  if (!navigator.clipboard) {
    toast("Não foi possível copiar: área de transferência indisponível neste contexto");
    return;
  }
  void navigator.clipboard.writeText(texto).then(
    () => toast(aviso),
    () => toast("Não foi possível copiar"),
  );
}

/** Bloco de contatos do sidecar: e-mail, redes, site, score e fontes. */
function ContatoEnriquecido({
  place,
  onEnriquecer,
}: {
  place: PlaceDetail;
  onEnriquecer?: () => void;
}) {
  const enriquecido = place.enriquecidoEm !== null || place.contatoScore !== null;
  const email = emailDeContato(place);
  const site = place.siteFinal ?? place.site;
  const outrosEmails = email ? place.emails.filter((e) => e !== email) : [];

  if (!enriquecido) {
    return (
      <div className="mb-3 rounded-md border border-line bg-subtle/40 px-2.5 py-2">
        <p className="text-xs text-ink-2">Ainda não buscamos e-mails e redes sociais deste lugar.</p>
        {onEnriquecer && (
          <>
            <Button
              variant="secondary"
              size="xs"
              className="mt-1.5"
              onClick={onEnriquecer}
            >
              <Sparkles /> Buscar e-mails desta coleta
            </Button>
            <p className="mt-1 text-[11px] text-ink-3">
              A ação visita os sites de todos os lugares do dataset.
            </p>
          </>
        )}
      </div>
    );
  }

  return (
    <section className="mb-3 rounded-md border border-line" aria-label="Contatos do site">
      <header className="flex items-center justify-between gap-2 border-b border-line bg-subtle/50 px-2.5 py-1.5">
        <span className="text-xs font-semibold text-ink-3">Contatos do site</span>
        {place.contatoScore !== null && (
          <Tip label="Qualidade do contato (0 a 100): quanto maior, mais formas de falar com a empresa. Soma e-mail, telefone, WhatsApp, site ativo, redes sociais, nota e avaliações.">
            <span className="inline-flex">
              <Badge tone="outline" className="tnum">
                Qualidade {place.contatoScore}
              </Badge>
            </span>
          </Tip>
        )}
      </header>

      <div className="flex flex-col gap-2 px-2.5 py-2 text-[12.5px] text-ink-2">
        {email ? (
          <div className="flex min-w-0 items-center gap-1.5">
            <Mail className="size-3.5 shrink-0 text-ink-3" />
            <a href={`mailto:${email}`} className="min-w-0 truncate text-accent hover:underline">
              {email}
            </a>
            <button
              type="button"
              onClick={() => copiarComAviso(email, "E-mail copiado")}
              className="shrink-0 rounded p-0.5 text-ink-3 hover:bg-subtle hover:text-ink"
              aria-label="Copiar e-mail"
            >
              <Copy className="size-3" />
            </button>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <span>Nenhum e-mail público encontrado neste site.</span>
            {site && (
              <Button
                variant="outline"
                size="xs"
                onClick={() => window.open(site, "_blank", "noreferrer")}
              >
                <Globe /> Abrir site
              </Button>
            )}
          </div>
        )}

        {outrosEmails.length > 0 && (
          <p className="text-xs break-words text-ink-3">
            outros: {outrosEmails.join(", ")}
          </p>
        )}

        {place.redes.length > 0 && (
          <div className="flex flex-col gap-0.5">
            <span className="text-xs text-ink-3">Redes</span>
            {place.redes.map((r, i) => (
              <span key={`${r.tipo ?? "rede"}-${i}`} className="flex min-w-0 items-center gap-1">
                <span className="shrink-0 text-ink-3">{r.tipo ?? "rede"}:</span>
                {r.url ? (
                  <a
                    href={r.url}
                    target="_blank"
                    rel="noreferrer"
                    className="min-w-0 truncate text-accent hover:underline"
                  >
                    {r.handle ?? truncFim(r.url, 48)}
                  </a>
                ) : (
                  <span className="min-w-0 truncate">{r.handle ?? "—"}</span>
                )}
              </span>
            ))}
          </div>
        )}

        {site && (
          <div className="flex flex-col gap-0.5">
            <span className="flex min-w-0 items-center gap-1.5">
              <Globe className="size-3.5 shrink-0 text-ink-3" />
              <a
                href={site}
                target="_blank"
                rel="noreferrer"
                className="min-w-0 truncate text-accent hover:underline"
              >
                {place.siteFinal ?? place.site}
              </a>
            </span>
            <span className="text-xs break-words text-ink-3 tnum">
              {place.siteStatus !== null ? `HTTP ${place.siteStatus}` : "sem status HTTP"}
              {place.siteTitulo ? ` · ${place.siteTitulo}` : ""}
              {place.enriquecidoEm ? ` · verificado em ${dataHora(place.enriquecidoEm)}` : ""}
            </span>
          </div>
        )}

        {place.erroContato && (
          <div className="flex flex-wrap items-center gap-2 rounded border border-warn-line bg-warn-soft px-2 py-1.5 text-xs text-warn">
            <span>Site não respondeu na última checagem.</span>
          </div>
        )}

        {place.fontes.length > 0 && (
          <details className="group">
            <summary className="cursor-pointer list-none text-xs font-medium text-ink-3 hover:text-ink">
              Fonte <span className="group-open:hidden">({place.fontes.length})</span>
            </summary>
            <ul className="mt-1 flex flex-col gap-0.5">
              {place.fontes.map((f, i) => (
                <li key={i} className="text-xs break-all text-ink-3">
                  <span className="font-medium text-ink-2">{f.campo ?? "—"}</span>
                  {f.metodo ? ` · ${f.metodo}` : ""}
                  {f.url ? (
                    <>
                      {" · "}
                      <a href={f.url} target="_blank" rel="noreferrer" className="text-accent hover:underline">
                        {truncFim(f.url, 48)}
                      </a>
                    </>
                  ) : null}
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </section>
  );
}

export function DetalheLugar({
  onEnriquecer,
}: {
  onEnriquecer?: () => void;
} = {}) {
  const datasetId = useAppStore((s) => s.datasetId);
  const placeId = useAppStore((s) => s.selPlaceId);
  const select = useAppStore((s) => s.select);
  const q = usePlaceDetail(datasetId, placeId);
  const detail = q.data?.place;
  const [copiado, setCopiado] = useState(false);
  const open = !!placeId;

  useEffect(() => setCopiado(false), [placeId]);

  const copiar = (txt: string) => {
    if (!navigator.clipboard) {
      toast("Não foi possível copiar: área de transferência indisponível neste contexto");
      return;
    }
    void navigator.clipboard.writeText(txt);
    setCopiado(true);
    window.setTimeout(() => setCopiado(false), 1400);
  };

  const telefoneTel = detail?.telefone ? detail.telefone.replace(/\D/g, "") : "";
  const email = detail ? emailDeContato(detail) : null;

  const copiarContato = () => {
    if (!detail) return;
    const bloco = [
      detail.nome,
      detail.cidade ?? detail.cidadePrincipal,
      detail.telefone,
      detail.emailPrincipal ?? detail.emails[0],
      detail.instagram,
      detail.siteFinal ?? detail.site,
    ]
      .filter((v): v is string => !!v)
      .join("\n");
    copiarComAviso(bloco, "Contato copiado");
  };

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
                      <MapPin className="size-3" /> no mapa
                    </Badge>
                  ) : (
                    <Badge tone="warn" className="gap-1">
                      <MapPinOff className="size-3" /> sem localização
                    </Badge>
                  )}
                  {detail.enriquecidoEm !== null || detail.contatoScore !== null ? (
                    <Badge tone="accent" className="gap-1">
                      <Sparkles className="size-3" /> E-mails buscados
                    </Badge>
                  ) : (
                    <Badge tone="subtle">E-mails ainda não buscados</Badge>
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
                    <MapPin /> Ver localização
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
                {email && (
                  <a
                    href={`mailto:${email}`}
                    className={buttonVariants({ variant: "outline", size: "sm" })}
                    aria-label={`Enviar e-mail para ${email}`}
                  >
                    <Mail /> E-mail
                  </a>
                )}
                {(["instagram", "facebook", "linkedin"] as const).map((tipo) => {
                  const url = urlDaRede(detail, tipo);
                  if (!url) return null;
                  const Icone = tipo === "instagram" ? Instagram : tipo === "facebook" ? Facebook : Linkedin;
                  return (
                    <a
                      key={tipo}
                      href={url}
                      target="_blank"
                      rel="noreferrer"
                      className={buttonVariants({ variant: "outline", size: "iconSm" })}
                      aria-label={`Abrir ${tipo}`}
                      title={`Abrir ${tipo}`}
                    >
                      <Icone className="size-3.5" />
                    </a>
                  );
                })}
                <Button variant="secondary" size="sm" onClick={copiarContato}>
                  <Copy /> Copiar contato
                </Button>
              </div>

              <ContatoEnriquecido
                place={detail}
                onEnriquecer={onEnriquecer}
              />

              <dl className="grid min-w-0 grid-cols-[122px_minmax(0,1fr)] gap-x-3 gap-y-1.5">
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
                    <dt className="text-[12px] text-ink-3">Site</dt>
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
                <Campo dt="Município">{detail.cidadeEndereco ?? detail.cidade ?? "—"}</Campo>
                <Campo dt="Buscado em">{detail.cidadePrincipal ?? "—"}</Campo>
                <Campo dt="UF">{detail.ufEndereco ?? detail.uf ?? "—"}</Campo>
                {detail.distCentroKm !== null && <Campo dt="Distância do centro">{fmtKm(detail.distCentroKm)}</Campo>}

              </dl>

              <details className="mt-3 rounded-md border border-line">
                <summary className="cursor-pointer px-2.5 py-1.5 text-xs font-semibold text-ink-3 hover:text-ink">
                  Detalhes técnicos
                </summary>
                <dl className="grid min-w-0 grid-cols-[122px_minmax(0,1fr)] gap-x-3 gap-y-1.5 border-t border-line px-2.5 py-2">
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
                      sem localização: não aparece no mapa, só na lista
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
              </details>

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
