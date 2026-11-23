import { describe, expect, it } from "vitest";
import { estadoInicial } from "./store";
import type { QueryState } from "./store";
import { paramsToState, stateToParams } from "./url";

function st(partial: Partial<QueryState> = {}): QueryState {
  return { ...estadoInicial, ...partial };
}

describe("stateToParams", () => {
  it("omit defaults — URL nunca apenas com estado inicial", () => {
    const p = stateToParams(st());
    expect(Object.fromEntries(p)).toEqual({});
  });

  it("serializa filtros e sele", () => {
    const p = stateToParams(st({
      datasetId: "DF-brasilia-20261029-222336",
      q: "advocacia",
      categorias: ["Advocacia", "Consultoria"],
      notaMin: 4.5,
      hasSite: "nao",
      sortCampo: "nome",
      sortDir: "asc",
      page: 2,
      selPlaceId: "0x111:0x222",
      inview: true,
      bbox: "-47.9,-15.8,-47.8,-15.7",
    }));
    expect(Object.fromEntries(p)).toEqual({
      d: "DF-brasilia-20261029-222336",
      q: "advocacia",
      cat: "Advocacia,Consultoria",
      nmin: "4.5",
      site: "nao",
      sort: "nome",
      dir: "asc",
      page: "2",
      sel: "0x111:0x222",
      view: "1",
      bbox: "-47.9,-15.8,-47.8,-15.7",
    });
  });

  it("bbox não entra sem view", () => {
    const p = stateToParams(st({ bbox: "-47.9,-15.8,-47.8,-15.7" }));
    expect(p.has("bbox")).toBe(false);
    expect(p.has("view")).toBe(false);
  });
});

describe("paramsToState", () => {
  it("defaults para valores inválidos (nunca lança)", () => {
    const p = new URLSearchParams(
      "d=x&sort=bogus&dir=zig&nmin=99&amin=-4&page=-3&cat=,,&view=1&bbox=1,2,3",
    );
    const s = paramsToState(p);
    expect(s.sortCampo).toBe("avaliacoes");
    expect(s.sortDir).toBe("desc");
    expect(s.notaMin).toBeNull(); // 99 fora de [0,5] → descartado
    expect(s.avMin).toBeNull();
    expect(s.page).toBe(1);
    expect(s.categorias).toEqual([]);
    expect(s.inview).toBe(true);
    expect(s.bbox).toBe(""); // bbox inválido descartado
  });

  it("parseia valores válidos", () => {
    const p = new URLSearchParams(
      "d=D1&q=advocacia&cat=a,b&mun=Brasília&bai=Asa Sul&uf=df&site=sim&tel=nao&nmax=4.5&amax=10&sort=nota&dir=asc&page=3&sel=0x1:0x2&view=1&bbox=-47.9,-15.8,-47.8,-15.7",
    );
    const s = paramsToState(p);
    expect(s.datasetId).toBe("D1");
    expect(s.categorias).toEqual(["a", "b"]);
    expect(s.municipios).toEqual(["Brasília"]);
    expect(s.bairros).toEqual(["Asa Sul"]);
    expect(s.estado).toBe("DF");
    expect(s.hasSite).toBe("sim");
    expect(s.hasTelefone).toBe("nao");
    expect(s.notaMax).toBe(4.5);
    expect(s.avMax).toBe(10);
    expect(s.sortCampo).toBe("nota");
    expect(s.sortDir).toBe("asc");
    expect(s.page).toBe(3);
    expect(s.selPlaceId).toBe("0x1:0x2");
    expect(s.inview).toBe(true);
    expect(s.bbox).toBe("-47.9,-15.8,-47.8,-15.7");
  });
});

describe("roundtrip", () => {
  it("state → params → state idempotente", () => {
    const origem = st({
      datasetId: "D1",
      q: "cafeteria",
      categorias: ["Cafeteria"],
      municipios: ["Campinas"],
      hasWhatsapp: "sim",
      notaMin: 4,
      notaMax: 5,
      avMin: 5,
      avMax: 100,
      sortCampo: "relevancia",
      sortDir: "asc",
      page: 4,
      selPlaceId: "0xA:0xB",
      inview: true,
      bbox: "-46.6,-23.5,-46.5,-23.4",
    });
    const params = stateToParams(origem);
    const volta = paramsToState(params);
    expect(stateToParams(volta).toString()).toBe(params.toString());
  });
});
