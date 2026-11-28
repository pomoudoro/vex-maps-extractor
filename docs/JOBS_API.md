# JOBS_API.md — Contratos da API de jobs de coleta e enriquecimento

> Versão 1.2 · 2026-11-27
> Fonte da verdade: `server/app.py`, `server/schemas.py`, `server/jobs.py`, `server/enrich_jobs.py`.
> Espelho TypeScript: `web/src/api/types.ts` e `web/src/api/client.ts`.
> Todas as respostas usam `camelCase` no wire (gera-se via alias Pydantic).

---

## 0. Base e erros

- Base: `http://127.0.0.1:8000` · prefixo `/api` · JSON UTF-8.
- Erros: `{"detail": {"code": string, "msg": string}}` (HTTP 4xx/5xx).
- Códigos de erro usados nos jobs: `param_invalid` (422), `not_found` (404), `internal` (500).

---

## 1. Catálogo de estados — `GET /api/estados`

Lista as 27 UFs válidas para início de coleta (mesmo catálogo de `estados.json` usado pelo scraper), ordenadas por sigla. Cada item traz a região do IBGE e a contagem de municípios do índice usado pelo autocomplete.

### Requisição

Sem parâmetros.

### Resposta (200)

```json
{
  "total": 27,
  "itens": [
    { "sigla": "AC", "nome": "Acre", "regiao": { "sigla": "N", "nome": "Norte" }, "municipios": 22 },
    { "sigla": "SP", "nome": "São Paulo", "regiao": { "sigla": "SE", "nome": "Sudeste" }, "municipios": 645 },
    ...
  ]
}
```

### Modelo

```ts
interface Regiao { sigla: string; nome: string; }
interface Estado { sigla: string; nome: string; regiao: Regiao | null; municipios: number; }
interface EstadosResponse { total: number; itens: Estado[]; }
```

`regiao` é `null` quando o catálogo não traz a região; `municipios` é a contagem
de municípios da UF no índice IBGE (0 se a UF não estiver no índice).

`GET /api/municipios?q=&uf=&limit=` aceita `uf` como CSV (`SP,RJ`) e `limit`
entre 1 e 10. A busca de municípios da interface usa as UFs selecionadas na
etapa de Localização.

---

## 2. Iniciar coleta — `POST /api/jobs`

Cria um novo job de coleta com status `aguardando`. O scraper não é iniciado imediatamente se já houver um processo rodando; o job entra na fila.

### Requisição

```ts
interface JobCreate {
  engine?: "v1" | "v2";        // default "v2"
  uf: string;                  // obrigatório, 1–120 chars: sigla, nome, CSV, região ou "all"
  termo: string;               // obrigatório: 1–8 termos separados por vírgula, cada 1–100 chars
  // v1 — cidade única
  cidade?: string | null;
  scrolls?: number | null;     // int ≥ 0
  detalhes?: number | null;    // int
  sem_detalhes?: boolean;      // default false
  // v2 — varredura por UF
  cidades?: string | null;     // cidades separadas por vírgula
  limite?: number | null;      // int ≥ 1
  workers?: number | null;     // int ≥ 1
  concurrency?: number | null; // int ≥ 1
  rate?: number | null;        // float ≥ 0.1
  max_minutos?: number | null; // float ≥ 1.0
  extras?: string | null;     // null = padrão do termo ("{termo} {cidade}"; com "pizza": + "pizza em {cidade}, {uf}")
  refazer?: boolean;           // default false
  completar_tiling?: boolean;  // default false — v2, 1 termo; agenda o job de tiling encadeado
  enriquecer?: boolean;        // default false — enriquece o dataset ao concluir (v2)
}
```

`uf` aceita uma sigla (`SP`), nome de estado (`São Paulo`), uma lista separada
por vírgula (`SP,RJ`, espaços opcionais), uma região (`N`/`norte`,
`NE`/`nordeste`, `S`/`sul`, `CO`/`centro-oeste`/`centrooeste`, `sudeste`) ou
`all` (as 27 UFs na ordem de `estados.json`). A ordem é preservada e repetidas
são deduplicadas. `SE` é Sergipe e tem precedência sobre a região Sudeste. Com
mais de uma UF o job grava o rótulo em `uf` (`SP+RJ`, ou `BR` para as 27) e a
lista em `ufs`. O motor v1 aceita **uma única UF**; CSV/`all`/região com mais de
uma UF no v1 retorna 422.

