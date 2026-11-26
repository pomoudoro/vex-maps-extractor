import { afterEach, expect, it, vi } from "vitest";
import { api, ApiErrorServer, EnrichJobAtivoError, exportUrl } from "./client";

afterEach(() => vi.unstubAllGlobals());

it("monta a query de places com filtros de contato", async () => {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({}),
  });
  vi.stubGlobal("fetch", fetchMock);

  await api.places("sample-dataset", {
    has_email: "sim",
    has_social: "nao",
    site_status: "parado",
    contato_score_min: 60,
    ordenar: "contato_score",
    dir: "desc",
  });

  expect(fetchMock).toHaveBeenCalledWith(
    "/api/datasets/sample-dataset/places?has_email=sim&has_social=nao" +
      "&site_status=parado&contato_score_min=60&ordenar=contato_score&dir=desc",
    { signal: undefined, headers: { Accept: "application/json" } },
  );
});

it("requests the full set of municipality facets supported by the API", async () => {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({}),
  });
  vi.stubGlobal("fetch", fetchMock);

  await api.facets("sample-dataset");

  expect(fetchMock).toHaveBeenCalledWith(
    "/api/datasets/sample-dataset/facets?top_n=1000",
    { signal: undefined, headers: { Accept: "application/json" } },
  );
});

it("monta a URL de export CSV com os filtros da visão, sem paginação", () => {
  const url = exportUrl(
    "sample-dataset",
    {
      q: "padaria",
      has_email: "sim",
      site_status: "ativo",
      contato_score_min: 70,
      ordenar: "contato_score",
      dir: "desc",
      page: 3,
      page_size: 50,
    },
    "csv",
  );

  expect(url).toBe(
    "/api/datasets/sample-dataset/export?q=padaria&has_email=sim&site_status=ativo" +
      "&contato_score_min=70&ordenar=contato_score&dir=desc&formato=csv",
  );
});

it("exporta jsonl/geojson com listas e id codificado", () => {
  expect(exportUrl("SP/são paulo", {}, "jsonl")).toBe(
    "/api/datasets/SP%2Fs%C3%A3o%20paulo/export?formato=jsonl",
  );
  expect(exportUrl("d1", { categoria: ["padaria", "mercado"] }, "geojson")).toBe(
    "/api/datasets/d1/export?categoria=padaria&categoria=mercado&formato=geojson",
  );
});

it("exporta Excel e restringe colunas de CSV/XLSX", () => {
  expect(exportUrl("d1", {}, "xlsx")).toBe(
    "/api/datasets/d1/export?formato=xlsx",
  );
  expect(exportUrl("d1", {}, "csv", ["nome", "telefone"])).toBe(
    "/api/datasets/d1/export?formato=csv&colunas=nome%2Ctelefone",
  );
  expect(
    exportUrl("d1", { categoria: ["padaria", "mercado"] }, "xlsx", ["nome", "uf"]),
  ).toBe(
    "/api/datasets/d1/export?categoria=padaria&categoria=mercado&formato=xlsx" +
      "&colunas=nome%2Cuf",
  );
  // Lista vazia = sem filtro de colunas (mantém o export padrão).
  expect(exportUrl("d1", {}, "csv", [])).toBe("/api/datasets/d1/export?formato=csv");
});

it("inicia o enriquecimento com POST no dataset e corpo do formulário", async () => {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ jobId: "job-1", status: "executando" }),
  });
  vi.stubGlobal("fetch", fetchMock);

  await api.iniciarEnriquecimento("sample-dataset", {
    escopo: "sem_email",
    workers: 4,
    maxSites: 100,
  });

  expect(fetchMock).toHaveBeenCalledWith(
    "/api/datasets/sample-dataset/enriquecer",
    {
      signal: undefined,
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify({ escopo: "sem_email", workers: 4, maxSites: 100 }),
    },
  );
});

it("preserva o jobId no erro 409 de enriquecimento já ativo", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: false,
      status: 409,
      json: async () => ({
        detail: {
          code: "job_ativo",
          msg: "já existe enriquecimento em execução",
          jobId: "job-ativo",
        },
      }),
    }),
  );

  const erro = await api
    .iniciarEnriquecimento("sample-dataset", { escopo: "todos" })
    .catch((e: unknown) => e);

  expect(erro).toBeInstanceOf(EnrichJobAtivoError);
  expect(erro).toMatchObject({
    code: "job_ativo",
    jobId: "job-ativo",
    message: "já existe enriquecimento em execução",
  });
});

