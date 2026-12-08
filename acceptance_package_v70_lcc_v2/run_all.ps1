# v70_lcc_v2 one-shot reproduction + acceptance script (PowerShell)
# Usage:  .\run_all.ps1                 # unit tests + base + stress + acceptance + analysis
#         .\run_all.ps1 -SkipStress
#         .\run_all.ps1 -RunId base_v2 -SkipStress   # fixed run ids (overwrite)
param(
    [switch]$SkipStress,
    [string]$RunId = "",
    [string]$Python = "D:\Anaconda\python.exe"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$pkg = "v70_lcc_v2"
$outRoot = "results\v70_lcc_v2"
$stamp = if ($RunId) { "" } else { "_" + (Get-Date -Format "yyyyMMdd_HHmmss") }
$baseId = if ($RunId) { $RunId } else { "base_v2$stamp" }
$stressId = if ($RunId) { $RunId + "_stress" } else { "stress_v2$stamp" }

Write-Host "=== 1/5 unit tests ($pkg) ===" -ForegroundColor Cyan
& $Python -m unittest discover -s "$pkg/tests" -v
if ($LASTEXITCODE -ne 0) { throw "unit tests failed" }

Write-Host "=== 2/5 base study ($baseId) ===" -ForegroundColor Cyan
& $Python -m "$pkg.runner" --config "$pkg\configs\base.json" `
    --out "$outRoot\$baseId" --run-id "$baseId"
if ($LASTEXITCODE -ne 0) { throw "base study failed" }

if (-not $SkipStress) {
    Write-Host "=== 3/5 congested-line stress study ($stressId) ===" -ForegroundColor Cyan
    & $Python -m "$pkg.runner" --config "$pkg\configs\stress.json" --stress `
        --out "$outRoot\$stressId" --run-id "$stressId"
    if ($LASTEXITCODE -ne 0) { throw "stress study failed" }
}

Write-Host "=== 4/5 acceptance checks ===" -ForegroundColor Cyan
$targets = @("$outRoot\$baseId")
if (-not $SkipStress) { $targets += "$outRoot\$stressId" }
& $Python -m "$pkg.acceptance" @targets
if ($LASTEXITCODE -ne 0) { throw "acceptance checks failed" }

Write-Host "=== 5/5 hourly trade-off analysis ===" -ForegroundColor Cyan
& $Python -m "$pkg.analysis" @targets

Write-Host "done. package=$pkg, results under $root\$outRoot" -ForegroundColor Green
