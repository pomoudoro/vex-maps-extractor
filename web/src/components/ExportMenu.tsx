import { Download } from "lucide-react";
import { exportUrl, type FormatoExport, type PlacesQuery } from "@/api/client";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Tip } from "@/components/ui/tooltip";
import { toast } from "@/components/ui/toast";

const FORMATOS: { v: FormatoExport; t: string }[] = [
  { v: "csv", t: "Visão atual (CSV)" },
  { v: "jsonl", t: "Visão atual (JSONL)" },
  { v: "geojson", t: "Visão atual (GeoJSON)" },
];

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
  const semResultado = total === null || total === 0;

  const baixar = (formato: FormatoExport) => {
    const a = document.createElement("a");
    a.href = exportUrl(datasetId, query, formato);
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
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="xs" aria-label="Exportar visão atual">
          <Download /> Exportar
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent>
        {FORMATOS.map((f) => (
          <DropdownMenuItem key={f.v} onSelect={() => baixar(f.v)}>
            {f.t}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
