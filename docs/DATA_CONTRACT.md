# DATA_CONTRACT.md — Contrato de dados entre servidor e frontend

> Versão 1.0 · 2026-10-30
> Fonte da verdade: Fase 1 (auditoria de `out/`) e `server/schemas.py` (pydantic).
> O frontend espelha este contrato em `web/src/api/types.ts`. Toda alteração de
> contrato passa por este documento.

## 0. Princípios

1. **Somente dados reais coletados.** O servidor nunca inventa campo, valor ou
   coordenada. Campo não coletado = `null`.
2. **Normalização, não mutação.** O formato original de `out/` é preservado no
   disco; o servidor normaliza registros v1/v2 para um único modelo `Place`.
3. **Tolerância.** Chaves desconhecidas nos arquivos são ignoradas; só entram no
   contrato via atualização explícita deste documento.
4. **Nunca inventar presença.** `hasSite`/`hasTelefone`/`hasCoordenadas` são
   derivados exatos de `!= null`; não há "possivelmente tem".

## 1. Modelo de dados

Chaves no **wire** em `camelCase`. Internamente os loaders do servidor trabalham
com os dicionários originais (`snake_case`) e constroem o modelo na saída.

### 1.1 `Place` — registro normalizado (lista e mapa)

```ts
{
  placeId: string          // "0x...:0x..."  (sempre presente — é a identidade)
  placeIdUrl: string|null  // "ChIJ..."      (place id do Google)
  nome: string
  categoria: string|null   // 1ª categoria
  categorias: string[]|null
  nota: number|null        // 0–5
  avaliacoes: number|null
  endereco: string|null
  bairro: string|null
  cep: string|null
  cidade: string|null           // cidade buscada no run
  cidadePrincipal: string|null  // município pelo endereço (dedupe do consolidado)
  cidadeEndereco: string|null   // município extraído do endereço
  uf: string|null          // UF alvo do run
  ufEndereco: string|null
  telefone: string|null    // "+55 (11) 4002-8922" | "0800 000 000..."
  whatsapp: string|null
  whatsappUrl: string|null
  site: string|null
  foto: string|null
  lat: number|null         // WGS84; null => o registro fica fora do mapa
  lng: number|null
  urlMaps: string|null     // link do Google Maps
  urlDetalhe: string|null
  distCentroKm: number|null
  hasCoordenadas: boolean  // derivado: lat != null && lng != null
  hasSite: boolean         // derivado: site != null
  hasTelefone: boolean     // derivado: telefone != null
  origem: {                // proveniência (metadados da coleta)
    pasta: string|null     // pasta da cidade no run
    engine: string|null    // "endpoint" (v2) | "dom" (v1)
    consulta: number|null  // 0 = consulta principal, >0 = extras/tile
    tile: string|null      // chave do tile quando veio do tiling
  }
}
```

Nenhum outro campo é derivado ou inferido pelo servidor.

### 1.2 `Dataset` — um diretório de saída em `out/`

```ts
{
  id: string                     // nome do diretório (ex.: "batch-SP-pizzaria-v3")
  tipo: "v1"|"v2"|null           // inferido da estrutura (raiz index.json x pastas por cidade)
  consolidado: boolean           // true se _lugares_unicos.jsonl é a fonte usada
  uf: string|null                // UF alvo
  termo: string|null             // termo de busca
  geradoEm: string|null          // ISO do _resumo.json ou, na falta, do arquivo mais recente
  cidades: number|null           // nº de cidades do run (do resumo; null quando desconhecido)
  totalOcorrencias: number|null  // linhas antes do dedupe (do resumo; null quando desconhecido)
  total: number                  // registros únicos normalizados (da fonte em uso)
  semCoordenadas: number         // quantos ficam fora do mapa
  comSite: number
  comTelefone: number
  comNota: number                // registros com nota != null
  comAvaliacoes: number
  bbox: { minLng: number; minLat: number; maxLng: number; maxLat: number }|null
  cobertura: Record<string, { n: number; pct: number }>|null   // do _resumo.json
  metricas: { requisicoes?: number; erros?: number; p50Ms?: number; p95Ms?: number; mediaMs?: number }|null
}
```

### 1.3 `PlaceDetail` = `Place` + proveniência expandida

