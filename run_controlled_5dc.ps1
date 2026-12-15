# Reproduce the paired 5-DC study without writing to the legacy paper folders.
param(
    [string]$Python = "D:\Anaconda\python.exe",
    [ValidateRange(1, 24)][int]$Workers = 10,
    [switch]$Reuse,
    [switch]$TeamReview
)
$ErrorActionPreference = "Stop"
function Invoke-ControlledStep([string[]]$Arguments) {
    & $Python @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Study failed at $($Arguments -join ' ')" }
}
Push-Location -LiteralPath $PSScriptRoot
$before = @{}
try {
    foreach ($key in "OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","OMP_NUM_THREADS","NUMEXPR_NUM_THREADS") {
        $before[$key] = [Environment]::GetEnvironmentVariable($key, "Process")
        [Environment]::SetEnvironmentVariable($key, "1", "Process")
    }
    Invoke-ControlledStep @("-m","pytest","v70_lcc_v4/tests","-q")
    $small = "$([Math]::Min($Workers,4))"
    if (-not $Reuse) {
        Invoke-ControlledStep @("-u","-m","v70_lcc_v4.run_controlled","--workers","$Workers")
        Invoke-ControlledStep @("-u","-m","v70_lcc_v4.frontier_5dc","--workers",$small,"--reference-limit","60")
        Invoke-ControlledStep @("-u","-m","v70_lcc_v4.extension39","--workers","$([Math]::Min($Workers,4))")
        Invoke-ControlledStep @("-u","-m","v70_lcc_v4.mechanism_checks","--workers",$small,"--reuse")
        Invoke-ControlledStep @("-u","-m","v70_lcc_v4.corridor_controls","--workers",$small,"--reuse")
        Invoke-ControlledStep @("-u","-m","v70_lcc_v4.forecast_sensitivity","--workers",$small)
        Invoke-ControlledStep @("-u","-m","v70_lcc_v4.service_sensitivity","--workers",$small)
    } else {
        Invoke-ControlledStep @("-m","v70_lcc_v4.extension39","--reuse")
    }
    Invoke-ControlledStep @("-m","v70_lcc_v4.audit_controlled")
    Invoke-ControlledStep @("-u","-m","v70_lcc_v4.verify_generation","--workers","$([Math]::Min($Workers,4))")
    Invoke-ControlledStep @("-m","v70_lcc_v4.analyze_controlled")
    Invoke-ControlledStep @("-m","v70_lcc_v4.audit_generation")
    Invoke-ControlledStep @("-m","v70_lcc_v4.temporal_match")
    Invoke-ControlledStep @("-u","-m","v70_lcc_v4.accept_rectified","--workers",$small)
    Invoke-ControlledStep @("-u","-m","v70_lcc_v4.accept_sensitivity")
    Invoke-ControlledStep @("-m","v70_lcc_v4.publish_rectified")
    Write-Host "Completed paper_5dc_controlled_v2/manuscript_zh.md"
    if ($TeamReview) {
        & (Join-Path $PSScriptRoot "run_research_team.ps1") -Python $Python -AllRoles -Study -Case main/regular -Task (
            "Review paper_5dc_controlled_v2/manuscript_zh.md against its tables. " +
            "Check paired inputs, service, AC limits, carbon and curtailment tradeoffs. " +
            "Report inconsistencies with source paths in Chinese. Do not change files."
        )
    }
} finally {
    foreach ($key in $before.Keys) {
        [Environment]::SetEnvironmentVariable($key, $before[$key], "Process")
    }
    Pop-Location
}