it("consulta status, log e cancelamento nas rotas de enriquecimento", async () => {
  const fetchMock = vi
    .fn()
    .mockResolvedValueOnce({ ok: true, json: async () => ({ id: "job-1" }) })
    .mockResolvedValueOnce({ ok: true, text: async () => "" })
    .mockResolvedValueOnce({ ok: true, json: async () => ({ ok: true }) });
  vi.stubGlobal("fetch", fetchMock);

  await api.statusEnriquecimento("job-1");
  await api.logEnriquecimento("job-1");
  await api.cancelarEnriquecimento("job-1");

  expect(fetchMock).toHaveBeenNthCalledWith(
    1,
    "/api/enriquecer/jobs/job-1",
    { signal: undefined, headers: { Accept: "application/json" } },
  );
  expect(fetchMock).toHaveBeenNthCalledWith(
    2,
    "/api/enriquecer/jobs/job-1/log?offset=0&limit=5000",
    { signal: undefined, headers: { Accept: "text/plain" } },
  );
  expect(fetchMock).toHaveBeenNthCalledWith(
    3,
    "/api/enriquecer/jobs/job-1/cancelar",
    {
      signal: undefined,
      method: "POST",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: "{}",
    },
  );
});

it("devolve o log de enriquecimento como texto puro", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: true,
      text: async () => "[1/3] https://exemplo.com\n",
    }),
  );

  await expect(api.logEnriquecimento("job-1")).resolves.toBe(
    "[1/3] https://exemplo.com\n",
  );
});

it("codifica os dois ids na URL do diff", async () => {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ resumo: {} }),
  });
  vi.stubGlobal("fetch", fetchMock);

  await api.compararDatasets("a+b", "c d");

  expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/diff?antes=a%2Bb&depois=c%20d");
});

it("codifica ids reais com + e espaço (dataset multi-termo)", async () => {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({ resumo: {} }),
  });
  vi.stubGlobal("fetch", fetchMock);

  await api.compararDatasets("batch-SP-pizzaria+hamburgueria-v2", "outro id");

  expect(fetchMock.mock.calls[0]?.[0]).toBe(
    "/api/diff?antes=batch-SP-pizzaria%2Bhamburgueria-v2&depois=outro%20id",
  );
});

it("propaga o ApiErrorServer do diff", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: false,
      status: 404,
      json: async () => ({
        detail: { code: "dataset_not_found", msg: "dataset não encontrado" },
      }),
    }),
  );

  const erro = await api.compararDatasets("a", "b").catch((e: unknown) => e);

  expect(erro).toBeInstanceOf(ApiErrorServer);
  expect(erro).toMatchObject({
    code: "dataset_not_found",
    message: "dataset não encontrado",
  });
});

it("cria o dataset mesclado com POST /api/merge e o corpo do formulário", async () => {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    json: async () => ({
      id: "sample-combinado",
      total: 10,
      unicos: 8,
      duplicados: 2,
      fontes: ["a", "b"],
    }),
  });
  vi.stubGlobal("fetch", fetchMock);

  await api.mesclarDatasets({
    datasets: ["a", "b"],
    saida: "sample-combinado",
    preferir: "ultima",
  });

  expect(fetchMock).toHaveBeenCalledWith("/api/merge", {
    signal: undefined,
    method: "POST",
    headers: { Accept: "application/json", "Content-Type": "application/json" },
    body: JSON.stringify({
      datasets: ["a", "b"],
      saida: "sample-combinado",
      preferir: "ultima",
    }),
  });
});

it("propaga o ApiErrorServer quando o destino do merge já existe", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue({
      ok: false,
      status: 409,
      json: async () => ({
        detail: { code: "merge_exists", msg: "destino já existe: sample-combinado" },
      }),
    }),
  );

  const erro = await api
    .mesclarDatasets({ datasets: ["a", "b"], saida: "sample-combinado" })
    .catch((e: unknown) => e);

  expect(erro).toBeInstanceOf(ApiErrorServer);
  expect(erro).toMatchObject({
    code: "merge_exists",
    message: "destino já existe: sample-combinado",
  });
});
