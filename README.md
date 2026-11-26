# VEX Maps Extractor

> Coleta e exploração de empresas do Google Maps por UF: varredura paralela, checkpoint em SQLite, tiling por malhas do IBGE e uma plataforma web para consultar os resultados e disparar novas coletas.

**Stack:** Python 3.12+ · Node.js 20+ · Windows · Chrome via CDP · FastAPI · React + TypeScript + MapLibre · MIT

**English summary:** VEX Maps Extractor collects business listings from Google Maps across all municipalities of a Brazilian state and ships a local web platform to explore the results and launch new collections. It is Windows-first, uses the system Chrome via CDP, checkpoints progress in SQLite, and refines dense cities with a quadtree over IBGE municipal boundaries.

---

## Sumário

- [1. O que é](#1-o-que-é)
- [2. O que já está pronto](#2-o-que-já-está-pronto)
- [3. Arquitetura](#3-arquitetura)
- [4. Requisitos](#4-requisitos)
- [5. Instalação](#5-instalação)
- [6. Uso rápido pelo CLI](#6-uso-rápido-pelo-cli)
- [7. Plataforma web](#7-plataforma-web)
- [8. Saída gerada](#8-saída-gerada)
- [9. API](#9-api)
- [10. Parâmetros do motor v2](#10-parâmetros-do-motor-v2)
- [11. Como funciona](#11-como-funciona)
- [12. Resultados de referência](#12-resultados-de-referência)
- [13. Testes](#13-testes)
- [14. Estrutura do repositório](#14-estrutura-do-repositório)
- [15. Limitações e cuidados](#15-limitações-e-cuidados)
- [16. Documentação](#16-documentação)
- [17. Licença](#17-licença)

---

## 1. O que é

O VEX Maps Extractor percorre **todos os municípios de uma UF** buscando um termo (ex.: `pizzaria`) — ou até 8 termos separados por vírgula (ex.: `pizzaria,hamburgueria`) — no Google Maps. Em vez de rolar a lista na tela, o motor v2 monta a URL do endpoint JSON de busca (`/search?tbm=map`) e a consulta diretamente dentro de um Chrome real via CDP. O resultado é gravado em disco, consolidado em CSV/JSONL e pode ser explorado em uma interface web local.

O projeto nasceu como `maps-scraper-v2` e foi evoluído para uma plataforma com duas frentes:

1. **Coleta** — motores v1 (DOM) e v2 (endpoint JSON), fila SQLite, concorrência e tiling.
2. **Exploração** — API FastAPI somente leitura sobre `out/` + SPA React/MapLibre, com filtros, mapa, detalhes e a aba **Nova pesquisa** para executar coletas sem abrir o terminal.

---

## 2. O que já está pronto

### 2.1 Motor v1 — DOM

- `main.py`: coleta interativa de uma cidade, rolando a lista do Maps e interceptando as respostas `/search?tbm=map`.
- `batch.py`: versão em lote por UF, com checkpoint por cidade, pausa entre cidades, consolidação em CSV/JSONL e parada segura em captcha/bloqueio.
- Limitação conhecida: a lista DOM satura em torno de ~120 lugares por cidade; para cidades grandes, use o motor v2 com tiling.

### 2.2 Motor v2 — endpoint JSON

- `run_parallel.py` + `maps_v2/`: consulta o endpoint JSON diretamente, sem tocar no DOM.
- Fila em **SQLite WAL** com claim atômico e lease; retomada após Ctrl+C, queda de energia ou bloqueio.
- `--concurrency` fetches simultâneos por worker, `--workers` processos Chrome e token bucket global (`--rate`).
- Retry/backoff e detecção de bloqueio (código de saída `42`, checkpoint preservado).
- **Consultas extras** automáticas quando a consulta principal traz menos de 40 lugares.

### 2.3 Tiling por quadtree

- Para cidades com muitos lugares, o motor baixa o polígono do município na API de malhas do IBGE (cache em `malhas/`).
- Cobre a área com tiles de 12 km; tile que devolve 100+ lugares é dividido em 4, até 1,5 km.
- Lugares já encontrados em qualquer cidade contam como repetidos, então o tile para de paginar cedo.
- Orçamento de requisições por cidade por sessão (`--tiling-max-req`).

### 2.4 Consolidação e auditoria

- Dedupe por `place_id`, atribuição de `cidade_principal` pelo endereço, filtro de pizzarias e cobertura de campos.
- `verify.py`: auditoria de checkpoint, integridade das pastas, totais, duplicação, cobertura e comparação com a v1 (`--strict`, `--parcial`).
- Saídas em CSV e JSONL, além de `_resumo.json`, `_diff-v1-v2.csv` e métricas por requisição.

### 2.5 Plataforma web

- **API FastAPI** (`server/`) somente leitura sobre `out/`, com normalização de registros v1/v2 para um modelo `Place`.
- **SPA React + TypeScript + Vite + MapLibre** (`web/`) com:
  - seletor de dataset;
  - busca livre por nome, endereço, bairro e categoria;
  - facetas e filtros combinados;
  - lista paginada, ordenação e detalhe do lugar;
  - mapa sincronizado com a lista e a área visível;
  - estado da consulta refletido na URL (compartilhável).

### 2.6 Central de Coletas (Nova pesquisa)

- `server/jobs.py` (`JobManager`) executa o CLI original em subprocesso, **sem `shell=True`**.
- Formulário em 6 etapas: Descoberta, Motor, Localização, Pesquisa, Configurações e Revisão & Execução.
- Ciclo de vida: `aguardando → preparando → executando → finalizando → concluída/falhou/cancelada`.
- Histórico persistido em `out/_jobs/jobs.json`, logs por job em `out/_jobs/<id>.log`.
- Cancelamento, acompanhamento em tempo real e descoberta automática do dataset gerado.
- Apenas **1 job por vez**; jobs em excesso entram na fila.

### 2.7 Testes

- **76 testes Python** (raiz + `server/tests`): parsing, consolidação, tiling, store SQLite, API, jobs e recuperação.
- **12 testes frontend** (Vitest): cliente da API, query builder e estado da URL.
- `tsc -b` e `npm run build` verdes.

---

## 3. Arquitetura

```text
┌──────────────────────────────────────────────────────────────────────┐
│ Chrome real (CDP :9222 / :9333+)                                     │
│   busca do Maps → /search?tbm=map (JSON)                            │
└───────────────────────────────┬──────────────────────────────────────┘
                                │
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│ maps_v2/                                                             │
│   template.py   captura/monta a URL do endpoint                      │
│   endpoint.py   fetch, retry/backoff, detecção de bloqueio           │
│   parse.py      decode do payload, endereço, telefone/WhatsApp       │
│   collector.py  paginação por cidade + consultas extras              │
│   tiling.py     quadtree + malhas IBGE                               │
│   store.py      fila SQLite (WAL), claim atômico, lease, eventos     │
│   consolidate.py CSV/JSONL, dedupe, diff v1                          │
└───────────────────────────────┬──────────────────────────────────────┘
                                │
                                ▼
┌──────────────────────────────────────────────────────────────────────┐
│ out/<run>/                                                           │
│   JSON bruto + CSV/JSONL + checkpoint SQLite + logs + métricas       │
└───────────────────────────────┬──────────────────────────────────────┘
                                │
              ┌─────────────────┴──────────────────┐
              ▼                                    ▼
┌───────────────────────────┐        ┌─────────────────────────────────┐
│ verify.py                 │        │ server/ (FastAPI)               │
│ auditoria dos resultados  │        │   /api/datasets, /api/places... │
└───────────────────────────┘        │   /api/jobs (JobManager)        │
                                     └────────────────┬────────────────┘
                                                      │
                                                      ▼
                                     ┌─────────────────────────────────┐
                                     │ web/ (React + MapLibre)         │
                                     │ Explorar empresas / Nova pesquisa│
                                     └─────────────────────────────────┘
```

---

## 4. Requisitos

| Item | Observação |
|---|---|
| Windows 10/11 | O projeto é Windows-first (perfis e caminhos do Chrome). |
| Google Chrome instalado | O scraper usa o Chrome do sistema via CDP. **Não** rode `playwright install`. |
| Python 3.12+ | Testado com 3.13. |
| Node.js 20+ e npm | Necessários apenas para a interface web. |
| Conexão com a internet | Para o Google Maps e para baixar os dados do IBGE no setup. |

Variáveis de ambiente opcionais:

| Variável | Padrão | Uso |
|---|---|---|
| `MAPS_CHROME` | `C:\Program Files\Google\Chrome\Application\chrome.exe` | Caminho do Chrome. |
| `MAPS_PROFILE` | `C:\chrome-bot-profile` | Perfil dedicado da v1. |
| `MAPS_PORT` | `9222` | Porta CDP da v1. |
| `MAPS_OUT_DIR` | `<repo>/out` | Pasta de datasets lida pela API. |

---

## 5. Instalação

```powershell
git clone https://github.com/pomoudoro/vex-maps-extractor.git
cd vex-maps-extractor

py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r server/requirements.txt

# Baixa/gera os dados de municípios do IBGE (não versionados)
python scripts/setup_dados.py

# Frontend
cd web
npm ci
cd ..
```

O `scripts/setup_dados.py` é idempotente e cria na raiz:

| Arquivo | Origem | Tamanho aproximado |
|---|---|---|
| `municipios.json` | API de localidades do IBGE | 2,4 MB |
| `municipios_geo_raw.json` | `kelvins/municipios-brasileiros` | 1,5 MB |
| `municipios_geo.json` | gerado por `maps_v2.geo` | 1,2 MB |

`estados.json` e `lista.json` já acompanham o repositório. Os três arquivos gerados são ignorados pelo Git. Use `python scripts/setup_dados.py --force` para baixar tudo de novo.

> Na primeira execução, o Chrome pode pedir consentimento de cookies no perfil dedicado. Resolva uma vez; o perfil mantém a sessão.

---

## 6. Uso rápido pelo CLI

Todos os comandos abaixo devem ser executados **na raiz do projeto**.

### 6.1 Canário (sempre o primeiro passo)

```powershell
py -3.13 run_parallel.py --uf SP --termo pizzaria `
  --cidades "Campinas,Santos,Sao Carlos,Pederneiras" `
  --concurrency 4 --rate 2.5 `
  --out out/canario-SP-pizzaria

py -3.13 verify.py --out out/canario-SP-pizzaria --uf SP --strict --parcial
```

O canário valida Chrome, template, paginação, consultas extras e escrita antes de uma varredura grande.

### 6.2 Varredura de uma UF

```powershell
py -3.13 run_parallel.py --uf SP --termo pizzaria `
  --concurrency 4 --rate 2.5 `
  --out out/batch-SP-pizzaria-v2
```

- `--concurrency 4`: quatro fetches simultâneos por worker.
- `--rate 2.5`: limite **global** de requisições por segundo. É o parâmetro que realmente controla o ritmo.
- `--workers 1`: com um único IP, mais workers não aceleram; use apenas com múltiplos IPs/proxies.

Para buscar mais de um termo na mesma varredura, separe por vírgula (até 8). Cada termo roda uma passada completa no mesmo `--out` e o resultado é consolidado uma única vez:

```powershell
py -3.13 run_parallel.py --uf SP --termo "pizzaria,hamburgueria" `
  --out out/batch-SP-pizzaria+hamburgueria-v2
```

Em multi-termo, `--limite` vale **por termo** (limita as cidades de cada passada, não o total). O checkpoint fica por termo (`_progresso-<slug>.db/.json`), as pastas de cidade recebem o sufixo do termo (`<uf>-<slug-cidade>-<slug-termo>`), `--consolidar`/`--refazer` valem para todos os termos, `--tiling` não é suportado e o `_resumo.json` expõe `"termos": [...]`.

### 6.3 Tiling nas cidades grandes

Depois da varredura, rode o mesmo comando com `--tiling`:

```powershell
py -3.13 run_parallel.py --uf SP --termo pizzaria `
  --out out/batch-SP-pizzaria-v2 --tiling
```

Por padrão, entram no tiling cidades com **100+ lugares**. O motor cobre o polígono do IBGE com tiles de 12 km e divide os tiles que retornam 100+ lugares.

### 6.4 Auditoria

```powershell
py -3.13 verify.py --out out/batch-SP-pizzaria-v2 --uf SP --termo pizzaria --strict
```

`--strict` falha em avisos e cidades faltantes. Use `--parcial` em canários para não tratar cidades não executadas como problema.

### 6.5 Retomar, refazer e consolidar

Os dois passos são retomáveis: interrompa com `Ctrl+C` e rode **o mesmo comando** novamente.

```powershell
# retomar de onde parou
py -3.13 run_parallel.py --uf SP --termo pizzaria --out out/batch-SP-pizzaria-v2

# rodar apenas por uma janela de tempo
py -3.13 run_parallel.py --uf SP --termo pizzaria --out out/batch-SP-pizzaria-v2 --max-minutos 60

# refazer cidades específicas (zera o checkpoint delas)
py -3.13 run_parallel.py --uf SP --termo pizzaria --out out/batch-SP-pizzaria-v2 `
  --cidades "Santos,Guaruja" --refazer

# apenas reconsolidar CSVs/JSONL, sem fazer requisições
py -3.13 run_parallel.py --uf SP --termo pizzaria --out out/batch-SP-pizzaria-v2 --consolidar
```

Ao final da coleta, `--baseline <coleta-anterior>` compara com a coleta anterior e grava `_alertas.json` no dataset; `--alerta-minimo N` (padrão `1`) define quantos novos+removidos disparam o alerta (`docs/DATA_CONTRACT.md` §7.3).

### 6.6 Menu interativo

```powershell
py -3.13 main.py
```

O menu lista as UFs e os municípios numerados:

- **um número** → busca só aquela cidade com o motor v1 (DOM);
- **vários números** (`3,17,40`) ou **`0`** (todos) → motor v2 com tiling, em `out/batch-UF-termo-v2`.

### 6.7 Motor v1 em lote

```powershell
py -3.13 batch.py --uf SP --termo pizzaria --limite 20 --detalhes 0
py -3.13 batch.py --uf SP --termo pizzaria --cidades "Campinas,Santos"
py -3.13 batch.py --uf SP --termo pizzaria --consolidar
```

Para o dia a dia, prefira o motor v2. O `batch.py` fica disponível para reprocessar ou comparar resultados da v1.

### 6.8 Enriquecimento de contatos

Sobre um dataset já coletado, o enriquecedor visita os sites das empresas e grava os contatos em um sidecar, sem alterar os arquivos brutos:

```powershell
python -m maps_v2.enrich --help

python -m maps_v2.enrich --out out/batch-SP-pizzaria-v2 --workers 8
```

- `--out` (obrigatório): pasta de um dataset já coletado.
- `--workers 8`: threads simultâneas (padrão `8`).
- `--max-sites N`: limita quantos sites distintos são visitados nesta execução (`0` = todos).
- `--somente-sem-email`: pula lugares que já têm e-mail no cache (ignorado com `--refazer`).
- `--refazer`: ignora o cache e busca de novo.
- `--ttl-dias 90`: validade do cache em dias.
- `--max-paginas 5`: máximo de páginas por site, incluindo a homepage.
- `--dry-run`: lista os sites que seriam processados, sem buscar nem escrever.

A execução grava `_contatos.jsonl`, `_contatos.csv` e `_enriquecimento_resumo.json` na pasta do dataset; o cache fica em `_enriquecimento.db` na mesma pasta. O dataset bruto é somente leitura. Rodar de novo aproveita o cache dentro do TTL (`--ttl-dias`, padrão 90 dias); `--refazer` ignora o cache. `--max-sites` limita apenas os sites visitados nesta execução e **não apaga contatos já coletados de outros lugares**: o sidecar anterior é mesclado por `place_id` (ver [`docs/DATA_CONTRACT.md`](docs/DATA_CONTRACT.md) §2.10).

### 6.9 Diff entre duas coletas (Fase 2C)

Compara dois `out_dir` por identidade de lugar (`place_id` ou `nome|endereco` normalizados) e mostra novos, removidos, alterados e iguais nos 10 campos do contrato. Campos voláteis (`coordenadas`, `ordem`, `termo`, `uf_endereco`) ficam de fora.

```powershell
py -3.13 diff.py --antes out/batch-SP-pizzaria-v2 --depois out/batch-SP-pizzaria-v2-nova
py -3.13 diff.py --antes A --depois B --saida C --json
```

Sem `--saida` nada é gravado; com `--saida` o comando grava `_diff.json` e `_diff.csv`. A API/UI expõem o mesmo diff (`maps_v2.diff`, Fase 2C).

### 6.10 Merge de coletas (Fase 3)

Mescla duas ou mais coletas por identidade de lugar (`place_id` ou `nome|endereco` normalizados) e grava um dataset no layout do consolidado. A linha base de cada duplicado vem de `--preferir` (`mais-completo`, padrão; `ultima`; ou o índice 1-based da entrada); campos vazios da base são completados pelas outras entradas, salvo `--sem-preencher`.

```powershell
py -3.13 merge.py --saida out/batch-SP-combinado-v2 out/batch-SP-pizzaria-v2 out/batch-SP-pizzaria-v2-nova
py -3.13 merge.py --saida out/combinado A B --preferir 2 --sem-preencher
py -3.13 merge.py --saida out/combinado A B --forcar --json
```

`--saida` é obrigatório e recebe `_lugares_unicos.jsonl`, `_lugares_unicos.csv`, `_resumo.json` e `_merge.json`; sem `--forcar` o comando recusa um destino com conteúdo e nunca sobrescreve dados. Cada linha registra em `fontes` os ids das entradas (CSV: `A|B`). Exit codes: `0` sucesso; `2` entrada inválida (menos de 2 coletas, ids repetidos, `--preferir` inválido, destino ocupado ou falha de escrita). A API expõe o mesmo motor em `POST /api/merge`.

---

## 7. Plataforma web

A interface **não inicia uma coleta automaticamente**: ela lê os datasets existentes em `out/` e, na aba **Nova pesquisa**, dispara jobs sob demanda.

### 7.1 Desenvolvimento

O script sobe a API e o Vite juntos, grava PIDs em `scripts/.pids` e logs em `logs/`:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\dev-up.ps1
```

Abra `http://127.0.0.1:5173`. A API fica em `http://127.0.0.1:8000` e o Vite encaminha `/api` para ela.

```powershell
# verificar serviços
powershell -ExecutionPolicy Bypass -File scripts\dev-status.ps1

# encerrar
powershell -ExecutionPolicy Bypass -File scripts\dev-down.ps1
```

Modo manual (dois terminais):

```powershell
# terminal 1 — API
py -3.13 server/serve.py --host 127.0.0.1 --port 8000

# terminal 2 — frontend
cd web
npm run dev
```

### 7.2 Produção local

O FastAPI serve o build da SPA quando `web/dist` existe, sem CORS e em um único processo:

```powershell
cd web
npm run build
cd ..

py -3.13 server/serve.py --host 127.0.0.1 --port 8000
```

Abra `http://127.0.0.1:8000`. Para apontar para outra pasta de resultados:

```powershell
py -3.13 server/serve.py --out D:\dados\maps
```

Ou defina `MAPS_OUT_DIR`.

### 7.3 Explorar empresas

1. Escolha o dataset no seletor superior.
2. Busque por nome, endereço, bairro ou categoria.
3. Combine filtros de categoria, nota, avaliações, presença de site/telefone e distância.
4. Alterne entre lista e mapa; selecione um lugar para ver os detalhes e os links do Google Maps.
5. A URL guarda o estado da consulta — copie e compartilhe.

### 7.4 Nova pesquisa

1. Abra a aba **Nova pesquisa**.
2. **Descoberta:** escolha um segmento no catálogo (`lista.json`, ~2.900 termos) ou digite um termo manual.
3. **Motor:** v1 (cidade única) ou v2 (varredura por UF).
4. **Localização:** UF e, no v1, o município.
5. **Pesquisa:** confirme o termo.
6. **Configurações:** ajuste `concurrency`, `rate`, `limite`, `max-minutos` etc.
7. **Revisão & Execução:** inicie e acompanhe estado, duração e logs; cancele se necessário.

Ao concluir, o dataset aparece automaticamente em **Explorar empresas**. O histórico fica em `out/_jobs/jobs.json`.

> A Central de Coletas executa **um job por vez**, não tem autenticação e foi pensada para uso local. Se for expor a API na rede, coloque uma camada de autenticação/proxy na frente.

---

## 8. Saída gerada

```text
out/batch-SP-pizzaria-v2/
  _pizzarias.csv / .jsonl        filtro "pizza" em nome/categoria, só places com endereço na UF
  _lugares_unicos.csv / .jsonl   todos os places, dedupe por place_id
  _lugares.csv / .jsonl          todas as ocorrências (place × cidade buscada)
  _cidades.csv                   resumo por cidade buscada
  _diff-v1-v2.csv                novo / mantido / alterado / removido vs v1
  _resumo.json                   totais, cobertura de campos, métricas, diff (+ "termos" em multi-termo)
  _progresso.db                  checkpoint SQLite (cidades, tiles, eventos; multi-termo: _progresso-<slug>.db)
  _progresso.json                export legível do checkpoint (multi-termo: _progresso-<slug>.json)
  _metricas-w1.jsonl             uma linha por requisição (tempo, status, novos)
  _log.txt
  <cidade>/index.json            places da cidade (+ "tiling" quando houve)
  <cidade>/run.json              consultas, páginas, tempo, avisos
  <cidade>/search/*.jsonl.gz     respostas brutas do endpoint

out/_jobs/
  jobs.json                      histórico de jobs da Central de Coletas
  <job>.log                      stdout + stderr do job

out/_runs/<job>/<dataset>/       saída isolada de jobs criados pela interface
```

Colunas úteis do CSV:

| Coluna | Significado |
|---|---|
| `cidade` | Cidade **buscada** na consulta. |
| `cidade_principal` | Município obtido pelo **endereço**; use esta para contar por município. |
| `consulta` | `0` = principal, `1`/`2` = extras, `tile` = tiling. |
| `dist_centro_km` | Distância até o centro do município. |
| `longe` | `true` quando fica a mais de 30 km do centro. |
| `municipio_confere` | Se o município do endereço confere com o buscado. |
| `telefone`, `whatsapp`, `site` | Contato disponível. |
| `nota`, `avaliacoes` | Reputação no Google Maps. |
| `lat`, `lng` | Coordenadas WGS84. |
| `place_id` | Identidade do lugar (dedupe). |

---

## 9. API

Base: `http://127.0.0.1:8000/api`. Documentação interativa em `http://127.0.0.1:8000/docs`.

| Método | Caminho | Descrição |
|---|---|---|
| `GET` | `/api/health` | Saúde da API. |
| `GET` | `/api/datasets` | Lista datasets descobertos em `out/`. |
| `GET` | `/api/datasets/{id}` | Metadados de um dataset. |
| `GET` | `/api/datasets/{id}/facets` | Facetas e contagens para filtros. |
| `GET` | `/api/datasets/{id}/places` | Lista paginada com busca, filtros e ordenação. |
| `GET` | `/api/datasets/{id}/marks` | Pontos para o mapa (com limite). |
| `GET` | `/api/datasets/{id}/places/{place_id}` | Detalhe de um lugar. |
| `GET` | `/api/diff?antes=&depois=` | Diff entre dois datasets (novos, removidos, alterados, iguais). |
| `POST` | `/api/merge` | Cria um dataset mesclado a partir de 2+ ids (nunca sobrescreve). |
| `GET` | `/api/municipios?q=&uf=&limit=` | Autocomplete de municípios (IBGE). |
| `GET` | `/api/estados` | Catálogo de 27 UFs. |
| `GET` | `/api/catalogo` | Catálogo de segmentos (`lista.json`). |
| `POST` | `/api/jobs` | Cria um job de coleta. |
| `GET` | `/api/jobs` | Lista jobs (mais recente primeiro). |
| `GET` | `/api/jobs/{id}` | Consulta um job. |
| `GET` | `/api/jobs/{id}/logs` | Logs do job (paginados por `offset`/`limit`). |
| `POST` | `/api/jobs/{id}/cancel` | Cancela um job. |

Os metadados de dataset expõem `alertas` quando a coleta trouxe `_alertas.json` (`--baseline`), com `baseline`, `resumo`, `total` e `disparado`; sem o arquivo o campo é `null`.

O contrato completo está em [`docs/DATA_CONTRACT.md`](docs/DATA_CONTRACT.md) e os jobs em [`docs/JOBS_API.md`](docs/JOBS_API.md).

---

## 10. Parâmetros do motor v2

`py -3.13 run_parallel.py --help` mostra todos. Os principais:

| Flag | Padrão | Observação |
|---|---|---|
| `--uf` | `SP` | UF alvo: sigla, lista (`SP,RJ`) ou `all` (27 UFs). |
| `--termo` | `pizzaria` | Termo(s) de busca separados por vírgula (até 8; cada um é uma passada). |
| `--out` | `out/batch-UF-termo-v2` | Pasta de saída (multi-termo: `out/batch-UF-t1+t2-v2`). |
| `--rate` | `2.5` | Requisições/s **globais**. É o limite real. |
| `--concurrency` | `4` | Fetches simultâneos por worker. |
| `--workers` | `1` | Processos Chrome; só ajuda com mais de um IP. |
| `--extras` | `pizza em {cidade}, {uf};...` | Consultas extras nas cidades pequenas. Vazio desliga. |
| `--extras-ate` | `40` | Roda as extras só se a principal trouxer menos de N lugares. |
| `--tiling-min` | `100` | Cidades com ≥ N lugares entram no tiling. |
| `--tile-km` | `12` | Passo da grade inicial. |
| `--tile-min-km` | `1.5` | Menor passo do quadtree. |
| `--tile-split` | `100` | Divide o tile se ele devolver ≥ N lugares. |
| `--tiling-max-req` | `1500` | Orçamento de requisições por cidade por sessão. |
| `--cidades` | — | Lista de cidades separadas por vírgula. |
| `--limite` | `0` | Máximo de cidades nesta execução (global; em multi-termo, por termo). |
| `--max-minutos` | `0` | Para de pegar cidades após N minutos. |
| `--refazer` | — | Reseta o checkpoint das cidades alvo (todos os termos). |
| `--consolidar` | — | Só consolida e sai (multi-termo: uma vez no fim, para todos os termos). |
| `--tiling` | — | Tiling nas cidades grandes; incompatível com multi-termo. |
| `--tiling-reabrir` | — | Divide tiles já ok que ficaram cheios. |

Calibração usada como referência: `--tile-km 12`, `--tile-min-km 1.5`, `--tile-split 100`, `--tiling-min 100`. Tiles menores que 1,5 km acrescentam pouca cobertura por muitas requisições.

---

## 11. Como funciona

1. **Template** (`maps_v2/template.py`): abre a busca da capital no Chrome e captura uma URL `/search?tbm=map` com paginação. A cada consulta, troca `q`, viewport (`!1d/!2d/!3d`) e offset (`!8i`), sem tocar no DOM.
2. **Varredura** (`collector.py`): para cada município, busca `<termo> em <cidade>, <UF>, Brasil` e pagina de 20 em 20 até a lista acabar. Se vierem menos de 40 lugares, roda as consultas extras.
3. **Fila** (`store.py`): SQLite em WAL com claim atômico e lease. Com `--workers N`, um supervisor vigia os processos; se um cair, devolve as cidades dele para a fila, fecha o Chrome e reinicia.
4. **Tiling** (`tiling.py`): consulta sem o nome da cidade respeita o viewport. Pega o polígono do município no IBGE e cobre a área com tiles; tile cheio é dividido em 4.
5. **Consolidação** (`consolidate.py`): dedupe por `place_id`, atribuição de `cidade_principal` pelo endereço, filtro de pizzarias, cobertura de campos e diff com a v1.
6. **Web** (`server/` + `web/`): a API normaliza v1/v2 para o modelo `Place`; a SPA consulta facetas, lista e mapa. A aba **Nova pesquisa** usa o `JobManager` para rodar o CLI em subprocesso e acompanhar logs.

---

## 12. Resultados de referência

Números de execuções originais do projeto (SP, termo `pizzaria`). **Os datasets não acompanham o repositório** e uma nova execução pode variar: o ranking do Maps muda entre sessões (~3% dos places).

| Execução | Cidades | Lugares únicos | Pizzarias | Tempo aproximado |
|---|---:|---:|---:|---:|
| v1 (DOM) | 645 | 9.705 | 6.961 | 3h53 |
| v2 (endpoint, amostra) | 167 | 15.095 | 10.109 | — |
| v2 + tiling (UF completa) | 645 | 33.625 | 23.957 | ~17 min + ~15–27 min de tiling |

A amostra v2 mostra o ganho do endpoint sobre o DOM mesmo sem tiling. O tiling é o que recupera a cauda longa das cidades grandes: São Paulo, por exemplo, passou de ~39 lugares (v1) para ~7.300 lugares / ~6.698 pizzarias.

---

## 13. Testes

```powershell
# Python (raiz + servidor)
.venv\Scripts\python.exe -m pytest -q tests server/tests

# Frontend
cd web
npm test
npm run build
```

Situação atual: **76 testes Python** e **12 testes frontend** passando; `tsc -b` e `vite build` verdes.

---

## 14. Estrutura do repositório

```text
main.py                     menu interativo e motor v1 (cidade única)
batch.py                    motor v1 em lote por UF
run_parallel.py             entrada do motor v2
verify.py                   auditoria dos resultados
maps_v2/
  runner.py                 CLI, worker, supervisor multiworker
  collector.py              paginação por cidade + consultas extras
  endpoint.py               fetch no Chrome, retry/backoff, bloqueio
  template.py               captura e montagem da URL do endpoint
  parse.py                  decode do payload, endereço, telefone/WhatsApp
  tiling.py                 quadtree + malhas IBGE
  store.py                  SQLite: fila, lease, tiles, eventos
  consolidate.py            CSV/JSONL, dedupe, diff v1
  writer.py                 gravação atômica por cidade
  geo.py, util.py
server/
  app.py                    API FastAPI (datasets + jobs)
  datasource.py             descoberta e cache dos datasets em out/
  query.py                  filtros, facetas, busca e municípios
  jobs.py                   JobManager (subprocesso, logs, cancelamento)
  schemas.py                modelos Pydantic
  serve.py                  entrada local (host/porta/out)
  tests/                    testes da API, jobs e recuperação
web/
  src/                      SPA React + TypeScript + MapLibre
  package.json              dependências e scripts
scripts/
  setup_dados.py            baixa/gera os dados do IBGE
  dev-up.ps1                sobe API + Vite
  dev-down.ps1              encerra os serviços
  dev-status.ps1            verifica saúde dos serviços
tests/                      testes do scraper + fixtures reais
exemplos/                   6 scripts .ps1 + 3 scripts Python comentados
docs/
  DATA_CONTRACT.md          contrato de dados da API
  JOBS_API.md               contrato dos endpoints de jobs
  JOBS_ARCHITECTURE.md      arquitetura do JobManager
  historico/                relatórios internos de auditoria/implementação
estados.json                27 UFs (versionado)
lista.json                  catálogo de segmentos (versionado)
municipios*.json            gerados por scripts/setup_dados.py (ignorados)
requirements.txt            dependências do scraper/testes
server/requirements.txt     dependências da API
```

---

## 15. Limitações e cuidados

- **Google limita por IP.** Mantenha `--rate` em torno de `2.5` e rode sempre um canário (`--cidades`/`--limite`) antes de uma UF inteira. Em bloqueio, o motor para com código `42` e preserva o checkpoint.
- **Termos de Serviço e LGPD.** Os dados são coletados de páginas públicas do Google Maps; o uso é de responsabilidade de quem executa. Respeite os Termos de Serviço do Google e a LGPD ao armazenar/compartilhar dados de empresas e pessoas.
- **Ranking variável.** Duas varreduras completas diferem em ~3% dos places.
- **Windows-first.** O fluxo depende do Chrome do sistema e de perfis locais; não foi testado em Linux/macOS.
- **1 job por vez.** O `JobManager` tem `MAX_CONCORRENTE = 1`.
- **Sem autenticação.** A API foi feita para uso local. Se for exposta, use proxy/VPN/autenticação.
- **Logs sem rotação.** Cada job grava seu próprio `out/_jobs/<id>.log`, sem limite de tamanho.
- **Processo órfão após reinício.** Um job em execução no momento do restart é marcado como `falhou`; o processo solto no SO pode continuar até terminar sozinho.
- **`out_dir` por heurística.** O `JobManager` descobre a pasta de saída pelo padrão de nome do scraper; mudanças nessa convenção exigem ajuste.
- **Dados não versionados.** `out/`, `old_out/`, `malhas/` e os `municipios*.json` ficam fora do Git. Rode `scripts/setup_dados.py` após o clone.

---

## 16. Documentação

- [`docs/DATA_CONTRACT.md`](docs/DATA_CONTRACT.md) — modelo `Place`, datasets, filtros e endpoints.
- [`docs/JOBS_API.md`](docs/JOBS_API.md) — contratos de criação, listagem, logs e cancelamento de jobs.
- [`docs/JOBS_ARCHITECTURE.md`](docs/JOBS_ARCHITECTURE.md) — ciclo de vida do `JobManager`, validações e recuperação.
- [`exemplos/README.md`](exemplos/README.md) — canário, UF completa, outra UF/termo, retomada, multiworker e ajustes do tiling.
- [`docs/historico/`](docs/historico/) — relatórios internos de auditoria e implementação.

---

## 17. Licença

Código sob [MIT](LICENSE). Copyright (c) 2026 pomoudoro.

Os dados coletados pertencem aos seus respectivos titulares e estão sujeitos aos Termos de Serviço do Google Maps e à LGPD. O software é fornecido “como está”, sem garantias; os autores não se responsabilizam pelo uso indevido dos dados ou por bloqueios de conta/IP.
