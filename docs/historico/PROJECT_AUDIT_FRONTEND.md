# Auditoria do Projeto — Integração Frontend

> Auditado em 2026-10-30, sobre o repositório `maps-scraper-v2` no estado atual.
> Escopo: entender o motor de coleta (existente e intocável), a estrutura real dos
> dados de saída e desenhar a camada de consulta/visualização sobre ela.
> Nenhuma coleta foi executada. Nenhum módulo de scraping foi alterado.

---

## 1. Visão geral da arquitetura atual

Projeto **Windows-first**, com o motor de coleta Python 3.12+/3.13 e uma camada
web de consulta somente leitura. As duas gerações do scraper continuam sendo
executadas por CLI e gravam em disco; a aplicação web não inicia coletas.

| | v1 (`main.py`, `batch.py`) | v2 (`run_parallel.py` + `maps_v2/`) |
|---|---|---|
| Técnica | Rola o DOM da lista do Maps e intercepta respostas `/search?tbm=map` | Monta a URL do endpoint JSON diretamente (sem tocar no DOM) |
| Concorrência | 1 aba | `--concurrency` fetches por worker, `--workers N` processos, token bucket global (`--rate`) |
| Checkpoint | arquivos na pasta do run | SQLite WAL (`_progresso.db`) com claim atômico + lease + supervisor de recuperação |
| Cidade grande | ~120 lugares (limite de scroll) | quadtree de tiles (12→1,5 km) sobre a malha IBGE |
| Saída | `out/<UF>-<cidade>-<data>/` | `out/batch-<UF>-<termo>-v2/` + consolidados `_*.csv/.jsonl` |

Ecossistema de suporte (reutilizável pelo frontend):

- `estados.json` — 27 UFs (`sigla`, `nome`, `regiao`, `id` IBGE).
- `municipios.json` — 5.571 municípios IBGE (hierarquia `microrregiao.mesorregiao.UF`).
- `municipios_geo.json` — centroide + `raio_km` por município (5.571 entradas, chave = id IBGE).
- `malhas/*.json` — polígonos dos municípios (cache do quadtree; o frontend NÃO precisa).
- `verify.py` — auditoria dos outputs (útil para checar integridade antes de servir dados).

Ambiente: Chrome real via CDP (Playwright conecta em `http://127.0.0.1:<porta>`),
perfis dedicados (`C:\chrome-bot-profile*`), encoding UTF-8 forçado no console.

Camada web existente no repositório: `server/` (FastAPI + Uvicorn) expõe uma
API somente leitura; `web/` é React 19 + TypeScript + Vite, MapLibre GL,
Tailwind CSS 4, TanStack Query e Zustand. Os requisitos do servidor ficam em
`server/requirements.txt`; as dependências do frontend ficam em
`web/package.json` e `web/package-lock.json`.

## 2. Inventário de módulos

```
main.py              v1: CLI + menu interativo; browser CDP; decode do payload; saída por cidade
batch.py             v1: varredura em lote usando os walkers do main.py (motor DOM)
run_parallel.py      15 linhas: shim -> maps_v2.runner.main()
verify.py            auditoria das pastas de saída (v1/v2), --strict
maps_v2/
  runner.py          CLI do v2, Worker (pipeline síncrono), supervisor multiworker, tiling
  collector.py       CityState: paginação (20/página, max 400 offset), consultas extras, CityResult
  template.py        captura/montagem da URL /search?tbm=map (q, viewport !1d/!2d/!3d, offset !8i)
  endpoint.py        fetch dentro da página do Chrome, retry/backoff, detecção de bloqueio (exit 42)
  parse.py           decode payload (XSSI `)]}'`, wrapper {"d": ...}), parse de endereço
                     (bairro/CEP/cidade/UF), normalização de telefone/WhatsApp, enriquecimento
  store.py           SQLite WAL: fila de cidades, lease, tiles, eventos, export _progresso.json
  writer.py          gravação atômica da saída por cidade (index.json, run.json, paginas gz)
  consolidate.py     lê todos os <cidade>/index.json, dedupe por place_id, cidade_principal
                     pelo endereço, gera _lugares/_lugares_unicos/_pizzarias/_cidades/_resumo.json
  tiling.py          quadtree 12→1,5 km, malha IBGE (cache), descarte fora do polígono
  geo.py             monta municipios_geo.json (centroides kelvins + refinamento com a v1)
  util.py            escrita atômica (tmp + os.replace), Log, TokenBucket, haversine
