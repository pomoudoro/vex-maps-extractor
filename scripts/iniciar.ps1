# scripts/iniciar.ps1
# Sobe a interface do VEX Maps Extractor e abre o navegador.
# Normalmente voce nao chama este arquivo direto: de dois cliques em iniciar.bat.
#
#   powershell -ExecutionPolicy Bypass -File scripts\iniciar.ps1 [-Porta 8000] [-SemNavegador]
#
# Feche esta janela (ou aperte Ctrl+C) para desligar.

param(
    [int]$Porta = 8000,
    [switch]$SemNavegador
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $repoRoot

$venvPy = Join-Path $repoRoot ".venv\Scripts\python.exe"
$distIndex = Join-Path $repoRoot "web\dist\index.html"

if (-not (Test-Path $venvPy) -or -not (Test-Path $distIndex)) {
    Write-Host "A instalacao ainda nao foi feita (ou esta incompleta)." -ForegroundColor Yellow
    Write-Host "De dois cliques em instalar.bat primeiro." -ForegroundColor Yellow
    exit 1
}

function Test-Porta([int]$p) {
    $conn = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue
    return $null -ne $conn
}
function Test-VexNaPorta([int]$p) {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 "http://127.0.0.1:$p/api/health"
        return $r.StatusCode -eq 200
    } catch { return $false }
}
# O python.exe do .venv e um lancador que abre outro processo: derruba a arvore toda.
function Stop-Servidor($proc) {
    if ($proc -and -not $proc.HasExited) {
        & taskkill.exe /T /F /PID $proc.Id 2>$null | Out-Null
    }
}
function Open-Navegador([string]$url) {
    if (-not $SemNavegador) { Start-Process $url | Out-Null }
}

# Ja tem um VEX rodando nessa porta? So abre o navegador.
if ((Test-Porta $Porta) -and (Test-VexNaPorta $Porta)) {
    $url = "http://127.0.0.1:$Porta"
    Write-Host "O VEX Maps Extractor ja esta rodando em $url" -ForegroundColor Green
    Open-Navegador $url
    exit 0
}

# Porta ocupada por outro programa: procura a proxima livre.
$escolhida = $Porta
while ((Test-Porta $escolhida) -and $escolhida -lt ($Porta + 20)) { $escolhida++ }
if (Test-Porta $escolhida) {
    Write-Host "As portas $Porta a $escolhida estao ocupadas. Use -Porta com outro numero." -ForegroundColor Red
    exit 1
}
if ($escolhida -ne $Porta) {
    Write-Host "A porta $Porta esta em uso por outro programa; usando $escolhida." -ForegroundColor Yellow
}

$url = "http://127.0.0.1:$escolhida"
Write-Host "Iniciando o VEX Maps Extractor em $url ..." -ForegroundColor Cyan
$servidor = Start-Process -FilePath $venvPy -NoNewWindow -PassThru `
    -ArgumentList @("server/serve.py", "--host", "127.0.0.1", "--port", "$escolhida")

$pronto = $false
for ($i = 0; $i -lt 60; $i++) {
    if ($servidor.HasExited) { break }
    if (Test-VexNaPorta $escolhida) { $pronto = $true; break }
    Start-Sleep -Milliseconds 500
}

if (-not $pronto) {
    Write-Host "O servidor nao respondeu. Veja as mensagens acima." -ForegroundColor Red
    Stop-Servidor $servidor
    exit 1
}

Write-Host ""
Write-Host "Pronto! Abrindo $url" -ForegroundColor Green
Write-Host "Deixe esta janela aberta enquanto usa. Para desligar, feche a janela ou aperte Ctrl+C." -ForegroundColor Green
Write-Host ""
Open-Navegador $url

try {
    $servidor.WaitForExit()
} finally {
    Stop-Servidor $servidor
}
exit $servidor.ExitCode
