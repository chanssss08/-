# M100 model-accuracy repair: empirical challenger laboratory

The production M100 xG prediction **remains unchanged** until reproducible
evidence establishes improvement. The aim is to fix low recent accuracy
rather than adding unevaluated hand-written team/market weights.

## New model candidates (same fixture cohort)
- `baseline`: unchanged venue-split team attack/defence with shrinkage 8.
- `time_decay`: 180-day exponential down-weighting of older league xG.
- `pooled`: league home/away normalization, joint team attack/defence
  fitted on all league fixtures (including cross-venue games), exposure 8.
- `time_decay_pooled`: combined 180-day time decay and pooling.

The benchmark loads actual completed goal outcomes and measured xG from the
committed Understat archive; it does NOT load bookmaker or image odds, starts
with prior matches, excludes same-calendar-day xG, evaluates the exact SAME
fixtures for every candidate, reports sample size, 1X2 single-choice accuracy,
3-class Brier, log-loss and block-bootstrap 95% confidence intervals of
candidate minus baseline log-loss. Split and candidate list are
predeclared in `.github/workflows/m100-archive-challenger.yml`.
The GitHub Action retains the report as a separate 30-day diagnostic artifact
instead of overwriting existing production or release-gate records.

**Critical limitations:** the historical xG archive was fetched in 2026 after
older matches; date-order replay is not external pre-match availability
attestation, even though it can compare formulas. The 2025/26 season is already
inspected and cannot count as a fresh untouched holdout. Bootstrap intervals
describe that already inspected archive only; no independent source ID or
bookmaker closing prices are authenticated. High win-rate from this diagnostic
must NOT be promoted to M100 real live accuracy, betting ROI or probabilities.
No injury, lineup, bookmaker odds, market blending or subjective institution
predictions are incorporated.

## Decision policy

Do not change official `historical_model.DEFAULTS` or live prediction
probabilities based solely on a better value in one backtest. A candidate must
pass full date-separated testing, same-fixture outcomes and fair market
comparison across leagues, source byte receipts and fresh forward untouched
fixtures. If a candidate is worse, reject it: a failed experiment is valuable
information and must remain visible. Official release gate stays closed.


## Actual measured archive experiment: 24 Oct 2026 (not certified live)

The PR-run GitHub Action evaluated all five league cohorts in one fixed
chronological 2025-08-01 through 2026-07-31 interval, with earlier archive
rows since 2022-08-01 supplying prior xG only. The same outcomes were used
for every candidate. Raw Understat data were fetched in 2026 after historical
kickoffs, so this is NOT an independent original-prematch timestamp test.

| League | Paired cases | Unchanged M100 win accuracy | Time-decay+pooled win accuracy | Baseline log loss | Candidate log loss |
| --- | ---: | ---: | ---: | ---: | ---: |
| EPL | 370 | 48.38% | 50.81% | 1.042384 | 1.025820 |
| Ligue 1 | 296 | 50.68% | 52.03% | 1.005395 | 0.985765 |
| Bundesliga | 296 | 53.38% | 56.08% | 1.008991 | 0.975712 |
| Serie A | 370 | 48.92% | 52.97% | 1.028002 | 0.999242 |
| La Liga | 361 | 51.80% | 52.08% | 0.995902 | 0.981545 |

The challenger has lower 3-class Brier and lower log loss in all five
inspected league cohorts and better single-choice accuracy for these five.
A plain `time_decay` alone worsened log loss in all five and must not be
substituted. The scorecard does NOT establish superiority to actual
pre-kickoff bookmaker markets, real-world 2026-10-24 analysis or a new
untouched future season. These selections are informed by inspected data.

## New opt-in research usage

`historical_model.forecast_history(..., config={"research_variant":
"time_decay_pooled", ...})` and M100 `history_config` allow using that
historically promising **research candidate** to produce a separate output
when explicitly requested. The unchanged `baseline` remains the DEFAULT.
The variant uses all available strictly prior source-eligible league rows,
with a 180-day half-life and pooled team attack/defence coefficients,
without lineups, bookmaker inputs, current-match xG or outcome access.

It remains `NO_CALL` and `production_ready: false`. Do not retrospectively
edit any frozen baseline match, apply this variant to those frozen
predictions, claim 2025/26 is a fresh untouched test, or recalibrate
probabilities against previously examined scores. This opt-in model is
intended for a separately versioned forward-cohort trial.
