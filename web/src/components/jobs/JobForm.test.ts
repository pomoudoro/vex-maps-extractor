import { describe, expect, it } from "vitest";
import type { Job } from "@/api/types";
import { camposDoJob, corpoDoJob } from "./JobForm";

const JOB: Job = {
  id: "abc",
  engine: "v2",
  uf: "SP",
  ufs: ["SP"],
  termo: "pet shop",
  status: "concluida",
  createdAt: null,
  startedAt: null,
  finishedAt: null,
  exitCode: 0,
  error: null,
  logFile: null,
  outDir: null,
  placeCount: 10,
  params: {},
  cidade: null,
  scrolls: null,
  detalhes: null,
  semDetalhes: false,
  cidades: "Campinas, Santos",
  limite: null,
  workers: null,
  concurrency: null,
  rate: 1.5,
  maxMinutos: null,
  extras: null,
  refazer: true,
  completarTiling: true,
  fase: "varredura",
  origemId: null,
  proximoJobId: null,
  enriquecer: false,
  avancado: { tiling_min: 150, manter_chrome: true },
  alertaMinimo: 3,
};

describe("corpoDoJob", () => {
  it("sem opções avançadas não envia nada além do essencial", () => {
    const corpo = corpoDoJob({ ...camposDoJob({ ...JOB, avancado: {}, rate: null, completarTiling: false, cidades: null }, null) });
    expect(corpo.avancado).toBeUndefined();
    expect(corpo.baseline).toBeUndefined();
    expect(corpo.rate).toBeUndefined();
    expect(corpo.cidades).toBeUndefined();
    expect(corpo).toMatchObject({ engine: "v2", uf: "SP", termo: "pet shop", enriquecer: false, completar_tiling: false });
  });

  it("repetir: preenche, não refaz e leva a coleta anterior para o alerta", () => {
    const campos = camposDoJob(JOB, "abc");
    expect(campos.refazer).toBe(false);
    const corpo = corpoDoJob(campos);
    expect(corpo.cidades).toBe("Campinas, Santos");
    expect(corpo.rate).toBe(1.5);
    expect(corpo.completar_tiling).toBe(true);
    expect(corpo.avancado).toEqual({ tiling_min: 150, manter_chrome: true });
    expect(corpo.baseline).toBe("abc");
    expect(corpo.alerta_minimo).toBe(3);
  });

  it("vários termos desligam o completar cidades grandes", () => {
    const corpo = corpoDoJob({ ...camposDoJob(JOB, null), termo: "pet shop, veterinária" });
    expect(corpo.termo).toBe("pet shop, veterinária");
    expect(corpo.completar_tiling).toBe(false);
  });

  it("busca detalhada (v1) envia só os campos dela", () => {
    const corpo = corpoDoJob({ ...camposDoJob(JOB, "abc"), engine: "v1", cidade: "Campinas" });
    expect(corpo.cidade).toBe("Campinas");
    expect(corpo.cidades).toBeUndefined();
    expect(corpo.baseline).toBeUndefined();
    expect(corpo.completar_tiling).toBeUndefined();
  });

  it("aceita vírgula decimal nos números", () => {
    const campos = camposDoJob(JOB, null);
    const corpo = corpoDoJob({ ...campos, rate: "1,5", avancado: { ...campos.avancado, tile_km: "2,5" } });
    expect(corpo.rate).toBe(1.5);
    expect(corpo.avancado?.tile_km).toBe(2.5);
  });
});
