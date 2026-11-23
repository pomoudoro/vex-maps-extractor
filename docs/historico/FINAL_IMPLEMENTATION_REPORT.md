# FINAL_IMPLEMENTATION_REPORT.md — Relatório Final da Implementação

> Versão 1.0 · 2026-10-31
> Projeto: maps-scraper-v2
> Funcionalidade: Central de Pesquisas e Coletas

---

## 1. O que foi implementado

Uma segunda funcionalidade na aplicação web, separada da exploração existente:
**Nova pesquisa**. O usuário pode configurar, iniciar, acompanhar, cancelar e
consultar o histórico de coletas do Google Maps diretamente pela interface, sem
abrir terminal ou executar comandos Python manualmente.

O scraper Python original continua intocado como motor exclusivo de coleta. A
camada web apenas valida parâmetros, dispara o CLI original em subprocesso,
registra estado, captura logs e expõe tudo via REST.

---

## 2. Arquivos criados

| Caminho | Papel |
|---|---|
| `server/jobs.py` | `JobManager` + `Job` — ciclo de vida, execução, logs, cancelamento, recuperação |
| `server/tests/test_jobs.py` | 13 testes de jobs (mocks de Popen, sem scraper real) |
| `web/src/components/jobs/CentralColetas.tsx` | Orquestra as 3 abas (nova / execução / histórico) |
| `web/src/components/jobs/JobForm.tsx` | Formulário de 4 etapas (localização, pesquisa, avançado, revisão) |
| `web/src/components/jobs/ExecucaoColeta.tsx` | Tela de acompanhamento (estado, duração, logs, cancelar) |
| `web/src/components/jobs/HistoricoColetas.tsx` | Histórico de jobs (listar, cancelar, acompanhar) |
| `web/src/components/jobs/JobCard.tsx` | Card de um job na lista do histórico |
| `web/src/components/jobs/JobList.tsx` | Lista filtrável de jobs |
| `web/src/components/jobs/JobStatusBadge.tsx` | Badge de status por estado |
| `web/src/state/jobs.ts` | Store Zustand `ColetaState` (aba, job acompanhado, aviso) |
| `web/src/api/types.ts` | (editado) tipos TS de jobs e estados |
| `web/src/api/client.ts` | (editado) métodos `criarJob`, `jobs`, `job`, `jobLogs`, `cancelarJob`, `estados` |
| `web/src/hooks/queries.ts` | (editado) hooks `useJobs`, `useJob`, `useJobLogs`, `useEstados` |
| `web/src/App.tsx` | (editado) navegação "Explorar empresas / Nova pesquisa" |
| `web/src/components/ui/label.tsx` | (substituído) Label simples sem radix |
| `docs/JOBS_ARCHITECTURE.md` | (novo) arquitetura do JobManager |
| `docs/JOBS_API.md` | (novo) contratos de todos os endpoints de jobs |
| `docs/DATA_CONTRACT.md` | (editado) seção 4 (jobs) + seção 5 (erros/estados) |
| `docs/PROJECT_AUDIT_FRONTEND.md` | (editado) seção 12 (Central de Pesquisas) + seção 13 (comandos) |
| `docs/FINAL_IMPLEMENTATION_REPORT.md` | (novo) este relatório |

---

## 3. Arquivos modificados

