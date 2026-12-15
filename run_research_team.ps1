# The default run is read-only. -Apply serializes the specialists.
[CmdletBinding(DefaultParameterSetName="Task")]
param(
    [Parameter(Mandatory, ParameterSetName="Task", Position=0)]
    [ValidateNotNullOrEmpty()][string]$Task,
    [Parameter(Mandatory, ParameterSetName="Smoke")][switch]$Smoke,
    [Parameter(ParameterSetName="Task")][switch]$AllRoles,
    [Parameter(ParameterSetName="Task")][switch]$Apply,
    [Parameter(ParameterSetName="Task")][string]$Case,
    [Parameter(ParameterSetName="Task")][switch]$Study,
    [ValidateRange(1,3)][int]$Workers = 3,
    [ValidateRange(1,86400)][int]$TimeoutSeconds = 600,
    [string]$Python = "D:\Anaconda\python.exe"
)
$ErrorActionPreference = "Stop"
$arguments = @("-u", "-m", "research_team", "--workers", "$Workers", "--timeout", "$TimeoutSeconds")
if ($Smoke) {
    $arguments += "--smoke"
} else {
    $arguments += "--task=$Task"
    if ($AllRoles) { $arguments += "--all-roles" }
    if ($Apply) { $arguments += "--apply" }
    if ($Case) { $arguments += "--case=$Case" }
    if ($Study) { $arguments += "--study" }
}
Push-Location -LiteralPath $PSScriptRoot
try {
    & $Python @arguments
    if ($LASTEXITCODE -ne 0) { throw "Research team failed, exit $LASTEXITCODE" }
} finally {
    Pop-Location
}
