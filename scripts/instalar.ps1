# scripts/instalar.ps1
# Instala tudo que o VEX Maps Extractor precisa para rodar no Windows.
# Normalmente voce nao chama este arquivo direto: de dois cliques em instalar.bat.
#
#   powershell -ExecutionPolicy Bypass -File scripts\instalar.ps1 [-Force] [-SemWeb]
#
#   -Force   baixa os dados do IBGE e refaz o build da interface mesmo se ja existirem
#   -SemWeb  pula Node.js e a interface web (usado no CI; o CLI continua funcionando)
#
# Pode rodar quantas vezes quiser: o que ja esta pronto e mantido.

param(
    [switch]$Force,
    [switch]$SemWeb
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $repoRoot

$total = if ($SemWeb) { 5 } else { 6 }
$passo = 0

function Write-Passo($texto) {
    $script:passo++
    Write-Host ""
    Write-Host "[$script:passo/$total] $texto" -ForegroundColor Cyan
}
function Write-Ok($texto) { Write-Host "  ok  $texto" -ForegroundColor Green }
function Write-Aviso($texto) { Write-Host "  !   $texto" -ForegroundColor Yellow }
function Stop-Instalacao($texto, [string[]]$comoResolver) {
    Write-Host ""
    Write-Host "  ERRO: $texto" -ForegroundColor Red
    foreach ($linha in $comoResolver) { Write-Host "        $linha" -ForegroundColor Yellow }
    Write-Host ""
    Write-Host "Depois de resolver, rode instalar.bat de novo." -ForegroundColor Yellow
    exit 1
}
function Invoke-Checked([string]$exe, [string[]]$argumentos, [string]$falha) {
    & $exe @argumentos
    if ($LASTEXITCODE -ne 0) { Stop-Instalacao $falha @("Veja a mensagem acima.") }
}
# Igual ao Invoke-Checked, mas so mostra a saida se o comando falhar.
function Invoke-Quieto([string]$exe, [string[]]$argumentos, [string]$falha) {
    $anterior = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $saida = & $exe @argumentos 2>&1
        $codigo = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $anterior
    }
    if ($codigo -ne 0) {
        $saida | ForEach-Object { Write-Host "$_" }
        Stop-Instalacao $falha @("Veja a mensagem acima.")
    }
}

# Versao "3.13.1" de um executavel Python, ou $null se ele nao rodar.
function Get-PythonVersion([string]$exe, [string[]]$prefixo) {
    try {
        $saida = & $exe @prefixo -c "import sys; print('%d.%d.%d' % sys.version_info[:3])" 2>$null
        if ($LASTEXITCODE -eq 0 -and $saida) { return [version]("$saida".Trim()) }
    } catch { }
    return $null
}

Write-Host "VEX Maps Extractor - instalacao" -ForegroundColor White
Write-Host "Pasta: $repoRoot"

# ---------------------------------------------------------------------------
Write-Passo "Verificando Python 3.12+"
$pyExe = $null
$pyPrefixo = @()
foreach ($candidato in @(
        @{ exe = "py"; prefixo = @("-3.13") },
        @{ exe = "py"; prefixo = @("-3.12") },
        @{ exe = "py"; prefixo = @("-3") },
        @{ exe = "python"; prefixo = @() }
    )) {
    if (-not (Get-Command $candidato.exe -ErrorAction SilentlyContinue)) { continue }
    $versao = Get-PythonVersion $candidato.exe $candidato.prefixo
    if ($versao -and $versao -ge [version]"3.12") {
        $pyExe = $candidato.exe
        $pyPrefixo = $candidato.prefixo
        Write-Ok "Python $versao"
        break
    }
}
if (-not $pyExe) {
    Stop-Instalacao "Python 3.12 ou mais novo nao foi encontrado." @(
        "Instale com:  winget install Python.Python.3.13",
        "ou baixe em https://www.python.org/downloads/ (marque 'Add python.exe to PATH')."
    )
}

# ---------------------------------------------------------------------------
Write-Passo "Verificando Google Chrome"
$chromes = @(
    $env:MAPS_CHROME,
    "C:\Program Files\Google\Chrome\Application\chrome.exe",
    "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    (Join-Path "$env:LOCALAPPDATA" "Google\Chrome\Application\chrome.exe")
) | Where-Object { $_ -and (Test-Path $_) }
if ($chromes) {
    Write-Ok "Chrome em $(@($chromes)[0])"
} else {
    Write-Aviso "Google Chrome nao encontrado. A coleta precisa dele (a interface abre sem ele)."
    Write-Aviso "Instale com:  winget install Google.Chrome"
    Write-Aviso "Se ele estiver em outra pasta, defina a variavel MAPS_CHROME com o caminho do chrome.exe."
}

