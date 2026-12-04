# Standalone original ESPN FULL-TIME capture and frozen research replay.
# This DOES NOT certify official M100 accuracy or merge overlapping cohorts.
[CmdletBinding()]
param(
    [string]$RepositoryRoot = (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent),
    [string]$EvidenceRoot = (Join-Path $env:LOCALAPPDATA 'M100\Evidence'),
    [string]$ReviewsRoot = (Join-Path $env:LOCALAPPDATA 'M100\PostmatchReviews'),
    [ValidateRange(1,200)]
    [int]$MaxBatches = 40
)

$ErrorActionPreference = 'Stop'
$RepositoryRoot = [System.IO.Path]::GetFullPath($RepositoryRoot)
$Script = Join-Path $RepositoryRoot 'scripts\m100_windows_postmatch_runner.py'
if (-not (Test-Path -LiteralPath $Script -PathType Leaf)) {
    throw "Postmatch review script not found: $Script"
}
if (-not (Test-Path -LiteralPath $EvidenceRoot -PathType Container)) {
    throw 'No local source evidence directory has been created. No scores may be invented.'
}
$Python = Get-Command py -ErrorAction SilentlyContinue
$Prefix = @()
if ($null -eq $Python) {
    $Python = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $Python) {
        throw 'Python 3.10+ not found. No source score can be verified.'
    }
} else {
    $Prefix = @('-3')
}
New-Item -Path $ReviewsRoot -ItemType Directory -Force | Out-Null
$Stamp = [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
$Output = Join-Path $ReviewsRoot ("m100-review-" + $Stamp + "-" + $PID)
$Arguments = @($Script, '--repository', $RepositoryRoot, '--evidence-root', $EvidenceRoot,
               '--output-root', $Output, '--max-batches', [string]$MaxBatches)
& $Python.Source @Prefix @Arguments
$Code = $LASTEXITCODE
# The committed primary-freeze lifecycle snapshot is intentionally NOT
# rewritten. Refresh a separate as-of queue: old NOT_KICKED_OFF labels
# may now need original 90-minute scoreboard evidence rechecks.
$FreshnessScript = Join-Path $RepositoryRoot 'scripts\m100_forward_lifecycle_freshness.py'
$PriorSnapshot = Join-Path $RepositoryRoot 'data\matches\m100_forward_pending_lifecycle.json'
if ((Test-Path -LiteralPath $Output -PathType Container) -and
    (Test-Path -LiteralPath $FreshnessScript -PathType Leaf) -and
    (Test-Path -LiteralPath $PriorSnapshot -PathType Leaf)) {
    $FreshnessOutput = Join-Path $Output 'original_primary_freeze_recheck_queue.json'
    & $Python.Source @Prefix $FreshnessScript --snapshot $PriorSnapshot --output $FreshnessOutput
    if ($LASTEXITCODE -eq 0) {
        Write-Host ("Historical earliest-freeze recheck queue: " + $FreshnessOutput)
    } else {
        Write-Warning 'Historical lifecycle freshness audit failed; no unverified results were inferred.'
    }
}
Write-Host ("M100 postmatch evidence: " + $Output)
Write-Host ("Manifest: " + (Join-Path $Output 'windows_postmatch_review_manifest.json'))
Write-Host 'Do NOT pool overlapping frozen cohorts or claim official calibrated accuracy.'
exit $Code
