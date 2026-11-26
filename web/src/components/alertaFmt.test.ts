import { expect, it } from "vitest";
import type { AlertasDataset } from "@/api/types";
import { rotuloAlerta, tituloAlerta } from "./alertaFmt";

function alerta(
  p: Partial<Omit<AlertasDataset, "resumo">> & { resumo?: Partial<AlertasDataset["resumo"]> } = {},
): AlertasDataset {
  const resumo = { novos: 0, removidos: 0, alterados: 0, iguais: 0, ...p.resumo };
  return {
    baseline: "batch-SP-a-v2",
    minimo: 1,
    total: resumo.novos + resumo.removidos,
    disparado: true,
    ...p,
    resumo,
  };
}

it("não rotula alerta ausente, não disparado ou sem mudanças", () => {
  expect(rotuloAlerta(null)).toBeNull();
  expect(rotuloAlerta(undefined)).toBeNull();
  expect(rotuloAlerta(alerta({ disparado: false }))).toBeNull();
  expect(rotuloAlerta(alerta())).toBeNull();
});

it("rotula apenas novos", () => {
  const a = alerta({ resumo: { novos: 3, alterados: 5, iguais: 40 } });
  expect(rotuloAlerta(a)).toBe("3 novos");
});

it("rotula novos e removidos no plural", () => {
  const a = alerta({ resumo: { novos: 3, removidos: 2, alterados: 1, iguais: 9 } });
  expect(rotuloAlerta(a)).toBe("3 novos · 2 removidos");
});

it("usa singular para um novo e um removido", () => {
  const a = alerta({
    baseline: "base-x",
    minimo: 2,
    resumo: { novos: 1, removidos: 1, iguais: 7 },
  });
  expect(rotuloAlerta(a)).toBe("1 novo · 1 removido");
  expect(tituloAlerta(a)).toBe("Comparado com base-x (mínimo 2)");
});