tests/               37 testes pytest (parse/collector/tiling/store/consolidate) + fixtures reais
exemplos/            6 .ps1 + 3 .py de uso
server/              API FastAPI de datasets, facetas, consultas, mapa e detalhes
  app.py             rotas REST e entrega de web/dist quando existe
  datasource.py      descoberta, normalização e cache dos outputs v1/v2
  query.py           busca, filtros, facetas, ordenação e índice IBGE de municípios
  schemas.py         contrato Pydantic tipado
  serve.py           inicialização local do servidor
web/                 SPA React + TypeScript + Vite
  src/api/            cliente HTTP e espelho TS do contrato
  src/components/     pesquisa, filtros, lista, mapa e detalhe
  src/state/          estado compartilhado e sincronização com a URL
  src/styles/         tokens e estilos globais
```

Pontos de entrada de COLETA (não devem ser tocados):

```powershell
py -3.13 main.py                                   # menu: 1 cidade = v1, várias/todas = v2
py -3.13 run_parallel.py --uf SP --termo pizzaria ...
py -3.13 run_parallel.py --uf SP ... --tiling      # 2ª fase (quadtree)
py -3.13 run_parallel.py --out <dir> --consolidar  # só regenera os CSVs/JSONL consolidados
py -3.13 batch.py --uf SP --termo pizzaria         # motor v1 em lote
py -3.13 verify.py --out <dir> --uf SP --strict
```

## 3. Fluxo completo de uma coleta (v2)

1. `--uf` seleciona municípios e `store.seed()` insere na fila SQLite com
   `prioridade` = baseline v1 (cidades grandes primeiro).
2. Worker abre Chrome + captura o **template** de URL da capital (busca que pagine).
3. Loop: `claim` atômico de uma cidade (lease 600 s) → monta URL com q + viewport
   + offset → `fetch_batch` com token bucket global → `apply_page`.
4. Paradas possíveis: página curta, página vazia, sem novos, offset 400 (saturado)
   ou erro. `ok=false` encerra a cidade com `erro`; código 42 = bloqueio global
   (desliga os workers, checkpoint preservado).
5. Se a consulta principal trouxer menos de `--extras-ate` (40) lugares, roda até 2
   consultas extras ("pizza em X", "<termo> X"), 2 páginas cada; lugar que SÓ a
   extra trouxe e fica > 30 km do centro é descartado.
6. Cidades com ≥ 100 lugares entram no tiling: grade de 12 km dentro do polígono
   IBGE, split em 4 quando o tile devolve ≥ 100 lugares, mínimo 1,5 km.
7. Cada cidade gravada atomicamente em `<slug>/index.json` + `run.json` +
   `search/paginas.jsonl.gz`.
8. No fim (ou `--consolidar`), `consolidate.py` varre todas as pastas, deduplica por
   place_id, atribui `cidade_principal` pelo endereço e grava `_lugares*`,
   `_lugares_unicos*`, `_pizzarias*`, `_cidades.csv` e `_resumo.json` (+ diff vs v1
   se `--v1-dir` existir).

Estado localizado em `_progresso.json` (legível) e `_progresso.db`. Ambos os
passos são retomáveis (Ctrl+C safe): rodar o mesmo comando de novo continua.

## 4. Estrutura dos resultados no disco

```
out/
  <run>/                             # v1: UF-slug-cidade-timestamp | v2: batch-UF-termo[-vN]
    index.json                       # v1 (raiz do run) OU <cidade>/index.json (v2)
    places/_manifest.json            # v1: detalhes abertos (pode ser [])
    search/lote_NNN.json             # v1: payloads brutos (~300 KB cada)
    search/paginas.jsonl.gz          # v2: payload por página (gzip)
    run.json                         # metadados do run (timestamps/avisos)
    _progresso.db / _progresso.json  # v2: checkpoint
    _metricas-*.jsonl                # v2: 1 linha por requisição
    <cidade>/index.json              # v2: lugares da cidade
    _lugares.csv | .jsonl            # todas as ocorrências (place x cidade buscada)
    _lugares_unicos.csv | .jsonl     # DEDUPE por place_id  <= base do frontend
    _pizzarias.csv | .jsonl          # filtro "pizza" (dependente do termo — não genérico)
    _cidades.csv                     # resumo por cidade buscada
    _diff-v1-v2.csv                  # só com --v1-dir
    _resumo.json                     # totais, cobertura de campos, métricas, diff
