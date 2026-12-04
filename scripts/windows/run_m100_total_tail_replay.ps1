# Standalone Windows whole-period tail research; no CI or paid APIs.
[CmdletBinding()]
param(
 [string]$RepositoryRoot = (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent),
 [string]$ReportRoot = (Join-Path $env:LOCALAPPDATA 'M100\HistoricalTailAudit'),
 [string]$HistoryStart = '2018-08-01',
 [string]$EvaluationStart = '2023-08-01',
 [string]$EvaluationEnd = '2026-07-31'
)
$ErrorActionPreference = 'Stop'
$RepositoryRoot = [System.IO.Path]::GetFullPath($RepositoryRoot)
$Script = Join-Path $RepositoryRoot 'scripts\m100_total_tail_paired_replay.py'
$Archive = Join-Path $RepositoryRoot 'data\matches\understat_xg_2018_2026.jsonl'
if (-not (Test-Path -LiteralPath $Archive -PathType Leaf)) {
 throw 'Original measured-xG historical archive missing; no fallback invented.'
}
if (-not (Test-Path -LiteralPath $Script -PathType Leaf)) {
 throw 'Original total-tail replay script missing.'
}
$Python = Get-Command py -ErrorAction SilentlyContinue
$Prefix = @()
if ($null -eq $Python) {
 $Python = Get-Command python -ErrorAction SilentlyContinue
 if ($null -eq $Python) { throw 'Python 3.10+ not found.' }
} else {
 $Prefix = @('-3')
}
New-Item -Path $ReportRoot -ItemType Directory -Force | Out-Null
$Tag = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
$Output = Join-Path $ReportRoot ('full-tail-' + $Tag + '-' + $PID + '.json')
$Arguments = @(
 $Script, '--input', $Archive, '--output', $Output,
 '--history-start', $HistoryStart,
 '--evaluation-start', $EvaluationStart,
 '--evaluation-end', $EvaluationEnd
)
& $Python.Source @Prefix @Arguments
$Code = $LASTEXITCODE
Write-Host ('M100 matched retrospective tail report: ' + $Output)
Write-Host 'Historical, not verified prospective; no new live model weights.'
exit $Code
