# JOBS_ARCHITECTURE.md — Arquitetura do gerenciador de jobs de coleta

> Versão 1.0 · 2026-10-31
> Escopo: documenta a implementação real do `JobManager` (`server/jobs.py`) e seus
> endpoints em `server/app.py`. Nenhuma funcionalidade do scraper original foi
> alterada; apenas um wrapper controlado por API foi adicionado sobre o CLI
> existente (`main.py` motor v1 e `run_parallel.py` motor v2).

---

## 1. Visão geral

A "Central de Pesquisas e Coletas" adiciona uma segunda funcionalidade ao mapa de
exploração existente: o usuário pode **configurar, iniciar, acompanhar, cancelar e
consultar o histórico de coletas** diretamente pela interface web.

O scraper Python original continua sendo o único responsável pelo trabalho de
coleta. A camada web apenas:

1. valida os parâmetros recebidos do frontend,
2. dispara o comando Python original (subprocesso, sem `shell=True`),
3. registra o estado do job,
4. captura stdout/stderr em arquivo de log,
5. expõe tudo via endpoints REST,
6. libera o frontend para consultar o histórico e abrir o dataset no mapa.

---

## 2. Arquitetura do `JobManager`

Arquivo: `server/jobs.py`

### 2.1 Responsabilidades

| Responsabilidade | Como é feita |
|---|---|
| Ciclo de vida do job | Estados `aguardando → preparando → executando → finalizando → concluída/falhou/cancelada` |
| Execução do scraper | `subprocess.Popen([python, script, args...])`, sem `shell=True`, `cwd` fixo na raiz do repo |
| Captura de logs | stdout + stderr redirecionados para `out/_jobs/<id>.log` |
| Persistência | `out/_jobs/jobs.json` (escrita atômica via `tmp + os.replace`) |
| Concorrência | No máximo 1 processo por vez; fila de `aguardando` processada por monitor |
| Cancelamento | `terminate()` → `kill()` no processo (e filhos no Windows) |
| Recuperação | Ao iniciar, jobs não-terminais são marcados `falhou` (servidor reiniciou durante a execução) |

### 2.2 Componentes internos

```
JobManager
├── Job (dataclass) — registro completo de um job (id, engine, uf, termo, status, timestamps, saída, params)
├── _lock (threading.Lock) — protege _jobs, _current_proc, _current_job_id
├── _jobs (dict) — jobs em memória
├── _current_proc (subprocess.Popen) — processo do scraper em execução (1 por vez)
├── _current_job_id (str) — id do job vinculado ao processo corrente
├── _monitor_thread (daemon) — loop que consome a fila de aguardando a cada 1 s
└── _wait_process (thread por job) — aguarda saída do processo e atualiza estado
```

### 2.3 Fluxo de execução

```
POST /api/jobs
   │
   ▼
JobManager.criar() — valida parâmetros → grava job (aguardando) em jobs.json → retorna id
   │
   ├─ (se nenhum processo rodando) monitor consome a fila
   │     ▼
   │   _start_job_locked() — status = preparando → salva
   │     ▼
   │   constrói comando [python, script, args...] (validação de argumentos)
   │     ▼
   │   subprocess.Popen(cmd, stdout=log_file, stderr=STDOUT, cwd=repo_root)
   │     ▼
   │   status = executando → salva → thread _wait_process aguarda saída
   │           │
   │           ▼
   │     processo terminou → exit_code → concluída / falhou / cancelada
   │           │
   │           ▼
   │     _detectar_saida() — descobre out_dir pelo padrão de nome do scraper
   │     _contar_lugares() — conta lugares em _lugares_unicos.jsonl ou index.json
   │
   └─ (se processo rodando) fica na fila aguardando
```

### 2.4 Estados dos jobs

| Estado | Significado | Terminal? |
|---|---|---|
| `aguardando` | Criado, esperando vez na fila | Não |
| `preparando` | Processo prestes a iniciar | Não |
| `executando` | Scraper rodando | Não |
| `finalizando` | Processo terminou com saída 0; detecção de saída em curso | Não |
| `concluida` | Sucesso, saída detectada, lugares contados | Sim |
| `falhou` | Erro de parâmetro, falha ao iniciar processo, ou exit_code != 0 (exceto 130) | Sim |
| `cancelada` | Usuário solicitou cancelamento (terminate → kill) ou exit_code == 130 | Sim |

### 2.5 Detecção de saída (out_dir)

O `JobManager` tenta descobrir onde o scraper gravou a saída, olhando para o padrão
de nome de diretório que o scraper original usa:

