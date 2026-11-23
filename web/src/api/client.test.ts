import { afterEach, expect, it, vi } from "vitest";
import { api } from "./client";

afterEach(() => vi.unstubAllGlobals());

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