```

`.gitignore` já exclui `out/` → **datasets de coleta não são versionados**; a camada
de consulta tem que descobrir o que existe em disco em tempo real.

## 5. Schema real dos registros

### 5.1 Registro v2 por cidade (`<cidade>/index.json` → `lugares[]`)

Resultado de `place_from_seed` (main.py) + `enrich_place` (parse.py):

| Campo | Tipo | Ausência | Observação |
|---|---|---|---|
| `ordem` | int | sempre | renumerado 1..N na finalização |
| `nome` | str | sem null | obrigatório no seed |
| `place_id` | str | sem null | `0x<hex>:0x<hex>` (identidade estável do place) |
| `place_id_url` | str | null possível | `ChIJ...` (place id do Google), pode faltar |
| `url_maps` | str | quase sempre | `https://www.google.com/maps/place/?q=place_id:ChIJ...` |
| `url_detalhe` | str | quase sempre | deep link de busca do Maps |
| `coordenadas` | `{lat: float?, lng: float?}` | **pode ser null** | lat/lng também podem faltar dentro do objeto |
| `categoria` / `categorias` | str / str[] | ambos podem ser null | `categorias` é a lista completa |
| `nota` | float | null | escala 0–5 |
| `avaliacoes` | int | null | contagem de reviews |
| `endereco` | str | pode faltar | formato BR: `"Rua X - Bairro, Cidade - UF, CEP"` |
| `bairro` | str | possível | seed 14 ou parse do endereço |
| `telefone` | str | possível | normalizado `+55 (DD) NNNNN-NNNN` ou `0800 ...` |
| `whatsapp` | str | possível | número normalizado extraído do wa.me |
| `whatsapp_url` | str | possível | URL bruta wa.me (quando veio URL) |
| `site` | str | possível | URL http(s) |
| `foto` | str | possível | URL de thumb do googleusercontent |
| `cep` | str | possível | parse do endereço |
| `cidade_endereco` | str | possível | município extraído do endereço |
| `uf_endereco` | str | possível | UF extraída do endereço |
| `municipio_confere` | bool \| null | null quando sem cidade_endereco | cidade_endereco == cidade buscada |
| `uf`, `cidade_coleta` | str | sempre (v2) | contexto da coleta |
| `consulta` | int | sempre (v2) | 0 = principal, 1/2 = extras |
| `dist_centro_km` | float | null | haversine do centroide da cidade buscada |
| `origem` | obj | sempre | `{engine, offset, posicao, lote, [single]}` (v2) ou `{lote, posicao}` (v1) |
| `detalhe` | str \| null | comum | caminho relativo do payload bruto quando aberto |

### 5.2 Consolidado (`_lugares_unicos.jsonl` = CAMPOS fixos)

```
uf, cidade, cidade_principal, termo, ordem, nome, categoria, nota, avaliacoes,
endereco, bairro, cep, cidade_endereco, uf_endereco, municipio_confere,
telefone, whatsapp, whatsapp_url, site, place_id, place_id_url, lat, lng,
url_maps, detalhe, pasta, engine, paginas, saturado, parada, consulta, tile,
dist_centro_km, longe, cidades_origem
```

- `cidade` = cidade buscada; `cidade_principal` = município pelo endereço
  (escolhida em `_escolher_principal` durante o dedupe); `cidades_origem`
  = cidades em que o place apareceu (join por `", "`).
- `lat`/`lng` promovem `coordenadas` para campos de primeiro nível.
- `longe` = bool derivado (dist > 30 km). `saturado`/`parada`/`paginas`/`engine`
  são metadados do run de origem.
- JSONL: UTF-8, `null` preservado, 1 objeto por linha, escrita atômica (`os.replace`).
- CSV: UTF-8-sig, strings vazias no lugar de null (perde a distinção null vs vazio —
  use JSONL como fonte fiel para o frontend).

### 5.3 Manifestos do nível do run

- `index.json` (v1 raiz): `{estado, cidade, termo, consulta, url_busca, gerado_em, total_lugares, lugares[]}`
- v2 `<cidade>/index.json` acrescenta: `engine` ("endpoint"), `paginas`, `saturado`,
  `parada`, `consultas[]`, `por_consulta[]`.