`termo` aceita de 1 a 8 termos separados por vírgula (`pizzaria, hamburgueria`).
Cada termo tem no máximo 100 caracteres. Espaços são aparados, vazios são
descartados e repetidos são deduplicados sem diferenciar maiúsculas (a primeira
grafia é preservada). O job grava os termos normalizados unidos por `", "`
(ex.: `"pizzaria, hamburgueria"`); no motor v2 cada termo é buscado em cada
cidade. O motor v1 aceita **um único termo**; mais de um retorna 422 na criação
(sem job criado). O schema aceita o texto bruto; a validação por termo (1–8,
cada 1–100 após strip) ocorre em `criar` e retorna 422 `param_invalid`.

`completar_tiling` (o JSON também aceita o alias `completarTiling`) só é válido
no motor v2 e com **um único termo**; caso contrário retorna 422. Com ele, o job
criado é a varredura (`fase: "varredura"`) e roda **sem** `--tiling`. Ao concluir
com sucesso, o servidor cria automaticamente um segundo job `fase: "tiling"`,
`status: "aguardando"`, `origemId` = id da varredura, mesmo `out_base` e mesmos
parâmetros (sem `refazer`/`completar_tiling`); esse job roda com `--tiling`. A
varredura recebe `proximoJobId` = id do job de tiling e termina `concluida`. Se a
criação do encadeado falhar, a varredura termina `falhou` com
`error: "falha ao criar job de tiling: ..."`. Os dois jobs aparecem em
`GET /api/jobs`. O servidor **nunca** envia `--consolidar`; o campo `consolidar`
foi removido do `JobCreate` e clientes antigos que ainda o enviam recebem 201
com o campo ignorado silenciosamente.

Exemplo (v1):

```json
{
  "engine": "v1",
  "uf": "SP",
  "termo": "pizzaria",
  "cidade": "Campinas",
  "scrolls": 0,
  "semDetalhes": true
}
```

Exemplo (v2):

```json
{
  "engine": "v2",
  "uf": "SP",
  "termo": "pizzaria, hamburgueria",
  "workers": 1,
  "concurrency": 4,
  "rate": 2.5
}
```

Exemplo (v2 com tiling encadeado):

```json
{
  "engine": "v2",
  "uf": "SP",
  "termo": "pizzaria",
  "completarTiling": true
}
```

#### Opções avançadas (`avancado`) e alerta (`baseline`)

`avancado` é um objeto opcional (chaves em snake_case), validado em
`server/jobs.py:validar_avancado`. Campos vazios/ausentes usam o padrão do motor.
Os ajustes do tiling só entram no comando da fase de tiling; tudo é herdado
pelo job encadeado e pelo **Continuar**.

| Chave | Tipo | Limites | Flag |
|---|---|---|---|
| `tiling_min` | int | 1–100000 | `--tiling-min` |
| `tile_km` | float | 0,5–50 | `--tile-km` |
| `tile_min_km` | float | 0,2–20 (≤ `tile_km`) | `--tile-min-km` |
| `tile_split` | int | 20–400 | `--tile-split` |
| `tiling_max_req` | int | 10–100000 | `--tiling-max-req` |
| `tiling_reabrir` | bool | — | `--tiling-reabrir` |
| `max_erros_seguidos` | int | 0–1000 | `--max-erros-seguidos` |
| `manter_chrome` | bool | — | `--manter-chrome` |
| `chrome` | string | arquivo existente chamado `chrome.exe`, `msedge.exe`, `brave.exe` ou `chromium.exe` | `--chrome` (v1 e v2) |

`baseline` é o **id de uma coleta** (de `GET /api/datasets`); o servidor o
resolve para a pasta e passa `--baseline <pasta>` (só v2). `alertaMinimo`
(int ≥ 1) vira `--alerta-minimo`. O job devolve `baselineId`, `alertaMinimo` e
`avancado`. Valor fora do limite, chave desconhecida, navegador inválido ou
`baseline` inexistente → 422 `param_invalid` com a mensagem do motivo.

