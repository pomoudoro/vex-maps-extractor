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
      hasEmail: "sim",
      hasSocial: "nao",
      siteStatus: "parado",
      contatoScoreMin: 60,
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
      email: "sim",
      social: "nao",
      sstat: "parado",
      smin: "60",
      sort: "nome",
      dir: "asc",
      page: "2",
      sel: "0x111:0x222",
      view: "1",
      bbox: "-47.9,-15.8,-47.8,-15.7",
    });
  });

  it("serializa múltiplas UFs repetindo uf, na ordem", () => {
    const p = stateToParams(st({ estados: ["SP", "RJ"] }));
    expect(p.getAll("uf")).toEqual(["SP", "RJ"]);
    expect(p.toString()).toContain("uf=SP&uf=RJ");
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
      "d=x&sort=bogus&dir=zig&nmin=99&amin=-4&page=-3&cat=,,&view=1&bbox=1,2,3" +
      "&email=talvez&social=1&sstat=caiu&smin=101",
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
    expect(s.hasEmail).toBeNull();
    expect(s.hasSocial).toBeNull();
    expect(s.siteStatus).toBeNull();
    expect(s.contatoScoreMin).toBeNull();
  });

  it("lê uf repetido, CSV antigo e normaliza", () => {
    expect(paramsToState(new URLSearchParams("uf=SP&uf=RJ")).estados).toEqual(["SP", "RJ"]);
    expect(paramsToState(new URLSearchParams("uf=SP,RJ")).estados).toEqual(["SP", "RJ"]);
    expect(paramsToState(new URLSearchParams("uf=sp")).estados).toEqual(["SP"]);
    expect(paramsToState(new URLSearchParams("uf=SP&uf=SP&uf=RJ")).estados).toEqual(["SP", "RJ"]);
    expect(paramsToState(new URLSearchParams("uf=sp&uf=SP")).estados).toEqual(["SP"]);
    expect(paramsToState(new URLSearchParams("")).estados).toEqual([]);
  });

  it("parseia valores válidos", () => {
    const p = new URLSearchParams(
      "d=D1&q=advocacia&cat=a,b&mun=Brasília&bai=Asa Sul&uf=df&site=sim&tel=nao" +
      "&email=sim&social=nao&sstat=ativo&smin=35&nmax=4.5&amax=10&sort=nota&dir=asc" +
      "&page=3&sel=0x1:0x2&view=1&bbox=-47.9,-15.8,-47.8,-15.7",
    );
    const s = paramsToState(p);
    expect(s.datasetId).toBe("D1");
    expect(s.categorias).toEqual(["a", "b"]);
    expect(s.municipios).toEqual(["Brasília"]);
    expect(s.bairros).toEqual(["Asa Sul"]);
    expect(s.estados).toEqual(["DF"]);
    expect(s.hasSite).toBe("sim");
    expect(s.hasTelefone).toBe("nao");
    expect(s.hasEmail).toBe("sim");
    expect(s.hasSocial).toBe("nao");
    expect(s.siteStatus).toBe("ativo");
    expect(s.contatoScoreMin).toBe(35);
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

describe("sort de contato", () => {
  it("preserva sort=contato_score", () => {
    const s = paramsToState(new URLSearchParams("sort=contato_score&dir=asc"));
    expect(s.sortCampo).toBe("contato_score");
    expect(stateToParams(s).get("sort")).toBe("contato_score");
  });
});

describe("roundtrip", () => {
  it("state → params → state idempotente", () => {
    const origem = st({
      datasetId: "D1",
      q: "cafeteria",
      categorias: ["Cafeteria"],
      municipios: ["Campinas"],
      estados: ["SP", "RJ"],
      hasWhatsapp: "sim",
      hasEmail: "nao",
      hasSocial: "sim",
      siteStatus: "erro",
      contatoScoreMin: 0,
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
    expect(volta.estados).toEqual(["SP", "RJ"]);
    expect(stateToParams(volta).toString()).toBe(params.toString());
  });
});
