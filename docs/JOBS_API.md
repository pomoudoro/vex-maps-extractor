# JOBS_API.md — Contratos da API de jobs de coleta

> Versão 1.0 · 2026-10-31
> Fonte da verdade: `server/app.py`, `server/schemas.py`, `server/jobs.py`.
> Espelho TypeScript: `web/src/api/types.ts` e `web/src/api/client.ts`.
> Todas as respostas usam `camelCase` no wire (gera-se via alias Pydantic).

---

## 0. Base e erros

- Base: `http://127.0.0.1:8000` · prefixo `/api` · JSON UTF-8.
- Erros: `{"detail": {"code": string, "msg": string}}` (HTTP 4xx/5xx).
- Códigos de erro usados nos jobs: `param_invalid` (422), `not_found` (404), `internal` (500).

---

## 1. Catálogo de estados — `GET /api/estados`

Lista as 27 UFs válidas para início de coleta (mesmo catálogo de `estados.json` usado pelo scraper).

### Requisição

Sem parâmetros.

### Resposta (200)

```json
{
  "total": 27,
  "itens": [
    { "sigla": "SP", "nome": "São Paulo" },
    { "sigla": "RJ", "nome": "Rio de Janeiro" },
    ...
  ]
}
```

### Modelo

```ts
interface Estado { sigla: string; nome: string; }
interface EstadosResponse { total: number; itens: Estado[]; }
```

---

## 2. Iniciar coleta — `POST /api/jobs`

Cria um novo job de coleta com status `aguardando`. O scraper não é iniciado imediatamente se já houver um processo rodando; o job entra na fila.

### Requisição

```ts
interface JobCreate {
  engine?: "v1" | "v2";        // default "v2"
  uf: string;                  // obrigatório, 2 letras, deve estar em estados.json
  termo: string;               // obrigatório, 1–100 caracteres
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
  extras?: string | null;
  refazer?: boolean;           // default false
  consolidar?: boolean;        // default false
}
```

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
  "termo": "pizzaria",
  "workers": 1,
  "concurrency": 4,
  "rate": 2.5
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
  "consolidar": false
}
```

### Erros

| Código | HTTP | Condição |
|---|---|---|
| `param_invalid` | 422 | UF inválida/inexistente, termo vazio ou >100, cidade vazia no v1, etc. |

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

---

## 7. Modelo `Job` (completo)

```ts
interface Job {
  id: string;
  engine: "v1" | "v2";
  uf: string;
  termo: string;
  status: "aguardando" | "preparando" | "executando" | "finalizando" | "concluida" | "falhou" | "cancelada";
  createdAt: string | null;
  startedAt: string | null;
  finishedAt: string | null;
  exitCode: number | null;
  error: string | null;
  logFile: string | null;
  outDir: string | null;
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
  consolidar: boolean;
}
```

---

## 8. Exemplos de uso (curl)

```bash
# Catálogo de estados
curl http://127.0.0.1:8000/api/estados

# Iniciar coleta v1
curl -X POST http://127.0.0.1:8000/api/jobs \
  -H "Content-Type: application/json" \
  -d '{"engine":"v1","uf":"SP","termo":"pizzaria","cidade":"Campinas","scrolls":0,"semDetalhes":true}'

# Listar jobs
curl http://127.0.0.1:8000/api/jobs

# Consultar um job
curl http://127.0.0.1:8000/api/jobs/76787ce933c0

# Logs
curl "http://127.0.0.1:8000/api/jobs/76787ce933c0/logs?offset=0&limit=1000"

# Cancelar
curl -X POST http://127.0.0.1:8000/api/jobs/76787ce933c0/cancel -d '{}'
```
