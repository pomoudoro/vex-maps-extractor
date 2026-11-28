import { describe, expect, it } from "vitest";
import type { Job, JobStatus } from "@/api/types";
import { coletaDoJob, ehStatusTerminal, escopoDoJob, idColetaExistente, podeContinuar, rotuloFase } from "./jobStatus";

const TODOS: JobStatus[] = [
  "aguardando",
  "preparando",
  "executando",
  "finalizando",
  "concluida",
  "falhou",
  "cancelada",
  "interrompida",
  "desconhecido",
];

function job(status: JobStatus, engine: Job["engine"] = "v2"): Pick<Job, "engine" | "status"> {
  return { engine, status };
}

describe("ehStatusTerminal", () => {
  it("verdadeiro para concluida/falhou/cancelada/interrompida/desconhecido", () => {
    for (const status of ["concluida", "falhou", "cancelada", "interrompida", "desconhecido"] as const) {
      expect(ehStatusTerminal(status)).toBe(true);
    }
  });

  it("falso para status em andamento", () => {
    for (const status of ["aguardando", "preparando", "executando", "finalizando"] as const) {
      expect(ehStatusTerminal(status)).toBe(false);
    }
  });

  it("cobre todos os status do contrato", () => {
    const terminais = TODOS.filter(ehStatusTerminal);
    expect(terminais).toEqual(["concluida", "falhou", "cancelada", "interrompida", "desconhecido"]);
  });
});

describe("podeContinuar", () => {
  it("v1 nunca continua", () => {
    for (const status of ["falhou", "cancelada", "interrompida", "desconhecido"] as const) {
      expect(podeContinuar(job(status, "v1"))).toBe(false);
    }
  });

  it("v2 com falhou/cancelada/interrompida/desconhecido continua", () => {
    for (const status of ["falhou", "cancelada", "interrompida", "desconhecido"] as const) {
      expect(podeContinuar(job(status))).toBe(true);
    }
  });

  it("v2 concluida/aguardando/executando não continua", () => {
    for (const status of ["concluida", "aguardando", "executando"] as const) {
      expect(podeContinuar(job(status))).toBe(false);
    }
  });

  it("v2 preparando/finalizando não continua", () => {
    for (const status of ["preparando", "finalizando"] as const) {
      expect(podeContinuar(job(status))).toBe(false);
    }
  });
});

describe("rotuloFase", () => {
  it("traduz as fases", () => {
    expect(rotuloFase("varredura")).toBe("Busca principal");
    expect(rotuloFase("tiling")).toBe("Completando cidades grandes");
  });
});

describe("coletaDoJob", () => {
  it("sobe pela cadeia de origem até o primeiro job", () => {
    const a = { id: "a", origemId: null };
    const b = { id: "b", origemId: "a" };
    const c = { id: "c", origemId: "b" };
    const mapa = new Map([a, b, c].map((j) => [j.id, j]));
    expect(coletaDoJob(c, mapa)).toBe("a");
    expect(coletaDoJob(a, mapa)).toBe("a");
  });

  it("origem fora da lista: usa o id da origem", () => {
    expect(coletaDoJob({ id: "x", origemId: "sumiu" }, new Map())).toBe("sumiu");
  });
});

describe("escopoDoJob", () => {
  const base = { engine: "v2" as const, cidade: null, cidades: null, ufs: ["SP"], uf: "SP" };
  it("estado, estados, Brasil e cidades", () => {
    expect(escopoDoJob(base)).toBe("Estado inteiro");
    expect(escopoDoJob({ ...base, ufs: ["PR", "SC", "RS"] })).toBe("3 estados inteiros");
    expect(escopoDoJob({ ...base, ufs: Array.from({ length: 27 }, (_, i) => `U${i}`) })).toBe("Brasil inteiro");
    expect(escopoDoJob({ ...base, cidades: "Campinas" })).toBe("Campinas");
    expect(escopoDoJob({ ...base, cidades: "Campinas, Santos" })).toBe("2 cidades");
    expect(escopoDoJob({ ...base, engine: "v1", cidade: "Campinas" })).toBe("Campinas (busca detalhada)");
  });
});

describe("idColetaExistente", () => {
  const porId = new Map([["a", { id: "a", origemId: null }]]);
  it("busca completa: raiz da cadeia", () => {
    expect(idColetaExistente({ id: "a", origemId: null, outDir: null }, porId, new Set(["a"]))).toBe("a");
  });
  it("busca detalhada: nome da pasta de saída", () => {
    const job = { id: "j1", origemId: null, outDir: "C:/x/out/_runs/j1/SP-campinas-20261031" };
    expect(idColetaExistente(job, porId, new Set(["SP-campinas-20261031"]))).toBe("SP-campinas-20261031");
  });
  it("busca detalhada com caminho do Windows (barras invertidas)", () => {
    const job = { id: "j1", origemId: null, outDir: "C:\\x\\out\\_runs\\j1\\SP-campinas-20261031" };
    expect(idColetaExistente(job, porId, new Set(["SP-campinas-20261031"]))).toBe("SP-campinas-20261031");
  });
  it("nenhuma coleta encontrada", () => {
    expect(idColetaExistente({ id: "z", origemId: null, outDir: "/out/_runs/z/cidade" }, porId, new Set())).toBeNull();
  });
});