- `run.json`: timestamps, contagens, avisos.
- `_resumo.json`: `{gerado_em, uf, termo, cidades, linhas, unicos, pizzarias,
  duplicados_entre_cidades, saturadas, sem_resultados, por_consulta, longe, fora_uf,
  cobertura{campo:{n,pct}}, metricas{requisicoes,erros,p50_ms,p95_ms,media_ms}, diff_v1}`

## 6. Volume e características dos dados

- Referência de produção (README): SP, termo `pizzaria`, 645 municípios →
  **33.625 lugares únicos / 23.957 pizzarias**; consolidado ≈ 30–40 MB JSONL.
- Dataset real presente agora: `out/DF-brasilia-20261029-222336` (v1, termo
  `advocacia` em Brasília/DF): **114 lugares**, 6 lotes, 0 detalhes, 100 % com
  coordenadas, notas 4,3–5,0 (todos avaliados), telefone em 111/114, site em
  102/114, categoria dominante "Serviços jurídicos".
- Duplicidade: 1 place pode aparecer em várias cidades; dedupe é por place_id.
- Campos ausentes são **null/ausentes**; nenhuma heurística inventa valor.
- `out/` pode conter mistura de runs v1 e v2, consolidados ou não.

## 7. Limitações encontradas

1. **A API já existe e é somente leitura**: consulta `out/`, mantém cache em
   memória por processo e não inicia o scraper. Consultas e facetas são aplicadas
   no servidor; o navegador recebe páginas de registros e pontos para o mapa.
2. **Sem consolidado, a base é fragmentada**: 645 arquivos `index.json` (150–330 KB
   cada). O consolidado `_lugares_unicos.jsonl` é a base certa; o adaptador deve ser
   capaz de computá-lo na leitura quando não existir.
3. `_pizzarias` é dependente do termo: filtro "pizza" embutido no `consolidate.py`;
   não serve como "resultado principal" genérico — usar `_lugares_unicos`.
4. v1 raramente grava `detalhe` (default `--detalhes -1`): detalhamento completo
   das entradas não é garantido; o contrato precisa tolerar.
5. `nota`/`avaliacoes` podem faltar (não são 0); agregados min/max devem ignorar null.
6. Datasets grandes não cabem integralmente no navegador com conforto
   (34k × payload cheio ≈ 30 MB): paginação + agregados server-side são obrigatórios.
7. Coordenadas WGS84 sem garantia de cobertura: registros sem lat/lng ficam fora do
   mapa e dentro da lista.
8. CSV tem encoding UTF-8-sig e null→"": parse de CSV não distingue null de vazio.
9. Coletas simultâneas reescrevem arquivos; a leitura deve invalidar cache por mtime
   (a escrita é atômica via `os.replace`, então nunca se lê arquivo parcial).
10. `fora_uf` só existe no consolidado (compara uf_endereco com a UF alvo).
11. A faceta de municípios está limitada a 1.000 opções por resposta. Esse teto
    cobre todos os municípios possíveis de um dataset de uma UF (a maior UF tem
    853 municípios no catálogo IBGE local); dataset multi-UF acima desse número
    exige busca ou paginação de facetas no servidor.

## 8. Riscos de compatibilidade (e mitigações adotadas)

| Risco | Mitigação |
|---|---|
| Schema pode ganhar novos campos no scraper | Contrato fecha as chaves conhecidas; servidor encaminha essas; frontend ignora desconhecidas |
| Datasets v1 e v2 com formatos distintos | Normalizador único (servidor) produz o modelo `Place` a partir de ambos |
| `out/` ausente/vazio | API responde lista vazia com estados de UI coerentes (não quebra) |
| Duplicidade de place_id entre arquivos | Servidor deduplica por place_id (mesma regra do consolidado) |
| UTF-8/acentos (Windows) | JSON transporta UTF-8; comparações casefold/sem acentos no servidor |
| Coleta rodando durante a leitura | JSONL tolera última linha trunca; cache por mtime |
| Multivalores `categorias` | Servidor expõe `categorias[]`; busca por termo usa nome + categoria |

## 9. Comandos existentes (referência rápida)

### Coleta (não alterar)

