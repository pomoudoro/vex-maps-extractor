import { expect, it } from "vitest";
import { formatarValor, linhasVisiveis, rotuloLado } from "./diffFmt";

it("formata valores ausentes ou vazios como travessão", () => {
  expect(formatarValor(null)).toBe("—");
  expect(formatarValor(undefined)).toBe("—");
  expect(formatarValor("")).toBe("—");
  expect(formatarValor("   ")).toBe("—");
});

it("formata números em pt-BR", () => {
  expect(formatarValor(1234)).toBe("1.234");
  expect(formatarValor(0)).toBe("0");
  expect(formatarValor(4.5)).toBe("4,5");
  expect(formatarValor(Number.NaN)).toBe("—");
});

it("mantém texto, lista e booleano legíveis", () => {
  expect(formatarValor("padaria")).toBe("padaria");
  expect(formatarValor(["a@x.com", "b@x.com"])).toBe("a@x.com, b@x.com");
  expect(formatarValor([])).toBe("—");
  expect(formatarValor(true)).toBe("sim");
});

it("limita a 200 linhas por aba e avisa quantas ficaram de fora", () => {
  expect(linhasVisiveis(250)).toEqual({ visiveis: 200, nota: "mostrando 200 de 250" });
  expect(linhasVisiveis(10)).toEqual({ visiveis: 10, nota: null });
  expect(linhasVisiveis(200)).toEqual({ visiveis: 200, nota: null });
});

it("rotula o lado com id e total de lugares", () => {
  expect(rotuloLado({ id: "batch-SP-a-v2", total: 120 })).toBe("batch-SP-a-v2 · 120 lugares");
});
