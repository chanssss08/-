# One-shot all-league M100 retrospective goal-dispersion comparison on Windows.
# Use actual measured-xG archive from the user's local authorized repository.
# No fixed 12/19-match cap, no paid service, no recalibration and no auto-push.
[CmdletBinding()]
param(
    [string]$RepositoryRoot = (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent),
    [string]$OutputRoot = (Join-Path $env:LOCALAPPDATA 'M100\ResearchBenchmarks'),
    [string]$HistoryStart = '2022-08-01',
    [string]$EvaluationStart = '2024-08-01',
    [string]$EvaluationEnd = '2026-10-31'
)

$ErrorActionPreference = 'Stop'
$RepositoryRoot = [System.IO.Path]::GetFullPath($RepositoryRoot)
$Archive = Join-Path $RepositoryRoot 'data\matches\understat_xg_2018_2026.jsonl'
$PythonScript = Join-Path $RepositoryRoot 'scripts\m100_score_tail_full_archive_compare.py'
if (-not (Test-Path -LiteralPath $Archive -PathType Leaf)) {
    throw 'Measured-xG original archive not found; refuse to invent results.'
}
if (-not (Test-Path -LiteralPath $PythonScript -PathType Leaf)) {
    throw 'Five-league score-tail comparison source not found.'
}
$Python = Get-Command py -ErrorAction SilentlyContinue
$Prefix = @()
if ($null -eq $Python) {
    $Python = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $Python) { throw 'Python 3.10+ must be installed.' }
} else {
    $Prefix = @('-3')
}
New-Item -ItemType Directory -Path $OutputRoot -Force | Out-Null
$Utc = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
$Output = Join-Path $OutputRoot ("m100-tempo-paired-" + $Utc + "-" + $PID + ".json")
$Arguments = @(
    $PythonScript, '--input', $Archive, '--output', $Output,
    '--history-start', $HistoryStart,
    '--evaluation-start', $EvaluationStart,
    '--evaluation-end', $EvaluationEnd,
    '--max-evaluated-per-league', '2000'
)
& $Python.Source @Prefix @Arguments
$Status = $LASTEXITCODE
Write-Host ("Research paired score comparison: " + $Output)
Write-Host 'Output remains local, retrospective, uncalibrated and nonproduction.'
exit $Status
