# Canario: testa o motor em poucas cidades antes de uma varredura grande.
# Mistura cidades grandes (paginam varias vezes), medias e pequenas (consultas extras).
#   powershell -ExecutionPolicy Bypass -File exemplos\01_canario.ps1
Set-Location (Split-Path $PSScriptRoot -Parent)

$out = "out/canario-SP-pizzaria"

.venv\Scripts\python.exe run_parallel.py --uf SP --termo pizzaria --concurrency 4 --rate 2.5 `
  --out $out `
  --cidades "Sao Paulo,Campinas,Santos,Sao Carlos,Pederneiras,Buri,Zacarias"

# --parcial: cidades que nao estavam no --cidades nao contam como problema
.venv\Scripts\python.exe verify.py --out $out --uf SP --strict --parcial
