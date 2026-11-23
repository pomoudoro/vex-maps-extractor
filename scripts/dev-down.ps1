#!/usr/bin/env pwsh
# scripts/dev-down.ps1
# Encerra backend e frontend do VEX Maps Extractor usando os PIDs salvos.

$ErrorActionPreference = "Continue"
$repoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$scriptsDir = Join-Path $repoRoot "scripts"
$pidsFile = Join-Path $scriptsDir ".pids"

function Stop-PidByName($name) {
    if (-not (Test-Path $pidsFile)) { Write-Host "Nenhum registro de PID encontrado." -ForegroundColor Yellow; return }
    $content = Get-Content $pidsFile -Raw | ConvertFrom-Json -ErrorAction SilentlyContinue
    if ($null -eq $content -or -not $content.PSObject.Properties.Name -contains $name) {
        Write-Host "Nenhum PID registrado para '$name'." -ForegroundColor Yellow
        return
    }
    $pid = $content[$name]
    try {
        $proc = Get-Process -Id $pid -ErrorAction SilentlyContinue
        if ($null -ne $proc) {
            Write-Host "Encerrando $name (PID $pid)..." -ForegroundColor Cyan
            Stop-Process -Id $pid -Force -ErrorAction SilentlyContinue
            Start-Sleep -Milliseconds 800
            if ((Get-Process -Id $pid -ErrorAction SilentlyContinue) -eq $null) {
                Write-Host "$name encerrado." -ForegroundColor Green
            } else {
                Write-Host "$name não respondeu; tentando encerrar árvore..." -ForegroundColor Yellow
                Stop-Process -Id $pid -Force -ErrorAction SilentlyContinue
            }
        } else {
            Write-Host "$name (PID $pid) não está mais em execução." -ForegroundColor Yellow
        }
    } catch {
        Write-Host "Erro ao encerrar $name (PID $pid): $_" -ForegroundColor Red
    }
    $content.PSObject.Properties.Remove($name)
    if ($content.PSObject.Properties.Count -eq 0) {
        Remove-Item $pidsFile -Force -ErrorAction SilentlyContinue
    } else {
        $content | ConvertTo-Json | Set-Content $pidsFile
    }
}

Stop-PidByName "backend"
Stop-PidByName "frontend"

# Também encerra processos órfãos conhecidos nas portas (apenas se vierem do projeto)
foreach ($port in @(8000, 5173)) {
    $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -ne $conn) {
        try {
            $proc = Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue
            if ($null -ne $proc -and ($proc.Path -like "*maps-scraper-v2*" -or $proc.Path -like "*vex-maps-extractor*")) {
                Write-Host "Encerrando processo órfão na porta $port (PID $($conn.OwningProcess))..." -ForegroundColor Cyan
                Stop-Process -Id $conn.OwningProcess -Force -ErrorAction SilentlyContinue
            }
        } catch { /* ignora */ }
    }
}

Write-Host "Concluído." -ForegroundColor Green
