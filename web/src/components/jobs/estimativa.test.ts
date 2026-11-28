import { describe, expect, it } from "vitest";
import {
  estimarSegundos,
  formatarEstimativa,
  RATE_BASE,
  SEGUNDOS_POR_MUNICIPIO,
  SEGUNDOS_PREPARO,
  estimarComPreparo,
} from "./estimativa";

describe("estimarSegundos", () => {
  it("multiplica municípios, segundos por município e termos no rate base", () => {
    expect(SEGUNDOS_POR_MUNICIPIO).toBe(1.6);
    expect(RATE_BASE).toBe(2.5);
    expect(estimarSegundos(100, 1, 2.5)).toBeCloseTo(160);
  });

  it("rate maior reduz o tempo proporcionalmente", () => {
    expect(estimarSegundos(100, 2, 5)).toBeCloseTo(160);
    expect(estimarSegundos(100, 1, 1.25)).toBeCloseTo(320);
  });

  it("rate inválido ou <= 0 usa RATE_BASE", () => {
    expect(estimarSegundos(10, 1, 0)).toBeCloseTo(16);
    expect(estimarSegundos(10, 1, Number.NaN)).toBeCloseTo(16);
  });

  it("sem municípios ou sem termos → 0", () => {
    expect(estimarSegundos(0, 1, 2.5)).toBe(0);
    expect(estimarSegundos(100, 0, 2.5)).toBe(0);
  });
});

describe("formatarEstimativa", () => {
  it("zero ou inválido → —", () => {
    expect(formatarEstimativa(0)).toBe("—");
    expect(formatarEstimativa(Number.NaN)).toBe("—");
  });

  it("menos de um minuto → segundos", () => {
    expect(formatarEstimativa(30)).toBe("~30 s");
  });

  it("menos de uma hora → minutos arredondados", () => {
    expect(formatarEstimativa(160)).toBe("~3 min");
  });

  it("uma hora cheia e com minutos", () => {
    expect(formatarEstimativa(3600)).toBe("~1 h");
    expect(formatarEstimativa(5400)).toBe("~1 h 30 min");
  });
});

describe("estimarComPreparo", () => {
  it("soma o preparo de cada termo à varredura", () => {
    expect(estimarComPreparo(1, 1, 2.5)).toBeCloseTo(1.6 + SEGUNDOS_PREPARO);
    expect(estimarComPreparo(100, 2, 2.5)).toBeCloseTo(320 + 2 * SEGUNDOS_PREPARO);
  });

  it("sem municípios → 0", () => {
    expect(estimarComPreparo(0, 1, 2.5)).toBe(0);
  });
});
