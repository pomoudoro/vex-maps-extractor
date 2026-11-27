import { describe, expect, it } from "vitest";
import type { Job, JobStatus } from "@/api/types";
import { ehStatusTerminal, podeContinuar, rotuloFase } from "./jobStatus";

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
    expect(rotuloFase("varredura")).toBe("Varredura");
    expect(rotuloFase("tiling")).toBe("Tiling");
  });
});