```json
{
  "engine": "v2",
  "uf": "SP",
  "termo": "pizzaria",
  "baseline": "batch-SP-pizzaria-v2",
  "alertaMinimo": 5,
  "avancado": { "max_erros_seguidos": 20, "tiling_min": 150 }
}
```

### Resposta (201)

```json
{
  "id": "76787ce933c0",
  "engine": "v1",
  "uf": "SP",
  "termo": "pizzaria",
  "status": "aguardando",
  "createdAt": "2026-10-31T00:00:00-03:00",
  "startedAt": null,
  "finishedAt": null,
  "exitCode": null,
  "error": null,
  "logFile": null,
  "outDir": null,
  "placeCount": null,
  "params": {},
  "cidade": "Campinas",
  "scrolls": 0,
  "detalhes": null,
  "semDetalhes": true,
  "cidades": null,
  "limite": null,
  "workers": null,
  "concurrency": null,
  "rate": null,
  "maxMinutos": null,
  "extras": null,
  "refazer": false,
  "completarTiling": false,
  "fase": "varredura",
  "origemId": null,
  "proximoJobId": null,
  "ufs": ["SP"],
  "enriquecer": false
}
```

### Erros

| Código | HTTP | Condição |
|---|---|---|
| `param_invalid` | 422 | UF inválida/inexistente, termo vazio, termo individual >100, mais de 8 termos, motor v1 com mais de uma UF ou mais de um termo, `completar_tiling` no v1 ou com mais de um termo, etc. |

No motor v1, `cidade` ausente/vazia não retorna 422 na criação: o job é criado e marcado `falhou` ao montar o comando (o motivo aparece em `error`).

---

## 3. Listar jobs — `GET /api/jobs`

Retorna todos os jobs ordenados por `createdAt` desc, com contagem total e flag de execução em curso.

### Requisição

Sem parâmetros.

### Resposta (200)

```json
{
  "jobs": [ { ...Job } ],
  "total": 4,
  "executando": false
}
```

### Modelo

```ts
interface JobList {
  jobs: Job[];
  total: number;
  executando: boolean;
}
```

---

## 4. Consultar job — `GET /api/jobs/{job_id}`

Retorna o registro completo de um job.

### Requisição

`job_id` no caminho (12 caracteres hex, gerado pelo servidor).

### Resposta (200)

Mesmo modelo de `Job` do `POST /api/jobs` (inclui `startedAt`, `finishedAt`, `exitCode`, `error`, `logFile`, `outDir`, `placeCount`).

### Erros

| Código | HTTP | Condição |
|---|---|---|
| `not_found` | 404 | Job não existe |

---

## 5. Logs — `GET /api/jobs/{job_id}/logs`

Retorna stdout+stderr capturados durante a execução.

### Requisição

Query params opcionais:

| Param | Tipo | Default | Limite |
|---|---|---|---|
| `offset` | int ≥ 0 | 0 | — |
| `limit` | int ≥ 1 | 5000 | 50000 |

### Resposta (200)

```json
{
  "jobId": "76787ce933c0",
  "logs": "linha 1\nlinha 2\nlinha 3\n",
  "totalLines": 3,
  "offset": 0,
  "limit": 5000
}
```

### Erros

| Código | HTTP | Condição |
|---|---|---|
| `not_found` | 404 | Job não existe ou sem arquivo de log |

---

## 6. Cancelar — `POST /api/jobs/{job_id}/cancel`

Solicita cancelamento de um job ainda não terminal.

### Requisição

Sem corpo (envia `{}`).

### Resposta (200)

```json
{
  "ok": true,
  "jobId": "76787ce933c0",
  "status": "cancelada"
}
```

### Erros

| Código | HTTP | Condição |
|---|---|---|
| `not_found` | 404 | Job não existe |

Comportamento do `ok`:
- `true`: cancelamento solicitado (processo corrente encerrado via terminate→kill, ou job na fila marcado para não iniciar).
- `false`: job já está em estado terminal (não há o que cancelar).

### 6.1 Continuar — `POST /api/jobs/{job_id}/continuar`

Cria um **novo** job `aguardando` que retoma o job anterior no mesmo `out_base`,
com novo `id`, mesmos parâmetros e `refazer: false`. `origemId` aponta para o job
antigo e `fase` é preservada; `completarTiling` só é preservado quando o job
antigo era `fase: "varredura"`. O job antigo não é alterado.

