# Modos de operação — orchestrator, build, plan, ask e debug

Convenção de trabalho para agentes neste workspace (VEX Maps Extractor). As definições executáveis estão em `.opencode/agents/`: `orchestrator`, `ask` e `debug` como primários; `builder`, `tester`, `reviewer`, `researcher` e `reverser` como subagentes. `build`, `plan`, `general` e `explore` são nativos do OpenCode. Este documento explica o critério de uso e o porquê.

## Regra de bolso

| Modo | Em uma frase | Edita arquivo? |
|---|---|---|
| `orchestrator` | Decompõe, delega a subagentes, acompanha e sintetiza. | Não |
| `build` | Implementa direto: edita, compila, roda o comando. | Sim |
| `plan` | Analisa, mapeia, planeja e revisa sem alterar. | Não |
| `ask` | Responde pergunta sobre o código com citação, sem alterar. | Não |
| `debug` | Reproduz a falha, prova a causa raiz e corrige com diff mínimo. | Sim |

## Baseline deste projeto

- Python: `.venv\Scripts\python.exe -m pytest -q tests server/tests` → **442 testes**.
- Frontend: `cd web; npm test` → **64 testes**.
- Build: `cd web; npm run build`.
- API: smoke test real em porta local quando o contrato exposto mudar.

Caso novo não substitui a regressão: a suíte inteira continua sendo o critério.

## Dados do usuário

`out/` e `old_out/` contêm resultados de coleta e não são versionados. Nenhum agente deve apagar, mover ou sobrescrever essas pastas sem pedido explícito. O mesmo vale para `.venv/` e `web/node_modules/`.

## 1. orchestrator

### O que faz / o que não faz

**Faz:**