```ts
{
  ...Place
  detalhe: string|null        // caminho do payload bruto, quando foi aberto na coleta
  cidadesOrigem: string[]     // cidades em que o place apareceu ([] quando desconhecido)
  paginasRun: number|null     // nº de páginas da cidade de origem (v2)
  paradaRun: string|null      // motivo de parada da cidade de origem (v2)
  saturadoRun: boolean|null
}
```

Campos não coletados permanecem `null` — inclusive em runs v1 (que não têm
resumo/páginas por cidade).

## 2. Endpoints (REST — `server/app.py`)

Base: `http://127.0.0.1:8000` · prefixo `/api` · JSON UTF-8 · `camelCase` no wire.
A API é **somente leitura sobre `out/`**; nada é escrito além de caches em memória.

Erros: `{"detail": {"code": string, "msg": string}}` com HTTP 4xx/5xx
(formato de erro do FastAPI).
`code` ∈ `dataset_not_found | param_invalid | not_found | internal`.

### 2.1 `GET /api/health`

```json
{ "ok": true, "versao": "1.0", "datasets": 1 }
```

### 2.2 `GET /api/datasets`

Lista os diretórios em `out/` que contêm `index.json` (raiz do run v1 ou pastas
v2 por cidade), ordenados por `gerado_em` desc. Cache invalidado por mtime
(checagem leve a cada chamada, ≤ 1 requisição de disco por lookup).

Resposta: `Dataset[]` (resumo; sem contar registros na listagem).

### 2.3 `GET /api/datasets/{id}`

`Dataset` completo (conta registros, calcula `bbox`/contagens).

### 2.4 `GET /api/datasets/{id}/facets`

Agregados do dataset **sem filtros** (universo), para construir os filtros:

```json
{
  "total": 114,
  "categorias": [ { "valor": "Serviços jurídicos", "n": 58 } ],
  "municipios": [ { "valor": "Brasília", "n": 114 } ],
  "estados":    [ { "valor": "DF", "n": 114 } ],
  "bairros":    [ { "valor": "Asa Norte", "n": 21 } ],
  "cidadesBusca": [ { "valor": "Brasília", "n": 114 } ],
  "nota":       { "min": 4.3, "max": 5.0, "com": 114 },
  "avaliacoes": { "min": 3, "max": 2163, "com": 114 },
  "comSite": 102, "semSite": 12,
  "comTelefone": 111, "semTelefone": 3,
  "comWhatsapp": 0,
  "comCoordenadas": 114, "semCoordenadas": 0
}
```

- Listas ordenadas por `n` desc e limitadas por `?top_n=N` (default 200,
  máximo 1.000). O frontend solicita `top_n=1000`; não existe cursor para
  percorrer facetas acima desse limite.
- `min`/`max` só consideram valores presentes; sem valores → objeto com `com: 0`.
- `municipios` usa `cidadePrincipal` (fallback `cidade`).
- `estados` e `municipios` refletem somente valores encontrados nos registros
  desse dataset. Um dataset de uma UF pode ter apenas uma opção em `estados`;
  a interface ainda mostra essa opção para permitir filtrar e compartilhar a
  consulta.
- O catálogo IBGE de 5.571 municípios consultado em `/api/municipios` é
  independente das facetas de empresas e serve à navegação “Ir para cidade” no
  mapa.

### 2.5 `GET /api/datasets/{id}/places`

Consulta paginada. Todos os parâmetros são opcionais e **combináveis** (AND):

| Param | Formato | Semântica |
|---|---|---|
| `q` | string | busca textual: tokens casefold/sem acento sobre `nome + categoria + categorias + bairro + cidadePrincipal + cidade + endereco`; todos os tokens são exigidos (AND) |
| `categoria` | repetível | classificação normalizada igual ao texto do filtro (substring em `categoria`/`categorias`; repetidos = OU) |
| `municipio` | repetível | igualdade normalizada em `cidadePrincipal` (fallback `cidade`) |
| `cidade` | repetível | igualdade normalizada em `cidade` (cidade buscada) |
| `estado` | string | igualdade normalizada em `uf` |
| `bairro` | repetível | substring normalizada em `bairro` |
| `has_site` | `sim|nao` | `site != null` / `site == null` |
| `has_telefone` | `sim|nao` | idem |
| `has_whatsapp` | `sim|nao` | idem |
| `has_coordenadas` | `sim|nao` | idem |
| `nota_min`, `nota_max` | float | restritos: só quem TEM nota entra |
| `av_min`, `av_max` | int | idem para avaliações |
| `bbox` | `minLng,minLat,maxLng,maxLat` | filtro geográfico inclusivo (apenas registros com coordenadas) |
| `ordenar` | `relevancia|nome|nota|avaliacoes|endereco|cidade|distancia` | default `avaliacoes` |
| `dir` | `asc|desc` | default `desc` (para `nome`/`endereco`/`cidade`: `asc`) |
| `page` | int ≥ 1 | default 1 |
| `page_size` | 1–200 | default 50 |

