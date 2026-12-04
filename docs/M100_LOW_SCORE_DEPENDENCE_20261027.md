# M100 low-score dependence repair: opt-in research challenger

## Why this exists

The old independent-Poisson M100 structural score distribution does not model
within-match dependence between the two teams' low goal counts. This can
understate draws and distort exact 0-0/1-1 scores. A small set of recent
fixtures is **not** sufficient justification to retune the default model.

This patch adds a strictly opt-in candidate
`history_config = {"research_variant": "time_decay_pooled_dc", "shrinkage": 2.0}` (the exactly replayed candidate). Specifying only the research variant keeps the existing default prior 8.0, for which these comparative metrics are **not** asserted.
It uses the **same previously selected time-decay pooled xG means** and a fixed
research Dixon–Coles low-score adjustment `rho=-0.12`:

- 0-0 probability factor: `1 - home_mean * away_mean * rho`;
- 0-1: `1 + home_mean * rho`;
- 1-0: `1 + away_mean * rho`;
- 1-1: `1 - rho`.

Full 31×31 mass is checked; all probabilities stay nonnegative for supported
xG means 0..8. The marginal goal distributions and 4+ goal tail are
preserved to floating-point tolerance. The original default remains unchanged.

**Critical consistency fix:** 1X2, exact scores, goal buckets, BTTS, Asian
handicap, odds-free quarter-line projections and theoretically settled
source-bound market quotes all use the *same selected score matrix* for this
candidate. Previously every downstream output independently reconstructed
an independent-Poisson matrix. This opt-in integration prevents the new
1X2 calculation from disagreeing with other markets.

## Historical retrospective (not forward validation)

Archive: `data/matches/understat_xg_2018_2026.jsonl`
SHA-256 `76aa01611b4e368c81e775c90bdb631345d51f9ff962e56dd7cbee14c1e0a2d9`.
Five major European leagues, identical earlier-date prior-xG fixtures.
For comparability with the prior-grid experiment, shrinkage is 2.0
and the score matrix covers 0..30 goals per side. Neither season is a
genuinely untouched or publisher-timestamp-authenticated live holdout.

| Historical comparison | N | Correlation | Baseline pooled time-decay | Opt-in DC (-0.12) |
|---|---:|---|---:|---:|
| 2024-25 | 1,673 | 1X2 log loss (lower better) | 0.974041 | 0.971392 |
| 2024-25 | 1,673 | multiclass Brier | 0.578886 | 0.577663 |
| 2024-25 | 1,673 | single-choice accuracy | 53.7358% | 53.7358% |
| 2024-25 | 1,673 | mean predicted draw | 22.1545% | 24.5853% |
| 2024-25 | 1,673 | actual draw | 24.7460% | 24.7460% |
| 2025-26 | 1,693 | 1X2 log loss | 0.991938 | 0.989290 |
| 2025-26 | 1,693 | multiclass Brier | 0.590609 | 0.589372 |
| 2025-26 | 1,693 | single-choice accuracy | 52.5103% | 52.5103% |
| 2025-26 | 1,693 | mean predicted draw | 22.5511% | 25.0447% |
| 2025-26 | 1,693 | actual draw | 25.3396% | 25.3396% |

Paired calendar-day block bootstrap of candidate-minus-original log loss
(2,000 seeded resamples): 2024-25 [-0.005624, +0.000261];
2025-26 [-0.005664, +0.000153]. **Both intervals include zero**, so there
is no demonstrated statistically reliable score improvement at this level
and **no increase in first-direction hit rate**. Per-league results vary:
France 2024-25 worsened for the low-score adjustment.

## Acceptance and reporting

- Default baseline, existing `time_decay_pooled`, source/body validity,
  historical snapshot hashes, and old frozen predictions must not change.
- Missing history or invalid fixture identity still blocks research prediction.
- No bookmaker input or lineup data enters xG/distribution computation.
- Any correlated candidate output must carry `NO_CALL`, 
  `production_ready=false`, and no verified live accuracy claim.
- The historical archive was retrieved after matches were played, has been
  previously examined, and does not certify pre-kickoff source availability.
- The patch is a **research algorithm candidate**, not an authorized
  production fix for market ROI, Asian line selection, or live accuracy.

Reproduce historical diagnostics via
`scripts/m100_archive_challenger_benchmark.py` with
`variants=("baseline", "time_decay_pooled", "time_decay_pooled_dc")`
and `shrinkage=2.0` for matched earlier-date archive fixtures.