```powershell
py -3.13 main.py                                            # menu interativo
py -3.13 run_parallel.py --uf SP --termo pizzaria --concurrency 4 --rate 2.5 --out out/batch-SP-pizzaria-v3
py -3.13 run_parallel.py --uf SP --out out/batch-SP-pizzaria-v3 --tiling
py -3.13 run_parallel.py --out out/batch-SP-pizzaria-v3 --consolidar
py -3.13 verify.py --out out/batch-SP-pizzaria-v3 --uf SP --strict
```

### Qualidade

```powershell
py -3.13 -m pytest -q tests server/tests
cd web; npm test
cd web; npm run build
```

Validação desta rodada: 61 testes Python e 12 testes frontend passaram. O build
gera `vendor-map` com 1.052,89 kB sem gzip (284,51 kB gzip), acima do aviso de
500 kB do Vite; o mapa é importado na rota principal, então esse é um ponto
mensurável para otimização futura.

## 10. Integração disponível

- A API lê SOMENTE `out/` (mais `municipios_geo.json` para busca geográfica).
  Não toca no scraper.
- Fonte preferencial por dataset: `_lugares_unicos.jsonl` (dedupe já feito).
  Fallback: varrer `<cidade>/index.json` (v2) ou o `index.json` raiz (v1) e aplicar
  a mesma regra de dedupe no servidor.
- Rotas implementadas: datasets, facetas, busca textual, filtros combinados,
  ordenação, paginação, detalhes, pontos com recorte geográfico e busca IBGE de
  municípios para navegação no mapa.
- As facetas `estados` e `municipios` vêm dos registros reais do dataset. A
  busca municipal IBGE é separada e serve apenas ao controle “Ir para cidade”.
- A API permite `top_n` até 1.000; a interface solicita esse máximo e a API
  devolve as opções mais frequentes primeiro.
- Volumes estimados de 30k+ registros são processados no servidor para não
  carregar o dataset inteiro no browser. A rodada visual usou o dataset real
  disponível, com 114 lugares; não foi feito benchmark com 30k registros.

## 11. Arquitetura implementada para o frontend

Decisão: **adaptador Python de consulta + SPA, dentro do repositório**.

```
maps-scraper-v2/
  server/               # adaptador de consulta (Python 3.13, FastAPI + uvicorn)
    app.py              # API: datasets, facetas, places, marks, detalhe e municípios IBGE
    datasource.py       # descoberta/normalização/cache de datasets (v1/v2) e municípios
    schemas.py          # contrato tipado (pydantic) — espelhado em TS em web/src/api/types.ts
    tests/              # pytest via TestClient (fixtures sintéticas próprias, identificadas)
  web/                  # SPA React+TS+Vite (MapLibre GL JS + Tailwind + TanStack Query + zustand)
    src/api/            # cliente HTTP e tipos TS do contrato
    src/components/     # busca, filtros, lista, mapa e detalhes
    src/state/          # consulta sincronizada com a URL
  docs/                 # esta auditoria, DATA_CONTRACT.md e documentação de execução
```

Justificativas:

- **Python no adaptador** (não um segundo backend Node): reutiliza conceitos do
  próprio projeto (`norm()`, `parse_endereco`, `haversine`), mesma linguagem;
  roda com `py -3.13`.
- **SPA separada** (`web/`), servida estaticamente pelo próprio uvicorn em produção
  (um processo, sem CORS); em dev o Vite roda na :5173 com proxy para :8000.
- O scraper NÃO é tocado; a API é somente leitura sobre `out/`.
- Tiles do mapa: configuráveis por `VITE_MAP_TILE_URL` e `VITE_MAP_TILE_ATTR`,
  com raster OSM como padrão. Em produção, configure um provedor que suporte o
  volume previsto e respeite os termos e limites do serviço.

## 12. Skills de design (Fase 3)

`frontend-design`, `ui-ux-pro-max` e `web-design-guidelines` **não estão
disponíveis no catálogo de skills deste ambiente Codex**. No OpenCode V2, a
instalação local documentada é:

1. Colocar cada skill completa em
   `maps-scraper-v2/.opencode/skills/<skill-id>/SKILL.md` (ou global em
   `~/.config/opencode/skills/`), com o frontmatter `name` + `description` e
   todos os arquivos referenciados no `SKILL.md`.
