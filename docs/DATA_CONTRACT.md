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
  uf: string|null          // UF da cidade onde o lugar foi coletado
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
  // contatos (sidecar _contatos.jsonl; null/[] quando o lugar não foi enriquecido)
  emails: string[]
  emailPrincipal: string|null
  emailStatus: "publicado"|"mx_ok"|"sem_mx"|"invalido"|null
  telefones: string[]
  redes: { tipo: string; url: string|null; handle: string|null }[]
  instagram: string|null   // derivados de redes[].tipo
  facebook: string|null
  linkedin: string|null
  tiktok: string|null
  youtube: string|null
  twitter: string|null
  siteStatus: number|null  // HTTP final do site (200-399 ativo; >=400 parado)
  siteFinal: string|null   // URL final após redirecionamentos
  siteTitulo: string|null
  contatoScore: number|null // 0-100; null quando o lugar não tem sidecar (§2.10)
  fontes: { campo: string|null; url: string|null; metodo: string|null }[]
  enriquecidoEm: string|null // ISO do coletado_em do sidecar
  erroContato: string|null
  origem: {                // proveniência (metadados da coleta)
    pasta: string|null     // pasta da cidade no run
    engine: string|null    // "endpoint" (v2) | "dom" (v1)
    consulta: number|null  // 0 = consulta principal, >0 = extras/tile
    tile: string|null      // chave do tile quando veio do tiling
  }
}
```

Nenhum outro campo é derivado ou inferido pelo servidor, exceto os campos de
contato vindos do sidecar `_contatos.jsonl` (§2.10).

### 1.2 `Dataset` — um diretório de saída em `out/`

```ts
{
  id: string                     // nome do diretório (ex.: "batch-SP-pizzaria-v3")
  tipo: "v1"|"v2"|null           // inferido da estrutura (raiz index.json x pastas por cidade)
  consolidado: boolean           // true se _lugares_unicos.jsonl é a fonte usada
  uf: string|null                // rótulo do run ("SP", "SP+RJ", "BR")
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
  enriquecido: boolean           // true se ao menos 1 registro recebeu merge do sidecar
  enriquecidoEm: string|null     // coletado_em mais recente do sidecar
  comEmail: number               // registros com e-mail principal
  semEmail: number
  comSocial: number              // registros com ao menos 1 rede
  comInstagram: number
  sitesMortos: number            // site_status >= 400 ou erro_contato sem status
  scoreMedio: number|null        // média de contatoScore (1 decimal); null sem enriquecidos
  bbox: { minLng: number; minLat: number; maxLng: number; maxLat: number }|null
  cobertura: Record<string, { n: number; pct: number }>|null   // do _resumo.json
  metricas: { requisicoes?: number; erros?: number; p50Ms?: number; p95Ms?: number; mediaMs?: number }|null
  alertas: {                     // sidecar _alertas.json (§7.3); null se ausente/inválido
    baseline: string             // nome do diretório da coleta anterior
    geradoEm: string|null
    minimo: number               // --alerta-minimo (padrão 1)
    resumo: { novos: number; removidos: number; alterados: number; iguais: number }
    total: number                // novos + removidos
    disparado: boolean           // total >= max(minimo, 1)
  }|null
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
`code` ∈ `dataset_not_found | dataset_invalido | param_invalid | not_found | internal`.

### 2.1 `GET /api/health`

```json
{ "ok": true, "versao": "1.0", "datasets": 1 }
```

### 2.2 `GET /api/datasets`

Lista os diretórios em `out/` que contêm `index.json` (raiz do run v1 ou pastas
v2 por cidade), ordenados por `gerado_em` desc. Cache invalidado por mtime
(checagem leve a cada chamada, ≤ 1 requisição de disco por lookup).

Resposta: `Dataset[]` (resumo; sem contar registros na listagem).

Dado corrompido é **tolerado** na listagem: `lugares` que não seja lista ou
`metricas` que não seja objeto não derrubam a rota; o dataset continua listado
com `total`/contagens `0` e `metricas: null`.

No detalhe (§2.3), `metricas` é **metadado** e não derruba a rota: corrompido,
responde 200 com `metricas: null`. Já o **dado** (`index.json` com `lugares`
inválido ou JSONL de lugares inválido) responde 422 `dataset_invalido`.

### 2.3 `GET /api/datasets/{id}`

`Dataset` completo (conta registros, calcula `bbox`/contagens).

Dataset corrompido no **dado** (`index.json` inválido, sem `lugares` lista de
objetos, ou `_lugares_unicos.jsonl` com linha inválida) → 422 `dataset_invalido`
(mesmo padrão de `/api/diff`); a `msg` cita o id e o motivo (`arquivo:linha` no
JSONL), nunca o caminho do filesystem. Nunca 200 vazio nem 500. `metricas` é
**metadado**: se corrompido, 200 com `metricas: null`. JSONL existente e
vazio → 200 com `total: 0`, sem cair para layouts antigos (`index.json`); o
fallback só acontece quando o arquivo não existe.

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
  "comEmail": 61, "semEmail": 53,
  "comSocial": 44, "comInstagram": 38,
  "sitesMortos": 7,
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
| `estado` | repetível | igualdade normalizada em `uf` (qualquer um dos valores; ex.: `?estado=SP&estado=RJ`) |
| `bairro` | repetível | substring normalizada em `bairro` |
| `has_site` | `sim|nao` | `site != null` / `site == null` |
| `has_telefone` | `sim|nao` | idem |
| `has_whatsapp` | `sim|nao` | idem |
| `has_coordenadas` | `sim|nao` | idem |
| `has_email` | `sim|nao` | `emailPrincipal != null` (ou `emails` não vazio) |
| `has_social` | `sim|nao` | tem ao menos uma rede (`instagram`…`twitter`) |
| `site_status` | `ativo|parado|erro` | `ativo` = HTTP 200–399; `parado` = HTTP ≥ 400; `erro` = sem status e com `erroContato` |
| `contato_score_min` | int 0–100 | restritivo: só quem TEM `contatoScore` e `>= min` |
| `nota_min`, `nota_max` | float | restritos: só quem TEM nota entra |
| `av_min`, `av_max` | int | idem para avaliações |
| `bbox` | `minLng,minLat,maxLng,maxLat` | filtro geográfico inclusivo (apenas registros com coordenadas) |
| `ordenar` | `relevancia|nome|nota|avaliacoes|endereco|cidade|distancia|contato_score` | default `avaliacoes` |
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

### 2.6 `GET /api/datasets/{id}/export`

Exporta **todo** o conjunto filtrado (ignora `page`/`page_size`) com os mesmos
filtros de `/places` (§2.5), inclusive `bbox`. Paridade exata: o nº de linhas de
dados do CSV/XLSX/JSONL é sempre igual ao `total` de `/places?...` com os mesmos
parâmetros.

| Param | Formato | Semântica |
|---|---|---|
| (filtros) | — | todos os de `/places` (§2.5) |
| `formato` | `csv` (default) \| `jsonl` \| `geojson` \| `xlsx` | formato do arquivo; qualquer outro valor → 400 `param_invalid` |
| `colunas` | lista separada por vírgula | CSV e XLSX: campos e ordem do header. Sem `colunas`, usa o preset de prospecção `nome,categoria,telefone,whatsapp,site,endereco,bairro,cidade,uf,nota,avaliacoes,email_principal,instagram,facebook,linkedin,site_status,contato_score,place_id,lat,lng,url_maps`. Qualquer campo de contato (§2.10) pode ser pedido, ex.: `colunas=nome,email_principal,instagram,contato_score`. Campo inexistente no registro → célula vazia (não quebra) |
| `ordenar` | idem `/places` | default `avaliacoes` |
| `dir` (alias `direcao`) | `asc\|desc` | default `desc` |

Formatos:

- **CSV** — `Content-Type: text/csv; charset=utf-8`; UTF-8 **com BOM**
  (`utf-8-sig`), linhas `\r\n` e header na ordem de `colunas`.
  `Content-Disposition: attachment; filename="vex-<id>-<YYYYMMDD>.csv"`.
  Proteção contra fórmula: célula **string** iniciada por `=`, `+`, `-`, `@`,
  tabulação ou CR recebe um apóstrofo (`'`) na frente (ex.: `=1+1` → `'=1+1`);
  números (inclusive negativos) não são alterados.
- **JSONL** — `Content-Type: application/x-ndjson`; uma linha JSON por
  registro, no objeto `Place` público (camelCase, idêntico a um item de
  `/places`). `Content-Disposition` com extensão `.jsonl`.
- **GeoJSON** — `Content-Type: application/geo+json`; `FeatureCollection` com
  `geometry` = `Point` `[lng, lat]` e `properties` = `Place` público sem
  `lat`/`lng`. Registros sem coordenadas são **omitidos** (nunca `[0,0]`);
  portanto o nº de features é o subconjunto com coordenadas.
- **XLSX** — `Content-Type:
  application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`; planilha
  mínima (aba `Lugares`), header na ordem de `colunas` e uma linha por registro,
  `Content-Disposition` com extensão `.xlsx`. Usa as mesmas colunas do CSV:
  chaves **snake_case** de `_rec_api` (`nome`, `telefone`, `contato_score`...),
  não o camelCase do `Place` público de JSONL/GeoJSON. Números são células
  numéricas, `null` vira célula vazia e strings viram `inlineStr` — sem
  apóstrofo: `=1+1` permanece texto e **não** vira fórmula.

### 2.7 `GET /api/datasets/{id}/places/{placeId}`

`PlaceDetail` completo (placeId URL-encoded). Acompanhado de `dataset_id`.
404 `not_found` quando o id não existe no dataset atual.

### 2.8 `GET /api/datasets/{id}/marks`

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

### 2.9 `GET /api/municipios?q=&uf=`

Autocomplete de localidades (fonte: `municipios_geo.json`, 5.571 municípios IBGE —
independente de coleta). Usado para "ir para" um município no mapa:

```json
{ "total": 10, "itens": [
  { "id": 5300108, "nome": "Brasília", "uf": "DF", "lat": -15.78, "lng": -47.91, "raioKm": 25.0 } ] }
```

- `q` mínimo 2 caracteres (casefold/sem acento; match exato prioritário).
- Limite alto máx. 10 resultados por chamada.

### 2.10 Contatos enriquecidos (`_contatos.jsonl`)

O enriquecimento é um **sidecar** opcional na raiz do dataset: uma linha JSON por
lugar. O dataset bruto não é reescrito — o merge é feito em memória na carga.

```json
{"place_id": "...", "site": "...", "site_final": "...", "site_status": 200,
 "site_titulo": "...", "emails": ["..."], "email_principal": "...",
 "email_status": "publicado|mx_ok|sem_mx|invalido",
 "telefones": ["..."], "whatsapp": "...",
 "redes": [{"tipo":"instagram","url":"...","handle":"..."}],
 "fontes": [{"campo":"email","url":"...","metodo":"mailto"}],
 "coletado_em": "...", "erro": null}
```

- O arquivo entra em `DatasetInfo.arquivos` em **todos** os layouts (v1, v2 por
  cidade e v2 consolidado): tocar no sidecar invalida o cache por (mtime,
  tamanho), como qualquer outra fonte.
- **Merge por `place_id`.** Linha malformada e linha sem `place_id` são
  ignoradas — nunca quebram a carga — e, antes da reescrita do sidecar, são
  anexadas a `_contatos.rejeitadas.jsonl` (uma por linha, UTF-8) para não
  haver perda silenciosa. `place_id` do sidecar que não existe no dataset é
  **preservado** (para não perder contato); órfãos podem, portanto, acumular
  no sidecar.
- Se o `_contatos.jsonl` existente não puder ser lido (arquivo travado por
  antivírus/editor, encoding inválido etc.), o enriquecimento **aborta** sem
  reescrever o sidecar. Se a gravação de `_contatos.rejeitadas.jsonl` falhar,
  também **aborta** sem materializar, para não descartar as linhas
  malformadas.
- `maxSites` (`--max-sites` no CLI) limita quantos sites distintos são
  **visitados nesta execução**; não remove contatos já coletados. A
  materialização lê o `_contatos.jsonl` anterior e faz merge por `place_id`
  (linhas reprocessadas substituem as antigas, exceto quando a nova vem sem
  nenhum contato — aí os contatos antigos, incluindo `fontes` e
  `coletado_em`, são preservados; as demais linhas são preservadas),
  regravando o CSV a partir da lista mesclada. O
  `_enriquecimento_resumo.json` continua sendo o resumo da execução atual.
- Duas execuções **concorrentes** do CLI no mesmo dataset não são suportadas
  (último escritor vence, podendo descartar linhas da outra). Pela API,
  `POST /api/datasets/{dataset_id}/enriquecer` serializa por dataset e responde
  409 (`job_ativo`) enquanto houver job ativo.
- Campos injetados no registro interno (snake_case) e expostos no wire em
  camelCase: `emails`, `email_principal` (fallback: 1º de `emails`),
  `email_status`, `telefones`, `whatsapp` (só preenche se o dataset não tinha),
  `redes`, `instagram`/`facebook`/`linkedin`/`tiktok`/`youtube`/`twitter`
  (derivados de `redes[].tipo`; valor = `url` ou `handle`), `site_status`,
  `site_final`, `site_titulo`, `fontes`, `enriquecido_em` (de `coletado_em`),
  `erro_contato` (de `erro`) e `contato_score`.
- `contatoScore` (0–100) é calculado apenas para registros que receberam merge:
  `35` e-mail principal; `+20` telefone (`telefone` ou `telefones`); `+10`
  whatsapp; `+10` `siteStatus` 200–399; `+5` por rede (máx. 15); `+10` nota
  ≥ 4.0; `+5` avaliações ≥ 20; teto 100. Sem sidecar o campo é `null`.
- Filtros `has_email`, `has_social`, `site_status` e `contato_score_min` e a
  ordenação `ordenar=contato_score` estão em §2.5. Facetas novas em §2.4;
  metadados `enriquecido`/`enriquecidoEm`/`comEmail`/`semEmail`/`comSocial`/
  `comInstagram`/`sitesMortos`/`scoreMedio` em §1.2.
- Exportação: o preset CSV/XLSX inclui `email_principal`, `instagram`, `facebook`,
  `linkedin`, `site_status` e `contato_score`, e qualquer campo de contato pode
  ser pedido em `colunas=` (§2.6). Listas (`emails`, `telefones`) saem unidas
  por `|`.
- Dataset sem `_contatos.jsonl` mantém o contrato anterior: campos de contato
  `null`/`[]`, sem `contatoScore`, facetas e metadados de contato zerados.
- **Só os filtrados:** `POST /api/datasets/{id}/enriquecer` aceita os mesmos
  filtros de `/places` na query string. Com `somenteFiltrados: true` no corpo,
  só os lugares que batem com eles são visitados (o servidor grava os
  `place_id` num arquivo e passa `--place-ids-arquivo`); nenhum lugar → 422.
  O corpo também aceita `ttlDias` (1–3650, padrão 90) e `maxPaginas` (1–20,
  padrão 5).
- **Prévia:** `GET /api/datasets/{id}/enriquecer/previa?somente_filtrados=&workers=`
  (+ filtros) devolve `{lugares, comSite, sites, segundosEstimados}`; a
  estimativa conta ~5 s por site dividido pelos workers.

### 2.10.1 `GET /api/datasets/{id}/verificar`

Auditoria **só de leitura** (`verify.auditar`): lê os checkpoints em modo
somente leitura e os `index.json`, sem reconsolidar nem gravar arquivos.
Resposta: `{"checagens": [{"nivel": "ok"|"aviso"|"erro", "titulo", "detalhe"}],
"numeros": {"cidades", "lugares", "unicos", "requisicoes", "duracao_s",
"cobertura_pct", "resultado"}}`, com avisos e erros primeiro. Id inexistente →
404; id ambíguo → 422.

### 2.10.2 Coordenadas que não entram no mapa

Lugares sem endereço (que atendem em área) vêm do Google com a coordenada do
centro do Brasil (-14.4095, -51.3169); alguns poucos vêm fora do país. A API
trata os dois casos como **sem localização** (`lat`/`lng` = `null`,
`hasCoordenadas: false`): o lugar continua na lista, mas não no mapa. Os
arquivos da coleta não mudam. O `bbox` do dataset usa a faixa de 1% a 99% das
coordenadas quando há 50+ pontos, para que poucos lugares distantes não afastem
o enquadramento inicial do mapa.

### 2.11 `GET /api/diff?antes=&depois=`

Compara dois datasets por identidade de lugar com o mesmo motor do CLI
(`maps_v2.diff`, §7.1). Rota síncrona; `antes` e `depois` são ids de datasets
descobertos em `out/` (os mesmos de `/api/datasets`).

| Param | Formato | Semântica |
|---|---|---|
| `antes` | dataset id | lado antigo (obrigatório) |
| `depois` | dataset id | lado novo (obrigatório) |

```json
{
  "antes":   {"id": "batch-SP-a-v2", "total": 120},
  "depois":  {"id": "batch-SP-b-v2", "total": 131},
  "resumo":  {"novos": 9, "removidos": 2, "alterados": 5, "iguais": 114},
  "novos":    [ { "...linha completa..." } ],
  "removidos":[ { "...linha completa..." } ],
  "alterados":[ {"chave": "0x...:0x...", "nome": "...",
                 "campos": {"telefone": {"antes": "...", "depois": "..."}}} ]
}
```

- `novos`/`removidos` trazem as linhas completas lidas do dataset; `alterados`
  traz `chave`, `nome` e apenas os campos divergentes (§7.1).
- `antes`/`depois` expõem **somente** `id` e `total`: caminho de filesystem
  nunca aparece na resposta.
- Erros: ids iguais → 400 `param_invalid`; id inexistente → 404
  `dataset_not_found`; id repetido em `_runs/<job>/<pasta>` → 400
  `param_invalid` (consolide a run); dataset sem lugares → 400 `param_invalid`;
  dataset corrompido (`index.json`/JSONL inválido) → 422 `dataset_invalido`
  (a `msg` cita o id e o motivo, nunca o caminho); query faltando → 422 padrão
  do FastAPI.

### 2.12 `POST /api/merge`

Cria um dataset mesclado a partir de ids existentes, com o mesmo motor do CLI
(`maps_v2.merge`, §7.2). Rota **síncrona**; os ids são os de `/api/datasets` e o
resultado é gravado em `MAPS_OUT_DIR/<saida>` no layout do consolidado.

```json
{
  "datasets": ["batch-SP-a-v2", "batch-SP-b-v2"],
  "saida": "batch-SP-combinado-v2",
  "preferir": "mais-completo",
  "preencherVazios": true
}
```

| Campo | Formato | Semântica |
|---|---|---|
| `datasets` | lista de dataset ids | ao menos 2 ids distintos (obrigatório) |
| `saida` | `^[A-Za-z0-9._-]{1,80}$` | nome do novo dataset; nunca `.`/`..`, separador de caminho ou nome reservado do Windows (`CON`, `PRN`, `AUX`, `NUL`, `COM1`-`COM9`, `LPT1`-`LPT9`, com ou sem extensão, case-insensitive) |
| `preferir` | `mais-completo` (padrão), `ultima` ou índice 1-based | linha base de cada grupo de duplicados |
| `preencherVazios` | bool (padrão `true`) | completa campos vazios da base com as outras entradas |

Resposta 200:

```json
{
  "id": "batch-SP-combinado-v2",
  "total": 240,
  "unicos": 210,
  "duplicados": 30,
  "fontes": ["batch-SP-a-v2", "batch-SP-b-v2"]
}
```

- `total` são as linhas de entrada somadas (após o dedupe interno de cada
  dataset); `unicos` são os lugares após o dedupe por identidade; `duplicados`
  é `total - unicos`; `fontes` repete os ids pedidos, na ordem do corpo.
- Grava `_lugares_unicos.jsonl`, `_lugares_unicos.csv`, `_resumo.json` e
  `_merge.json` em `MAPS_OUT_DIR/<saida>` (mesmos artefatos do CLI, §7.2).
- O dataset criado aparece no próximo `GET /api/datasets` (cache invalidado).
- Erros: menos de 2 ids, ids repetidos, `saida` inválida (inclusive nome
  reservado do Windows) ou `preferir` inválido → 400 `param_invalid`; id
  inexistente → 404 `dataset_not_found`; id repetido em `_runs/<job>/<pasta>`
  → 400 `param_invalid` (consolide a run); dataset corrompido em qualquer lado
  (`index.json`/JSONL inválido) → 422 `dataset_invalido`, com a `msg` citando o
  id e o motivo, nunca o caminho; destino já existente → 409 `merge_exists`
  (nunca sobrescreve); merges concorrentes para o mesmo `saida` são
  serializados — um vence e o outro recebe 409 `merge_exists`, sem vazar
  caminho; corpo inválido → 422 padrão do FastAPI.

## 3. Erros e estados

- Dataset inexistente → 404 `dataset_not_found` (o frontend responde trocando de
  dataset ou mostrando "nenhum dataset disponível").
- Dataset corrompido (`index.json`/JSONL inválido) → 422 `dataset_invalido`, sem
  tratar como vazio e sem 500. Exceção: `GET /api/datasets` mantém o dataset na
  lista com contagens zeradas, para um arquivo ruim não esconder os demais.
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
8. Exportação (`/export`) usa a mesma seleção/ordenação de `/places` com os
   mesmos filtros: CSV/XLSX têm 1 header + N linhas e JSONL tem N linhas, com
   `N == total` de `/places`; GeoJSON contém as N features que têm coordenadas.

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
GET /api/datasets/DF-brasilia-20261029-222336/export?has_site=sim&formato=csv&colunas=nome,telefone,site,nota
GET /api/datasets/DF-brasilia-20261029-222336/export?nota_min=4.5&formato=geojson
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
{
  "total": 27,
  "itens": [
    { "sigla": "AC", "nome": "Acre", "regiao": { "sigla": "N", "nome": "Norte" }, "municipios": 22 },
    { "sigla": "SP", "nome": "São Paulo", "regiao": { "sigla": "SE", "nome": "Sudeste" }, "municipios": 645 }
  ]
}
```

`regiao` pode ser `null`; `municipios` é a contagem da UF no índice IBGE.
`GET /api/municipios` aceita `uf` como CSV (`SP,RJ`).

### 4.2 `POST /api/jobs`

Inicia um novo job (status `aguardando`). Retorna 201 com o `Job` criado.
`uf` aceita uma sigla (`SP`), nome de estado, CSV (`SP,RJ`), região
(`N`/`norte`, `NE`/`nordeste`, `S`/`sul`, `CO`/`centro-oeste`/`centrooeste`,
`sudeste`) ou `all` (27 UFs); `SE` é Sergipe e tem precedência sobre a região
Sudeste. Com mais de uma UF o rótulo vai em `uf` (`SP+RJ`/`BR`) e a lista em
`ufs`. O motor v1 aceita apenas uma UF e um termo.
`completar_tiling: true` (alias `completarTiling`) só é válido no v2 com um
termo: a varredura roda sem `--tiling` e, ao concluir com sucesso, o servidor
cria um job `fase: "tiling"` (`aguardando`, `origemId` da varredura, mesmo
`out_base`) e grava `proximoJobId` na varredura. `enriquecer: true` enriquece o
dataset automaticamente ao concluir a coleta (best effort).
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

### 4.6.1 `POST /api/jobs/{job_id}/continuar`

Cria um novo job `aguardando` (novo id, mesmo `out_base` e parâmetros,
`refazer: false`, `origemId` = job antigo, `fase` preservada) e retorna 201.
`completarTiling` só é preservado se o job antigo era `fase: "varredura"`.
Só motor v2 e status terminais `falhou`, `cancelada`, `interrompida` ou
`desconhecido`; o `out_base` precisa existir. Inexistente ? 404 `not_found`;
demais violações ? 422 `param_invalid`.

### 4.7 Modelo `Job` (wire, camelCase)

```ts
interface Job {
  id: string;
  engine: "v1" | "v2";
  uf: string;                  // rótulo: "SP", "SP+RJ" ou "BR" (27 UFs)
  termo: string;
  status: "aguardando" | "preparando" | "executando" | "finalizando" | "concluida" | "falhou" | "cancelada" | "interrompida" | "desconhecido";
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
  completarTiling: boolean;
  fase: "varredura" | "tiling";
  origemId: string|null;
  proximoJobId: string|null;
  ufs: string[];
  enriquecer: boolean;
}
```

### 4.8 Invariantes dos jobs

1. No máximo 1 processo do scraper por vez (`MAX_CONCORRENTE = 1`).
2. Nenhum caminho ou comando é aceito do frontend; todos os argumentos são
   montados pelo servidor a partir de parâmetros validados.
3. Jobs não-terminais sobreviventes a uma reinicialização do servidor cujo
   processo não pode ser confirmado são marcados `interrompida`, com o motivo
   em `error` (recuperação automática). Se o processo for confirmado vivo, o
   acompanhamento é retomado.
4. `completar_tiling` encadeia um job `fase: "tiling"` no mesmo `out_base` ao
   concluir a varredura; a varredura grava `proximoJobId` e termina `concluida`.
5. Cancelamento encerra o processo e (no Windows) seus filhos subprocessos.
6. `outDir` e `placeCount` são preenchidos por heurística de detecção da saída
   do scraper, não informados por ele.

## 5. Erros e estados (atualizado)

- Dataset inexistente ? 404 `dataset_not_found`.
- `param_invalid` para enum/filtros inválidos, `page < 1`, `page_size` fora de 1200.
- Job inexistente ? 404 `not_found` (`GET /jobs/{id}`, `GET /jobs/{id}/logs`,
  `POST /jobs/{id}/cancel`, `POST /jobs/{id}/continuar`).
- Parâmetros de job inválidos ? 422 `param_invalid`.
- `continuar` em job v1, em status não terminal (`concluida` etc.) ou com
  `out_base` ausente/inexistente ? 422 `param_invalid`.
- Dataset vazio ? respostas OK com `total: 0` (o frontend mostra estado vazio real,
  nunca dado fictício).

## 6. Tipagem compartilhada

- `server/schemas.py` (pydantic)  fonte da verdade server.
- `web/src/api/types.ts`  espelho TypeScript.
- Alteração de contrato = atualizar os 3 lugares (este doc, schemas.py, types.ts).

## 7. CLI do coletor v2 — múltiplas UFs

`--uf` aceita uma sigla (`SP`), nome de estado (`São Paulo`), uma lista separada
por vírgula (`SP,RJ`, com espaços opcionais), uma região (`N`/`norte`,
`NE`/`nordeste`, `S`/`sul`, `CO`/`centro-oeste`/`centrooeste`, `sudeste`) ou
`all` (as 27 UFs na ordem de `estados.json`). A ordem pedida é preservada e UFs
repetidas são deduplicadas. `SE` é Sergipe e tem precedência sobre a região
Sudeste.

- O diretório default de saída é `out/batch-<rótulo>-<termo>-v2`, onde o
  rótulo é `SP` (uma UF), `SP+RJ` (lista) ou `BR` (as 27 UFs).
- `--cidades` continua filtrando por nome. Se o mesmo nome existir em mais de
  uma UF selecionada, o CLI aborta com a lista `Nome (UF)`.
- O consolidado (`_resumo.json`) mantém `"uf"` com esse rótulo e passa a expor
  `"ufs": ["SP", "RJ"]` na ordem pedida. `_lugares*.csv`/`.jsonl` usam a UF do
  `index.json` de cada pasta (`"estado"`), não o rótulo global.
- Pasta sem `"estado"` no `index.json`: usa a única UF pedida quando há uma só;
  em execução multi-UF a pasta é ignorada (dataset antigo ambíguo).
- `--limite` é **global por passada/UF**: limita o total de cidades após a
  ordenação por UF (em multi-termo, aplica-se a cada termo), então o corte pode
  concentrar tudo na primeira UF e deixar as seguintes sem cidade.
- Em execução multi-UF as pastas de cidade são gravadas como `<uf>-<slug>`
  (ex.: `sp-campinas`) para desambiguar homônimos; com uma UF só o slug antigo
  (`campinas`) é mantido.
- `--termo` aceita de 1 a 8 termos separados por vírgula (ex.:
  `pizzaria,hamburgueria`). Cada termo é uma passada completa no mesmo diretório;
  termos repetidos (inclusive por slug, como `café`/`cafe`) são deduplicados
  preservando a primeira grafia.
- `--limite` vale **por termo** em execução multi-termo: limita as cidades de
  cada passada, não o total somado.
- `--tiling` é incompatível com multi-termo (o CLI aborta).
- `--consolidar` e `--refazer` valem para **todos** os termos: `--consolidar`
  exporta o progresso de cada termo e consolida uma única vez no fim; `--refazer`
  reseta o checkpoint de cada termo.
- `--consolidar` é uma opção **exclusiva do CLI**: o servidor de jobs nunca a
  envia. Quando o tiling é pedido (`completarTiling`), o servidor encadeia um
  segundo job com `--tiling` no mesmo `out_base`.
- Em multi-termo o diretório default é `out/batch-<UF>-<t1>+<t2>-v2` (slugs dos
  termos) e o checkpoint é por termo: `_progresso-<slug>.db`/`.json`. As pastas
  de cidade recebem o sufixo do termo (`<slug-cidade>-<slug-termo>`; em multi-UF,
  `<uf>-<slug-cidade>-<slug-termo>`).
- O `_resumo.json` expõe `"termos": ["pizzaria", "hamburgueria"]` (o campo
  `"termo"` mantém o rótulo `pizzaria+hamburgueria`).
- Recorte por termo: `_filtrados.csv`/`.jsonl` guardam os lugares únicos com
  endereço nas UFs pedidas cujo nome+categoria contêm as palavras de algum termo
  (termos com "pizza" usam só `pizza`). O `_resumo.json` expõe `"filtrados"`
  (contagem) e `"filtro"` (palavras por termo, ex.: `["pizza", "hamburgueria"]`).
  Só quando algum termo tem "pizza" o consolidado grava também `_pizzarias.*`
  e `"pizzarias"` (recorte só de pizza), como antes. Coletas antigas têm só
  `_pizzarias.*`/`"pizzarias"`; o servidor não lê nenhum desses arquivos (a
  fonte é `_lugares_unicos.jsonl`), então seguem compatíveis.
- Consultas extras: sem `--extras`, o padrão é `{termo} {cidade}`; termos com
  "pizza" mantêm `pizza em {cidade}, {uf};{termo} {cidade}`. No job,
  `extras: null` segue esse padrão.

### 7.1 Diff entre duas coletas (`diff.py`, Fase 2C)

Compara dois `out_dir` por identidade de lugar:

```powershell
.venv\Scripts\python.exe diff.py --antes out/batch-SP-pizzaria-v2 --depois out/batch-SP-pizzaria-v2-nova
.venv\Scripts\python.exe diff.py --antes A --depois B --saida C --json
```

- **Leitura** (`maps_v2.diff.carregar_lugares`): `_lugares_unicos.jsonl`,
  `_lugares.jsonl`, `_lugares_unicos.csv`, `_lugares.csv`, pastas de nível 1 com
  `index.json` e, por fim, `index.json` na raiz. As linhas são deduplicadas.
  A leitura é **estrita**: JSONL inválido (linha que não parseia ou não é
  objeto) e `index.json` truncado/não-objeto/`lugares` não-lista/item não-objeto
  abortam com `dataset invalido: <dataset>: <arquivo>:<linha>: <motivo>` —
  dataset corrompido nunca é lido como vazio.
- **Chave de identidade**: `place_id`; sem ele, `nome|endereco` normalizados
  (sem acento, casefold e `strip`) — a mesma regra do dedupe do consolidado.
- **Campos comparados** (nesta ordem): `nome`, `categoria`, `nota`, `avaliacoes`,
  `endereco`, `bairro`, `cep`, `cidade_endereco`, `telefone`, `site`.
- **Ignorados**: `coordenadas`, `ordem`, `termo` e `uf_endereco`.
- **Comparação**: `null` e `""` são iguais; strings passam por `strip()`;
  `nota`/`avaliacoes` são comparados por valor numérico (`5 == "5"`). `iguais`
  conta os lugares presentes nos dois lados sem nenhum campo diferente.
- **`_diff.json`** (`ensure_ascii=False`, `indent=2`, newline final):

  ```json
  {
    "antes":   {"caminho": "out/A", "total": 120},
    "depois":  {"caminho": "out/B", "total": 131},
    "resumo":  {"novos": 14, "removidos": 3, "alterados": 7, "iguais": 103},
    "novos":    [{"place_id": "0x...:0x...", "nome": "..."}],
    "removidos":[{"place_id": "0x...:0x...", "nome": "..."}],
    "alterados":[{"chave": "0x...:0x...", "nome": "...",
                  "campos": {"telefone": {"antes": "...", "depois": "..."}}}]
  }
  ```

- **`_diff.csv`**: cabeçalho `tipo,chave,nome,campo,antes,depois`, UTF-8 com BOM
  (mesma convenção do consolidado). `alterado` gera uma linha por campo;
  `novo`/`removido` gera uma linha com `campo`, `antes` e `depois` vazios.
- **Sem escrita por padrão**: sem `--saida` nada é gravado; o comando nunca
  escreve em `out/`/`old_out/` por conta própria.
- **Exit codes**: `0` sucesso; `2` entrada inválida (diretório inexistente,
  dataset corrompido, nenhum lugar encontrado ou falha de escrita). A validação
  dos dois lados acontece antes de qualquer escrita: com erro, nenhum
  `_diff.json`/`_diff.csv` é criado (sem diff parcial).
- **API/UI**: `GET /api/diff?antes=&depois=` (§2.11) usa o mesmo `maps_v2.diff`
  e troca o `caminho` de cada lado pelo `id` do dataset; dataset corrompido
  responde 422 `dataset_invalido`.

### 7.2 Merge de coletas (Fase 3)

Mescla duas ou mais coletas por identidade de lugar:

```powershell
.venv\Scripts\python.exe merge.py --saida out/batch-SP-combinado-v2 out/batch-SP-pizzaria-v2 out/batch-SP-pizzaria-v2-nova
.venv\Scripts\python.exe merge.py --saida out/combinado A B --preferir 2 --sem-preencher
.venv\Scripts\python.exe merge.py --saida out/combinado A B --forcar --json
```

- **Leitura**: a mesma de `maps_v2.diff.carregar_lugares` (§7.1), com dedupe
  interno por dataset.
- **Chave de identidade**: `place_id`; sem ele, `nome|endereco` normalizados
  (sem acento, casefold e `strip`).
- **`--preferir`**: `mais-completo` (padrão; mais campos úteis preenchidos,
  empate pela ordem de entrada), `ultima` (última ocorrência) ou o índice
  1-based da entrada. Campos vazios da base são completados pelas outras linhas
  do grupo, sem sobrescrever valores; `--sem-preencher` desliga isso.
- **`--saida`** é obrigatório: é o único destino escrito (nunca `out/` por
  conta própria). Sem `--forcar`, recusa destino com conteúdo; com `--forcar`,
  sobrescreve apenas os quatro arquivos do merge e preserva o restante.
- **Artefatos**: `_lugares_unicos.jsonl` e `_lugares_unicos.csv` (linhas únicas
  com a coluna `fontes`; no CSV, ids separados por `|`), `_resumo.json`
  (`merge: true`, `gerado_em`, `linhas`, `unicos`, `duplicados`, `termos`,
  `ufs`, `fontes`) e `_merge.json` (`entradas` com `id`/`caminho`/`linhas`,
  `preferir`, `preencher_vazios`, `duplicados`, `unicos`, `gerado_em`,
  `versao`). `caminho` guarda apenas o nome da pasta de entrada (como o
  `baseline` do `_alertas.json`), nunca um caminho absoluto. A procedência de
  cada linha fica em `fontes`.
- **Exit codes**: `0` sucesso; `2` entrada inválida (menos de 2 entradas, ids
  repetidos, `--preferir` inválido, dataset corrompido, destino ocupado, nenhum
  lugar encontrado ou falha de escrita). Nada é gravado se uma entrada for
  inválida.
- **API/UI**: `POST /api/merge` (§2.12) usa o mesmo `maps_v2.merge`, troca os
  caminhos pelos ids na resposta e recusa sobrescrever o destino com 409.

### 7.3 Alerta de mudanças (`--baseline`, `--alerta-minimo`)

Ao final da coleta consolidada, `run_parallel.py --baseline <coleta-anterior>`
compara o resultado com o baseline (`maps_v2.alerta`) e grava `_alertas.json`
na raiz do dataset — o único arquivo criado. `--alerta-minimo N` (padrão `1`,
mínimo `0`) define o limiar de disparo.

```json
{
  "baseline": "batch-SP-a-v2",
  "gerado_em": "2026-11-25T10:00:00-03:00",
  "minimo": 1,
  "resumo": {"novos": 3, "removidos": 1, "alterados": 2, "iguais": 40},
  "total": 4,
  "disparado": true
}
```

- `baseline` guarda apenas o nome do diretório (nunca o caminho); `novos`/
  `removidos`/`alterados`/`iguais` usam o mesmo motor do diff (§7.1).
- `total` = `novos + removidos` (alterações não entram); `disparado` =
  `total >= max(minimo, 1)`.
- `GET /api/datasets` e `GET /api/datasets/{id}` expõem o conteúdo em `alertas`
  (§1.2, camelCase). Arquivo ausente ou inválido → `alertas: null`, sem erro.
