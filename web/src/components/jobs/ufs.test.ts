import { describe, expect, it } from "vitest";
import { alternarUf, rotuloUfs } from "./ufs";

describe("alternarUf", () => {
  it("v1 (sem múltiplo) sempre substitui a seleção", () => {
    expect(alternarUf([], "SP", false)).toEqual(["SP"]);
    expect(alternarUf(["RJ"], "SP", false)).toEqual(["SP"]);
    expect(alternarUf(["SP"], "SP", false)).toEqual(["SP"]);
  });

  it("multi adiciona no fim e mantém a ordem de seleção", () => {
    const um = alternarUf([], "SP", true);
    const dois = alternarUf(um, "RJ", true);
    const tres = alternarUf(dois, "MG", true);
    expect(um).toEqual(["SP"]);
    expect(dois).toEqual(["SP", "RJ"]);
    expect(tres).toEqual(["SP", "RJ", "MG"]);
  });

  it("multi remove a UF já presente sem reordenar as demais", () => {
    expect(alternarUf(["SP", "RJ", "MG"], "RJ", true)).toEqual(["SP", "MG"]);
    expect(alternarUf(["SP"], "SP", true)).toEqual([]);
  });

  it("não muta o array recebido", () => {
    const atual = ["SP", "RJ"];
    alternarUf(atual, "MG", true);
    alternarUf(atual, "SP", true);
    expect(atual).toEqual(["SP", "RJ"]);
  });
});

describe("rotuloUfs", () => {
  it("vazio → string vazia", () => {
    expect(rotuloUfs([])).toBe("");
  });

  it("uma UF → sigla", () => {
    expect(rotuloUfs(["SP"])).toBe("SP");
  });

  it("duas UFs → unidas por ' + '", () => {
    expect(rotuloUfs(["SP", "RJ"])).toBe("SP + RJ");
  });

  it("todas as 27 → BR (27 UFs)", () => {
    const todas = Array.from({ length: 27 }, (_, i) => `UF${i + 1}`);
    expect(rotuloUfs(todas)).toBe("BR (27 UFs)");
  });

  it("respeita total customizado", () => {
    expect(rotuloUfs(["SP", "RJ"], 2)).toBe("BR (2 UFs)");
  });
});
