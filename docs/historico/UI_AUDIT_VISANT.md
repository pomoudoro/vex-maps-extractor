# Audit: web/src

## Surfaces

One row per screen. **Fill this in before fixing anything.** Classifying
after changing things is justifying what was already done.

- **A acquisition**: whoever is not a customer yet. Persuade, prove, convert.
- **B work**: whoever uses it every day. Speed, density, keyboard.
- **C trust**: money, permission, destructive action. It cannot lie.

Applying A instincts to a B screen is the most expensive Visant frontend mistake.

| File | Surface (A/B/C) | Business variable it moves | Notes |
|---|---|---|---|
| src/App.tsx | B | Tempo para encontrar e comparar empresas em uma pesquisa | Molda lista, mapa, filtros e detalhes como uma só tela. |
| src/components/BarraTopo.tsx | B | Escopo do dataset e velocidade de iniciar uma busca | Mantém seleção da fonte, busca e saúde da API acessíveis. |
| src/components/BuscaLivre.tsx | B | Descoberta de empresas por nome, categoria ou local | Envia a consulta textual para os resultados reais. |
| src/components/ChipsFiltros.tsx | B | Tempo para entender e revisar os critérios ativos | Exibe e remove critérios sem reabrir cada controle. |
| src/components/DatasetPicker.tsx | B | Precisão do conjunto analisado | Evita misturar execuções e termos diferentes. |
| src/components/DetalheLugar.tsx | B | Decisão de contato ou pesquisa externa por empresa | Revela os dados coletados e os links disponíveis. |
| src/components/FacetMulti.tsx | B | Precisão da segmentação e tamanho da lista qualificada | Aplica valores reais do dataset com contagens. |
| src/components/ListaResultados.tsx | B | Empresas comparadas por minuto | Ordena e pagina registros para prospecção. |
| src/components/Mapa.tsx | B | Descoberta e recorte geográfico de empresas | Sincroniza pontos, área visível e seleção da lista. |
| src/components/PainelFiltros.tsx | B | Qualidade do segmento e redução de busca manual | Aplica filtros reais combinados ao dataset atual. |
| src/components/states.tsx | B | Evitar confundir erro, espera e ausência real de resultados | Comunica estados da consulta sem fabricar zero. |
| src/components/ui/badge.tsx | B | Leitura consistente de atributos de uma empresa | Dá uma linguagem comum aos metadados da lista. |
| src/components/ui/button.tsx | B | Conclusão previsível de ações de pesquisa | Mantém affordances e foco consistentes. |
| src/components/ui/dialog.tsx | B | Acesso a filtros e detalhes em telas estreitas | Preserva a consulta durante a navegação responsiva. |
| src/components/ui/input.tsx | B | Entrada confiável de busca e faixas numéricas | Mantém campos de pesquisa e filtros previsíveis. |
| src/components/ui/popover.tsx | B | Velocidade de refinar critérios sem sair da lista | Apresenta opções de faceta no contexto do filtro. |
| src/components/ui/scroll-area.tsx | B | Acesso a listas longas de opções e resultados | Mantém navegação de opções e registros utilizável. |
| src/components/ui/select.tsx | B | Precisão da ordenação escolhida | Expõe as opções de ordenação suportadas pela API. |
| src/components/ui/separator.tsx | B | Leitura dos grupos de critérios | Marca a estrutura do painel de filtros. |
| src/components/ui/tooltip.tsx | B | Compreensão de estados compactos sem ocupar a lista | Explica indicadores de API e ações concisas. |
| src/main.tsx | B | Inicialização consistente da interface e das consultas | Monta os provedores usados pela tela. |

## Screen seen

One row per screen OPENED, with what was seen. Without this the gate does not
open: a frozen AnimatePresence passes tsc, ESLint, motion-lint, impeccable,
audit:design and copy-lint without lighting anything up.

Each row carries: route, width, data state, and what happened.
Before measuring anything, check that the page hydrated (see
`visant-killer/references/environment.md`): half the findings of one session
were the dev server lying, not the screen.

| Route | Width | Data state | What happened |
|---|---:|---|---|
| `/` | 1920 x 900 | API online; dataset `DF-brasilia-20261029-222336`; 114 records; 114 map points | Opened in the user's Chrome tab at `http://localhost:8000/`; list, filters and map hydrated. Municipality facet is present but collapsed. State control is absent because the component only renders it when there are more than one state. |

## Findings

### Confirmed before changes

1. `PainelFiltros.tsx` gates the state control on `f.estados.length > 1`. The real dataset has exactly one state (`DF`), so the control disappears. Show the one available state as a normal filter option; do not offer states with no records as if they were dataset contents.
2. The municipality facet is already present and is backed by the selected dataset's real facets. The map's `Ir para cidade` field separately searches the IBGE municipality index for navigation; it does not change the business-results filter.
3. The app reads the existing dataset through the local read-only API. The observed 114 businesses and 114 coordinates match the live API; no new collection is needed.

### Pending gates

- Run the Visant detector report on `web/src` before source changes.
- Verify the one-state filter and municipality facet against the real API in the browser.
- Measure mobile overflow at 390px and verify a backend error is distinct from a genuine empty result.
- Typecheck/build and the existing frontend/backend tests are still pending.