Regras:
- Só motor v2.
- Só jobs em status terminal `falhou`, `cancelada`, `interrompida` ou `desconhecido` (`concluida` não continua).
- O `out_base` do job precisa existir no disco.

### Resposta (201)

Retorna o `Job` completo do novo job (mesmo modelo do `POST /api/jobs`).

### Erros

| Código | HTTP | Condição |
|---|---|---|
| `not_found` | 404 | Job não existe |
| `param_invalid` | 422 | Motor v1, status não continuável ou `out_base` ausente/inexistente |

---

## 7. Modelo `Job` (completo)

```ts
interface Job {
  id: string;
  engine: "v1" | "v2";
  uf: string;                  // rótulo: "SP", "SP+RJ" ou "BR" (27 UFs)
  termo: string;               // termos normalizados separados por ", "
  status: "aguardando" | "preparando" | "executando" | "finalizando" | "concluida" | "falhou" | "cancelada" | "interrompida" | "desconhecido";
  createdAt: string | null;
  startedAt: string | null;
  finishedAt: string | null;
  exitCode: number | null;
  error: string | null;
  logFile: string | null;
  outDir: string | null;       // v2: raiz do run (out/_runs/<job_id>); v1: pasta da cidade
  placeCount: number | null;
  params: Record<string, unknown>;
  cidade: string | null;
  scrolls: number | null;
  detalhes: number | null;
  semDetalhes: boolean;
  cidades: string | null;
  limite: number | null;
  workers: number | null;
  concurrency: number | null;
  rate: number | null;
  maxMinutos: number | null;
  extras: string | null;
  refazer: boolean;
  completarTiling: boolean;    // pediu tiling encadeado ao concluir a varredura
  fase: "varredura" | "tiling";
  origemId: string | null;     // job que originou este (encadeamento/continuar)
  proximoJobId: string | null; // job de tiling criado ao concluir a varredura
  ufs: string[];               // siglas realizadas, na ordem pedida (ex.: ["SP","RJ"])
  enriquecer: boolean;         // pediu enriquecimento automático ao concluir
}
```

Status terminais: `concluida`, `falhou`, `cancelada`, `interrompida` e
`desconhecido`. `fase` indica se o job é a varredura (`varredura`) ou o tiling
encadeado (`tiling`); `origemId`/`proximoJobId` ligam os dois jobs. Na
recuperação ao iniciar o servidor, um job não-terminal cujo processo não pode
ser confirmado vira `interrompida` com o motivo em `error`; `desconhecido`
existe como status válido e é aceito por `continuar`.

### 7.1 Dataset — termos da coleta

`GET /api/datasets` e `GET /api/datasets/{dataset_id}` expõem os termos lidos do
`_resumo.json` do motor v2:

```ts
interface DatasetTermos {
  termo: string | null;        // legado: termos normalizados unidos por ", "
  termos: string[];            // ex.: ["pizzaria", "hamburgueria"]
}
```

Datasets antigos sem `termos` no `_resumo.json` retornam `[]`.

---

## 8. Exemplos de uso (curl)

```bash
# Catálogo de estados
curl http://127.0.0.1:8000/api/estados

# Iniciar coleta v1
curl -X POST http://127.0.0.1:8000/api/jobs \
  -H "Content-Type: application/json" \
  -d '{"engine":"v1","uf":"SP","termo":"pizzaria","cidade":"Campinas","scrolls":0,"semDetalhes":true}'

# Iniciar coleta v2 (até 8 termos, separados por vírgula)
curl -X POST http://127.0.0.1:8000/api/jobs \
  -H "Content-Type: application/json" \
  -d '{"engine":"v2","uf":"SP","termo":"pizzaria, hamburgueria","workers":1,"concurrency":4,"rate":2.5}'

# Iniciar coleta v2 com tiling encadeado (1 termo)
curl -X POST http://127.0.0.1:8000/api/jobs \
  -H "Content-Type: application/json" \
  -d '{"engine":"v2","uf":"SP","termo":"pizzaria","completarTiling":true}'

# Continuar um job v2 terminal (falhou/cancelada/interrompida/desconhecido)
curl -X POST http://127.0.0.1:8000/api/jobs/76787ce933c0/continuar -d '{}'

# Listar jobs
curl http://127.0.0.1:8000/api/jobs

# Consultar um job
curl http://127.0.0.1:8000/api/jobs/76787ce933c0

# Logs
curl "http://127.0.0.1:8000/api/jobs/76787ce933c0/logs?offset=0&limit=1000"

# Cancelar
curl -X POST http://127.0.0.1:8000/api/jobs/76787ce933c0/cancel -d '{}'
```

