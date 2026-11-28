import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, EnrichJobAtivoError, type FiltrosQuery } from "@/api/client";
import type { EnrichJob, EnriquecerInicio, EnriquecerRequest } from "@/api/types";
import { qk } from "@/hooks/queries";
import { toast } from "@/components/ui/toast";
import { fmtInt } from "@/lib/format";

/** Chaves de cache do enriquecimento (status e log de um job). */
export const enrichQk = {
  job: (id: string) => ["enrichJob", id] as const,
  log: (id: string) => ["enrichLog", id] as const,
};

export interface UseEnrichJob {
  job: EnrichJob | null;
  iniciar: (datasetId: string, body: EnriquecerRequest, filtros?: FiltrosQuery) => Promise<EnriquecerInicio | null>;
  cancelar: () => Promise<void>;
  carregando: boolean;
  erro: string | null;
  limparErro: () => void;
}

/**
 * Ciclo de vida de um job de enriquecimento: dispara, acompanha o status a
 * cada 1,5 s enquanto executa e, ao concluir, invalida as queries do dataset
 * e avisa o resumo por toast. 409 de job já ativo passa a acompanhar o job
 * existente (`jobId` devolvido pelo servidor).
 */
export function useEnrichJob(): UseEnrichJob {
  const queryClient = useQueryClient();
  const [jobId, setJobId] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const notificado = useRef<string | null>(null);

  const status = useQuery({
    queryKey: enrichQk.job(jobId ?? ""),
    queryFn: ({ signal }) => api.statusEnriquecimento(jobId as string, signal),
    enabled: !!jobId,
    refetchInterval: (query) => {
      if (query.state.status === "error") return false;
      const job = query.state.data;
      if (!job) return 1500;
      return job.status === "executando" ? 1500 : false;
    },
  });

  const job = status.data ?? null;
  const refetchStatus = status.refetch;

  useEffect(() => {
    if (!job || job.status !== "concluido" || notificado.current === job.id) return;
    notificado.current = job.id;
    const ds = job.datasetId;
    void queryClient.invalidateQueries({ queryKey: qk.datasets() });
    void queryClient.invalidateQueries({ queryKey: qk.dataset(ds) });
    void queryClient.invalidateQueries({ queryKey: ["places", ds] });
    void queryClient.invalidateQueries({ queryKey: ["place", ds] });
    void queryClient.invalidateQueries({ queryKey: qk.facets(ds) });
    void queryClient.invalidateQueries({ queryKey: ["marks", ds] });
    const emails = job.resumo?.com_email ?? 0;
    const redes = job.resumo?.com_rede ?? 0;
    toast(
      `${fmtInt(emails)} ${emails === 1 ? "e-mail" : "e-mails"} e ` +
        `${fmtInt(redes)} ${redes === 1 ? "rede" : "redes"} adicionados`,
    );
  }, [job, queryClient]);

  const iniciar = useCallback(
    async (datasetId: string, body: EnriquecerRequest, filtros?: FiltrosQuery): Promise<EnriquecerInicio | null> => {
      setErro(null);
      setEnviando(true);
      try {
        const resp = await api.iniciarEnriquecimento(datasetId, body, undefined, filtros);
        notificado.current = null;
        setJobId(resp.jobId);
        return resp;
      } catch (e) {
        if (e instanceof EnrichJobAtivoError) {
          notificado.current = null;
          setJobId(e.jobId);
          setErro(
            "Já existe uma busca de e-mails em andamento para esta coleta. " +
              "Acompanhe o progresso na faixa do topo.",
          );
          return null;
        }
        setErro(e instanceof Error ? e.message : "Não foi possível iniciar o enriquecimento.");
        return null;
      } finally {
        setEnviando(false);
      }
    },
    [],
  );

  const cancelar = useCallback(async () => {
    if (!jobId) return;
    setErro(null);
    try {
      await api.cancelarEnriquecimento(jobId);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível cancelar o enriquecimento.");
    } finally {
      await refetchStatus();
    }
  }, [jobId, refetchStatus]);

  const limparErro = useCallback(() => setErro(null), []);

  return { job, iniciar, cancelar, carregando: enviando || status.isLoading, erro, limparErro };
}
