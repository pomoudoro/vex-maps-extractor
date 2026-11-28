# Desenvolvimento

[← voltar ao README](../README.md)

Para quem vai mexer no código. Para só usar, o `instalar.bat` + `iniciar.bat` bastam.

## Ambiente de desenvolvimento (API + Vite com hot reload)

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
.venv\Scripts\python.exe server/serve.py --host 127.0.0.1 --port 8000

# terminal 2 — frontend
cd web
npm run dev
```

## Produção local sem os scripts

O FastAPI serve o build da SPA quando `web/dist` existe, sem CORS e em um único processo:

```powershell
cd web
npm run build
cd ..

.venv\Scripts\python.exe server/serve.py --host 127.0.0.1 --port 8000
```

Abra `http://127.0.0.1:8000`. Para apontar para outra pasta de resultados:

```powershell
.venv\Scripts\python.exe server/serve.py --out D:\dados\maps
```

Ou defina `MAPS_OUT_DIR`.

## Testes

```powershell
# Python (raiz + servidor)
.venv\Scripts\python.exe -m pytest -q tests server/tests

# Frontend
cd web
npm test
npm run build
```

Situação atual: **560 testes Python** e **113 testes frontend** passando; `tsc -b` e `vite build` verdes.

Os testes não dependem dos `municipios*.json` gerados pelo `setup_dados.py`: rodam num clone limpo, como no CI.

**Os testes nunca acessam o Google.** O `conftest.py` da raiz liga `VEX_SEM_REDE=1` em toda execução do pytest. Com ela, `BrowserSession` recusa abrir ou conectar o Chrome, o `JobManager` recusa iniciar o scraper real se o `Popen` não estiver mockado, e o cliente HTTP do enriquecimento não sai para a rede. A variável é herdada pelos processos filhos. Um teste que precise exercitar esses caminhos deve mockar tudo e desligar a trava só dentro dele (veja `tests/test_main.py`). O `server/tests/conftest.py` também para o monitor de todo `JobManager` criado num teste antes de desfazer os mocks.

## CI

`.github/workflows/ci.yml` roda em todo push e pull request:

| Job | Runner | O que faz |
|---|---|---|
| `python` | Windows | `pytest` em `tests/` e `server/tests/` |
| `instalador` | Windows | `scripts/instalar.ps1` do zero, de novo (idempotência) e `scripts/iniciar.ps1` até `/api/health` responder |
| `web` | Ubuntu | `npm ci`, `npm test` e `npm run build` |

## Scripts de instalação

`instalar.bat` e `iniciar.bat` só chamam `scripts/instalar.ps1` e `scripts/iniciar.ps1`. Opções:

| Script | Opção | Efeito |
|---|---|---|
| `instalar.ps1` | `-Force` | Baixa de novo os dados do IBGE e refaz `npm ci` + build |
| `instalar.ps1` | `-SemWeb` | Pula Node.js e a interface (só o CLI) |
| `iniciar.ps1` | `-Porta N` | Porta inicial (padrão `8000`; se ocupada, tenta as próximas) |
| `iniciar.ps1` | `-SemNavegador` | Não abre o navegador |

Os `.ps1` ficam em ASCII de propósito: o Windows PowerShell 5.1 lê arquivo sem BOM como ANSI e estragaria acentos.

## Teste real contra o Google Maps

`scripts/teste_real.ps1` roda os motores de verdade em passos pequenos, com *rate* 1,5 e ~250 requisições no total: v1 numa cidade, canário v2 com 7 cidades + `verify.py`, multi-termo e tiling limitado em Santos. Ele para no primeiro código diferente de 0 (42 = bloqueio, 43 = erros seguidos) e grava `out/teste-real-<data>/_relatorio.md`. A interface e a retomada com Ctrl+C ficam como passos manuais no relatório. Rode só com nenhuma outra coleta aberta e depois de algumas horas sem coletar.
