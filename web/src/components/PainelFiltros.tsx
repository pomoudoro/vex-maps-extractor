import { useEffect, useState } from "react";
import { SlidersHorizontal } from "lucide-react";
import type { Presenca, SiteStatus } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import { FacetMulti } from "@/components/FacetMulti";
import { useFacets } from "@/hooks/queries";
import { useAppStore } from "@/state/store";
import { fmtInt } from "@/lib/format";
import { cn } from "@/lib/utils";

/* ------------------------------------------------------------------ */
/* Segmento "Todos | Com | Sem" para presença (site/tel/whatsapp)      */
/* ------------------------------------------------------------------ */
function PresencaSeg({
  label: titulo,
  valor,
  onChange,
}: {
  label: string;
  valor: Presenca | null;
  onChange: (v: Presenca | null) => void;
}) {
  const opt: { v: Presenca | null; t: string }[] = [
    { v: null, t: "Todos" },
    { v: "sim", t: "Com" },
    { v: "nao", t: "Sem" },
  ];
  return (
    <div className="flex items-center justify-between gap-2">
      <span className="text-[12.5px] text-ink-2">{titulo}</span>
      <div className="flex overflow-hidden rounded-md border border-line" role="group" aria-label={titulo}>
        {opt.map(({ v, t }, i) => (
          <button
            key={t}
            type="button"
            aria-pressed={valor === v}
            onClick={() => onChange(v)}
            className={cn(
              "h-6 px-2 text-xs font-medium transition-colors",
              i > 0 && "border-l border-line",
              valor === v
                ? "bg-accent-soft text-accent"
                : "bg-surface text-ink-3 hover:bg-subtle hover:text-ink-2",
            )}
          >
            {t}
          </button>
        ))}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Faixa numérica min–max                                             */
/* ------------------------------------------------------------------ */
function FaixaNum({
  label: titulo,
  minV,
  maxV,
  onCommit,
  min,
  max,
  preset,
  presetAtivo,
  presetLabel,
  zeroNulo,
}: {
  label: string;
  minV: number | null;
  maxV: number | null;
  onCommit: (min: number | null, max: number | null) => void;
  min?: number;
  max?: number;
  preset?: number | null;
  presetAtivo?: boolean;
  presetLabel?: string;
  /** max vazio → null (sem limite) em vez de 0 */
  zeroNulo?: boolean;
}) {
  const [txtMin, setTxtMin] = useState(minV === null ? "" : String(minV));
  const [txtMax, setTxtMax] = useState(maxV === null ? "" : String(maxV));

  useEffect(() => setTxtMin(minV === null ? "" : String(minV)), [minV]);
  useEffect(() => setTxtMax(maxV === null ? "" : String(maxV)), [maxV]);

  const parse = (t: string, limiteMax?: number, limiteMin?: number): number | null => {
    const s = t.trim().replace(",", ".");
    if (!s) return null;
    let n = Number.parseFloat(s);
    if (!Number.isFinite(n)) return null;
    if (limiteMax !== undefined && n > limiteMax) n = limiteMax;
    if (limiteMin !== undefined && n < limiteMin) n = limiteMin;
    return n;
  };

  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-[12.5px] text-ink-2">{titulo}</span>
      <div className="flex items-center gap-1.5">
        <Input
          type="number"
          inputMode="decimal"
          value={txtMin}
          placeholder={min !== undefined ? String(min) : "mín"}
          min={min}
          max={max}
          step="0.1"
          onChange={(e) => setTxtMin(e.target.value)}
          onBlur={() => onCommit(parse(txtMin, max, min), maxV)}
          onKeyDown={(e) => e.key === "Enter" && onCommit(parse(txtMin, max, min), maxV)}
          className="h-7 flex-1 tnum"
          aria-label={`${titulo} mínimo`}
        />
        <span className="text-xs text-ink-3">–</span>
        <Input
          type="number"
          inputMode="decimal"
          value={txtMax}
          placeholder={max !== undefined ? String(max) : "máx"}
          min={min}
          max={max}
          step="0.1"
          onChange={(e) => setTxtMax(e.target.value)}
          onBlur={() => {
            const v = parse(txtMax, max, min);
            onCommit(minV, zeroNulo && txtMax.trim() === "" ? null : v);
          }}
          onKeyDown={(e) => e.key === "Enter" && onCommit(minV, parse(txtMax, max, min))}
          className="h-7 flex-1 tnum"
          aria-label={`${titulo} máximo`}
        />
      </div>
      {preset !== undefined && preset !== null && presetLabel && (
        <button
          type="button"
          aria-pressed={!!presetAtivo}
          onClick={() =>
            presetAtivo ? onCommit(null, null) : onCommit(minV, preset)
          }
          className={cn(
            "self-start rounded-full border px-2 py-0.5 text-xs font-medium transition-colors",
            presetAtivo
              ? "border-accent bg-accent-soft text-accent"
              : "border-line text-ink-2 hover:border-accent-line hover:text-accent",
          )}
        >
          {presetLabel}
        </button>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Painel de filtros                                                  */
/* ------------------------------------------------------------------ */
export function PainelFiltros() {
  const st = useAppStore();
  const facets = useFacets(st.datasetId);
  const fc = facets.data;
  const temContatos =
    (!!fc && fc.comEmail + fc.comSocial + fc.sitesMortos > 0) ||
    st.hasEmail !== null || st.hasSocial !== null || st.siteStatus !== null || st.contatoScoreMin !== null;
  const f = facets.data;

  return (
    <div className="flex h-full min-h-0 flex-col bg-surface">
      <header className="flex h-10 shrink-0 items-center justify-between border-b border-line px-3">
        <div className="flex items-center gap-1.5 text-[12.5px] font-semibold text-ink">
          <SlidersHorizontal className="size-3.5 text-ink-3" />
          Filtros
        </div>
        <Button
          variant="ghost"
          size="xs"
          disabled={
            !st.q && !st.categorias.length && !st.municipios.length && !st.bairros.length &&
            !st.estados.length && !st.hasSite && !st.hasTelefone && !st.hasWhatsapp &&
            !st.hasEmail && !st.hasSocial && !st.siteStatus && st.contatoScoreMin === null &&
            st.notaMin === null && st.notaMax === null && st.avMin === null && st.avMax === null
          }
          onClick={st.limparFiltros}
        >
          Limpar tudo
        </Button>
      </header>

      <ScrollArea className="min-h-0 flex-1">
        <div className="flex flex-col gap-3 p-3">
          {/* Categorias */}
          <FacetMulti
            label="Categorias"
            opcoes={f?.categorias ?? []}
            selecionados={st.categorias}
            onToggle={st.toggleCategoria}
            onLimpar={() => useAppStore.setState({ categorias: [], page: 1 })}
            dedupeCase={false}
          />

          {/* Municípios (cidade_principal|cidade) */}
          <FacetMulti
            label="Municípios"
            opcoes={f?.municipios ?? []}
            selecionados={st.municipios}
            onToggle={st.toggleMunicipio}
            onLimpar={() => useAppStore.setState({ municipios: [], page: 1 })}
          />

          {/* Bairros */}
          <FacetMulti
            label="Bairros"
            opcoes={f?.bairros ?? []}
            selecionados={st.bairros}
            onToggle={st.toggleBairro}
            onLimpar={() => useAppStore.setState({ bairros: [], page: 1 })}
          />

          {/* Estado (UF) — chips das facetas do dataset */}
          {(f?.estados?.length ?? 0) > 0 && (
            <div className="flex flex-col gap-1.5">
              <span className="text-[12.5px] text-ink-2">Estado (UF)</span>
              <div className="flex flex-wrap gap-1">
                {(f?.estados ?? []).map((e) => {
                  const ativo = st.estados.includes(e.valor);
                  return (
                    <button
                      key={e.valor}
                      type="button"
                      aria-pressed={ativo}
                      onClick={() => st.toggleEstado(e.valor)}
                      className={cn(
                        "rounded-md border px-2 py-0.5 text-xs font-medium transition-colors tnum",
                        ativo
                          ? "border-accent bg-accent-soft text-accent"
                          : "border-line text-ink-2 hover:border-accent-line hover:text-accent",
                      )}
                    >
                      {e.valor} <span className="opacity-60">{fmtInt(e.n)}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          <Separator />

          {/* Presença */}
          <div className="flex flex-col gap-2">
            <span className="text-xs font-semibold tracking-wide text-ink-3 uppercase">
              Presença de dados
            </span>
            <PresencaSeg
              label="Site"
              valor={st.hasSite}
              onChange={(v) => st.setPresenca("hasSite", v)}
            />
            <PresencaSeg
              label="Telefone"
              valor={st.hasTelefone}
              onChange={(v) => st.setPresenca("hasTelefone", v)}
            />
            <PresencaSeg
              label="WhatsApp"
              valor={st.hasWhatsapp}
              onChange={(v) => st.setPresenca("hasWhatsapp", v)}
            />
            {f && (
              <span className="text-xs text-ink-3 tnum">
                {fmtInt(f.comSite)} com site · {fmtInt(f.semSite)} sem ·{" "}
                {fmtInt(f.comWhatsapp)} com WhatsApp
              </span>
            )}
          </div>

          <Separator />

          {/* Contatos (sidecar _contatos.jsonl): só quando a coleta já tem e-mails/redes */}
          {!temContatos ? (
            <p className="rounded-md border border-line bg-subtle/50 px-2.5 py-2 text-xs leading-relaxed text-ink-3">
              Esta coleta ainda não tem e-mails nem redes sociais. Use <b>Buscar e-mails</b> acima da lista
              para liberar os filtros de contato.
            </p>
          ) : (
          <div className="flex flex-col gap-2">
            <span className="text-xs font-semibold tracking-wide text-ink-3 uppercase">
              Contatos dos sites
            </span>
            <PresencaSeg
              label="Com e-mail"
              valor={st.hasEmail}
              onChange={(v) => st.setPresenca("hasEmail", v)}
            />
            <PresencaSeg
              label="Com rede social"
              valor={st.hasSocial}
              onChange={(v) => st.setPresenca("hasSocial", v)}
            />
            <div className="flex items-center justify-between gap-2">
              <span className="text-[12.5px] text-ink-2" title="Se o site abriu quando os e-mails foram buscados">Situação do site</span>
              <div className="flex overflow-hidden rounded-md border border-line" role="group" aria-label="Situação do site">
                {(
                  [
                    { v: null, t: "Todos" },
                    { v: "ativo", t: "Ativo" },
                    { v: "parado", t: "Parado" },
                    { v: "erro", t: "Erro" },
                  ] as { v: SiteStatus | null; t: string }[]
                ).map(({ v, t }, i) => (
                  <button
                    key={t}
                    type="button"
                    aria-pressed={st.siteStatus === v}
                    onClick={() => st.setSiteStatus(v)}
                    className={cn(
                      "h-6 px-2 text-xs font-medium transition-colors",
                      i > 0 && "border-l border-line",
                      st.siteStatus === v
                        ? "bg-accent-soft text-accent"
                        : "bg-surface text-ink-3 hover:bg-subtle hover:text-ink-2",
                    )}
                  >
                    {t}
                  </button>
                ))}
              </div>
            </div>
            <div className="flex items-center justify-between gap-2">
              <span className="text-[12.5px] text-ink-2" title="0 a 100: quanto maior, mais formas de falar com a empresa">Qualidade do contato</span>
              <div className="flex gap-1">
                {[40, 70, 90].map((n) => {
                  const ativo = st.contatoScoreMin === n;
                  return (
                    <button
                      key={n}
                      type="button"
                      aria-pressed={ativo}
                      onClick={() => st.setContatoScoreMin(ativo ? null : n)}
                      className={cn(
                        "h-6 rounded-md border px-2 text-xs font-medium transition-colors tnum",
                        ativo
                          ? "border-accent bg-accent-soft text-accent"
                          : "border-line text-ink-2 hover:border-accent-line hover:text-accent",
                      )}
                    >
                      ≥ {n}
                    </button>
                  );
                })}
              </div>
            </div>
            {f && (
              <span className="text-xs leading-relaxed text-ink-3 tnum">
                {fmtInt(f.comEmail)} com e-mail · {fmtInt(f.semEmail)} sem ·{" "}
                {fmtInt(f.comSocial)} com rede social · {fmtInt(f.comInstagram)} com Instagram ·{" "}
                {fmtInt(f.sitesMortos)} site(s) com problema
              </span>
            )}
          </div>
          )}

          <Separator />

          {/* Nota */}
          <FaixaNum
            label="Nota (Google)"
            minV={st.notaMin}
            maxV={st.notaMax}
            onCommit={(a, b) => st.setNota(a, b)}
            min={0}
            max={5}
            preset={4.5}
            presetAtivo={st.notaMin === 4.5 && st.notaMax === null}
            presetLabel="≥ 4,5"
            zeroNulo
          />
          {f && f.nota.com > 0 && (
            <span className="text-xs text-ink-3 tnum">
              {fmtInt(f.nota.com)} com nota ({fmtInt(f.nota.min)}–{fmtInt(f.nota.max)})
            </span>
          )}

          {/* Avaliações */}
          <FaixaNum
            label="Nº de avaliações"
            minV={st.avMin}
            maxV={st.avMax}
            onCommit={(a, b) => st.setAv(a, b)}
            min={0}
            preset={10}
            presetAtivo={st.avMax === 10 && st.avMin === null}
            presetLabel="≤ 10 (poucas)"
            zeroNulo
          />
          {f && f.avaliacoes.com > 0 && (
            <span className="text-xs text-ink-3 tnum">
              {fmtInt(f.avaliacoes.com)} com avaliações ({fmtInt(f.avaliacoes.min)}–
              {fmtInt(f.avaliacoes.max)})
            </span>
          )}

          <Separator />

          <p className="text-xs leading-relaxed text-ink-3">
            Os números de cada opção contam a coleta inteira. Lugares sem nota ficam de fora
            quando você filtra por nota.
            {f && f.semCoordenadas > 0
              ? ` ${fmtInt(f.semCoordenadas)} ${f.semCoordenadas === 1 ? "lugar sem localização aparece" : "lugares sem localização aparecem"} só na lista, não no mapa.`
              : ""}
          </p>
        </div>
      </ScrollArea>
    </div>
  );
}
