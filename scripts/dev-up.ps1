#!/usr/bin/env pwsh
# scripts/dev-up.ps1
# Inicia backend (FastAPI/uvicorn :8000) e frontend (Vite :5173) do VEX Maps Extractor.
# Registra PIDs em scripts/.pids e logs em logs/.
# Evita inicializações duplicadas.

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$scriptsDir = Join-Path $repoRoot "scripts"
$logsDir = Join-Path $repoRoot "logs"
$pidsFile = Join-Path $scriptsDir ".pids"
$backendOutLog = Join-Path $logsDir "backend.out.log"
$backendErrLog = Join-Path $logsDir "backend.err.log"
$frontendOutLog = Join-Path $logsDir "frontend.out.log"
$frontendErrLog = Join-Path $logsDir "frontend.err.log"

New-Item -ItemType Directory -Force -Path $scriptsDir, $logsDir | Out-Null

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
function Get-PidFromFile($name) {
    if (-not (Test-Path $pidsFile)) { return $null }
    $content = Get-Content $pidsFile -Raw | ConvertFrom-Json -ErrorAction SilentlyContinue
    if ($null -eq $content) { return $null }
    return $content[$name]
}

function Save-Pid($name, $procId) {
    $content = @{}
    if (Test-Path $pidsFile) {
        $content = Get-Content $pidsFile -Raw | ConvertFrom-Json -ErrorAction SilentlyContinue
        if ($null -eq $content) { $content = @{} }
    }
    $content[$name] = $procId
    $content | ConvertTo-Json | Set-Content $pidsFile
}

function Remove-PidFile($name) {
    if (-not (Test-Path $pidsFile)) { return }
    $content = Get-Content $pidsFile -Raw | ConvertFrom-Json -ErrorAction SilentlyContinue
    if ($null -eq $content) { return }
    $content.PSObject.Properties.Remove($name)
    if ($content.PSObject.Properties.Count -eq 0) {
        Remove-Item $pidsFile -Force -ErrorAction SilentlyContinue
    } else {
        $content | ConvertTo-Json | Set-Content $pidsFile
    }
}

function Is-PortListening($port) {
    try {
        $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
        return $null -ne $conn
    } catch {
        return $false
    }
}

function Get-ProcessByPidFile($name) {
    $procId = Get-PidFromFile $name
    if ($null -eq $procId) { return $null }
    try {
        return Get-Process -Id $procId -ErrorAction SilentlyContinue
    } catch {
        return $null
    }
}

# ---------------------------------------------------------------------------
# Verificação de duplicatas
# ---------------------------------------------------------------------------
$backendProc = Get-ProcessByPidFile "backend"
$frontendProc = Get-ProcessByPidFile "frontend"

if ($null -ne $backendProc) {
    Write-Host "Backend já está rodando (PID $($backendProc.Id))." -ForegroundColor Cyan
} elseif (Is-PortListening 8000) {
    Write-Host "Porta 8000 já está em uso por outro processo. Verifique antes de continuar." -ForegroundColor Yellow
    Get-NetTCPConnection -LocalPort 8000 -State Listen | Select-Object LocalPort,OwningProcess,State | Format-Table -AutoSize
} else {
    Write-Host "Iniciando backend em http://127.0.0.1:8000 ..." -ForegroundColor Cyan
    $py = Join-Path $repoRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path $py)) { $py = "py" }
    $backendProc = Start-Process -FilePath $py -ArgumentList @("server/serve.py","--host","127.0.0.1","--port","8000") -WorkingDirectory $repoRoot -RedirectStandardOutput $backendOutLog -RedirectStandardError $backendErrLog -PassThru
    Save-Pid "backend" $backendProc.Id
    Write-Host "Backend iniciado (PID $($backendProc.Id)). Log: $backendOutLog / $backendErrLog" -ForegroundColor Green
}

if ($null -ne $frontendProc) {
    Write-Host "Frontend já está rodando (PID $($frontendProc.Id))." -ForegroundColor Cyan
} elseif (Is-PortListening 5173) {
    Write-Host "Porta 5173 já está em uso por outro processo. Verifique antes de continuar." -ForegroundColor Yellow
    Get-NetTCPConnection -LocalPort 5173 -State Listen | Select-Object LocalPort,OwningProcess,State | Format-Table -AutoSize
} else {
    Write-Host "Iniciando frontend em http://localhost:5173 ..." -ForegroundColor Cyan
    $npm = "npm"
    $frontendProc = Start-Process -FilePath $npm -ArgumentList @("run","dev") -WorkingDirectory (Join-Path $repoRoot "web") -RedirectStandardOutput $frontendOutLog -RedirectStandardError $frontendErrLog -PassThru
    Save-Pid "frontend" $frontendProc.Id
    Write-Host "Frontend iniciado (PID $($frontendProc.Id)). Log: $frontendOutLog / $frontendErrLog" -ForegroundColor Green
}

Write-Host "`nServiços:" -ForegroundColor Cyan
Write-Host "  Backend : http://127.0.0.1:8000" -ForegroundColor Cyan
Write-Host "  Frontend: http://localhost:5173" -ForegroundColor Cyan
Write-Host "  Logs    : $logsDir (backend.out.log, backend.err.log, frontend.out.log, frontend.err.log)" -ForegroundColor Cyan
Write-Host "  PIDs    : $pidsFile" -ForegroundColor Cyan
