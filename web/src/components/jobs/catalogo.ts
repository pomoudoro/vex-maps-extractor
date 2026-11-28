/**
 * Busca no catálogo de segmentos (`lista.json`) e nomes legíveis das categorias.
 *
 * A busca casa o INÍCIO das palavras ("pet" acha "Pet shops", não "tapetes"),
 * ignora acentos e maiúsculas, remove termos repetidos entre grupos e ordena:
 * termo exato > termo que começa com a busca > palavra do termo que começa com
 * a busca > grupo/categoria que bate.
 */

export type Catalogo = Record<string, Record<string, string[]>>;

export interface ItemCatalogo {
  top: string;
  grupo: string;
  termo: string;
}

/** Palavras das chaves do catálogo que perdem acento no slug. */
const ACENTOS: Record<string, string> = {
  saude: "saúde",
  construcao: "construção",
  manutencao: "manutenção",
  juridico: "jurídico",
  financas: "finanças",
  educacao: "educação",
  servicos: "serviços",
  agronegocio: "agronegócio",
  tecnicos: "técnicos",
  cientificos: "científicos",
  alimentacao: "alimentação",
  estetica: "estética",
  comercio: "comércio",
  imobiliario: "imobiliário",
  industria: "indústria",
  comunicacao: "comunicação",
  seguranca: "segurança",
  funebres: "fúnebres",
  religiao: "religião",
  organizacoes: "organizações",
  locacao: "locação",
  midia: "mídia",
};

/** "servicos_tecnicos_e_cientificos" → "Serviços técnicos e científicos". */
export function rotuloCategoria(chave: string): string {
  const palavras = chave
    .split("_")
    .filter(Boolean)
    .map((p) => {
      const minuscula = p.toLowerCase();
      if (minuscula === "b2b") return "B2B";
      return ACENTOS[minuscula] ?? minuscula;
    });
  const texto = palavras.join(" ");
  return texto.charAt(0).toUpperCase() + texto.slice(1);
}

/** Minúsculas e sem acentos, para comparar. */
export function normalizar(texto: string): string {
  return texto.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();
}

function palavras(texto: string): string[] {
  return normalizar(texto).split(/[^a-z0-9]+/).filter(Boolean);
}

/** Posição do item na ordem da busca (menor = melhor); `null` = não bate. */
function pontuar(item: ItemCatalogo, busca: string): number | null {
  const termo = normalizar(item.termo);
  if (termo === busca) return 0;
  if (termo.startsWith(busca)) return 1;
  const partes = busca.split(/\s+/).filter(Boolean);
  const doTermo = palavras(item.termo);
  if (partes.every((parte) => doTermo.some((w) => w.startsWith(parte)))) return 2;
  const doGrupo = [...palavras(rotuloCategoria(item.grupo)), ...palavras(rotuloCategoria(item.top))];
  if (partes.every((parte) => doGrupo.some((w) => w.startsWith(parte)))) return 3;
  return null;
}

/** Todos os termos do catálogo, sem repetidos (fica a primeira ocorrência). */
export function listarTermos(catalogo: Catalogo | undefined): ItemCatalogo[] {
  if (!catalogo) return [];
  const vistos = new Set<string>();
  const out: ItemCatalogo[] = [];
  for (const top of Object.keys(catalogo)) {
    for (const grupo of Object.keys(catalogo[top] ?? {})) {
      for (const termo of catalogo[top]?.[grupo] ?? []) {
        const chave = normalizar(termo);
        if (!chave || vistos.has(chave)) continue;
        vistos.add(chave);
        out.push({ top, grupo, termo });
      }
    }
  }
  return out;
}

/** Busca ordenada pela relevância; busca vazia → lista vazia. */
export function buscarNoCatalogo(
  catalogo: Catalogo | undefined,
  texto: string,
  limite = 60,
): ItemCatalogo[] {
  const busca = normalizar(texto).replace(/\s+/g, " ");
  if (!busca) return [];
  const pontuados: { item: ItemCatalogo; nota: number; ordem: number }[] = [];
  listarTermos(catalogo).forEach((item, ordem) => {
    const nota = pontuar(item, busca);
    if (nota !== null) pontuados.push({ item, nota, ordem });
  });
  pontuados.sort((a, b) => a.nota - b.nota || a.item.termo.length - b.item.termo.length || a.ordem - b.ordem);
  return pontuados.slice(0, limite).map((p) => p.item);
}

/** Total de termos distintos do catálogo. */
export function totalTermos(catalogo: Catalogo | undefined): number {
  return listarTermos(catalogo).length;
}
