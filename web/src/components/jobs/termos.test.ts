import { describe, expect, it } from "vitest";
import { dividirTermos, rotuloTermos, validarTermos } from "./termos";

describe("dividirTermos", () => {
  it("divide por vírgula e apara espaços", () => {
    expect(dividirTermos("pizzaria, hamburgueria")).toEqual(["pizzaria", "hamburgueria"]);
    expect(dividirTermos("  pizzaria ,hamburgueria  ")).toEqual(["pizzaria", "hamburgueria"]);
  });

  it("descarta vazios e deduplica sem diferenciar maiúsculas", () => {
    expect(dividirTermos(" , pizzaria , , Pizzaria, hamburgueria ")).toEqual([
      "pizzaria",
      "hamburgueria",
    ]);
  });

  it("string vazia ou só separadores → lista vazia", () => {
    expect(dividirTermos("")).toEqual([]);
    expect(dividirTermos(" , , ")).toEqual([]);
  });

  it("mantém a primeira grafia do termo repetido", () => {
    expect(dividirTermos("Hamburgueria, hamburgueria, PIZZARIA, pizzaria")).toEqual([
      "Hamburgueria",
      "PIZZARIA",
    ]);
  });
});

describe("validarTermos", () => {
  it("vazio → erro", () => {
    expect(validarTermos("")).not.toBeNull();
    expect(validarTermos(" , , ")).not.toBeNull();
  });

  it("um termo é válido", () => {
    expect(validarTermos("pizzaria")).toBeNull();
  });

  it("exatamente 8 termos é válido", () => {
    const oito = Array.from({ length: 8 }, (_, i) => `termo${i}`).join(",");
    expect(validarTermos(oito)).toBeNull();
  });

  it("9 termos → erro", () => {
    const nove = Array.from({ length: 9 }, (_, i) => `termo${i}`).join(",");
    expect(validarTermos(nove)).toContain("no máximo 8");
  });

  it("termo com 100 chars é válido e com 101 → erro", () => {
    expect(validarTermos("x".repeat(100))).toBeNull();
    expect(validarTermos("x".repeat(101))).toContain("100 caracteres");
  });

  it("limite de 1 termo (v1): um termo é válido e dois → erro", () => {
    expect(validarTermos("pizzaria", 1)).toBeNull();
    expect(validarTermos("a,b", 1)).toContain("único termo");
  });
});

describe("rotuloTermos", () => {
  it("vazio → string vazia", () => {
    expect(rotuloTermos("")).toBe("");
  });

  it("um termo → o próprio termo", () => {
    expect(rotuloTermos("pizzaria")).toBe("pizzaria");
  });

  it("vários termos → contagem", () => {
    expect(rotuloTermos("pizzaria, hamburgueria, farmácia")).toBe("3 termos");
  });
});
