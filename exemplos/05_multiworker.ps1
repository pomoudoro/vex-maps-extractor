# Varios processos Chrome (workers) dividindo a mesma fila SQLite.
#
# ATENCAO: --rate e GLOBAL (dividido entre os workers). Com um unico IP,
# 4 workers levaram o mesmo tempo que 1 (9 min 46 s x 9 min 51 s em SP).
# Use workers quando tiver mais de um IP/proxy, ou para isolar falhas.
#   powershell -ExecutionPolicy Bypass -File exemplos\05_multiworker.ps1
Set-Location (Split-Path $PSScriptRoot -Parent)

$out = "out/batch-SP-pizzaria-4w"

# Cada worker usa perfil C:\chrome-bot-profile-v2-wN e porta 9333+N-1.
# Se um worker cair, o supervisor devolve as cidades dele a fila,
# fecha o Chrome dele e o reinicia (ate 2x).
.venv\Scripts\python.exe run_parallel.py --uf SP --termo pizzaria --workers 4 --concurrency 2 --rate 2.5 `
  --out $out --limite 100

# Perfis/portas em outro lugar (ex.: rodar duas UFs ao mesmo tempo sem colidir)
.venv\Scripts\python.exe run_parallel.py --uf MG --termo pizzaria --workers 2 --concurrency 2 --rate 2.5 `
  --out out/batch-MG-pizzaria --profile-base C:\chrome-bot-mg --port-base 9400 --limite 20
