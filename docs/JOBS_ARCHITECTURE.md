# JOBS_ARCHITECTURE.md — Arquitetura do gerenciador de jobs de coleta

> Versão 1.1 · 2026-11-27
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
| Recuperação | Ao iniciar, jobs não-terminais cujo processo não pode ser confirmado são marcados `interrompida` com o motivo em `error` |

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
   │           │
   │           ▼
   │     se completar_tiling e fase=varredura → cria job de tiling (aguardando)
   │     no mesmo out_base e grava proximo_job_id; o job de tiling roda com --tiling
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
| `interrompida` | Servidor reiniciou e o processo não pôde ser confirmado; motivo em `error` | Sim |
| `desconhecido` | Status válido e aceito por `continuar`; a recuperação atual grava `interrompida` porque sempre classifica o motivo | Sim |

### 2.5 Detecção de saída (out_dir)

O `JobManager` tenta descobrir onde o scraper gravou a saída, olhando para o padrão
de nome de diretório que o scraper original usa:

- **v1 (`main.py`)**: `out/<UF>-<slug(cidade)>-<timestamp>/` — busca o diretório mais recente com esse prefixo.
- **v2 (`run_parallel.py`)**: `out/batch-<UF>-<slug(termo)>-v2/` — em multi-termo, `out/batch-<UF>-t1+t2-v2/` (ex.: `batch-SP-pizzaria+hamburgueria-v2`). Busca o diretório mais recente com esse prefixo.

Quando encontra, grava `job.out_dir` e conta lugares:
1. Se existir `_lugares_unicos.jsonl`, conta linhas (dados consolidados — fonte preferida).
2. Senão, se existir `index.json`, conta `lugares[]`.

### 2.6 Tiling encadeado

`completar_tiling` (aceito também como `completarTiling` no JSON) só é válido
para o motor v2 e um único termo; o v1 ou multi-termo retorna 422.

1. O job criado é a **varredura** (`fase = "varredura"`) e roda **sem** `--tiling`.
2. Ao terminar com `exit_code == 0`, o servidor cria um segundo job
   `fase = "tiling"`, `status = "aguardando"`, `origem_id` = id da varredura,
   mesmo `out_base` e mesmos parâmetros (sem `refazer`/`completar_tiling`).
3. A varredura recebe `proximo_job_id` = id do job de tiling e termina `concluida`.
4. O job de tiling entra na fila normal e seu comando inclui `--tiling`.
5. Se a criação do encadeado falhar, a varredura termina `falhou` com
   `error = "falha ao criar job de tiling: ..."` e `proximo_job_id` fica nulo.

O servidor **nunca** envia `--consolidar`; a consolidação é feita pelo próprio
`run_parallel.py` ao fim de cada passada.

---

## 3. Comandos e argumentos utilizados

O `JobManager` nunca inventa argumentos; espelha exatamente o que o scraper aceita.

### 3.1 Motor v1 — `main.py` (cidade única)

```
.venv\Scripts\python.exe main.py --uf <UF> --cidade <cidade> --termo <termo> --scrolls N --detalhes N --sem-detalhes --debug
```

Argumentos enviados (sempre): `--uf`, `--cidade`, `--termo`, `--debug`.
Opcionais: `--scrolls`, `--detalhes`, `--sem-detalhes`.

### 3.2 Motor v2 — `run_parallel.py` (varredura por UF)

```
.venv\Scripts\python.exe run_parallel.py --uf <UF> --termo <termo> [--cidades X] [--limite N] [--workers N] [--concurrency N] [--rate X] [--max-minutos X] [--extras X] [--refazer] [--tiling] --debug
```

Argumentos enviados (sempre): `--uf`, `--termo`, `--debug`.
Em multi-termo, `--termo` recebe os termos separados por vírgula (ex.: `pizzaria,hamburgueria`) e a saída usa `batch-<UF>-t1+t2-v2`.
Opcionais: `--cidades`, `--limite`, `--workers`, `--concurrency`, `--rate`, `--max-minutos`, `--extras`, `--refazer`, `--tiling` (somente no job `fase = "tiling"`). O servidor não envia `--consolidar`.

---

## 4. Validações dos parâmetros

Todas feitas no servidor (`server/jobs.py`), antes de qualquer subprocesso:

| Parâmetro | Regras |
|---|---|
| `engine` | Deve ser `"v1"` ou `"v2"` |
| `uf` | Obrigatória, 1–120 chars: sigla (`SP`), nome de estado (`São Paulo`), CSV (`SP,RJ`), região (`N`/`norte`, `NE`/`nordeste`, `S`/`sul`, `CO`/`centro-oeste`/`centrooeste`, `sudeste`) ou `all` (27 UFs). `SE` é Sergipe e tem precedência sobre a região Sudeste. v1 aceita apenas uma UF |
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
| `refazer` / `completar_tiling` | bool (opcional); `completar_tiling` só no v2 e com 1 termo |

Erros de validação retornam HTTP 422 com `{"detail": {"code": "param_invalid", "msg": "..."}}`.

---

## 5. Persistência do histórico

- Arquivo: `out/_jobs/jobs.json`
- Formato: array JSON de objetos `Job.to_dict()` (escrita atômica: grava `.json.tmp` + `os.replace`).
- Logs: `out/_jobs/<id>.log` (stdout+stderr do scraper, abertura em modo texto com `buffering=1`).
- Ao iniciar o servidor (`_recover_on_start`): jobs não-terminais cujo processo não pode ser confirmado são marcados `interrompida`, com o motivo em `error` (ex.: `"processo inexistente"`, `"identidade do processo impossível de confirmar"`).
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