2. Para distribuição remota, registrar o catálogo HTTP no array `skills` de
   `opencode.json`/`opencode.jsonc`.
3. O OpenCode observa alterações na configuração de skills durante a sessão.

O usuário também forneceu `visant-killer/SKILL.md`. A skill e as dependências
`visant-frontend`, `visant-motion`, `visant-copy` e o catálogo de slop foram
consultados e aplicados nesta rodada. O relatório de tela, achados e gates está
em [UI_AUDIT_VISANT.md](UI_AUDIT_VISANT.md). A skill foi usada como ferramenta
de auditoria e não foi adicionada como dependência da aplicação.

## 12. Central de Pesquisas e Coletas (nova funcionalidade)

Adicionada nesta rodada. Permite ao usuário iniciar, acompanhar, cancelar e
consultar o histórico de coletas diretamente pela interface web, usando o scraper
Python original como motor de coleta.

### 12.1 Identidade visual e navegação

- Duas funcionalidades na barra superior: "Explorar empresas" (consulta de
  datasets existentes, inalterada) e "Nova pesquisa" (configuração e início
  de coletas).
- Quando "Nova pesquisa" está ativo, a área principal mostra o CentralColetas
  com 3 abas: nova pesquisa (formulário), execução (acompanhamento) e histórico.

### 12.2 Formulário de nova pesquisa (JobForm)

4 etapas navegáveis:

1. Localização — seleção de UF (catálogo de 27 estados de estados.json);
   v1 exige cidade (autocomplete IBGE via /api/municipios); v2 aceita cidades
   separadas por vírgula ou vazio (todo o estado).
2. O que pesquisar — termo de busca (obrigatório, 1–100 caracteres).
3. Avançado — parâmetros opcionais específicos do motor escolhido (v1:
   scrolls, detalhes, sem_detalhes; v2: workers, concurrency, rate, limite,
   max_minutos, refazer, consolidar).
4. Revisão — resumo de todos os parâmetros antes de iniciar.

### 12.3 Tela de execução (ExecucaoColeta)

Mostra estado, início, duração, quantidade coletada, logs (polling a cada 5 s),
código de saída, erros e diretório de saída. Botão de cancelar enquanto em
andamento.

### 12.4 Histórico (HistoricoColetas)

Lista todos os jobs com filtro de busca por termo/UF, botões de cancelar e
acompanhar, e link para abrir o resultado em Explorar empresas.

### 12.5 Backend (server/jobs.py, server/app.py, server/schemas.py)

- JobManager: ciclo de vida (aguardando → preparando → executando →
  finalizando → concluída/falhou/cancelada), execução via subprocess.Popen
  sem shell=True, captura de logs em out/_jobs/<id>.log, persistência em
  out/_jobs/jobs.json, cancelamento (terminate()→kill()), recuperação
  após reinicialização (jobs não-terminais → falhou), 1 job por vez.
- Endpoints: POST /api/jobs, GET /api/jobs, GET /api/jobs/{id},
  GET /api/jobs/{id}/logs, POST /api/jobs/{id}/cancel, GET /api/estados.
- Validação rigorosa de parâmetros antes de qualquer subprocesso.

### 12.6 Testes

- server/tests/test_jobs.py: 13 testes (mocks de Popen, nunca executa scraper
  real) — criação v1/v2, validação de UF/termo, listagem, consulta, logs,
  cancelamento, catálogo de estados.
- Total de testes Python: 74 (originais de tests/ + server/tests/ + 13
  novos de jobs).
- Testes frontend: 12 (vitest). Typecheck: limpo. Build de produção: verde.

### 12.7 Limitações conhecidas

- 1 job por vez (não há concorrência de coletas).
- Sem progresso percentual (o scraper não expõe dados para calculá-lo).
- outDir detectado por heurística de nome de diretório, não informado pelo scraper.
- Processo órfão após reinicialização do servidor: o PID é perdido e o job fica
  como falhou; o processo em andamento continua solto no SO até encerrar.
- Logs sem rotação.
- Sem autenticação nos endpoints de execução.

## 13. Comandos de validação

```powershell
# Backend
py -3.13 server/serve.py --host 127.0.0.1 --port 8000

# Frontend (dev)
cd web; npm run dev

# Testes completos
py -3.13 -m pytest tests/ server/tests/ -q
cd web; npm test
cd web; npm run build   # tsc -b && vite build
```
