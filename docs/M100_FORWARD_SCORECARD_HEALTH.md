# M100: Prospective Frozen-Forecast Accuracy Completeness Gate

## Why this exists

The real forward research collector freezes forecasts repeatedly. Repeated
runs of the same match **are not extra independent games**, and missing or
unverifiable final scores cannot be discarded to inflate the success rate.
`scripts/m100_unique_forward_cohort.py` already assigns a distinct match
to its **earliest registered freeze**. The new
`scripts/m100_forward_scorecard_health.py` separately audits the **published
summary against the entire registered freeze history**, surfacing late
review/report coverage and unresolved reasons.

## What the audit validates

- Every research summary remains explicitly non-production and unauthenticated.
- Every declared reviewed run ID belongs to the registered set; reported
  freeze count and frozen-index digest match the registered immutable run.
- The exact set of distinct cases equals the union of selected registered
  run fixtures, and each match is owned by the earliest registered run,
  regardless of review order.
- Number of scored/unfinished fixtures, duplicate occurrences, and reported
  completeness are consistent with the available research review summary.
- A missing earliest run cannot be replaced by a more successful later
  forecast or counted as a loss. It is an unresolved source-coverage problem.
- Even if all **selected** fixtures were internally scored, any registered
  but unreviewed runs remain visible as a separate backlog.
- Incomplete research cohorts **cannot contain a published accuracy number**.
  Reasons (pending final, ESPN evidence pending, invalid frozen probability,
  source/review missing, etc.) are shown by league.

New postmatch research summaries preserve the exact `selected_run_ids` used
by the rolling seven-day collector. Old summaries can be read only when
every selected run has a corresponding report; otherwise no missing run may
be silently inferred. The postmatch workflow now requires the health
audit to pass **before publishing** its summary. The regular M99 release
audit also reads the committed registry and latest summary, and retains the
independently recomputed **coverage** report as a GitHub Actions artifact.

## What this does *not* prove

The health report does not reopen every original outcome capture or all
historical M100 source archives. Its validation of the compact review
summary does not independently reconstruct actual 90-minute scores, model
probabilities, outcome publication times or external publisher identity.
A SHA-256 reference establishes file equality **when original bytes are
available**, not an independently authenticated time or provenance.

Do not report model "recent accuracy", ROI, Asian handicap / totals
performance or external sample-out-of-sample validation from a partial
research cohort. The official M100 production gate remains CLOSED;
`NO_CALL` and `official_m100_accuracy_changed: false` remain unchanged.

## Running within the GitHub evidence workflow

`python scripts/m100_forward_scorecard_health.py --registry
data/matches/m100_forward_freeze_registry.json --summary
data/matches/m100_real_postmatch_latest.json --output
data/matches/m100_forward_scorecard_health.json`

The current live registry can legitimately advance beyond the last published
postmatch summary. That is recorded as
`registry_runs_not_in_review` and
`registered_fixtures_absent_from_review_selection`, never interpreted as
a failed prediction or converted into a misleading partial hit rate.


## Earliest-freeze review selection across calendar windows

The previous nightly postmatch collector selected the latest 25 runs that were
**less than seven days old**. A fixture whose earliest valid frozen model run
aged beyond seven days could therefore disappear from follow-up while its
score was still missing. Taking a newer freeze in its place would amount to
backfilling the model after seeing more information and is forbidden.

`scripts/m100_forward_review_selection.py` now selects **up to 25 earliest
owner runs** using the complete immutable run registry. A later run containing
only fixtures originally frozen in an earlier run is *not* downloaded again.
Those extra runs are explicitly counted in
`duplicate_only_later_runs_not_fetched`. This is neither a deletion of the
registered history nor additional independent forecasts.

The selection report, stored alongside native scoreboard source captures
as `postmatch/review_selection.json`, contains the complete distinct fixture
count, selected owner run IDs, capacity backlog, and selected owners older
than GitHub's 90-day workflow-artifact retention window. **Expired owner
artifacts remain unresolved; they cannot be replaced by a newer forecast.**
A capacity backlog over 25 primary runs is visible and prohibits a
whole-registry completeness claim. The selection is fail-closed if the
registry clocks or run IDs are invalid.