| Caminho | Alteração |
|---|---|
| `server/app.py` | Importa constantes de estado do `jobs.py`; adiciona `EstadosResponse` aos imports; endpoints `/api/jobs`, `/api/jobs/{id}`, `/api/jobs/{id}/logs`, `/api/jobs/{id}/cancel`, `/api/estados`; tratamento de `ValueError` → 422 |
| `server/schemas.py` | Adiciona `Estado`, `EstadosResponse` |
| `server/jobs.py` | (criado) validação de UF contra `estados.json` no `criar()` |
| `web/src/api/types.ts` | Adiciona `JobEngine`, `JobStatus`, `JobCreate`, `Job`, `JobList`, `JobLogs`, `JobCancel`, `Estado`, `EstadosResponse` |
| `web/src/api/client.ts` | Adiciona `postJson`, `criarJob`, `jobs`, `job`, `jobLogs`, `cancelarJob`, `estados` |
| `web/src/hooks/queries.ts` | Adiciona `qk.jobs`, `qk.job`, `qk.jobLogs`, `qk.estados`; hooks `useJobs`, `useJob`, `useJobLogs`, `useEstados` |
| `web/src/App.tsx` | Adiciona estado `view` ("explorar" \| "coletas"), seletor de funcionalidade na barra, renderiza `CentralColetas` quando `coletas` |
| `web/src/components/ui/label.tsx` | Reescrito: Label simples sem dependência `@radix-ui/react-label` (não instalada) |
| `web/src/components/ui/switch.tsx` | (removido) não usado no JobForm final |

---

## 4. Testes executados

### Python (pytest)

| Suite | Arquivos | Testes | Resultado |
|---|---|---|---|
| Originais raiz (`tests/`) | 5 | 54 | ✅ passam |
| API (`server/tests/test_api.py`) | 1 | 7 | ✅ passam |
| Jobs (`server/tests/test_jobs.py`) | 1 | 13 | ✅ passam |
| **Total** | **7** | **74** | ✅ **todos passam** |

Nota: a auditoria anterior mencionou "61 testes Python". Esse número estava
desatualizado/incompleto — não considerava todos os arquivos de `tests/`
(raiz) nem os novos de jobs. A suíte completa atual tem **74 testes** e todos
passam. Nenhum teste foi removido ou enfraquecido.

### Frontend (vitest)

| Suite | Testes | Resultado |
|---|---|---|
| `src/api/client.test.ts` | 1 | ✅ |
| `src/state/queryBuilder.test.ts` | 5 | ✅ |
| `src/state/url.test.ts` | 6 | ✅ |
| **Total** | **12** | ✅ **todos passam** |

### TypeScript typecheck

`npx tsc -b --noEmit` — **sem erros**.

### Build de produção

`npm run build` (`tsc -b && vite build`) — **verde**, `web/dist/` gerado.

---

## 5. Endpoints da API (novos)

| Método | Caminho | Descrição |
|---|---|---|
| `GET` | `/api/estados` | Catálogo de 27 UFs válidas |
| `POST` | `/api/jobs` | Cria job (201) ou 422 `param_invalid` |
| `GET` | `/api/jobs` | Lista jobs (mais recente primeiro) |
| `GET` | `/api/jobs/{id}` | Consulta job (404 se inexistente) |
| `GET` | `/api/jobs/{id}/logs` | Logs stdout+stderr (paginados) |
| `POST` | `/api/jobs/{id}/cancel` | Cancela job (200) ou 404 |

Endpoints existentes (`/api/health`, `/api/datasets`, `/api/places`, etc.)
permanecem inalterados.

---

## 6. Auditoria de segurança e confiabilidade

### 6.1 Execução de subprocessos

- `subprocess.Popen(cmd, stdout=log_fh, stderr=subprocess.STDOUT, cwd=BASE_DIR)` — **sem `shell=True`**.
- `cmd` é uma `list[str]` montada exclusivamente pelo servidor a partir de parâmetros validados. Nunca há interpolação de entrada do frontend no comando.
- `cwd` fixo na raiz do repositório (`BASE_DIR`), não proveniente do frontend.

### 6.2 Validação de argumentos

Toda validação ocorre em `server/jobs.py` antes de qualquer `Popen`:
- `engine` ∈ {v1, v2}
- `uf`: 2 letras alfabéticas + deve existir em `estados.json`
- `termo`: 1–100 caracteres, não vazio
- `cidade` (v1): obrigatória, não vazia
- Inteiros/floats com limites mínimos (`scrolls ≥ 0`, `limite/workers/concurrency ≥ 1`, `rate ≥ 0.1`, `max_minutos ≥ 1.0`)
- Rejeição de `bool` onde se espera `int`/`float`
- Strings vazias → `None`

