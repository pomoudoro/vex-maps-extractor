# Retomar, refazer, consolidar e auditar uma pasta existente.
#   powershell -ExecutionPolicy Bypass -File exemplos\04_retomar_e_consolidar.ps1
Set-Location (Split-Path $PSScriptRoot -Parent)

$out = "out/batch-SP-pizzaria-v2"

# Retomar depois de Ctrl+C, queda de energia ou bloqueio: o MESMO comando.
# Cidades 'ok' sao puladas; 'em_andamento' de um worker morto voltam para a fila.
.venv\Scripts\python.exe run_parallel.py --uf SP --termo pizzaria --concurrency 4 --rate 2.5 --out $out

# Rodar so por N minutos (ex.: janela da madrugada) e continuar depois
.venv\Scripts\python.exe run_parallel.py --uf SP --termo pizzaria --out $out --max-minutos 5

# Refazer algumas cidades (zera o checkpoint delas)
.venv\Scripts\python.exe run_parallel.py --uf SP --termo pizzaria --out $out --cidades "Santos,Guaruja" --refazer

# So reconsolidar os CSVs/JSONL (nao faz nenhuma requisicao)
.venv\Scripts\python.exe run_parallel.py --uf SP --termo pizzaria --out $out --consolidar

# Auditoria; compara com a v1 se existir out/batch-SP-pizzaria
.venv\Scripts\python.exe verify.py --out $out --uf SP --strict --v1-dir out/batch-SP-pizzaria
