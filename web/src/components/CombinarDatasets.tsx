import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Combine, ExternalLink } from "lucide-react";
import { api } from "@/api/client";
import type { MergeResultado } from "@/api/types";
import { PainelErro } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { qk } from "@/hooks/queries";
import { fmtInt } from "@/lib/format";

type Preferir = "mais-completo" | "ultima";

const NOME_SAIDA = /^[A-Za-z0-9._-]{1,80}$/;

function nomeValido(nome: string): boolean {
  return NOME_SAIDA.test(nome) && nome !== "." && nome !== "..";
}

/**
 * Cria um dataset mesclado a partir das duas coletas escolhidas no diff.
 * `onCombinado` é o "Abrir": o pai decide como tornar o novo dataset atual.
 */
export function CombinarDatasets({
  antes,
  depois,
  onCombinado,
}: {
  antes: string;
  depois: string;
  onCombinado: (id: string) => void;
}) {
  const queryClient = useQueryClient();
  const [saida, setSaida] = useState("");
  const [preferir, setPreferir] = useState<Preferir>("mais-completo");
  const [resultado, setResultado] = useState<MergeResultado | null>(null);

  const idsValidos = Boolean(antes && depois && antes !== depois);
  const nomeOk = nomeValido(saida);
  const podeCombinar = idsValidos && nomeOk;

  const mutacao = useMutation({
    mutationFn: (dados: { datasets: string[]; saida: string; preferir: Preferir }) =>
      api.mesclarDatasets(dados),
  });

  const descritores = [
    saida !== "" && !nomeOk ? "combinar-saida-erro" : null,
    mutacao.isError ? "combinar-erro" : null,
  ].filter(Boolean);

  const enviar = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!podeCombinar || mutacao.isPending) return;
    setResultado(null);
    try {
      const r = await mutacao.mutateAsync({ datasets: [antes, depois], saida, preferir });
      // A barra do topo só deve mostrar o novo dataset quando a lista o conhecer.
      await queryClient.invalidateQueries({ queryKey: qk.datasets() });
      setResultado(r);
    } catch {
      /* o erro fica em mutacao.error e aparece no PainelErro */
    }
  };

  const alterarSaida = (valor: string) => {
    setSaida(valor);
    setResultado(null);
    if (mutacao.isError) mutacao.reset();
  };

  const alterarPreferir = (valor: Preferir) => {
    setPreferir(valor);
    setResultado(null);
    if (mutacao.isError) mutacao.reset();
  };

  return (
    <section
      aria-labelledby="combinar-titulo"
      className="rounded-lg border border-line bg-subtle/20 p-3"
    >
      <h2 id="combinar-titulo" className="text-[13px] font-semibold text-ink">
        Combinar coletas
      </h2>
      <p className="mt-0.5 text-[12px] text-ink-3">
        Junte “antes” e “depois” em um novo dataset, sem alterar os originais.
      </p>

      <form
        className="mt-3 flex flex-col gap-2 md:flex-row md:items-end"
        onSubmit={enviar}
        aria-describedby={descritores.length ? descritores.join(" ") : undefined}
      >
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <label
            htmlFor="combinar-saida"
            className="text-[11px] font-medium uppercase tracking-wide text-ink-3"
          >
            Nome da coleta nova
          </label>
          <Input
            id="combinar-saida"
            value={saida}
            onChange={(e) => alterarSaida(e.target.value)}
            placeholder="ex.: sp-pet-shops-combinado"
            autoComplete="off"
            spellCheck={false}
            disabled={mutacao.isPending}
            aria-invalid={saida !== "" && !nomeOk}
            aria-describedby={descritores.length ? descritores.join(" ") : undefined}
            className="font-mono"
          />
        </div>

        <div className="flex w-full flex-col gap-1 md:w-44">
          <label
            htmlFor="combinar-preferir"
            className="text-[11px] font-medium uppercase tracking-wide text-ink-3"
          >
            Se o mesmo lugar estiver nas duas, usar
          </label>
          <select
            id="combinar-preferir"
            value={preferir}
            onChange={(e) => alterarPreferir(e.target.value as Preferir)}
            disabled={mutacao.isPending}
            className="h-8 w-full rounded-md border border-line bg-surface px-2 text-[12.5px] text-ink outline-none focus:border-accent"
          >
            <option value="mais-completo">A versão mais completa</option>
            <option value="ultima">A da coleta mais nova</option>
          </select>
        </div>

        <Button
          type="submit"
          size="md"
          disabled={!podeCombinar || mutacao.isPending}
          aria-busy={mutacao.isPending}
          title={
            !idsValidos
              ? "Selecione duas coletas diferentes"
              : !nomeOk
                ? "Informe um nome de saída válido"
                : undefined
          }
        >
          <Combine /> {mutacao.isPending ? "Combinando…" : "Combinar"}
        </Button>
      </form>

      {saida !== "" && !nomeOk && (
        <p id="combinar-saida-erro" className="mt-2 text-[11.5px] text-warn">
          Use 1–80 caracteres: letras, números, ponto, hífen ou sublinhado (exceto “.” e “..”).
        </p>
      )}

      {(antes || depois) && !idsValidos && (
        <p className="mt-2 text-[11.5px] text-ink-3">
          Selecione duas coletas diferentes nos campos acima.
        </p>
      )}

      {mutacao.isError && (
        <div id="combinar-erro" className="mt-2">
          <PainelErro
            titulo="Falha ao combinar"
            msg={mutacao.error instanceof Error ? mutacao.error.message : undefined}
            compact
          />
        </div>
      )}

      {resultado && (
        <div
          role="status"
          aria-live="polite"
          className="mt-3 flex flex-wrap items-center gap-2 rounded-md border border-line bg-surface px-3 py-2"
        >
          <p className="min-w-0 flex-1 text-[12.5px] text-ink-2">
            <span className="font-mono font-medium text-ink">{resultado.id}</span> criado com{" "}
            <span className="tnum">{fmtInt(resultado.total)}</span> lugares:{" "}
            <span className="tnum">{fmtInt(resultado.unicos)}</span> únicos e{" "}
            <span className="tnum">{fmtInt(resultado.duplicados)}</span> duplicados.
          </p>
          <Button variant="secondary" size="sm" onClick={() => onCombinado(resultado.id)}>
            <ExternalLink /> Abrir
          </Button>
        </div>
      )}
    </section>
  );
}