- **v1 (`main.py`)**: `out/<UF>-<slug(cidade)>-<timestamp>/` — busca o diretório mais recente com esse prefixo.
- **v2 (`run_parallel.py`)**: `out/batch-<UF>-<slug(termo)>-v2/` — em multi-termo, `out/batch-<UF>-t1+t2-v2/` (ex.: `batch-SP-pizzaria+hamburgueria-v2`). Busca o diretório mais recente com esse prefixo.

Quando encontra, grava `job.out_dir` e conta lugares:
1. Se existir `_lugares_unicos.jsonl`, conta linhas (dados consolidados — fonte preferida).
2. Senão, se existir `index.json`, conta `lugares[]`.

---

## 3. Comandos e argumentos utilizados

O `JobManager` nunca inventa argumentos; espelha exatamente o que o scraper aceita.

### 3.1 Motor v1 — `main.py` (cidade única)

```
py -3.13 main.py --uf <UF> --cidade <cidade> --termo <termo> --scrolls N --detalhes N --sem-detalhes --debug
```

Argumentos enviados (sempre): `--uf`, `--cidade`, `--termo`, `--debug`.
Opcionais: `--scrolls`, `--detalhes`, `--sem-detalhes`.

### 3.2 Motor v2 — `run_parallel.py` (varredura por UF)

```
py -3.13 run_parallel.py --uf <UF> --termo <termo> [--cidades X] [--limite N] [--workers N] [--concurrency N] [--rate X] [--max-minutos X] [--extras X] [--refazer] [--consolidar] --debug
```

Argumentos enviados (sempre): `--uf`, `--termo`, `--debug`.
Em multi-termo, `--termo` recebe os termos separados por vírgula (ex.: `pizzaria,hamburgueria`) e a saída usa `batch-<UF>-t1+t2-v2`.
Opcionais: `--cidades`, `--limite`, `--workers`, `--concurrency`, `--rate`, `--max-minutos`, `--extras`, `--refazer`, `--consolidar`.

---

## 4. Validações dos parâmetros

Todas feitas no servidor (`server/jobs.py`), antes de qualquer subprocesso:

| Parâmetro | Regras |
|---|---|
| `engine` | Deve ser `"v1"` ou `"v2"` |
| `uf` | Obrigatória, exatamente 2 letras alfabéticas, deve existir em `estados.json` |
| `termo` | Obrigatório, 1–8 termos separados por vírgula, cada 1–100 caracteres (após strip); v1 aceita apenas 1 termo |
| `cidade` (v1) | Obrigatória, não vazia |
| `scrolls` | int ≥ 0 (opcional) |
| `detalhes` | int (opcional) |
| `sem_detalhes` | bool (opcional) |
| `cidades` (v2) | string não vazia ou null (opcional) |
| `limite` | int ≥ 1 (opcional) |
| `workers` | int ≥ 1 (opcional) |
| `concurrency` | int ≥ 1 (opcional) |
| `rate` | float ≥ 0.1 (opcional) |
| `max_minutos` | float ≥ 1.0 (opcional) |
| `extras` | string não vazia ou null (opcional; null = padrão do termo, ver `docs/CLI.md`) |
| `refazer` / `consolidar` | bool (opcional) |

Erros de validação retornam HTTP 422 com `{"detail": {"code": "param_invalid", "msg": "..."}}`.

---

## 5. Persistência do histórico

- Arquivo: `out/_jobs/jobs.json`
- Formato: array JSON de objetos `Job.to_dict()` (escrita atômica: grava `.json.tmp` + `os.replace`).
- Logs: `out/_jobs/<id>.log` (stdout+stderr do scraper, abertura em modo texto com `buffering=1`).
- Ao iniciar o servidor (`_recover_on_start`): jobs não-terminais são marcados `falhou` com erro `"servidor reiniciado durante a execução"`.
- `GET /api/jobs` retorna todos os jobs ordenados por `created_at` desc, com contagem total e flag `executando`.

---

## 6. Cancelamento

Endpoint: `POST /api/jobs/{id}/cancel`

Comportamento:
1. Se o job não existe → 404.
2. Se já estiver em estado terminal → retorna `ok: false`, não faz nada.
3. Se for o job corrente (processo vinculado): `terminate()` → (no Windows, encerra o processo e filhos), grava `cancelada`, retorna `ok: true`.
4. Se estiver na fila (`aguardando`): marca `cancelada` para que o monitor não o inicie, retorna `ok: true`.