---

## 9. Enriquecimento de contatos

O enriquecimento roda `python -m maps_v2.enrich --out <dataset>` como subprocesso e acompanha o job. Só existe **um job ativo por dataset**; os demais endpoints são de consulta e cancelamento. O estado fica em `out/_enrich_jobs/`, separado dos jobs de coleta (`out/_jobs/`).

O dataset bruto não é alterado: os contatos vão para o sidecar `_contatos.jsonl` (+ `_contatos.csv`) na raiz do dataset, com resumo em `_enriquecimento_resumo.json` e cache SQLite em `_enriquecimento.db`. O sidecar anterior é mesclado por `place_id` a cada execução (ver `docs/DATA_CONTRACT.md` §2.10).

### 9.1 Iniciar — `POST /api/datasets/{dataset_id}/enriquecer`

Dispara o enriquecimento do dataset e devolve o job criado.

#### Requisição

```ts
interface EnriquecerRequest {
  escopo?: "todos" | "sem_email" | "desatualizados"; // default "todos"
  workers?: number;   // int 1–32, default 8
  maxSites?: number;  // int ≥ 0, default 0 (todos os sites)
  refazer?: boolean;  // default false
}
```

Escopos (`ESCOPOS` em `server/enrich_jobs.py`):

| `escopo` | Efeito |
|---|---|
| `todos` | Processa todos os lugares com site, reaproveitando o cache dentro do TTL. |
| `sem_email` | Pula lugares que já têm e-mail no cache (`--somente-sem-email`); o filtro não se aplica quando `refazer` está ligado. |
| `desatualizados` | Reaproveita o cache e busca apenas o que venceu o TTL; hoje gera o mesmo comando de `todos`. |

`refazer` **não é um escopo**: é um booleano independente que adiciona `--refazer` e ignora o cache por completo, em qualquer escopo. `maxSites` limita quantos sites distintos são visitados nesta execução (`0` = todos) e não remove contatos já coletados de outros lugares: o sidecar anterior é mesclado por `place_id` (linhas reprocessadas substituem as antigas; as demais são preservadas).

#### Resposta (202)

```json
{ "jobId": "76787ce933c0", "status": "executando" }
```

`status` é o estado do job no momento da resposta. Normalmente `executando`; se o subprocesso não puder ser iniciado, o job já nasce `falhou` (o motivo aparece em `erro` no `GET /api/enriquecer/jobs/{id}`).

#### Erros

| Código | HTTP | Condição |
|---|---|---|
| `dataset_not_found` | 404 | Dataset não existe em `out/`. |
| `job_ativo` | 409 | Já existe job `executando` para o dataset. O corpo traz também o `jobId` do job ativo. |
| `param_invalid` | 422 | Rejeição do manager (ex.: dataset fora de `out/`). |

Exemplo do 409:

```json
{
  "detail": {
    "code": "job_ativo",
    "msg": "já existe enriquecimento em execução para o dataset SP-campinas-teste",
    "jobId": "76787ce933c0"
  }
}
```

Corpo fora do schema (`escopo` desconhecido, `workers` fora de 1–32, `maxSites` negativo) é rejeitado pela validação do FastAPI com 422 antes do handler.

### 9.2 Listar — `GET /api/enriquecer/jobs`

Histórico dos enriquecimentos, do mais recente para o mais antigo (`iniciadoEm` desc).

#### Requisição

| Param | Tipo | Default | Limite |
|---|---|---|---|
| `limit` | int ≥ 1 | 20 | 100 |

#### Resposta (200)

```json
{ "jobs": [ { ...EnrichJob } ], "total": 3 }
```

`total` é a quantidade retornada na resposta — a lista já vem truncada por `limit`. Jobs que ficaram `executando` sem processo vivo são marcados `falhou` com `erro: "processo_perdido"` na leitura.

