# Ajustes do tiling (quadtree) sobre uma pasta ja varrida.
# Padroes calibrados em SP: --tile-km 12 --tile-min-km 1.5 --tile-split 100 --tiling-min 100
#   powershell -ExecutionPolicy Bypass -File exemplos\06_ajustes_do_tiling.ps1
Set-Location (Split-Path $PSScriptRoot -Parent)

$out = "out/batch-SP-pizzaria-v2"

# So algumas cidades (canario do tiling)
.venv\Scripts\python.exe run_parallel.py --uf SP --out $out --tiling --cidades "Campinas,Sorocaba"

# Mais cidades: inclui as que tiveram >= 60 lugares na varredura
# (medido em SP: +130 pizzarias por +810 requisicoes)
.venv\Scripts\python.exe run_parallel.py --uf SP --out $out --tiling --tiling-min 60

# Cobertura maxima: grade inicial de 6 km (2x mais requisicoes, +2% de pizzarias)
.venv\Scripts\python.exe run_parallel.py --uf SP --out $out --tiling --tile-km 6 --cidades "Ribeirao Preto"

# Orcamento: no maximo 300 requisicoes por cidade nesta sessao; o resto fica
# 'pendente' no SQLite e continua na proxima execucao do mesmo comando
.venv\Scripts\python.exe run_parallel.py --uf SP --out $out --tiling --tiling-max-req 300

# Dividir tiles ja prontos que voltaram cheios, com um minimo menor
# (medido: tiles de 0,75 km nao compensam, 0,31 pizzaria/req)
.venv\Scripts\python.exe run_parallel.py --uf SP --out $out --tiling --tiling-reabrir --tile-min-km 0.75 --cidades "Sao Paulo"