- Decompõe o pedido em etapas verificáveis e distribui cada uma ao subagente certo (ver matriz abaixo).
- Acompanha a execução, lê o relatório de cada filho e confere se a evidência sustenta o "pronto".
- Sintetiza o resultado: o que mudou, comando executado, artefato que comprova, o que ficou pendente e qual é o próximo passo.
- Decide escalada e desescalada de modo (ver [Quando trocar de modo](#quando-trocar-de-modo)).

**Não faz:**

- **Não implementa**: não escreve código, não aplica patch, não corrige arquivo. Correção vai para o `builder`.
- **Não edita arquivos** de nenhum tipo, inclusive documentação. Tarefa de doc também é delegada.
- **Não declara teste visual, de navegador, de API ou de build sem execução real.** Sem a saída da execução atual, o estado é pendência, não aprovação.
- Não inventa resultado de subagente.
- Não trata "olhei e parece certo" como revisão nem como teste.

### Matriz de delegação

Nomes exatos de subagente; não criar variações.

| Precisa de | Subagente |
|---|---|
| Localizar arquivos, símbolos, fluxo ou dependências | `explore` |
| Implementar, corrigir, refatorar ou compilar | `builder` |
| Rodar build e testes, ler artefatos e comparar com a baseline | `tester` |
| Investigar binário, offsets, protocolo, injeção ou anti-cheat | `reverser` |
| Revisar diff, procurar regressões e problemas de concorrência | `reviewer` |
| Consultar documentação externa, API ou versão | `researcher` |
| Executar tarefa multi-etapa fora das categorias acima | `general` |

### Contrato de prompt para subagente

Todo prompt de delegação carrega os cinco campos. Campo faltando é prompt incompleto.

| Campo | Conteúdo |
|---|---|
| Objetivo | Uma frase verificável. Não "melhorar X", e sim "fazer Y passar em Z". |
| Caminhos relevantes | Arquivos, diretórios, docs e artefatos que o filho deve ler antes de agir. |
| Restrições | O que não pode mudar: arquivos proibidos, estilo, encoding, limites de escopo. |
| Critério de aceite | O que comprova a conclusão: comando, saída, arquivo, contagem. |
| Formato do relatório | Status, arquivos alterados, comandos, saída relevante, pendências, próximo passo. |

Prompt vago gera resultado vago. A definição do problema não é terceirizada: o orquestrador entrega o problema já delimitado, e o subagente não adivinha escopo.

### Paralelismo

- Só dispara em paralelo o que não tem dependência entre si: `explore` + `researcher`, `reverser` + `explore`.
- Nunca dois `builder` no mesmo arquivo.
- Nunca `builder` e `tester` em paralelo sobre `web/dist` ou `out/`: build e teste disputam a pasta.
- Saída de um filho que alimenta outro é dependência: serializa.

### Pipeline padrão

```text
explore (se necessário) → builder → tester → reviewer → builder corrige → tester repete
```

- `explore` só quando o alvo não está localizado; se os caminhos já são conhecidos, pula.
- `builder` implementa com o contrato de prompt completo.
- `tester` roda o recorte de build/teste e lê a saída dos comandos.
- `reviewer` revisa o diff, não o resumo escrito pelo `builder`.
- Correção volta ao `builder` com o achado literal do `reviewer`.
- `tester` repete a mesma verificação; evidência de execução antiga não vale.

Encerra em uma das duas condições:

- **(a) Fechado:** suíte verde + revisão sem achado bloqueante. Status `implementado`.
- **(b) Pendência explícita:** o que falta, por quê, e qual artefato comprova o estado atual. Status `parcial` ou `bloqueado`.

### Regras

- Não inventar resultado de subagente: sem comando e saída no relatório do filho, o item não está provado.
- Não pedir "dá uma olhada" ao `builder`: todo pedido usa os cinco campos do contrato.
- Pedido ambíguo = uma pergunta objetiva ao usuário antes de distribuir; não distribuir adivinhação.
- A baseline deste projeto é obrigatória: 442 testes Python + 64 frontend + `npm run build`. Caso novo não substitui regressão.
- Smoke test da API, build do frontend e teste visual só valem com execução real registrada nesta sessão; sem isso, é pendência.
- Falha de teste não se conserta editando o teste; conserte a causa ou documente a divergência.
- `reverser` documenta offset relativo ao módulo e à build, nunca absoluto fixo.
- Relatório final: status, arquivos alterados, comandos, evidências, pendências, próximo passo.

### Custo

- Latência e tokens maiores que em `build`: cada delegação é uma ida e volta, e o acompanhamento também consome contexto.
- Sessão filha começa com contexto zerado, então o contexto do pedido precisa ir inteiro no prompt.
- O ganho é rastreabilidade: cada "pronto" traz comando e artefato, e a revisão é feita por quem não escreveu o código.

## 2. build

### Quando usar

- Correção localizada em 1–2 arquivos.
- Causa conhecida: arquivo, linha e motivo identificados.
- Critério de aceite óbvio: compila, o teste X passa, a saída confere.
- Velocidade importa e a cerimônia de delegação custaria mais que a tarefa.

### O que ainda vale manter

- Não editar teste para passar: falha de teste se conserta na causa ou se documenta a divergência.
- Preservar encoding, BOM e line ending do arquivo; seguir o estilo do vizinho.
- Evidência da execução atual, nunca artefato antigo de teste.
- Se tocar comportamento coberto, a baseline deste projeto continua obrigatória: 442 testes Python + 64 frontend; caso novo não substitui regressão.
- API, frontend e CLI só se provam com execução real nesta sessão (smoke test, `npm run build`, `--help`).
- Respeitar o escopo: sem refatoração de carona.

### Sinal de escalada

Vai para `orchestrator` quando:

- aparece um 3º arquivo;
- a mudança atravessa módulos (`maps_v2` → `server` → `web`);
- um teste que passava quebrou e a causa não é óbvia;
- precisa de revisão independente (concorrência, SQLite, contrato de API);
- precisa de pesquisa externa ou análise de binário;
- dois ciclos de correção sem fechar.

## 3. plan

Read-only: analisa, mapeia, planeja e responde. Não edita arquivo e não delega execução.

- Usar para responder dúvida sobre o código, mapear módulos e fluxos, levantar dependências, planejar antes de executar e revisar proposta sem alterá-la.
- Produz análise, plano, riscos e pergunta; não produz diff.
- Nunca promete alteração ("vou aplicar") nem finge execução ("rodei e passou"). Se a resposta depende de execução, o modo é outro.
- Plano aprovado não é mudança feita: o próximo passo é `build` para 1–2 arquivos com causa conhecida, ou `orchestrator` para o resto, e quem executa reporta a evidência.

## 4. ask

Read-only: responde com citação, não altera e não executa.

- Usar para "onde está", "como funciona", "por que isso existe", "quem chama isso".
- Toda afirmação cita `arquivo:linha`; sem citação, é opinião rotulada.
- Não produz diff nem promete ação futura. Se a resposta exige execução, o modo é `debug` ou `build`.
- Diferente de `plan`: `plan` entrega plano de ação; `ask` entrega resposta.

## 5. debug

Reproduz, isola, prova a causa raiz e corrige com diff mínimo.

- Usar quando a falha reproduz e a causa é desconhecida; `build` assume causa conhecida.
- Ordem: reproduzir com comando e saída → isolar o menor caso → hipótese falseável → provar com evidência → corrigir a causa → reprovar com o mesmo comando.
- Instrumentação temporária marcada `MAPS-DEBUG:` e removida antes de encerrar.
- Sem prova, não há causa raiz. Hipótese não é diagnóstico.

## Quando trocar de modo

| Gatilho | De → para | Por quê |
|---|---|---|
| Novo requisito vira o 3º arquivo tocado | `build` → `orchestrator` | Passa a exigir decomposição, teste e revisão independente. |
| Regressão na baseline (442 Python + 64 frontend) | `build` → `orchestrator` | Precisa de `tester` para isolar e `reviewer` antes de novo "pronto". |
| `reviewer` apontou achado bloqueante | permanece `orchestrator` | Correção volta ao `builder`, `tester` repete e há revisão nova. |
| Plano fechado e aprovado | `plan` → `build` | Agora há alteração de arquivo com critério definido. |
| Correção pontual no meio de um pipeline | permanece `orchestrator` | Delega ao `builder`; não se troca de modo no meio da execução. |
| Pergunta conversacional ("como funciona X?") | nunca `orchestrator` | Resposta direta ou `plan`; delegar aqui só adiciona latência. |
| Investigação de binário, offset ou injeção | `plan`/`build` → `orchestrator` | `reverser` documenta offset relativo ao módulo e à build, nunca absoluto fixo. |
| Dois ciclos de correção sem fechar em `build` | `build` → `orchestrator` | Sinal de causa mal compreendida; precisa de `explore` e revisão independente. |
| Falha reproduzível com causa desconhecida | `build` → `debug` | `build` assume causa conhecida; sem reproduzir, a correção é chute. |
| Causa raiz atravessa módulos ou cai em binário/offset | `debug` → `orchestrator` | Precisa de `reverser` e de revisão independente antes de novo "pronto". |
| Mudança só de documentação em 1 arquivo | `orchestrator` → `build` | Não há build/teste a provar; a evidência é o diff. |

## Checklist rápido de decisão

1. É só entender, mapear, planejar ou revisar sem gravar? **Sim** → `plan`.
2. A resposta precisa alterar algum arquivo? **Não** → `plan`.
3. Cabe em 1–2 arquivos, com causa conhecida e critério de aceite óbvio? **Sim** → `build`.
4. Precisa de prova por execução (build, teste, artefato)? **Sim** → não é `plan`; segue.
5. Precisa de revisão independente de quem escreveu, ou toca concorrência, SQLite ou contrato de API? **Sim** → `orchestrator`.
6. É multi-arquivo, atravessa módulos ou exige pesquisa externa/binário? **Sim** → `orchestrator`; não → `build`.
