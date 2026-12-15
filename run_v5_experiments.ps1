# -*- coding: utf-8 -*-
<#
.SYNOPSIS
    One-click reproduction of the A/B/C and E1-E6 experiment batch (v70_lcc_v5).

.DESCRIPTION
    Starts the 50-day main experiment (E3) as parallel shards, runs the short
    experiments (E1/E2, E4, E5, E6) in the foreground, waits for the shards, then
    rebuilds the analysis tables, the report/figures and the acceptance checks.
    Every experiment driver skips runs whose metrics.json already exists, so the
    script can be re-run to resume an interrupted batch.

.EXAMPLE
    .\run_v5_experiments.ps1
    .\run_v5_experiments.ps1 -Shards 2 -Threads 6
#>
param(
    [string]$Python = "D:\Anaconda\python.exe",
    [int]$Shards = 4,
    [int]$Threads = 3,
    [switch]$SkipShards,
    [switch]$SkipShort
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$logDir = Join-Path $root "results\v70_lcc_v5\logs"
New-Item -ItemType Directory -Force $logDir | Out-Null

function Invoke-Step([string]$name, [string[]]$arguments) {
    Write-Host "=== $name ==="
    $log = Join-Path $logDir ("console_" + $name + ".log")
    & $Python @arguments 1> $log 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "$name exited with code $LASTEXITCODE (see $log)"
    }
}

$shards = @()
if (-not $SkipShards) {
    for ($i = 0; $i -lt $Shards; $i++) {
        $log = Join-Path $logDir ("console_e3_s$i.log")
        $argList = @("-m", "v70_lcc_v5.exp_runner", "e3", "--with-c",
                     "--shard", "$i", "--shards", "$Shards", "--threads", "$Threads")
        $shards += Start-Process -FilePath $Python -ArgumentList $argList `
            -WorkingDirectory $root -NoNewWindow -PassThru `
            -RedirectStandardOutput $log -RedirectStandardError ($log + ".err")
        Write-Host "started E3 shard $i (pid $($shards[-1].Id))"
    }
}

if (-not $SkipShort) {
    Invoke-Step "e1e2" @("-m", "v70_lcc_v5.exp_runner", "e1e2", "--threads", "$Threads")
    Invoke-Step "e4"   @("-m", "v70_lcc_v5.exp_runner", "e4",   "--threads", "$Threads")
    Invoke-Step "e5"   @("-m", "v70_lcc_v5.exp_runner", "e5",   "--threads", "$Threads")
    Invoke-Step "e6"   @("-m", "v70_lcc_v5.exp_runner", "e6",   "--threads", "$Threads")
}

foreach ($process in $shards) {
    Write-Host "waiting for E3 shard pid $($process.Id) ..."
    $process.WaitForExit()
    if ($process.ExitCode -ne 0) {
        Write-Warning "E3 shard pid $($process.Id) exited with $($process.ExitCode)"
    }
}

Invoke-Step "analysis"   @("-m", "v70_lcc_v5.analysis_v5")
Invoke-Step "report"     @("-m", "v70_lcc_v5.report_v5")
Invoke-Step "acceptance" @("-m", "v70_lcc_v5.acceptance_v5")
Write-Host "done. report: docs_v5\实验实施报告_v5.md"
