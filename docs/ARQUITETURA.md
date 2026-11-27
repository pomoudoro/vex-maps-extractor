# Arquitetura

[← voltar ao README](../README.md)

Como o projeto está organizado e como cada parte funciona por dentro.

## Visão geral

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

## Como funciona

1. **Template** (`maps_v2/template.py`): abre a busca da capital no Chrome e captura uma URL `/search?tbm=map` com paginação. A cada consulta, troca `q`, viewport (`!1d/!2d/!3d`) e offset (`!8i`), sem tocar no DOM.
2. **Varredura** (`collector.py`): para cada município, busca `<termo> em <cidade>, <UF>, Brasil` e pagina de 20 em 20 até a lista acabar. Se vierem menos de 40 lugares, roda as consultas extras.
3. **Fila** (`store.py`): SQLite em WAL com claim atômico e lease. Com `--workers N`, um supervisor vigia os processos; se um cair, devolve as cidades dele para a fila, fecha o Chrome e reinicia.
4. **Tiling** (`tiling.py`): consulta sem o nome da cidade respeita o viewport. Pega o polígono do município no IBGE e cobre a área com tiles; tile cheio é dividido em 4.
5. **Consolidação** (`consolidate.py`): dedupe por `place_id`, atribuição de `cidade_principal` pelo endereço, recorte pelo termo (`_filtrados`), cobertura de campos e diff com a v1.
6. **Web** (`server/` + `web/`): a API normaliza v1/v2 para o modelo `Place`; a SPA consulta facetas, lista e mapa. A aba **Nova pesquisa** usa o `JobManager` para rodar o CLI em subprocesso e acompanhar logs.

## Componentes

### Motor v1 — DOM

- `main.py`: coleta interativa de uma cidade, rolando a lista do Maps e interceptando as respostas `/search?tbm=map`.
- `batch.py`: versão em lote por UF, com checkpoint por cidade, pausa entre cidades, consolidação em CSV/JSONL e parada segura em captcha/bloqueio.
- Limitação conhecida: a lista DOM satura em torno de ~120 lugares por cidade; para cidades grandes, use o motor v2 com tiling.

### Motor v2 — endpoint JSON

- `run_parallel.py` + `maps_v2/`: consulta o endpoint JSON diretamente, sem tocar no DOM.
- Fila em **SQLite WAL** com claim atômico e lease; retomada após Ctrl+C, queda de energia ou bloqueio.
- `--concurrency` fetches simultâneos por worker, `--workers` processos Chrome e token bucket global (`--rate`).
- Retry/backoff e detecção de bloqueio (código de saída `42`, checkpoint preservado).
- **Consultas extras** automáticas quando a consulta principal traz menos de 40 lugares.

### Tiling por quadtree

- Para cidades com muitos lugares, o motor baixa o polígono do município na API de malhas do IBGE (cache em `malhas/`).
- Cobre a área com tiles de 12 km; tile que devolve 100+ lugares é dividido em 4, até 1,5 km.
- Lugares já encontrados em qualquer cidade contam como repetidos, então o tile para de paginar cedo.
- Orçamento de requisições por cidade por sessão (`--tiling-max-req`).

### Consolidação e auditoria

- Dedupe por `place_id`, atribuição de `cidade_principal` pelo endereço, recorte pelo termo (`_filtrados`; pizzaria mantém também `_pizzarias`) e cobertura de campos.
- `verify.py`: auditoria de checkpoint, integridade das pastas, totais, duplicação, cobertura e comparação com a v1 (`--strict`, `--parcial`).
- Saídas em CSV e JSONL, além de `_resumo.json`, `_diff-v1-v2.csv` e métricas por requisição.

### Plataforma web

- **API FastAPI** (`server/`) somente leitura sobre `out/`, com normalização de registros v1/v2 para um modelo `Place`.
- **SPA React + TypeScript + Vite + MapLibre** (`web/`) com:
  - seletor de dataset;
  - busca livre por nome, endereço, bairro e categoria;
  - facetas e filtros combinados;
  - lista paginada, ordenação e detalhe do lugar;
  - mapa sincronizado com a lista e a área visível;
  - estado da consulta refletido na URL (compartilhável).

### Central de Coletas (Nova pesquisa)

