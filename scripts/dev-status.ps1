#!/usr/bin/env pwsh
# scripts/dev-status.ps1
# Verifica saúde dos serviços do VEX Maps Extractor.

$ErrorActionPreference = "SilentlyContinue"
$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$scriptsDir = Join-Path $repoRoot "scripts"
$pidsFile = Join-Path $scriptsDir ".pids"
$logsDir = Join-Path $repoRoot "logs"

function Test-Port($port) {
    try {
        $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($null -eq $conn) { return @{ ok=$false; pid=$null } }
        return @{ ok=$true; pid=$conn.OwningProcess }
    } catch {
        return @{ ok=$false; pid=$null }
    }
}

function Test-Endpoint($url) {
    try {
        $resp = Invoke-RestMethod -Uri $url -Method Get -TimeoutSec 5 -ErrorAction SilentlyContinue
        return @{ ok=$true; body=$resp }
    } catch {
        return @{ ok=$false; error=$_.Exception.Message }
    }
}

Write-Host "=== Status do VEX Maps Extractor ===" -ForegroundColor Cyan
Write-Host ""

# Backend
$b = Test-Port 8000
Write-Host "Backend (127.0.0.1:8000):" -ForegroundColor Cyan
if ($b.ok) {
    Write-Host "  Porta 8000: escutando (PID $($b.pid))" -ForegroundColor Green
    $h = Test-Endpoint "http://127.0.0.1:8000/api/health"
    if ($h.ok) { Write-Host "  /api/health: OK" -ForegroundColor Green }
    else { Write-Host "  /api/health: falhou ($($h.error))" -ForegroundColor Red }
    $d = Test-Endpoint "http://127.0.0.1:8000/api/datasets"
    if ($d.ok) { Write-Host "  /api/datasets: OK ($($d.body | Measure-Object).count dataset(s))" -ForegroundColor Green }
    else { Write-Host "  /api/datasets: falhou ($($d.error))" -ForegroundColor Red }
    $e = Test-Endpoint "http://127.0.0.1:8000/api/estados"
    if ($e.ok) { Write-Host "  /api/estados: OK ($($e.body.total) UF(s))" -ForegroundColor Green }
    else { Write-Host "  /api/estados: falhou ($($e.error))" -ForegroundColor Red }
    $j = Test-Endpoint "http://127.0.0.1:8000/api/jobs"
    if ($j.ok) { Write-Host "  /api/jobs: OK ($($j.body.total) job(s))" -ForegroundColor Green }
    else { Write-Host "  /api/jobs: falhou ($($j.error))" -ForegroundColor Red }
} else {
    Write-Host "  Porta 8000: não está escutando" -ForegroundColor Red
}

# Frontend
$f = Test-Port 5173
Write-Host "Frontend (localhost:5173):" -ForegroundColor Cyan
if ($f.ok) {
    Write-Host "  Porta 5173: escutando (PID $($f.pid))" -ForegroundColor Green
    $fe = Test-Endpoint "http://localhost:5173/"
    if ($fe.ok) { Write-Host "  GET /: OK (frontend servindo SPA)" -ForegroundColor Green }
    else { Write-Host "  GET /: falhou ($($fe.error))" -ForegroundColor Red }
} else {
    Write-Host "  Porta 5173: não está escutando" -ForegroundColor Red
}

# PIDs
Write-Host ""
Write-Host "PIDs registrados:" -ForegroundColor Cyan
if (Test-Path $pidsFile) {
    $content = Get-Content $pidsFile -Raw | ConvertFrom-Json -ErrorAction SilentlyContinue
    if ($null -ne $content) {
        foreach ($p in $content.PSObject.Properties) {
            Write-Host "  $($p.Name): $($p.Value)" -ForegroundColor Cyan
        }
    } else {
        Write-Host "  (nenhum)" -ForegroundColor Yellow
    }
} else {
    Write-Host "  (nenhum arquivo de PID)" -ForegroundColor Yellow
}

# Logs
Write-Host ""
Write-Host "Logs:" -ForegroundColor Cyan
foreach ($log in @("backend.out.log","backend.err.log","frontend.out.log","frontend.err.log")) {
    $path = Join-Path $logsDir $log
    if (Test-Path $path) {
        $size = (Get-Item $path).Length
        Write-Host "  $path (existe, $size bytes)" -ForegroundColor Green
    } else {
        Write-Host "  $path (não existe)" -ForegroundColor Yellow
    }
}