Resposta:

```json
{
  "total": 214,
  "pages": 5,
  "page": 1,
  "page_size": 50,
  "itens": [ { ...Place } ]
}
```

- `relevancia`: com `q`, ranqueia por posição do primeiro token no nome → nota →
  avaliações; sem `q`, ordena por nota desc. O termo de ordenação aparece na
  resposta como o próprio campo — o frontend não recalcula.
- Ordenar por `nota`/`avaliacoes`: **nulls sempre por último** (em `asc` e `desc`).
- `total` é pós-filtros (inclui `bbox`); `pages = ceil(total/page_size)`.

### 2.6 `GET /api/datasets/{id}/places/{placeId}`

`PlaceDetail` completo (placeId URL-encoded). Acompanhado de `dataset_id`.
404 `not_found` quando o id não existe no dataset atual.

### 2.7 `GET /api/datasets/{id}/marks`

Massa de pontos para o mapa — mesmos filtros de `places` (sem paginação),
payload mínimo para clustering client-side:

```json
{
  "total": 214,
  "exibidos": 214,
  "cap": 60000,
  "pontos": [ { "placeId": "0x...", "lat": -15.76, "lng": -47.89 } ]
}
```

- Soft limit `cap` (default 60.000, ajustável por `?cap=`): acima disso, a lista
  de pontos é truncada e `exibidos < total` sinaliza o corte — a UI mostra aviso
  e orienta o refinamento por filtros/bbox.
- **Não é fonte da lista**: a lista segue `GET /places`; os dois independentes.

### 2.8 `GET /api/municipios?q=&uf=`

Autocomplete de localidades (fonte: `municipios_geo.json`, 5.571 municípios IBGE —
independente de coleta). Usado para "ir para" um município no mapa:

```json
{ "total": 10, "itens": [
  { "id": 5300108, "nome": "Brasília", "uf": "DF", "lat": -15.78, "lng": -47.91, "raioKm": 25.0 } ] }
```

- `q` mínimo 2 caracteres (casefold/sem acento; match exato prioritário).
- Limite alto máx. 10 resultados por chamada.

## 3. Erros e estados

- Dataset inexistente → 404 `dataset_not_found` (o frontend responde trocando de
  dataset ou mostrando "nenhum dataset disponível").
- `param_invalid` para enum/filtros inválidos, `page < 1`, `page_size` fora de 1–200.
- Dataset vazio → respostas OK com `total: 0` (o frontend mostra estado vazio real,
  nunca dado fictício).

## 4. Invariantes garantidas pelo servidor

1. `total` de `places` = nº de registros únicos que satisfazem TODOS os filtros
   ativos; `pages = ceil(total/page_size)`; nunca se perde registro ao paginar.
2. Nenhuma lista contém place_id duplicado (dedupe por place_id vindo da fonte
   consolidada ou aplicado no servidor).
3. `bbox` é aplicado antes da paginação e refletido no `total`.
4. Facetas refletem o dataset sem filtros (universo para construção de filtro);
   contadores de resultado ativo vêm de `/places?...&total`.
5. `hasCoordenadas` só é true com lat E lng != null; pontos truncados em `marks`
   ficam visíveis via `exibidos < total`.
6. Cache invalidado por (mtime, tamanho) dos arquivos-fonte; coleta rodando em
   paralelo nunca produz leitura parcial (escrita do scraper é atômica).
7. Respostas com `Cache-Control: no-store`.

## 5. Tipagem compartilhada

- `server/schemas.py` (pydantic) — fonte da verdade server.
- `web/src/api/types.ts` — espelho TypeScript, revisado manualmente contra este
  documento (projeto pequeno; codegen automático fica como otimização futura).
- Alteração de contrato = PR que atualiza os 3 lugares (este doc, schemas.py,
  types.ts).

## 6. Exemplo de uso

```
GET /api/datasets/DF-brasilia-20261029-222336/places?q=advocacia&nota_min=4.5&ordenar=avaliacoes&dir=desc&page=1&page_size=50
GET /api/datasets/DF-brasilia-20261029-222336/marks?nota_min=4.5
GET /api/municipios?q=sao+paulo
```

