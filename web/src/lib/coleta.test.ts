import { describe, expect, it } from "vitest";
import { detalheColeta, rotuloColeta, termoDaColeta } from "./coleta";

describe("rotuloColeta", () => {
  it("termo, UF, cidades e data", () => {
    expect(
      rotuloColeta({ termo: "Pizzarias", termos: [], uf: "SP", cidades: 645, geradoEm: "2026-11-01T15:37:00-03:00" }),
    ).toBe("Pizzarias · SP · 645 cidades · 01/11/2026");
  });

  it("uma cidade no singular e sem data", () => {
    expect(rotuloColeta({ termo: "pizzaria", termos: [], uf: "SP", cidades: 1, geradoEm: null })).toBe(
      "pizzaria · SP · 1 cidade",
    );
  });

  it("vários termos e campos ausentes", () => {
    expect(rotuloColeta({ termo: null, termos: ["pizzaria", "hamburgueria"], uf: null, cidades: null, geradoEm: "x" })).toBe(
      "pizzaria, hamburgueria",
    );
  });
});

describe("termoDaColeta / detalheColeta", () => {
  it("sem termo", () => {
    expect(termoDaColeta({ termo: null, termos: [] })).toBe("(sem termo)");
  });

  it("detalhe com total e id", () => {
    expect(detalheColeta({ id: "a1b2c3d4e5f6", total: 12345 })).toBe("12.345 lugares · id a1b2c3d4e5f6");
  });
});