**Importante**: um registro marcado como `cancelada` não significa necessariamente que o processo já encerrou; no Windows, `terminate()` encerra o processo Python e seus filhos, mas a confirmação final vem quando o thread `_wait_process` observa o exit_code (130 = interrompido).

---

## 7. Recuperação após reinicialização

Quando o servidor (re)inicia:
1. `_recover_on_start()` carrega `jobs.json`.
2. Qualquer job com status não-terminal (`aguardando`, `preparando`, `executando`, `finalizando`) é reclassificado como `falhou`, com `error = "servidor reiniciado durante a execução"` e `finished_at` preenchido.
3. O monitor é iniciado normalmente; a fila de `aguardando` (se sobrou alguma após a recuperação) é consumida.

Limitação: um processo de scraper em andamento no momento da reinicialização **não** é detectado como órfão (o PID é perdido); o job fica como `falhou` e os arquivos parciais em `out/` permanecem, mas não são limpos nem retomados.

---

## 8. Limitações conhecidas

| Limitação | Detalhe |
|---|---|
| 1 job por vez | `MAX_CONCORRENTE = 1`; não há suporte a múltiplas coletas simultâneas. |
| Sem progresso percentual | O scraper não expõe progresso mensurável; a UI mostra apenas estado + logs. |
| out_dir por heurística | O diretório de saída é descoberto por padrão de nome, não informado pelo scraper. |
| Processo órfão após reinicialização | PID perdido; job marcado `falhou`; processo em andamento continua solto no SO (até encerrar sozinho). |
| Logs sem rotação | Arquivo `out/_jobs/<id>.log` cresce ilimitadamente por job. |
| Sem autenticação | Endpoints de execução não têm controle de acesso; expô-los na rede requer camada externa. |
| Não reexecuta jobs falhados | Não há botão "tentar novamente"; o usuário cria um novo job. |

---

## 9. Como iniciar

### Backend (API)

```powershell
# Na raiz do repositório
py -3.13 server/serve.py --host 127.0.0.1 --port 8000
```

Ou diretamente com uvicorn:

```powershell
py -3.13 -m uvicorn server.app:app --port 8000
```

### Frontend

```powershell
cd web
npm run dev        # Vite dev server na :5173 (proxy /api → :8000)
npm run build      # build de produção em web/dist (servido pelo uvicorn em produção)
```

### Usando a Central de Pesquisas

1. Abra a aplicação web.
2. Na barra de navegação, clique em **"Nova pesquisa"** (funcionalidade separada de "Explorar empresas").
3. Preencha as 4 etapas: **Localização** (estado, cidade/UF), **O que pesquisar** (termo), **Avançado** (parâmetros opcionais), **Revisão**.
4. Clique em **"Iniciar coleta"**. O job é criado com status `aguardando`.
5. A tela muda para execução: acompanhe estado, duração, logs e quantidade coletada.
6. Quando concluída, o novo dataset aparece automaticamente na listagem de `Explorar empresas` (descoberta existente de `out/`).
7. Abra o resultado diretamente no mapa.

---

## 10. Arquivos envolvidos

| Arquivo | Papel |
|---|---|
| `server/jobs.py` | JobManager, Job, estados, construção de comandos, validações |
| `server/app.py` | Endpoints `/api/jobs`, `/api/jobs/{id}`, `/api/jobs/{id}/logs`, `/api/jobs/{id}/cancel`, `/api/estados` |
| `server/schemas.py` | Modelos Pydantic `JobCreate`, `Job`, `JobList`, `JobLogs`, `JobCancel`, `Estado`, `EstadosResponse` |
| `server/serve.py` | Inicialização local (porta, host, out dir alternativo) |
| `server/tests/test_jobs.py` | 13 testes (mocks de Popen, nunca executa scraper real) |
| `web/src/api/types.ts` | Tipos TS `Job`, `JobCreate`, `JobList`, `JobLogs`, `JobCancel`, `Estado`, `EstadosResponse` |
| `web/src/api/client.ts` | Métodos `criarJob`, `jobs`, `job`, `jobLogs`, `cancelarJob`, `estados` |
| `web/src/hooks/queries.ts` | Hooks `useJobs`, `useJob`, `useJobLogs`, `useEstados` |
| `web/src/state/jobs.ts` | Store Zustand `ColetaState` (aba, job acompanhado, aviso) |
| `web/src/components/jobs/` | `CentralColetas`, `JobForm`, `ExecucaoColeta`, `HistoricoColetas`, `JobCard`, `JobList`, `JobStatusBadge` |
| `web/src/App.tsx` | Navegação "Explorar empresas / Nova pesquisa" |
