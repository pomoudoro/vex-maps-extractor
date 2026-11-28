# API HTTP

[← voltar ao README](../README.md)

A API FastAPI sobe junto com a interface (`iniciar.bat` ou `server/serve.py`).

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
| `GET` | `/api/datasets/{id}/verificar` | Auditoria só de leitura da coleta (checagens em linguagem simples). |
| `GET` | `/api/datasets/{id}/enriquecer/previa` | Quantos lugares/sites a busca de e-mails visitaria e o tempo estimado (aceita os filtros de `/places` com `somente_filtrados=true`). |
| `POST` | `/api/datasets/{id}/enriquecer` | Inicia a busca de e-mails (`escopo`, `workers`, `maxSites`, `ttlDias`, `maxPaginas`, `somenteFiltrados` + filtros na query). |
| `GET` | `/api/diff?antes=&depois=` | Diff entre dois datasets (novos, removidos, alterados, iguais). |
| `POST` | `/api/merge` | Cria um dataset mesclado a partir de 2+ ids (nunca sobrescreve). |
| `GET` | `/api/municipios?q=&uf=&limit=` | Autocomplete de municípios (IBGE); `uf` aceita CSV (`SP,RJ`). |
| `GET` | `/api/estados` | Catálogo de 27 UFs (região e contagem de municípios). |
| `GET` | `/api/catalogo` | Catálogo de segmentos (`lista.json`). |
| `POST` | `/api/jobs` | Cria um job de coleta (aceita `avancado`, `baseline` e `alertaMinimo`). |
| `GET` | `/api/jobs` | Lista jobs (mais recente primeiro). |
| `GET` | `/api/jobs/{id}` | Consulta um job. |
| `GET` | `/api/jobs/{id}/logs` | Logs do job (paginados por `offset`/`limit`). |
| `POST` | `/api/jobs/{id}/cancel` | Cancela um job. |
| `POST` | `/api/jobs/{id}/continuar` | Cria um novo job V2 no mesmo `out` de um job terminal (`falhou`/`cancelada`/`interrompida`/`desconhecido`). |

Os metadados de dataset expõem `alertas` quando a coleta trouxe `_alertas.json` (`--baseline`), com `baseline`, `resumo`, `total` e `disparado`; sem o arquivo o campo é `null`.

O contrato completo está em [`DATA_CONTRACT.md`](DATA_CONTRACT.md) e os jobs em [`JOBS_API.md`](JOBS_API.md).
