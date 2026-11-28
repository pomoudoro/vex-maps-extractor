import { useState } from "react";
import { Download } from "lucide-react";
import { exportUrl, type FormatoExport, type PlacesQuery } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Dialog, DialogCenter } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Tip } from "@/components/ui/tooltip";
import { toast } from "@/components/ui/toast";
import { fmtInt } from "@/lib/format";

/** Excel primeiro (o que a maioria quer); os formatos técnicos ficam por último. */
const FORMATOS: { v: FormatoExport; t: string; d: string }[] = [
  { v: "xlsx", t: "Excel (.xlsx)", d: "Abre no Excel ou no Google Planilhas" },
  { v: "csv", t: "CSV", d: "Planilha em texto, para qualquer programa" },
  { v: "geojson", t: "GeoJSON", d: "Para programas de mapa (QGIS, Google My Maps)" },
  { v: "jsonl", t: "JSONL", d: "Para quem programa" },
];

/** Colunas padrão do backend, na ordem canônica do export. */
const COLUNAS: { v: string; t: string }[] = [
  { v: "nome", t: "Nome" },
  { v: "categoria", t: "Categoria" },
  { v: "telefone", t: "Telefone" },
  { v: "whatsapp", t: "WhatsApp" },
  { v: "site", t: "Site" },
  { v: "endereco", t: "Endereço" },
  { v: "bairro", t: "Bairro" },
  { v: "cidade", t: "Cidade" },
  { v: "uf", t: "UF" },
  { v: "nota", t: "Nota" },
  { v: "avaliacoes", t: "Avaliações" },
  { v: "email_principal", t: "E-mail principal" },
  { v: "instagram", t: "Instagram" },
  { v: "facebook", t: "Facebook" },
  { v: "linkedin", t: "LinkedIn" },
  { v: "site_status", t: "Status do site" },
  { v: "contato_score", t: "Score de contato" },
  { v: "place_id", t: "Place ID" },
  { v: "lat", t: "Latitude" },
  { v: "lng", t: "Longitude" },
  { v: "url_maps", t: "URL do Maps" },
];

const TODAS = COLUNAS.map((c) => c.v);

/** Exporta a visão filtrada (mesmos filtros de /places, sem paginação). */
export function ExportMenu({
  datasetId,
  query,
  total,
}: {
  datasetId: string;
  query: PlacesQuery;
  total: number | null;
}) {
  const [colunasAberto, setColunasAberto] = useState(false);
  const semResultado = total === null || total === 0;

  const baixar = (formato: FormatoExport, colunas?: string[]) => {
    const a = document.createElement("a");
    a.href = exportUrl(datasetId, query, formato, colunas);
    a.download = "";
    a.rel = "noopener";
    document.body.appendChild(a);
    a.click();
    a.remove();
    toast("Download iniciado");
  };

  if (semResultado) {
    return (
      <Tip label="Nenhum resultado para exportar">
        <span tabIndex={0} className="inline-flex cursor-not-allowed rounded-md">
          <Button variant="outline" size="xs" disabled aria-label="Exportar">
            <Download /> Exportar
          </Button>
        </span>
      </Tip>
    );
  }

  return (
    <>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="outline" size="xs" aria-label={`Exportar ${fmtInt(total)} lugares`}>
            <Download /> Exportar
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent>
          <p className="px-2 pt-1.5 pb-1 text-[11.5px] text-ink-3 tnum">
            Baixa os {fmtInt(total)} {total === 1 ? "lugar filtrado" : "lugares filtrados"}:
          </p>
          {FORMATOS.map((f) => (
            <DropdownMenuItem key={f.v} onSelect={() => baixar(f.v)}>
              <span className="flex flex-col">
                <span>{f.t}</span>
                <span className="text-[11px] text-ink-3">{f.d}</span>
              </span>
            </DropdownMenuItem>
          ))}
          <DropdownMenuItem onSelect={() => setColunasAberto(true)}>
            Escolher as colunas…
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <Dialog open={colunasAberto} onOpenChange={setColunasAberto}>
        {colunasAberto && (
          <EscolherColunas
            onBaixar={baixar}
            onFechar={() => setColunasAberto(false)}
          />
        )}
      </Dialog>
    </>
  );
}

function EscolherColunas({
  onBaixar,
  onFechar,
}: {
  onBaixar: (formato: FormatoExport, colunas?: string[]) => void;
  onFechar: () => void;
}) {
  const [selecionadas, setSelecionadas] = useState<string[]>(TODAS);

  const alternar = (coluna: string) => {
    setSelecionadas((atual) =>
      atual.includes(coluna)
        ? atual.filter((c) => c !== coluna)
        : TODAS.filter((c) => c === coluna || atual.includes(c)),
    );
  };

  // Nada marcado = sem filtro de colunas; o backend exporta o conjunto padrão.
  const baixar = (formato: "csv" | "xlsx") => {
    onBaixar(formato, selecionadas.length ? selecionadas : undefined);
    onFechar();
  };

  return (
    <DialogCenter
      title="Escolher colunas"
      description="Marque as colunas da planilha. Os filtros aplicados na lista continuam valendo."
    >
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
        <div className="mb-2 flex items-center gap-1">
          <Button variant="ghost" size="xs" onClick={() => setSelecionadas(TODAS)}>
            Marcar todas
          </Button>
          <Button variant="ghost" size="xs" onClick={() => setSelecionadas([])}>
            Limpar
          </Button>
          <span className="ml-auto text-[11.5px] text-ink-3 tnum">
            {selecionadas.length}/{TODAS.length}
          </span>
        </div>
        <fieldset>
          <legend className="sr-only">Colunas da planilha</legend>
          <div className="grid grid-cols-2 gap-x-3 gap-y-1.5">
            {COLUNAS.map((c, i) => (
              <label
                key={c.v}
                className="flex cursor-pointer items-center gap-2 text-[12.5px] text-ink-2"
              >
                <input
                  type="checkbox"
                  checked={selecionadas.includes(c.v)}
                  onChange={() => alternar(c.v)}
                  autoFocus={i === 0}
                  className="size-3.5 shrink-0 accent-accent"
                />
                {c.t}
              </label>
            ))}
          </div>
        </fieldset>
        {selecionadas.length === 0 && (
          <p className="mt-2 text-[11.5px] text-ink-3">
            Nenhuma marcada: o download usa todas as colunas padrão.
          </p>
        )}
      </div>
      <footer className="flex shrink-0 justify-end gap-2 border-t border-line px-4 py-3">
        <Button variant="outline" onClick={() => baixar("csv")}>
          Baixar CSV
        </Button>
        <Button onClick={() => baixar("xlsx")}>
          <Download /> Baixar Excel
        </Button>
      </footer>
    </DialogCenter>
  );
}