`m100_forward_scorecard_health.py` now distinguishes unreviewed
**earliest owner runs** (a genuine coverage gap) from unreviewed
**duplicate-only later runs** (safe to omit during result acquisition).
It exposes `full_distinct_fixture_owner_coverage_verified` separately
from the older `full_registry_coverage_verified` flag. Even a complete
internal cohort does **not** authenticate the ESPN source or authorize
official accuracy; the unchanged `production_ready: false` and
`overall_accuracy_authorized: false` are explicit.

## Original-kickoff lifecycle evidence (2026-10-25)

The frozen registry and compact published accuracy summary cannot by
themselves distinguish **not yet kicked off** from **90-minute result
evidence missing**. The postmatch job therefore now runs
`scripts/m100_forward_pending_lifecycle.py` after downloading the ORIGINAL
earliest-owner GitHub Actions artifacts and postmatch reviews.

It checks every selected owner's frozen index SHA-256 against the registry
without executing archived model source, verifies exact fixture IDs and
original declared UTC kickoff times, and binds each research review to the
same original index hash. It separately reports:

- `NOT_KICKED_OFF`: the current UTC time is before the original kickoff;
- `MAY_BE_PLAYING`: kickoff has passed but the strict 2-hour result guard
  has not;
- `DUE_TO_RECHECK_FINAL_SOURCE`: an earlier review was pre-final, but the
  clock now permits collecting the 90-minute result evidence;
- `90MIN_FINAL_SOURCE_NOT_CONFIRMED`: a post-guard capture still could not
  verify the completed original ESPN 90-minute scoreboard;
- `ORIGINAL_FROZEN_INDEX_UNAVAILABLE` or
  `POSTMATCH_REVIEW_ARTIFACT_MISSING`: the earliest owner's original
  evidence is absent; never substitute a later freeze;
- `INTERNALLY_SCORED_UNAUTHENTICATED` for a hash-bound completed outcome.
  This is not official M100 release-gate scoring.

Selection capacity or expired artifacts remain separately visible; missing
evidence never becomes a fake kickoff or a model loss. Cases, timestamps,
earliest research freeze IDs and the next possible 90-minute source-check
time are stored in `postmatch/pending_lifecycle.json` and published to
`data/matches/m100_forward_pending_lifecycle.json` after the workflow
passes. The full raw captured match results remain in the protected
90-day workflow evidence artifact.

The result counts are retrospective *availability diagnostics only*.
A two-hour guard is a minimum time check, not proof of regulation final.
Kickoff and retrieval times from these systems are not independently
attested, and no accuracy, official opening/closing odds or ROI claim is
authorized. **M100 production remains CLOSED.**


## Strict whole-cohort frozen-outcome calibration audit

The additional `scripts/m100_forward_calibration_gate.py` is run on
**original per-run research postmatch review files** (the complete evidence
artifacts, not just the compact scorecard summary) before any new summary
can be published. It reconstructs the earliest-freeze deduplicated cohort
from the registered model runs and independently recomputes top-choice,
three-class Brier and log-loss from each bound original case. It checks
that the resulting distinct cases and any reported summary metrics are
identical. A missing original run, missing/replaced fixture, corrupt score
formula, altered frozen probability, or a newly registered unreviewed
primary run cannot produce an official performance claim.

When **ANY** earliest registered frozen fixture is unresolved, the audit
publishes `INCOMPLETE_COHORT_METRICS_WITHHELD` with **NULL** for the overall
research scores and confidence calibration. It reports only coverage by
league (registered, research-scored, unresolved). No metric from a partial,
selected-only or convenient subset may stand in for overall accuracy.

After every unique original fixture is research-scored, retrospective
descriptive scores (top-choice, mean Brier, mean log-loss) may appear, with
a neutral fixed uniform-1X2 reference (`2/3` Brier, `ln(3)` log-loss).
These are not a live bookmaker benchmark. Confidence reliability bins
also require at least **100** distinct completed fixtures and at least
**10** observations in every nonempty confidence bin. This is a minimum
descriptive stability threshold, **not a statistically validated calibration
test**. Missing evidence never authorizes training, feature reweighting or
OOS performance claims.

The new postmatch workflow generates a retained Actions artifact
`postmatch/forward_calibration_readiness.json` and publishes
`data/matches/m100_forward_calibration_readiness.json` only after the
original-freeze outcome, lifecycle and completeness gates all succeed.

*Evidence boundaries:* original frozen model input and original ESPN
response bodies are **not reopened** by this compact calibration audit;
only already bound per-run review records are available. Independent
source clocks, original publisher authenticity and a truly untouched
holdout remain unverified. The M100 production gate stays CLOSED.
