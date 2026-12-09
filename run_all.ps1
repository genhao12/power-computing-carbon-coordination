# v70_lcc_v4 one-shot reproduction pipeline (Milestone 3)
#
# Usage:
#   .\run_all.ps1                     # full run: tests -> exp1..exp4 -> acceptance -> figures
#   .\run_all.ps1 -SkipHeavy          # reuse existing exp1..exp4 results, verify + replot
#   .\run_all.ps1 -Workers 8          # parallel workers for exp2/exp3
#   .\run_all.ps1 -Python "D:\Anaconda\python.exe"
#
# The full run takes roughly 2.5-3 hours on a 24-core Windows workstation; the
# -SkipHeavy path takes about one minute and is the end-to-end validation used
# after the Milestone-2 experiments have been produced.
param(
    [switch]$SkipHeavy,
    [int]$Workers = 8,
    [string]$Python = "D:\Anaconda\python.exe",
    [string]$OutRoot = "results\paper_final"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$pkg = "v70_lcc_v4"
$experiments = @("exp1", "exp2", "exp3", "exp4")

function Assert-LastExit([string]$Label) {
    if ($LASTEXITCODE -ne 0) {
        throw "$Label failed with exit code $LASTEXITCODE"
    }
}

Write-Host "=== 1/4 unit tests ($pkg/tests, 45 tests) ===" -ForegroundColor Cyan
& $Python -m pytest "$pkg/tests" -q
Assert-LastExit "unit tests"

if (-not $SkipHeavy) {
    Write-Host "=== 2/4 paper experiments (exp1..exp4, workers=$Workers, MIPGap=1e-3) ===" -ForegroundColor Cyan
    foreach ($exp in $experiments) {
        Write-Host "--- $exp ---" -ForegroundColor DarkCyan
        & $Python -m "$pkg.run_paper_experiments" --experiments $exp --workers $Workers --mip-gap 1e-3
        Assert-LastExit "$exp"
    }
} else {
    Write-Host "=== 2/4 experiments skipped (-SkipHeavy): reuse $OutRoot ===" -ForegroundColor Yellow
    foreach ($exp in @("exp1_main", "exp2_sensitivity", "exp3_risk_50d", "exp4_ieee39")) {
        if (-not (Test-Path (Join-Path $OutRoot $exp))) {
            throw "-SkipHeavy requested but $OutRoot\$exp is missing; run the full pipeline first"
        }
    }
}

Write-Host "=== 3/4 acceptance checks ===" -ForegroundColor Cyan
$targets = @(
    (Join-Path $OutRoot "exp1_main\base"),
    (Join-Path $OutRoot "exp1_main\stress"),
    (Join-Path $OutRoot "exp4_ieee39\base"),
    (Join-Path $OutRoot "exp4_ieee39\stress")
)
& $Python -m "$pkg.acceptance" @targets
Assert-LastExit "acceptance"

& $Python -m "$pkg.verify_paper_results"
Assert-LastExit "result gate verification"

Write-Host "=== 4/4 paper figures and tables (source: $OutRoot/exp*) ===" -ForegroundColor Cyan
& $Python -m "$pkg.plot_paper_figs" --verify
Assert-LastExit "figures/tables"

Write-Host ""
Write-Host "Pipeline finished." -ForegroundColor Green
Write-Host "  figures : $OutRoot\figures\fig1..fig5 .png/.pdf (300 dpi) + qa_report.json"
Write-Host "  tables  : $OutRoot\tables\table1..table3 .md/.csv"
Write-Host "  gates   : $OutRoot\milestone2_gate.json + per-study acceptance_checks.json"
if ($SkipHeavy) {
    Write-Host "  mode    : -SkipHeavy (experiments reused, not recomputed)" -ForegroundColor Yellow
}
