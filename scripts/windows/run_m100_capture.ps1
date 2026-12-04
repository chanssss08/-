# One-shot M100 REAL prospective collection on Windows; no GitHub Actions.
# Actual source captures use public ESPN endpoints; never invent missing data.
# Outputs are outside the repository under %LOCALAPPDATA%, not auto-pushed.
[CmdletBinding()]
param(
    [string]$RepositoryRoot = (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent),
    [string]$EvidenceRoot = (Join-Path $env:LOCALAPPDATA 'M100\Evidence'),
    [ValidateRange(1,72)]
    [int]$HorizonHours = 48,
    [switch]$IncludeSchedule
)

$ErrorActionPreference = 'Stop'
$RepositoryRoot = [System.IO.Path]::GetFullPath($RepositoryRoot)
$Runner = Join-Path $RepositoryRoot 'scripts\m100_windows_forward_runner.py'
if (-not (Test-Path -LiteralPath $Runner -PathType Leaf)) {
    throw "M100 runner not found in real cloned repository: $Runner"
}
if (-not (Test-Path -LiteralPath (Join-Path $RepositoryRoot 'data\matches\understat_xg_2018_2026.jsonl') -PathType Leaf)) {
    throw 'Required measured-xG archive missing. No fallback xG will be invented.'
}
$Git = Get-Command git -ErrorAction SilentlyContinue
if ($null -eq $Git) {
    throw 'Git is required for an actual code commit SHA; use a cloned repository.'
}
$Python = Get-Command py -ErrorAction SilentlyContinue
$Prefix = @()
if ($null -eq $Python) {
    $Python = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $Python) {
        throw 'Python 3.10+ not found; install Python to run local source audits.'
    }
} else {
    $Prefix = @('-3')
}

New-Item -Path $EvidenceRoot -ItemType Directory -Force | Out-Null
$Stamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
$Output = Join-Path $EvidenceRoot ("m100-" + $Stamp + "-" + $PID)
$ArgsList = @(
    $Runner, '--repository', $RepositoryRoot,
    '--output-root', $Output,
    '--horizon-hours', [string]$HorizonHours
)
if ($IncludeSchedule) {
    $ArgsList += @(
        '--schedule-league','eng.1',
        '--schedule-league','esp.1',
        '--schedule-league','ger.1',
        '--schedule-league','ita.1',
        '--schedule-league','fra.1',
        '--schedule-league','uefa.champions',
        '--schedule-league','uefa.europa'
    )
}

& $Python.Source @Prefix @ArgsList
$Code = $LASTEXITCODE
Write-Host ("M100 local evidence directory: " + $Output)
Write-Host ("Check: " + (Join-Path $Output 'local_pipeline_result.json'))
Write-Host 'NO_CALL / research-only. Neither green source checks nor captures validate betting accuracy.'
exit $Code