Ver também `docs/PROJECT_AUDIT_FRONTEND.md` (auditoria) e o README de execução em
`server/` (como subir o adaptador) e `web/` (como subir a interface).

## 4. Jobs de coleta (Central de Pesquisas e Coletas)

A API expõe endpoints para iniciar, listar, consultar, cancelar e obter logs de
coletas disparadas sobre o CLI original do scraper (`main.py` motor v1 e
`run_parallel.py` motor v2). A execução ocorre em segundo plano (subprocesso,
sem `shell=True`); o frontend faz polling a cada 5 s para atualizar estado e
logs.

### 4.1 `GET /api/estados`

Catálogo de UFs válidas (mesmo `estados.json` do scraper).

```json
{ "total": 27, "itens": [ { "sigla": "SP", "nome": "São Paulo" }, ... ] }
```

### 4.2 `POST /api/jobs`

Inicia um novo job (status `aguardando`). Retorna 201 com o `Job` criado.
Parâmetros inválidos ? 422 `param_invalid`.

### 4.3 `GET /api/jobs`

Lista todos os jobs (mais recente primeiro).

```json
{ "jobs": [ ...Job ], "total": N, "executando": boolean }
```

### 4.4 `GET /api/jobs/{job_id}`

Consulta um job pelo id. Inexistente ? 404 `not_found`.

### 4.5 `GET /api/jobs/{job_id}/logs`

Logs capturados (stdout+stderr). Query `offset` (default 0) e `limit`
(default 5000, máximo 50000).

```json
{ "jobId": "...", "logs": "...", "totalLines": N, "offset": 0, "limit": 5000 }
```

Sem arquivo de log ? 404 `not_found`.

### 4.6 `POST /api/jobs/{job_id}/cancel`

Solicita cancelamento. `ok: true` se solicitado (processo encerrado via
`terminate()`?`kill()` ou job na fila marcado para não iniciar); `ok: false`
se já terminal. Inexistente ? 404.

### 4.7 Modelo `Job` (wire, camelCase)

```ts
interface Job {
  id: string;
  engine: "v1" | "v2";
  uf: string;
  termo: string;
  status: "aguardando" | "preparando" | "executando" | "finalizando" | "concluida" | "falhou" | "cancelada";
  createdAt: string|null;
  startedAt: string|null;
  finishedAt: string|null;
  exitCode: number|null;
  error: string|null;
  logFile: string|null;
  outDir: string|null;
  placeCount: number|null;
  params: Record<string, unknown>;
  cidade: string|null;
  scrolls: number|null;
  detalhes: number|null;
  semDetalhes: boolean;
  cidades: string|null;
  limite: number|null;
  workers: number|null;
  concurrency: number|null;
  rate: number|null;
  maxMinutos: number|null;
  extras: string|null;
  refazer: boolean;
  consolidar: boolean;
}
```

### 4.8 Invariantes dos jobs

1. No máximo 1 processo do scraper por vez (`MAX_CONCORRENTE = 1`).
2. Nenhum caminho ou comando é aceito do frontend; todos os argumentos são
   montados pelo servidor a partir de parâmetros validados.
3. Jobs não-terminais sobreviventes a uma reinicialização do servidor são
   marcados `falhou` (recuperação automática).
4. Cancelamento encerra o processo e (no Windows) seus filhos subprocessos.
5. `outDir` e `placeCount` são preenchidos por heurística de detecção da saída
   do scraper, não informados por ele.

## 5. Erros e estados (atualizado)

- Dataset inexistente ? 404 `dataset_not_found`.
- `param_invalid` para enum/filtros inválidos, `page < 1`, `page_size` fora de 1200.
- Job inexistente ? 404 `not_found` (`GET /jobs/{id}`, `GET /jobs/{id}/logs`,
  `POST /jobs/{id}/cancel`).
- Parâmetros de job inválidos ? 422 `param_invalid`.
- Dataset vazio ? respostas OK com `total: 0` (o frontend mostra estado vazio real,
  nunca dado fictício).

## 6. Tipagem compartilhada

- `server/schemas.py` (pydantic)  fonte da verdade server.
- `web/src/api/types.ts`  espelho TypeScript.
- Alteração de contrato = atualizar os 3 lugares (este doc, schemas.py, types.ts).