### 6.1 Continuar

Endpoint: `POST /api/jobs/{id}/continuar`

Cria um novo job `aguardando` (novo id, mesmo `out_base` e parâmetros,
`refazer=false`, `origem_id` = job antigo, `fase` preservada) e retorna 201 com
o `Job`. `completar_tiling` só é preservado quando o job antigo era
`fase="varredura"`. O job antigo não é alterado.

- Só motor v2.
- Só status terminais `falhou`, `cancelada`, `interrompida`, `desconhecido`.
- `out_base` precisa existir.
- 404 `not_found` se o job não existe; 422 `param_invalid` nas demais violações.

---

## 7. Recuperação após reinicialização

Quando o servidor (re)inicia:
1. `_recover_on_start()` carrega `jobs.json`.
2. Para cada job com status não-terminal (`aguardando`, `preparando`, `executando`, `finalizando`), `_processo_valido` tenta confirmar o processo (PID, executável, linha de comando e cwd).
3. Se o processo for confirmado vivo, o acompanhamento é retomado (`_monitor_recovered`).
4. Se não for confirmável, o job vira `interrompida`, com o motivo em `error` (ex.: `"processo inexistente"`) e `finished_at` preenchido.
5. O monitor é iniciado normalmente; a fila de `aguardando` (se sobrou alguma após a recuperação) é consumida.

Limitação: quando o processo não pode ser confirmado, o job fica como `interrompida` e os arquivos parciais em `out/` permanecem, mas não são limpos nem retomados automaticamente; use `POST /api/jobs/{id}/continuar` (v2) ou o mesmo comando do CLI com o mesmo `--out`.

---

## 8. Limitações conhecidas

| Limitação | Detalhe |
|---|---|
| 1 job por vez | `MAX_CONCORRENTE = 1`; não há suporte a múltiplas coletas simultâneas. |
| Sem progresso percentual | O scraper não expõe progresso mensurável; a UI mostra apenas estado + logs. |
| out_dir por heurística | O diretório de saída é descoberto por padrão de nome, não informado pelo scraper. |
| Processo órfão após reinicialização | O processo é verificado por PID/executável/linha de comando/cwd; se não for confirmável, o job vira `interrompida`; se sobreviver, o acompanhamento é retomado. |
| Logs sem rotação | Arquivo `out/_jobs/<id>.log` cresce ilimitadamente por job. |
| Sem autenticação | Endpoints de execução não têm controle de acesso; expô-los na rede requer camada externa. |
| Continuar só no v2 | O botão "Continuar" aparece para jobs v2 terminais (`falhou`/`cancelada`/`interrompida`/`desconhecido`); o servidor exige `out_base` existente e devolve 422 se ele não existir. v1 exige criar um novo job. |

---

## 9. Como iniciar

### Backend (API)

```powershell
# Na raiz do repositório
.venv\Scripts\python.exe server/serve.py --host 127.0.0.1 --port 8000
```

Ou diretamente com uvicorn:

```powershell
.venv\Scripts\python.exe -m uvicorn server.app:app --port 8000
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
3. Preencha as 4 etapas: **Localização** (UFs, regiões e municípios), **O que pesquisar** (termo), **Avançado** (parâmetros opcionais), **Revisão**.
4. Clique em **"Iniciar coleta"**. O job é criado com status `aguardando`.
5. A tela muda para execução: acompanhe estado, duração, logs e quantidade coletada.
6. Quando concluída, o novo dataset aparece automaticamente na listagem de `Explorar empresas` (descoberta existente de `out/`).
7. Abra o resultado diretamente no mapa.

---

## 10. Arquivos envolvidos

| Arquivo | Papel |
|---|---|
| `server/jobs.py` | JobManager, Job, estados, construção de comandos, validações |
| `server/app.py` | Endpoints `/api/jobs`, `/api/jobs/{id}`, `/api/jobs/{id}/continuar`, `/api/jobs/{id}/logs`, `/api/jobs/{id}/cancel`, `/api/estados`, `/api/municipios` |
| `server/schemas.py` | Modelos Pydantic `JobCreate`, `Job`, `JobList`, `JobLogs`, `JobCancel`, `Estado`, `EstadosResponse` |
| `server/serve.py` | Inicialização local (porta, host, out dir alternativo) |
| `server/tests/test_jobs.py` | Testes do JobManager (mocks de Popen, nunca executa scraper real) |
| `web/src/api/types.ts` | Tipos TS `Job`, `JobCreate`, `JobList`, `JobLogs`, `JobCancel`, `Estado`, `EstadosResponse` |
| `web/src/api/client.ts` | Métodos `criarJob`, `jobs`, `job`, `jobLogs`, `cancelarJob`, `continuarJob`, `estados`, `municipios` |
| `web/src/hooks/queries.ts` | Hooks `useJobs`, `useJob`, `useJobLogs`, `useEstados`, `useMunicipios` |
| `web/src/state/jobs.ts` | Store Zustand `ColetaState` (aba, job acompanhado, aviso) |
| `web/src/components/jobs/` | `CentralColetas`, `JobForm`, `ExecucaoColeta`, `HistoricoColetas`, `JobCard`, `JobList`, `JobStatusBadge` |
| `web/src/App.tsx` | Navegação "Explorar empresas / Nova pesquisa" |
