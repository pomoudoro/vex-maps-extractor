# Outra UF e outro termo.
# --extras sao as consultas complementares das cidades pequenas ({cidade}, {uf}, {termo}).
# O padrao ("pizza em {cidade}, {uf};{termo} {cidade}") e especifico de pizzaria:
# troque por variantes do seu termo, ou desligue com --extras "".
#   powershell -ExecutionPolicy Bypass -File exemplos\03_outra_uf_outro_termo.ps1
Set-Location (Split-Path $PSScriptRoot -Parent)

# Hamburguerias em MG (853 municipios)
$out = "out/batch-MG-hamburgueria"
py -3.13 run_parallel.py --uf MG --termo hamburgueria --concurrency 4 --rate 2.5 --out $out `
  --extras "hamburguer em {cidade}, {uf};{termo} {cidade}" `
  --cidades "Belo Horizonte,Uberlandia,Ouro Preto,Tiradentes"   # tire o --cidades para a UF inteira
py -3.13 run_parallel.py --uf MG --termo hamburgueria --out $out --tiling --cidades "Belo Horizonte"
py -3.13 verify.py --out $out --uf MG --termo hamburgueria --strict --parcial

# Sem consultas extras (so a consulta principal), ex.: farmacias no RJ
py -3.13 run_parallel.py --uf RJ --termo farmacia --extras "" --limite 10 --out out/batch-RJ-farmacia

# Observacao: o arquivo _pizzarias.csv filtra "pizza" no nome/categoria.
# Para outros termos use _lugares_unicos.csv (todos os places, dedupe por place_id).
