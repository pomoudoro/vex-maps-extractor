# scripts/teste_real.ps1
# Teste REAL dos motores v1 e v2 contra o Google Maps, em passos pequenos e com
# ritmo baixo. Faz cerca de 250 requisicoes no total. Para no primeiro problema.
#
#   powershell -ExecutionPolicy Bypass -File scripts\teste_real.ps1 [-Rate 1.5]
#
# Rode so depois de alguns horas sem coletar (o IP precisa "esfriar") e com
# nenhuma outra coleta aberta. O resultado fica em out\teste-real-<data>\.
# Os passos de interface (Nova pesquisa, Cancelar, Continuar) e o Ctrl+C da
# retomada sao manuais: veja o fim deste arquivo.

param(
    [double]$Rate = 1.5
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $repoRoot
$py = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { Write-Host "Rode instalar.bat primeiro." -ForegroundColor Red; exit 1 }

# Nunca rodar com a trava dos testes ligada (ela bloqueia o Chrome de proposito).
Remove-Item Env:VEX_SEM_REDE -ErrorAction SilentlyContinue

$stamp = Get-Date -Format "yyyyMMdd-HHmm"
$base = Join-Path $repoRoot "out\teste-real-$stamp"
New-Item -ItemType Directory -Force -Path $base | Out-Null
$relatorio = Join-Path $base "_relatorio.md"
$linhas = New-Object System.Collections.Generic.List[string]
$linhas.Add("# Teste real $stamp (rate $Rate)")
$linhas.Add("")
$linhas.Add("| Passo | Codigo | Lugares | Requisicoes | Tempo |")
$linhas.Add("|---|---:|---:|---:|---:|")

function Get-Abas {
    $n = @(Get-CimInstance Win32_Process | Where-Object {
        $_.Name -eq "chrome.exe" -and $_.CommandLine -match "chrome-bot-profile" -and $_.CommandLine -match "--type=renderer"
    }).Count
    return $n
}

function Invoke-Passo([string]$nome, [string]$pasta, [string[]]$argumentos) {
    Write-Host ""
    Write-Host "== $nome" -ForegroundColor Cyan
    Write-Host "   $($argumentos -join ' ')"
    $t = [Diagnostics.Stopwatch]::StartNew()
    & $py @argumentos
    $codigo = $LASTEXITCODE
    $t.Stop()
    $lugares = "-"
    $resumo = Join-Path $pasta "_resumo.json"
    if (Test-Path $resumo) {
        try { $lugares = (Get-Content $resumo -Raw -Encoding UTF8 | ConvertFrom-Json).unicos } catch { }
    }
    $reqs = 0
    Get-ChildItem -Path $pasta -Filter "_metricas-*.jsonl" -ErrorAction SilentlyContinue | ForEach-Object {
        $reqs += @(Get-Content $_.FullName).Count
    }
    $script:linhas.Add("| $nome | $codigo | $lugares | $reqs | $([int]$t.Elapsed.TotalSeconds)s |")
    $script:linhas | Set-Content -Encoding UTF8 $relatorio
    $sobras = Get-Abas
    if ($sobras -gt 0) { Write-Host "   aviso: Chrome do bot ainda aberto ($sobras processo(s) de aba)" -ForegroundColor Yellow }
    if ($codigo -ne 0) {
        $motivo = switch ($codigo) { 42 { "BLOQUEIO do Google" } 43 { "muitas cidades seguidas com erro" } default { "falha" } }
        Write-Host "   PAROU: codigo $codigo ($motivo). Veja $pasta\_log.txt" -ForegroundColor Red
        Write-Host "Relatorio parcial: $relatorio"
        exit $codigo
    }
    Write-Host "   ok: $lugares lugares, $reqs requisicoes" -ForegroundColor Green
}

# ---------------------------------------------------------------------------
Write-Host "Teste real do VEX Maps Extractor" -ForegroundColor White
$rodando = @(Get-CimInstance Win32_Process | Where-Object {
    $_.Name -match "python" -and $_.CommandLine -match "run_parallel|main\.py --|batch\.py"
})
if ($rodando.Count -gt 0) {
    Write-Host "Ja tem coleta rodando (PID $($rodando.ProcessId -join ', ')). Encerre antes." -ForegroundColor Red
    exit 1
}
Write-Host "Passo 0 (manual): abra o Google Maps no Chrome do bot e confira que NAO aparece"
Write-Host "'trafego incomum' nem captcha. Feche esse Chrome antes de seguir."
$ok = Read-Host "Tudo certo? (s/n)"
if ($ok -notmatch "^[sS]") { Write-Host "Cancelado."; exit 1 }

# 1. v1, uma cidade pequena, sem paginas de detalhe
$v1 = Join-Path $base "v1"
Invoke-Passo "1 v1 Pederneiras" $v1 @("main.py", "--uf", "SP", "--cidade", "Pederneiras",
    "--termo", "pizzaria", "--out", $v1, "--sem-detalhes")

# 2. v2 canario (7 cidades grandes, medias e pequenas) + auditoria
$can = Join-Path $base "v2-canario"
Invoke-Passo "2 v2 canario" $can @("run_parallel.py", "--uf", "SP", "--termo", "pizzaria",
    "--cidades", "Sao Paulo,Campinas,Santos,Sao Carlos,Pederneiras,Buri,Zacarias",
    "--concurrency", "4", "--rate", "$Rate", "--out", $can)
Invoke-Passo "2b verify canario" $can @("verify.py", "--out", $can, "--uf", "SP", "--strict", "--parcial")

# 3. v2 multi-termo
$mt = Join-Path $base "v2-multitermo"
Invoke-Passo "3 v2 multi-termo" $mt @("run_parallel.py", "--uf", "SP", "--termo", "pizzaria,hamburgueria",
    "--cidades", "Pederneiras,Buri", "--rate", "$Rate", "--out", $mt)

# 4. v2 tiling limitado sobre o canario
Invoke-Passo "4 v2 tiling Santos" $can @("run_parallel.py", "--uf", "SP", "--termo", "pizzaria",
    "--cidades", "Santos", "--tiling", "--tiling-max-req", "150", "--rate", "$Rate", "--out", $can)

$linhas.Add("")
$linhas.Add("Passos manuais (anote aqui):")
$linhas.Add("- [ ] 5. iniciar.bat -> Nova pesquisa: SP, 3 cidades, enriquecer ligado -> Cancelar no meio -> Continuar -> tiling encadeado; dataset em Explorar; nenhuma aba about:blank sobrando")
$linhas.Add("- [ ] 6. Retomada: rodar o passo 2 numa pasta nova, Ctrl+C no meio, rodar de novo e conferir que continua")
$linhas | Set-Content -Encoding UTF8 $relatorio

Write-Host ""
Write-Host "Passos automaticos concluidos. Relatorio: $relatorio" -ForegroundColor Green
Write-Host "Faltam os passos manuais 5 (interface) e 6 (retomada com Ctrl+C), listados no relatorio."
exit 0
