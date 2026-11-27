import { describe, expect, it } from "vitest";
import type { Estado } from "@/api/types";
import { aplicarRegiao, alternarUf, regioesDe, rotuloUfs } from "./ufs";

const estado = (
  sigla: string,
  regiao: { sigla: string; nome: string } | null = null,
): Estado => ({ sigla, nome: sigla, regiao, municipios: 0 });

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

describe("regioesDe", () => {
  it("agrupa por região na ordem N, NE, SE, S, CO e mantém a ordem das UFs", () => {
    const regioes = regioesDe([
      estado("SP", { sigla: "SE", nome: "Sudeste" }),
      estado("AC", { sigla: "N", nome: "Norte" }),
      estado("BA", { sigla: "NE", nome: "Nordeste" }),
      estado("RJ", { sigla: "SE", nome: "Sudeste" }),
      estado("RS", { sigla: "S", nome: "Sul" }),
      estado("GO", { sigla: "CO", nome: "Centro-Oeste" }),
      estado("AM", { sigla: "N", nome: "Norte" }),
    ]);
    expect(regioes.map((r) => r.sigla)).toEqual(["N", "NE", "SE", "S", "CO"]);
    expect(regioes[0]).toEqual({ sigla: "N", nome: "Norte", ufs: ["AC", "AM"] });
    expect(regioes[2]).toEqual({ sigla: "SE", nome: "Sudeste", ufs: ["SP", "RJ"] });
  });

  it("ignora UFs sem região e lista vazia", () => {
    expect(regioesDe([estado("XX"), estado("SP", { sigla: "SE", nome: "Sudeste" })])).toEqual([
      { sigla: "SE", nome: "Sudeste", ufs: ["SP"] },
    ]);
    expect(regioesDe([])).toEqual([]);
  });
});

describe("aplicarRegiao", () => {
  it("v1 pega apenas a primeira UF da região", () => {
    expect(aplicarRegiao(["RJ"], ["SP", "RJ", "MG"], false)).toEqual(["SP"]);
  });

  it("multi adiciona as UFs que faltam preservando a ordem atual", () => {
    expect(aplicarRegiao(["RJ"], ["SP", "RJ", "MG"], true)).toEqual(["RJ", "SP", "MG"]);
    expect(aplicarRegiao([], ["SP", "RJ"], true)).toEqual(["SP", "RJ"]);
  });

  it("clicar de novo remove todas as UFs da região", () => {
    expect(aplicarRegiao(["SP", "RJ", "MG"], ["SP", "RJ"], true)).toEqual(["MG"]);
  });

  it("não muta o array recebido", () => {
    const atual = ["RJ"];
    aplicarRegiao(atual, ["SP", "RJ"], true);
    aplicarRegiao(atual, ["SP", "RJ"], false);
    expect(atual).toEqual(["RJ"]);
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
