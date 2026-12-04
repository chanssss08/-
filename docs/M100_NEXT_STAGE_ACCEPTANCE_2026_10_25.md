# M100 next-stage acceptance: predictive error and evidence gate

Status: RESEARCH ONLY — production gate CLOSED. This document defines next-stage
acceptance checks; it does not assert that they have already passed.

## Verified starting point (2026-10-25 repository inspection)
- Calendar evaluation: 450 completed EPL results, 330 eligible predictions,
  120 insufficient-history exclusions; 280 matched market comparisons.
- 330 forecasts: 1X2 accuracy 45.45%, log loss 1.066272, Brier 0.642809.
- 330 frequency baseline: 38.48%, log loss 1.106115, Brier 0.671696.
- Common 280: model accuracy 45.71%, log loss 1.064312, Brier 0.641581;
  market accuracy 48.57%, log loss 1.029990, Brier 0.621788.
- Under-2.5 Brier 0.253917; top-score hit rate 12.42%.
- Later 7-of-15 observed-subset scoring is *descriptive*, not official accuracy
  or independent prospective model validation.

## Non-negotiable safeguards
1. Never treat retrospective date-ordered replay as evidence of historical
   availability: keep collection times and provenance disclosed.
2. Do not tune or select variants on inspected dates and then report the same
   dates as untouched OOS. Require a new genuinely pre-registered future cohort.
3. Never fabricate xG, opening/live odds, injury snapshots, lineup information
   or forecasts when source evidence is missing. Starting lineups are optional;
   absence disables lineup-specific analysis, not the whole fixture.
4. Capture independent bookmaker opening and latest paired quotes with timestamps
   and identities before describing shifts or agency attitude; reject missing
   pairs and provider duplicates. Do not infer real-time moves from archived
   un-timestamped closing lines.
5. Preserve explicit abstention flags when a recommendation lacks enough evidence;
   make market/no-market scenarios auditable and separately scored.
6. No official accuracy or ROI based on an incomplete or selected subset.
   Historical stake returns without trustworthy pre-match offered odds are not
   reproducible betting performance.

## Next upgrade acceptance matrix
| Workstream | Required output | Pass criterion |
|---|---|---|
| Coverage | Per-league and per-date match totals, xG sample counts, missing-data causes | All exclusions enumerated, denominator preserved |
| 1X2 | Frozen pre-match H/D/A vector with source/time metadata | Unique fixture identity, finite probabilities summing to one |
| Calibration | Reliability bins and multiclass Brier/log loss vs league and same-fixture market | Genuine future evaluation; report paired uncertainty |
| Scores | Full 0–0 through tail goal-mass check, top-k scores and conditional 2/3-goal concentration | Normalized total mass; no hand-picked score clustering |
| Totals | Separate probabilities and paired market odds for every available threshold | Monotonic cumulative probabilities, missing odds => no value call |
| Handicap | Asian quarter-line push/half-win rules, paired prices and line evolution | Correct settlement and source-bound prices; otherwise NO_CALL |
| Sources | Raw body hash, capture time, fixture IDs, independent sources | No retrospective provenance substitution |
| Release | CI regression, frozen-first forecast audit, coverage, future holdout | Fail closed if any mandatory evidence is missing |

## Reporting contract
Every future match report must distinguish:
- verified pre-match facts;
- unavailable or date-unverified evidence;
- model-only research direction;
- market comparison (only on independently source-bound quotes);
- 1X2, handicap, goals, and score outputs or explicit NO_CALL;
- confidence and source/coverage limitations.

## Current decision
No parameter retuning is justified by the inspected cohorts alone. The current
research model is weaker than the de-vigged market on shared historical fixtures.
Keep the release gate closed until prospective data, source times, calibrated
results, and CI evidence exist. The next technical milestone is to implement and
test the above denominator-aware diagnostics against immutable forecasts.
