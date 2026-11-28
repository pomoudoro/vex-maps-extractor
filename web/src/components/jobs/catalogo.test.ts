import { describe, expect, it } from "vitest";
import { buscarNoCatalogo, listarTermos, normalizar, rotuloCategoria, totalTermos } from "./catalogo";

const CATALOGO = {
  estabelecimentos: {
    servicos_pessoais: ["Lavadores de tapetes", "Pet sitters", "Limpeza de carpetes"],
    comercio_varejista: ["Pet shops", "Espetarias"],
    animais_e_pets: ["Pet shops", "Clínicas veterinárias", "Pet sitters", "Banho e tosa"],
  },
  profissionais: {
    servicos_tecnicos_e_cientificos: ["Inspetores de qualidade"],
    saude: ["Médicos", "Clínicos gerais"],
  },
};

describe("rotuloCategoria", () => {
  it("troca underscores, recoloca acentos e capitaliza", () => {
    expect(rotuloCategoria("servicos_tecnicos_e_cientificos")).toBe("Serviços técnicos e científicos");
    expect(rotuloCategoria("animais_e_pets")).toBe("Animais e pets");
    expect(rotuloCategoria("servicos_profissionais_e_b2b")).toBe("Serviços profissionais e B2B");
    expect(rotuloCategoria("saude")).toBe("Saúde");
  });
});

describe("buscarNoCatalogo", () => {
  it("casa o início das palavras e não pedaços no meio", () => {
    const termos = buscarNoCatalogo(CATALOGO, "pet").map((i) => i.termo);
    expect(termos).toContain("Pet shops");
    expect(termos).toContain("Pet sitters");
    expect(termos).not.toContain("Lavadores de tapetes");
    expect(termos).not.toContain("Espetarias");
    expect(termos).not.toContain("Inspetores de qualidade");
    expect(termos).not.toContain("Limpeza de carpetes");
  });

  it("remove termos repetidos entre grupos", () => {
    const termos = buscarNoCatalogo(CATALOGO, "pet").map((i) => i.termo);
    expect(termos.filter((t) => t === "Pet shops")).toHaveLength(1);
    expect(termos.filter((t) => t === "Pet sitters")).toHaveLength(1);
  });

  it("acha pela categoria e ordena o termo antes do grupo", () => {
    const termos = buscarNoCatalogo(CATALOGO, "pet").map((i) => i.termo);
    // "Banho e tosa" só bate pela categoria "Animais e pets": vem depois dos termos
    expect(termos.indexOf("Banho e tosa")).toBeGreaterThan(termos.indexOf("Pet sitters"));
  });

  it("ignora acentos e maiúsculas", () => {
    expect(buscarNoCatalogo(CATALOGO, "CLINICAS").map((i) => i.termo)).toEqual([
      "Clínicas veterinárias",
      "Clínicos gerais",
    ].filter((t) => normalizar(t).startsWith("clinicas")));
    expect(buscarNoCatalogo(CATALOGO, "medicos").map((i) => i.termo)).toEqual(["Médicos"]);
  });

  it("várias palavras precisam todas bater", () => {
    expect(buscarNoCatalogo(CATALOGO, "clin vet").map((i) => i.termo)).toEqual(["Clínicas veterinárias"]);
  });

  it("busca vazia → nada", () => {
    expect(buscarNoCatalogo(CATALOGO, "  ")).toEqual([]);
  });
});

describe("listarTermos/totalTermos", () => {
  it("conta termos distintos", () => {
    expect(listarTermos(CATALOGO).length).toBe(totalTermos(CATALOGO));
    expect(totalTermos(CATALOGO)).toBe(10);
    expect(totalTermos(undefined)).toBe(0);
  });
});
