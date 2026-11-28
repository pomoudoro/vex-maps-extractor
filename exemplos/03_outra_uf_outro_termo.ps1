# Outra UF e outro termo.
# --extras sao as consultas complementares das cidades pequenas ({cidade}, {uf}, {termo}).
# O padrao e "{termo} {cidade}" (pizzaria ganha tambem "pizza em {cidade}, {uf}"):
# acrescente variantes do seu termo, ou desligue com --extras "".
#   powershell -ExecutionPolicy Bypass -File exemplos\03_outra_uf_outro_termo.ps1
Set-Location (Split-Path $PSScriptRoot -Parent)

# Hamburguerias em MG (853 municipios)
$out = "out/batch-MG-hamburgueria"
.venv\Scripts\python.exe run_parallel.py --uf MG --termo hamburgueria --concurrency 4 --rate 2.5 --out $out `
  --extras "hamburguer em {cidade}, {uf};{termo} {cidade}" `
  --cidades "Belo Horizonte,Uberlandia,Ouro Preto,Tiradentes"   # tire o --cidades para a UF inteira
.venv\Scripts\python.exe run_parallel.py --uf MG --termo hamburgueria --out $out --tiling --cidades "Belo Horizonte"
.venv\Scripts\python.exe verify.py --out $out --uf MG --termo hamburgueria --strict --parcial

# Sem consultas extras (so a consulta principal), ex.: farmacias no RJ
.venv\Scripts\python.exe run_parallel.py --uf RJ --termo farmacia --extras "" --limite 10 --out out/batch-RJ-farmacia

# Observacao: _filtrados.csv guarda so os places com o termo no nome/categoria
# (farmacia -> "farmacia"); _lugares_unicos.csv tem todos (dedupe por place_id).