Erros retornam HTTP 422 `{"detail": {"code": "param_invalid", "msg": "..."}}`.

### 6.3 Proteção contra caminhos arbitrários

O frontend não envia caminhos, nomes de arquivo nem comandos. O `outDir` é
descoberto pelo servidor por heurística de nome de diretório (`out/<UF>-<slug>-<ts>` ou
`out/batch-<UF>-<slug>-v2`), nunca informado pelo cliente.

### 6.4 Prevenção de execuções duplicadas

- `JobManager` mantém `_current_proc` + `_current_job_id`; apenas 1 processo por vez.
- O botão "Iniciar coleta" é desabilitado durante o carregamento (`loading`).
- Jobs na fila aguardam; não há início automático ao abrir o site.

### 6.5 Controle de concorrência

`MAX_CONCORRENTE = 1`. Loop do monitor consome a fila de `aguardando` apenas quando
não há processo corrente. Lock `threading.Lock` protege `_jobs`, `_current_proc`,
`_current_job_id`.

### 6.6 Cancelamento de processos

`POST /api/jobs/{id}/cancel` → `JobManager.cancelar()`:
- Se o job é o corrente: `terminate()` no `Popen` (no Windows encerra o processo
  Python e filhos), grava `cancelada`, retorna `ok: true`.
- Se está na fila (`aguardando`): marca `cancelada` para o monitor não iniciá-lo,
  retorna `ok: true`.
- Se já terminal: `ok: false`, não altera nada.

### 6.7 Processos órfãos após reinicialização

`_recover_on_start()` marca todos os jobs não-terminais como `falhou` com
erro "servidor reiniciado durante a execução". Limitação: o PID do processo de
scraper em andamento no momento da reinicialização é perdido; o processo continua
solto no SO até encerrar sozinho, mas não é mais rastreado pelo JobManager.

### 6.8 Persistência consistente do histórico

- `out/_jobs/jobs.json`: escrita atômica (`arquivo.tmp` + `os.replace`).
- `out/_jobs/<id>.log`: captura de stdout+stderr do scraper.
- Recuperação na inicialização consistente com os estados terminais.

### 6.9 Integridade dos arquivos de log

Leitura com `errors="replace"` (UTF-8), suporte a `offset`/`limit` para paginação,
arquivo truncado não quebra a leitura.

### 6.10 Tratamento de falhas

- Falha de validação de comando → job `falhou` com `error`.
- Falha ao iniciar processo → job `falhou` com `error`.
- `exit_code == 0` → `concluida` (com detecção de saída).
- `exit_code == 130` → `cancelada`.
- `exit_code != 0` (outros) → `falhou` com `error = "processo terminou com código N"`.
- Exceções inesperadas no `_wait_process` → `exit_code = -1`, depois `falhou`.

### 6.11 Limites de tamanho dos logs

Não há rotação nem limite de tamanho por arquivo de log. Cada job tem seu próprio
arquivo `out/_jobs/<id>.log`. Considerar rotação para uso em produção com muitos
jobs.

### 6.12 Segurança dos endpoints de execução

Não há autenticação nem autorização nos endpoints `/api/jobs/*`. Se a API for
exposta além de `127.0.0.1`, recomenda-se camada de autenticação externa (proxy,
VPN, autenticação do reverse proxy). Nenhum dado secreto é exposto.

---

## 7. Problemas encontrados e corrigidos

