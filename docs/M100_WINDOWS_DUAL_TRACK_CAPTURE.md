# M100 Windows + ChatGPT/GitHub dual-track evidence capture

**As of 2026-11-04:** the hosted Actions runs are failing within seconds,
without accessible job step logs. This page describes a **second, independent
execution path** that can collect new, prospective source bytes on an existing
Windows PC without paying for GitHub Actions runner minutes. This is a program
committed to the repository, **not an assertion that the user's Windows PC is
installed, configured, connected or has run it**.

## One-time prerequisites

Clone the private repository using authorized Git credentials. Use Python
3.10+ and Git for Windows. Have an internet connection that can reach ESPN
and a locally present, checked-in Understat measured-xG history and archive
manifest. Do not insert API tokens into Python source or in command-line
arguments. Retain original received bytes; never fabricate xG, bookmaker
publication clocks, results or timestamps.

Run software acceptance without network:

~~~powershell
cd C:\path\to\M99-6-Football--Analysis
python scripts\m100_schedule_offline_acceptance.py --report "$env:LOCALAPPDATA\M100\offline_acceptance_20261104.json"
~~~

If the report's directory does not already exist, the script creates it.
A pass validates the code-level regression set only, **not model accuracy**.
An existing report is deliberately not overwritten.

## Capture new future fixtures + xG research freezes

~~~powershell
cd C:\path\to\M99-6-Football--Analysis
powershell.exe -NoProfile -File .\scripts\windows\run_m100_capture.ps1
~~~

Include optional cross-competition schedule collection:

~~~powershell
powershell.exe -NoProfile -File .\scripts\windows\run_m100_capture.ps1 -IncludeSchedule
~~~

The wrapper uses `%LOCALAPPDATA%\M100\Evidence\m100-<UTC>-<PID>` and fails
rather than reusing an existing directory. Each evidence run includes, when
available, a `fixture_sources` directory with original ESPN response bytes
and their capture receipts, a raw-byte fixture identity audit, local ESPN
aggregator 1X2/spread/total candidates, a market movement observation audit
and optional unvalidated injury source records. It also attempts to freeze
prospective historical measured-xG research predictions with a declared Git
commit SHA, with no unsupported club/league xG imputation.

The local research freeze is **not** an official M100 prediction. Missing
injury feeds do not skip the whole match or re-enable starting lineups.
A missing future fixture, missing original bytes, missing measured-xG archive,
missing Git commit SHA, checksum mismatch or invalid original time is
reported as a blocker, not made into an artificial completed task.

Files of interest:

- `local_pipeline_result.json`: every attempted stage, actual exit code,
  SHA-256 for outputs and explicit blockers. This is always generated after
  an attempted run, even if capture fails.
- `fixture_sources/forward_index.json`: current observed fixtures with
  provenance, not a prediction or bookmaker consensus.
- `research_freezes/frozen_research_index.json`: new prospective measured-xG
  research archive if eligible, still **NO_CALL** / nonproduction.
- `same_batch_source_coverage.json`: exact-ID, same-source SHA-256 xG/market/
  injury audit **only if the required observation files were captured**.
- `schedule_batch.json`: optional cross-competition *observed* workload,
  not a validated fatigue adjustment. Full-time scoreboard receipt time
  is merely an upper bound for final-whistle time.

Only one public ESPN aggregator is used here; its field name `close` is **not**
evidence of bookmaker closing prices. The injury endpoint may return empty;
that **does not establish that there are no injuries**. Missing data stay
marked insufficient rather than quietly filled.

## Optional built-in Windows scheduling (user setup required)

This has **not** been installed on anyone's computer by ChatGPT. To enable
repeated local captures, configure Windows Task Scheduler to run the following
action from the *cloned repository directory* every 8 hours, under your own
Windows account, while your PC and internet are on:

- Program: `powershell.exe`
- Arguments: `-NoProfile -File "C:\path\to\M99-6-Football--Analysis\scripts\windows\run_m100_capture.ps1"`
- Start in: `C:\path\to\M99-6-Football--Analysis`

