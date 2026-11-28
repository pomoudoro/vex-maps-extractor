# Exemplos de uso

Rode tudo **a partir da pasta do projeto**. Os `.ps1` já entram nela sozinhos.

Antes, rode o `instalar.bat` uma vez: ele cria o `.venv` com as dependências que os exemplos usam.

```powershell
powershell -ExecutionPolicy Bypass -File exemplos\01_canario.ps1
```

## Linha de comando (PowerShell)

| Script | O que mostra | Requisições |
|---|---|---|
| [`01_canario.ps1`](01_canario.ps1) | 7 cidades (grandes, médias e pequenas) + `verify --strict --parcial`. **Comece por aqui.** | ~45 (≈30 s) |
| [`02_uf_completa.ps1`](02_uf_completa.ps1) | Pipeline completo de uma UF: varredura → tiling → auditoria, com tratamento do código 42 (bloqueio) | SP: ~2.500 + ~3.000 |
| [`03_outra_uf_outro_termo.ps1`](03_outra_uf_outro_termo.ps1) | Hamburguerias em MG com consultas extras próprias; farmácias no RJ sem extras | depende |
| [`04_retomar_e_consolidar.ps1`](04_retomar_e_consolidar.ps1) | Retomar, rodar por janela de tempo (`--max-minutos`), `--refazer` cidades, `--consolidar`, comparar com a v1 | — |
| [`05_multiworker.ps1`](05_multiworker.ps1) | `--workers N`, perfis e portas separados, recuperação automática de worker que cai | — |
| [`06_ajustes_do_tiling.ps1`](06_ajustes_do_tiling.ps1) | Canário do tiling, `--tiling-min`, `--tile-km`, orçamento por cidade, `--tiling-reabrir` | — |

## Python

### [`analisar_resultado.py`](analisar_resultado.py): ler a saída (só biblioteca padrão)

```powershell
.venv\Scripts\python.exe exemplos/analisar_resultado.py out/batch-SP-pizzaria-v2
.venv\Scripts\python.exe exemplos/analisar_resultado.py out/batch-SP-pizzaria-v2 --cidade Campinas --exportar campinas.csv
.venv\Scripts\python.exe exemplos/analisar_resultado.py out/batch-MG-hamburgueria --arquivo _lugares_unicos.csv
```

Mostra os totais, os 10 municípios com mais lugares (pelo endereço), as melhores avaliadas, a cobertura de telefone/WhatsApp/site e de qual consulta veio cada place. Exemplo real da saída de SP:

```
top municipios (pelo endereco):
    6698  São Paulo
     690  Guarulhos
     550  Campinas
...
origem (consulta que achou o place):
  principal   12456
  tiling      11303
  extra 1       157
  extra 2        41
```

### [`coletar_uma_cidade.py`](coletar_uma_cidade.py): o motor v2 como biblioteca

```powershell
.venv\Scripts\python.exe exemplos/coletar_uma_cidade.py Pederneiras
.venv\Scripts\python.exe exemplos/coletar_uma_cidade.py "Juiz de Fora" --uf MG --json jf.json
```

Faz o mesmo que o `run_parallel.py`, só que para uma cidade e sem fila/SQLite. Abre o Chrome, captura o template na capital e pagina o endpoint, rodando as consultas extras quando vêm menos de 40 lugares. Imprime cada página:

```
  [pizzaria em Pederneiras, SP, Brasil] offset   0: 15 places, 15 novos
  [pizza em Pederneiras, SP] offset   0: 20 places,  5 novos
  [pizza em Pederneiras, SP] offset  20:  3 places,  3 novos
  [pizzaria Pederneiras] offset   0: 20 places,  1 novos
  [pizzaria Pederneiras] offset  20:  0 places,  0 novos
Pederneiras: 24 lugares | 5 paginas | parada=ultima_pagina_curta | por consulta=[15, 8, 1]
```

### [`ver_tiles_de_uma_cidade.py`](ver_tiles_de_uma_cidade.py): planejar o tiling sem abrir o Chrome

```powershell
.venv\Scripts\python.exe exemplos/ver_tiles_de_uma_cidade.py "Sao Paulo"
.venv\Scripts\python.exe exemplos/ver_tiles_de_uma_cidade.py Campinas --tile-km 6 --geojson campinas_tiles.geojson
```

Lê o polígono IBGE (cache em `malhas/`), monta a grade inicial e estima o custo mínimo. O `.geojson` abre em [geojson.io](https://geojson.io) ou no QGIS, com o município e os tiles.

```
São Paulo/SP (IBGE 3550308): caixa de 47 x 72 km
grade inicial: 18 tile(s) de 12 km | viewport 1d=10200 m
```

## Dicas

- Sempre rode um canário (`--cidades` ou `--limite`) antes de uma UF inteira, e não passe de `--rate 2.5`.
- Interrompeu? Rode **o mesmo comando**: o checkpoint SQLite retoma de onde parou, inclusive no tiling.
- Para contar por município use a coluna `cidade_principal` (endereço), não `cidade` (cidade buscada).
- `_filtrados.csv` traz só os places com o termo no nome/categoria (pizzaria: “pizza”); `_lugares_unicos.csv` traz todos. Coletas antigas têm `_pizzarias.csv` no lugar de `_filtrados.csv`.