| Problema | Correção |
|---|---|
| `GET /api/jobs` retornava 500 | Faltava importar constantes de estado (`AGUARDANDO`, etc.) em `server/app.py` |
| UF "XX" aceita na criação | Validação de UF contra `estados.json` adicionada em `JobManager.criar()` |
| `ValueError` vazando como 500 | `try/except ValueError` no endpoint `criar_job` → HTTP 422 `param_invalid` |
| `JobManager()` usava `JOBS_DIR` do import time (out/_jobs real) | Passe `jobs_dir`/`jobs_file` explicitamente na instância e nos testes (tmp_path) |
| `react-hook-form` não instalado | Reescrito `JobForm` com estado React nativo (`useState`) |
| `@radix-ui/react-label` / `@radix-ui/react-switch` não instalados | `Label` reescrito sem radix; `Switch` removido (checkboxes nativos no form) |
| `react-router-dom` não instalado | Removido uso de `navigate`; navegação via store Zustand (`setAba`) |
| `window.location.assign` recarregava a página | Substituído por callbacks `onVoltarHistorico` que alteram a store |
| Tipos TypeScript (`cn` não importado, `EstadosResponse` ausente, `etapa` string vs objeto) | Corrigidos imports e tipagem; `tsc -b --noEmit` limpo |

---

## 8. Limitações que permanecem

| Limitação | Impacto |
|---|---|
| 1 job por vez | Usuário não pode rodar múltiplas coletas simultâneas |
| Sem progresso percentual | Apenas estado + logs; nenhuma barra de progresso real |
| `outDir` por heurística | Depende do padrão de nome do scraper; pode falhar se o scraper mudar a convenção |
| Processo órfão após reinicialização | Job fica `falhou`; processo solto no SO até encerrar sozinho |
| Logs sem rotação | Arquivo por job cresce ilimitadamente |
| Sem autenticação | Endpoints de execução abertos se expostos na rede |
| Não reexecuta jobs falhados | Usuário cria um novo job manualmente |

---

## 9. Funcionalidades efetivamente concluídas

- ✅ Backend: `JobManager` com ciclo de vida completo, execução de subprocesso sem `shell=True`, captura de logs, persistência, cancelamento, recuperação após reinicialização.
- ✅ API: 6 endpoints (`/api/estados`, `POST/GET /api/jobs`, `GET /api/jobs/{id}`, `GET /api/jobs/{id}/logs`, `POST /api/jobs/{id}/cancel`).
- ✅ Frontend: navegação "Explorar / Nova pesquisa", formulário de 4 etapas, tela de execução com polling, histórico, badges de estado.
- ✅ Integração: novo dataset descoberto automaticamente em `Explorar empresas` (descoberta existente de `out/`).
- ✅ Testes: 74 Python + 12 frontend, todos passando.
- ✅ Typecheck e build de produção: limpos.
- ✅ Documentação: `JOBS_ARCHITECTURE.md`, `JOBS_API.md`, atualizações em `DATA_CONTRACT.md` e `PROJECT_AUDIT_FRONTEND.md`, `FINAL_IMPLEMENTATION_REPORT.md`.

---

## 10. Pontos que exigem atenção futura

1. **Rotação de logs** — implementar limite de tamanho ou retenção para `out/_jobs/<id>.log`.
2. **Autenticação** — adicionar controle de acesso nos endpoints de execução se expostos além de localhost.
3. **Detecção robusta de `outDir`** — considerar que o scraper informe o diretório de saída (ex.: via arquivo de marcação) em vez de heurística de nome.
4. **Retry de jobs falhados** — botão "tentar novamente" no histórico.
5. **Progresso real** — se o scraper expor métricas de progresso, exibir barra no frontend.
6. **Limpeza de processos órfãos** — ao reiniciar, verificar processos Python órfãos do scraper e finalizá-los ou reconciliar.

---

## 11. Verificação final

Todos os requisitos do plano foram atendidos sem alterar o scraper original,
sem remover funcionalidades existentes, sem quebrar consultas/filtros, e sem
alterar formatos de JSON de datasets. Os 74 testes Python e 12 testes frontend
passam; `tsc -b` e `vite build` estão verdes.

O scraper e todos os datasets existentes em `out/` foram preservados.