Avoid parallel overlapping runs or unbounded disk growth; raw evidence archives
are **never silently deleted**. Since each output path is immutable, repeated
runs need disk space and eventual manual retention decisions. There is no
automatic Git push, no API tokens or personal account synchronization implied
by these scripts. When reviewing locally generated artifacts, only publish
safely shareable hashes and research summaries to GitHub after ensuring the
full underlying original bytes are retained for audit. Publishing a local
report later does NOT retroactively prove ESPN's original publication clock.

## Remaining formal release barriers

Original publisher identity/timestamps, independent bookmakers' actual
opening/latest prices, Dutch/Portuguese measured-xG coverage and an untouched
predeclared outcome cohort remain unverified. M100 confidence, outcome
accuracy, CLV and return on investment cannot be asserted by a successful
source collection. Official production release stays closed.

**Status:** executable Windows pipeline and tests committed; no actual run
against the user's Windows environment has been performed. If the hosted
runner continues to fail, local acceptance and local prospective collection
can proceed without pretending the GitHub workflow passed.


## Continue the same work after full time: original-score review

The online Actions postmatch workflow cannot currently be relied on to execute,
so Windows has a **separate** review entrypoint that uses the existing
`scripts/m100_forward_postmatch_review.py` adapter for original ESPN
regulation-time full-time source bytes:

~~~powershell
cd C:\path\to\M99-6-Football--Analysis
powershell.exe -NoProfile -File .\scripts\windows\run_m100_postmatch.ps1
~~~

Or directly:

~~~powershell
python scripts\m100_windows_postmatch_runner.py --evidence-root "$env:LOCALAPPDATA\M100\Evidence" --repository . --output-root "$env:LOCALAPPDATA\M100\PostmatchReviews\my-unique-review-id" --max-batches 40
~~~

Each execution scans already saved distinct frozen research source batches,
SHA-checks their original frozen index against the original local capture
manifest and invokes the provider-native outcome adapter. All result
bytes/receipts are preserved in a new uniquely named postmatch output directory.
Missing real full-time statuses and mismatched source identities remain
`POSTMATCH_EVIDENCE_PENDING` or blocked; **not** guessed losses or wins.

A forecasted match may be present in multiple separate runs. The report
`windows_postmatch_review_manifest.json` therefore contains **per-original
freeze-batch** research scores and unresolved counts only, never a pooled
accuracy. It suppresses duplicate identical frozen-index hashes and reports
when the configured 40-batch limit omits any runs. For official M100 accuracy,
a separately specified immutable earliest-owner rule and untouched holdout
with authenticated source clocks remain necessary.

Do not run this against research files which were not captured before kickoff.
This script does not perform ongoing monitoring on behalf of ChatGPT: it is
installed and scheduled locally only by the Windows user. It never changes
the model weights or production release gate.

**Actual execution status:** scripts and synthetic regression tests have been
committed. No user's Windows machine has been operated from this conversation,
and hosted Actions' latest complete CI passes have not been verified.


### November 4 postmatch verification hardening

The standalone replay no longer accepts a scored outcome from a summary
JSON alone. It now reopens the locally saved original ESPN response bytes
and capture receipt, verifies their SHA-256 references, resolves the
immutable frozen source directory, checks its manifest digest, and compares
the score report's H/D/A probabilities against the original frozen
prediction file. It then recomputes log loss, three-class Brier score,
top-choice correctness and actual result from home/away goals. Tampering,
missing original archives, path escapes and result/probability conflicts
leave that case blocked rather than contributing a valid research score.

This does **not** establish independent publisher timestamps or officially
validated forecast accuracy.

The committed earliest-owner lifecycle snapshot from October 25 still
records 34 distinct fixtures, of which 15 had source-referenced research
results and 19 were awaiting outcomes. By November 4 all 19 scheduled
kickoffs are past their two-hour full-time-recheck threshold. Their old
NOT_KICKED_OFF labels must NOT be read as current live statuses. They
require renewed original ESPN full-time evidence and original earliest
frozen prediction bytes before any cohort performance claim. The hosted
Actions follow-up has not been verified as successful.