# ---------------------------------------------------------------------------
Write-Passo "Preparando o ambiente Python (.venv)"
$venvPy = Join-Path $repoRoot ".venv\Scripts\python.exe"
$venvOk = (Test-Path $venvPy) -and ((Get-PythonVersion $venvPy @()) -ne $null)
if (-not $venvOk) {
    if (Test-Path (Join-Path $repoRoot ".venv")) {
        Write-Aviso ".venv existente esta quebrado; recriando."
        Remove-Item -Recurse -Force (Join-Path $repoRoot ".venv")
    }
    Invoke-Checked $pyExe ($pyPrefixo + @("-m", "venv", ".venv")) "Nao foi possivel criar o .venv."
    Write-Ok ".venv criado"
} else {
    Write-Ok ".venv ja existe"
}
Write-Host "  instalando dependencias (pode levar 1-2 minutos na primeira vez)..."
Invoke-Checked $venvPy @("-m", "pip", "install", "--disable-pip-version-check", "-q",
    "-r", "requirements.txt", "-r", "server/requirements.txt") "Falha ao instalar as dependencias Python."
Write-Ok "dependencias Python instaladas"

# ---------------------------------------------------------------------------
Write-Passo "Baixando os dados de municipios do IBGE"
$setupArgs = @("scripts/setup_dados.py")
if ($Force) { $setupArgs += "--force" }
Invoke-Quieto $venvPy $setupArgs "Falha ao baixar os dados do IBGE (verifique a internet)."
Write-Ok "dados de municipios prontos"

# ---------------------------------------------------------------------------
# O Vite 7 (web/package.json) exige Node ^20.19.0 || >=22.12.0: o 21 e o 22.0-22.11 ficam de fora.
function Test-NodeCompativel([version]$v) {
    if ($v.Major -eq 20) { return $v.Minor -ge 19 }
    if ($v.Major -eq 22) { return $v.Minor -ge 12 }
    return $v.Major -ge 23
}

Write-Passo "Verificando Node.js 20.19+ ou 22.12+"
if ($SemWeb) {
    Write-Aviso "pulado (-SemWeb)"
} else {
    $nodeVersao = $null
    if (Get-Command node -ErrorAction SilentlyContinue) {
        $bruto = (& node --version 2>$null)
        if ($bruto -match "^v(\d+)\.(\d+)\.(\d+)") { $nodeVersao = [version]"$($Matches[1]).$($Matches[2]).$($Matches[3])" }
    }
    $comoInstalar = @(
        "Instale a versao LTS com:  winget install OpenJS.NodeJS.LTS",
        "ou baixe em https://nodejs.org/ (versao LTS).",
        "Feche e abra o terminal (ou rode instalar.bat de novo) depois de instalar."
    )
    if (-not $nodeVersao) {
        Stop-Instalacao "Node.js nao foi encontrado (a interface web precisa dele)." $comoInstalar
    }
    if (-not (Test-NodeCompativel $nodeVersao)) {
        Stop-Instalacao "Node.js $nodeVersao e antigo demais: a interface precisa do 20.19+ ou 22.12+." $comoInstalar
    }
    Write-Ok "Node.js $nodeVersao"

    # -----------------------------------------------------------------------
    Write-Passo "Montando a interface web"
    $web = Join-Path $repoRoot "web"
    $distIndex = Join-Path $web "dist\index.html"
    $lock = Join-Path $web "package-lock.json"
    $modulesLock = Join-Path $web "node_modules\.package-lock.json"

    $precisaNpmCi = $Force -or -not (Test-Path $modulesLock) -or
        ((Get-Item $lock).LastWriteTime -gt (Get-Item $modulesLock).LastWriteTime)

    $precisaBuild = $Force -or $precisaNpmCi -or -not (Test-Path $distIndex)
    if (-not $precisaBuild) {
        $fontes = @(Get-ChildItem -Recurse -File (Join-Path $web "src")) +
            @(Get-Item (Join-Path $web "index.html"), (Join-Path $web "vite.config.ts"), $lock)
        $maisNovo = ($fontes | Measure-Object -Property LastWriteTime -Maximum).Maximum
        $precisaBuild = $maisNovo -gt (Get-Item $distIndex).LastWriteTime
    }

    Push-Location $web
    try {
        if ($precisaNpmCi) {
            Write-Host "  instalando pacotes da interface (npm ci)..."
            Invoke-Quieto "npm.cmd" @("ci", "--no-audit", "--no-fund", "--loglevel=error") "Falha no npm ci."
        }
        if ($precisaBuild) {
            Write-Host "  gerando web/dist (npm run build)..."
            Invoke-Quieto "npm.cmd" @("run", "build") "Falha no build da interface."
            Write-Ok "interface gerada em web/dist"
        } else {
            Write-Ok "interface ja esta atualizada"
        }
    } finally {
        Pop-Location
    }
}

# ---------------------------------------------------------------------------
Write-Host ""
Write-Host "Pronto! Instalacao concluida." -ForegroundColor Green
if ($SemWeb) {
    Write-Host "Teste o CLI com:  .venv\Scripts\python.exe run_parallel.py --help"
} else {
    Write-Host "Agora de dois cliques em iniciar.bat para abrir a interface." -ForegroundColor Green
}
exit 0