- `server/jobs.py` (`JobManager`) executa o CLI original em subprocesso, **sem `shell=True`**.
- Formulário em 6 etapas: Descoberta, Motor, Localização, Pesquisa, Configurações e Revisão & Execução.
- Ciclo de vida: `aguardando → preparando → executando → finalizando → concluída/falhou/cancelada`.
- Histórico persistido em `out/_jobs/jobs.json`, logs por job em `out/_jobs/<id>.log`.
- Cancelamento, acompanhamento em tempo real e descoberta automática do dataset gerado.
- Apenas **1 job por vez**; jobs em excesso entram na fila.

## Estrutura do repositório

```text
instalar.bat                instalação em 1 clique (chama scripts/instalar.ps1)
iniciar.bat                 abre a interface (chama scripts/iniciar.ps1)
main.py                     menu interativo e motor v1 (cidade única)
batch.py                    motor v1 em lote por UF
run_parallel.py             entrada do motor v2
verify.py                   auditoria dos resultados
diff.py                     CLI do diff entre duas coletas
merge.py                    CLI do merge de coletas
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
  dataset.py                leitor único dos datasets v1 e v2
  diff.py, merge.py         diff e merge por identidade de lugar
  alerta.py                 alerta pós-coleta contra uma baseline
  enrich.py                 enriquecimento de contatos pelos sites
  enrich_cache.py           cache SQLite do enriquecimento
  extract_contacts.py       extração de e-mail/redes/telefone do HTML
  fetch.py                  cliente HTTP do enriquecimento
  geo.py, util.py
server/
  app.py                    API FastAPI (datasets + jobs)
  datasource.py             descoberta e cache dos datasets em out/
  query.py                  filtros, facetas, busca e municípios
  jobs.py                   JobManager (subprocesso, logs, cancelamento)
  enrich_jobs.py            jobs de enriquecimento de contatos
  schemas.py                modelos Pydantic
  serve.py                  entrada local (host/porta/out)
  tests/                    testes da API, jobs e recuperação
web/
  src/                      SPA React + TypeScript + MapLibre
  package.json              dependências e scripts
scripts/
  instalar.ps1              verifica requisitos, cria .venv, baixa IBGE, gera web/dist
  iniciar.ps1               sobe a API servindo a interface e abre o navegador
  setup_dados.py            baixa/gera os dados do IBGE
  dev-up.ps1                sobe API + Vite
  dev-down.ps1              encerra os serviços
  dev-status.ps1            verifica saúde dos serviços
tests/                      testes do scraper + fixtures reais
exemplos/                   6 scripts .ps1 + 3 scripts Python comentados
docs/
  GUIA_DO_USUARIO.md        todas as escolhas de uma coleta + checklist
  CLI.md                    referência da linha de comando
  ARQUITETURA.md            este documento
  API.md                    endpoints HTTP
  DESENVOLVIMENTO.md        ambiente de dev, testes e CI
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

## Limitações conhecidas

- **Google limita por IP.** Mantenha `--rate` em torno de `2.5` e rode sempre um canário (`--cidades`/`--limite`) antes de uma UF inteira. Em bloqueio, o motor para com código `42` e preserva o checkpoint.
- **Termos de Serviço e LGPD.** Os dados são coletados de páginas públicas do Google Maps; o uso é de responsabilidade de quem executa. Respeite os Termos de Serviço do Google e a LGPD ao armazenar/compartilhar dados de empresas e pessoas.
- **Ranking variável.** Duas varreduras completas diferem em ~3% dos places.
- **Windows-first.** O fluxo depende do Chrome do sistema e de perfis locais; não foi testado em Linux/macOS.
- **1 job por vez.** O `JobManager` tem `MAX_CONCORRENTE = 1`.
- **Sem autenticação.** A API foi feita para uso local. Se for exposta, use proxy/VPN/autenticação.
- **Logs sem rotação.** Cada job grava seu próprio `out/_jobs/<id>.log`, sem limite de tamanho.
- **Processo órfão após reinício.** Um job em execução no momento do restart é marcado como `falhou`; o processo solto no SO pode continuar até terminar sozinho.
- **`out_dir` por heurística.** O `JobManager` descobre a pasta de saída pelo padrão de nome do scraper; mudanças nessa convenção exigem ajuste.
- **Dados não versionados.** `out/`, `old_out/`, `malhas/` e os `municipios*.json` ficam fora do Git. Rode `instalar.bat` (ou `scripts/setup_dados.py`) após o clone.
