# Pipeline completo de uma UF: varredura -> tiling -> auditoria.
# Em SP (645 municipios): ~17 min de varredura + ~15 min de tiling a 2,5 req/s.
#   powershell -ExecutionPolicy Bypass -File exemplos\02_uf_completa.ps1
Set-Location (Split-Path $PSScriptRoot -Parent)

$uf    = "SP"
$termo = "pizzaria"
$out   = "out/batch-$uf-$termo-v2"

# 1) consulta principal em todos os municipios + consultas extras nas cidades com < 40 lugares
.venv\Scripts\python.exe run_parallel.py --uf $uf --termo $termo --concurrency 4 --rate 2.5 --out $out
if ($LASTEXITCODE -eq 42) { Write-Host "Bloqueio detectado: espere e rode de novo (retoma do checkpoint)"; exit 42 }

# 2) tiling (quadtree) nas cidades com >= 100 lugares
.venv\Scripts\python.exe run_parallel.py --uf $uf --termo $termo --out $out --tiling

# 3) auditoria completa (falha se faltar cidade, houver erro ou cidade grande truncada)
.venv\Scripts\python.exe verify.py --out $out --uf $uf --termo $termo --strict

Write-Host "Resultado final: $out/_filtrados.csv"
