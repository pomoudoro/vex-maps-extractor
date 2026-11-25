import { describe, expect, it } from "vitest";
import { toMarksQuery, toPlacesQuery, consultaVazia } from "./queryBuilder";
import { chipsAtivos, estadoInicial, useAppStore } from "./store";
import type { QueryState } from "./store";

function st(partial: Partial<QueryState> = {}): QueryState {
  return { ...estadoInicial, ...partial };
}

describe("toPlacesQuery", () => {
  it("estado limpo → sem bbox e com paginação/ordenação padrão", () => {
    const q = toPlacesQuery(st());
    expect(q).toEqual({
      ordenar: "avaliacoes",
      dir: "desc",
      page: 1,
      page_size: 50,
    });
    expect(q.bbox).toBeUndefined();
    expect(q.q).toBeUndefined();
    expect(q.has_email).toBeUndefined();
    expect(q.has_social).toBeUndefined();
    expect(q.site_status).toBeUndefined();
    expect(q.contato_score_min).toBeUndefined();
  });

  it("aplica filtros combináveis em snake_case", () => {
    const q = toPlacesQuery(st({
      q: "  advocacia  ",
      categorias: ["advocacia"],
      municipios: ["Brasília"],
      bairros: ["Asa Sul"],
      estados: ["DF"],
      hasSite: "sim",
      hasTelefone: "nao",
      hasEmail: "sim",
      hasSocial: "nao",
      siteStatus: "parado",
      contatoScoreMin: 60,
      notaMin: 4.5,
      avMax: 50,
      page: 2,
    }));
    expect(q.q).toBe("advocacia");
    expect(q.categoria).toEqual(["advocacia"]);
    expect(q.municipio).toEqual(["Brasília"]);
    expect(q.bairro).toEqual(["Asa Sul"]);
    expect(q.estado).toEqual(["DF"]);
    expect(q.has_site).toBe("sim");
    expect(q.has_telefone).toBe("nao");
    expect(q.has_email).toBe("sim");
    expect(q.has_social).toBe("nao");
    expect(q.site_status).toBe("parado");
    expect(q.contato_score_min).toBe(60);
    expect(q.nota_min).toBe(4.5);
    expect(q.av_max).toBe(50);
    expect(q.page).toBe(2);
    expect(q.has_whatsapp).toBeUndefined();
    expect(q.bbox).toBeUndefined();
  });

  it("envia a ordenação por contato_score", () => {
    expect(toPlacesQuery(st({ sortCampo: "contato_score" })).ordenar).toBe("contato_score");
  });

  it("bbox só entra com 'só área visível' ativo", () => {
    expect(toPlacesQuery(st({ bbox: "-47.9,-15.8,-47.8,-15.7" })).bbox).toBeUndefined();
    expect(toPlacesQuery(st({ inview: true })).bbox).toBeUndefined();
    expect(toPlacesQuery(st({ inview: true, bbox: "-47.9,-15.8,-47.8,-15.7" })).bbox)
      .toBe("-47.9,-15.8,-47.8,-15.7");
  });

  it("envia múltiplas UFs na lista e no mapa", () => {
    const s = st({ estados: ["SP", "RJ"] });
    expect(toPlacesQuery(s).estado).toEqual(["SP", "RJ"]);
    expect(toMarksQuery(s).estado).toEqual(["SP", "RJ"]);
  });

  it("consultaVazia: UFs contam como filtro", () => {
    expect(consultaVazia(st())).toBe(true);
    expect(consultaVazia(st({ estados: ["SP"] }))).toBe(false);
  });

  it("consultaVazia: bbox interno sem inview não conta como filtro", () => {
    expect(consultaVazia(st())).toBe(true);
    expect(consultaVazia(st({ bbox: "-47.9,-15.8,-47.8,-15.7" }))).toBe(true);
    expect(consultaVazia(st({ notaMin: 4 }))).toBe(false);
    expect(consultaVazia(st({ inview: true, bbox: "-47.9,-15.8,-47.8,-15.7" }))).toBe(false);
  });
});

describe("toggleEstado", () => {
  it("normaliza, alterna UFs e limparFiltros zera", () => {
    const { toggleEstado, limparFiltros } = useAppStore.getState();
    toggleEstado("sp");
    expect(useAppStore.getState().estados).toEqual(["SP"]);
    toggleEstado("RJ");
    expect(useAppStore.getState().estados).toEqual(["SP", "RJ"]);
    toggleEstado("SP");
    expect(useAppStore.getState().estados).toEqual(["RJ"]);
    toggleEstado("  ");
    expect(useAppStore.getState().estados).toEqual(["RJ"]);
    limparFiltros();
    expect(useAppStore.getState().estados).toEqual([]);
  });
});

describe("chipsAtivos", () => {
  it("expõe um chip por UF e a remoção volta à página 1", () => {
    useAppStore.setState({ estados: ["SP", "RJ"], page: 3 });

    const ufChips = chipsAtivos(useAppStore.getState()).filter((c) => c.id.startsWith("uf:"));
    expect(ufChips.map((c) => c.id)).toEqual(["uf:SP", "uf:RJ"]);

    const chipSp = ufChips.find((c) => c.id === "uf:SP");
    if (!chipSp) throw new Error("chip uf:SP ausente");

    chipSp.limpar();
    expect(useAppStore.getState().estados).toEqual(["RJ"]);
    expect(useAppStore.getState().page).toBe(1);

    const restantes = chipsAtivos(useAppStore.getState()).filter((c) => c.id.startsWith("uf:"));
    expect(restantes.map((c) => c.id)).toEqual(["uf:RJ"]);
    const chipRj = restantes.find((c) => c.id === "uf:RJ");
    if (!chipRj) throw new Error("chip uf:RJ ausente");
    chipRj.limpar();
    expect(useAppStore.getState().estados).toEqual([]);
    expect(chipsAtivos(useAppStore.getState()).some((c) => c.id.startsWith("uf:"))).toBe(false);

    useAppStore.getState().limparFiltros();
  });
});

describe("toMarksQuery", () => {
  it("não pagina e não ordena, mas herda todos os filtros", () => {
    const q = toMarksQuery(st({
      q: "到达",
      notaMin: 4,
      hasEmail: "sim",
      hasSocial: "nao",
      siteStatus: "erro",
      contatoScoreMin: 20,
      page: 3,
      sortCampo: "nome",
      sortDir: "asc",
    }));
    // chave de ordenação/paginação inexistente
    expect("ordenar" in q).toBe(false);
    expect("page" in q).toBe(false);
    expect("page_size" in q).toBe(false);
    expect(q.q).toBe("到达");
    expect(q.nota_min).toBe(4);
    expect(q.has_email).toBe("sim");
    expect(q.has_social).toBe("nao");
    expect(q.site_status).toBe("erro");
    expect(q.contato_score_min).toBe(20);
  });
});