### 9.3 Consultar — `GET /api/enriquecer/jobs/{job_id}`

Retorna o registro completo do job, com progresso e resumo.

#### Modelo

```ts
interface EnrichJob {
  id: string;
  datasetId: string;
  datasetDir: string;
  escopo: "todos" | "sem_email" | "desatualizados";
  status: "executando" | "concluido" | "falhou" | "cancelado";
  pid: number | null;
  iniciadoEm: string | null;
  terminadoEm: string | null;
  exitCode: number | null;
  erro: string | null;
  logFile: string | null;
  progresso: { feitos: number; total: number };
  resumo: EnrichResumo | null;   // snake_case, como em _enriquecimento_resumo.json
  workers: number;
  maxSites: number;
  refazer: boolean;
}

interface EnrichResumo {
  gerado_em: string;
  dataset: string;
  lugares_com_site: number;
  sites_processados: number;
  sites_em_cache: number;
  com_email: number;
  com_rede: number;
  sites_com_erro: number;
  sites_sociais: number;
  ttl_dias: number;
}
```

- `progresso`: última linha `[feitos/total]` do log; sem ela, o total é derivado de `lugares_com_site` do resumo.
- `resumo`: `null` enquanto o job não termina com sucesso; no `concluido`, é lido de `_enriquecimento_resumo.json` (continua `null` se o arquivo não existir).
- `erro`: motivo da falha (ex.: `processo_perdido`, `processo terminou com código N`, `falha ao iniciar processo`).

#### Erros

| Código | HTTP | Condição |
|---|---|---|
| `not_found` | 404 | Job não existe. |

### 9.4 Log — `GET /api/enriquecer/jobs/{job_id}/log`

Retorna stdout + stderr do subprocesso em texto puro, fatiado por linhas.

#### Requisição

| Param | Tipo | Default | Limite |
|---|---|---|---|
| `offset` | int ≥ 0 | 0 | — |
| `limit` | int ≥ 1 | 5000 | 50000 |

#### Resposta (200)

`text/plain` com o trecho pedido. Log ausente devolve corpo vazio.

#### Erros

| Código | HTTP | Condição |
|---|---|---|
| `not_found` | 404 | Job não existe. |

### 9.5 Cancelar — `POST /api/enriquecer/jobs/{job_id}/cancelar`

Sem corpo. Encerra a árvore do subprocesso (terminate → kill) e marca o job `cancelado`.

#### Resposta (200)

```json
{ "ok": true, "jobId": "76787ce933c0", "status": "cancelado" }
```

#### Erros

| Código | HTTP | Condição |
|---|---|---|
| `not_found` | 404 | Job não existe. |
| `job_terminal` | 409 | Job já está em `concluido`, `falhou` ou `cancelado`. |

### 9.6 Estados e persistência

| `status` | Significado |
|---|---|
| `executando` | Subprocesso em andamento. |
| `concluido` | Processo terminou com código 0; `resumo` é lido de `_enriquecimento_resumo.json`. |
| `falhou` | Processo terminou com código ≠ 0, não pôde ser iniciado ou foi perdido num restart. |
| `cancelado` | Cancelamento solicitado via API. |

- Estado em `out/_enrich_jobs/jobs.json` e log em `out/_enrich_jobs/<id>.log`; logs antigos são podados, preservando no máximo 5 além do log do job atual.
- Após restart, jobs `executando` sem processo vivo viram `falhou` com `erro: "processo_perdido"`; se o processo sobreviveu, o acompanhamento é retomado.
- Ao encerrar o servidor, jobs de enriquecimento em execução são cancelados.

### 9.7 Enriquecimento automático ao concluir a coleta

Com `enriquecer: true` no `POST /api/jobs`, quando o job de coleta termina com
`exitCode == 0` o servidor dispara o mesmo fluxo do §9.1 para o `outDir` do job
(`escopo: "todos"`, `workers: 8`). O disparo é best effort: `job_ativo` (já há
enriquecimento para o dataset) ou dataset inválido são ignorados, e qualquer
exceção do callback é anexada ao log do job como
`[auto-enriquecimento] <motivo>`, sem alterar o status `concluida`. O novo job
de enriquecimento aparece em `GET /api/enriquecer/jobs`.
