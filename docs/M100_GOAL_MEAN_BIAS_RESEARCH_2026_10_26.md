# M100 research challenger: calibrated goal means (2026-10-26)

**Scope:** research only. Default baseline and production release gate remain unchanged. This document records a real historical replay, not independently time-attested pre-match predictions.

## Problem identified

In the reused 2025-26 Understat archive, the original independent-Poisson M100 estimated a 35.6159% frequency of four-or-more total goals; observed frequency was 29.7106%. The 1X2 favorite calibration check did **not** establish general overconfidence: among 192 baseline cases with a side above 60% predicted win probability, mean forecast was 65.871%, whereas 72.396% won. Blanket favorite shrinkage is unsupported by this sample.

## Fixed research experiment

- Archive: `data/matches/understat_xg_2018_2026.jsonl`, locally verified SHA-256 `76aa01611b4e368c81e775c90bdb631345d51f9ff962e56dd7cbee14c1e0a2d9`.
- Five leagues, strictly earlier calendar dates supply xG features for each fixture; no same-day fixture is added before its predictions.
- Historical archive timestamps and source identities are **not** authenticated as pre-kickoff. The source archive is previously examined, so the later season **is not untouched**.
- 2024-25 calibration/selection: 1,673 identical-fixture cases. Twelve fixed candidates: total goal mean multipliers 0.88/0.92/0.96/1.00 multiplied by relative team-goal gap factors 0.8/0.9/1.0. Lowest 1X2 log loss was (0.96, 1.0), at 0.998762 versus baseline 0.998782 (trivial difference).
- 2025-26 follow-up replay: 1,693 identical-fixture cases. The selected candidate scales both predicted means by 0.96 while leaving their ratio unchanged. Max-goals cap 12 was used for this **diagnostic** replay, whereas the research forecast candidate computes with the usual cap of 30.

| Metric | Baseline | goals_96 | Candidate minus baseline |
|---|---:|---:|---:|
| 1X2 accuracy | 0.505021 | 0.505021 | 0 |
| 1X2 log loss | 1.017024 | 1.016871 | -0.000153 |
| 1X2 multiclass Brier | 0.607822 | 0.607899 | +0.000077 (worse) |
| Over 3.5 Brier | 0.209444 | 0.206880 | -0.002564 |
| Mean P(4+ goals) | 0.356159 | 0.329717 | -0.026442 |
| Observed fraction 4+ | 0.297106 | 0.297106 | — |

Paired calendar-date block bootstrap (2,000 seeded repetitions), candidate minus baseline:
- 1X2 log loss 95% interval: [-0.000886, +0.000585] (includes zero).
- 1X2 Brier: [-0.000384, +0.000532] (includes zero).
- Over 3.5 Brier: [-0.003694, -0.001378].

The 4+ goal Brier improvement varied by league: EPL -0.003002; La Liga -0.004813; Ligue 1 -0.002596; Bundesliga **+0.002044 (worse)**; Serie A -0.003596.

## Engineering decision

- Accept `history_config.research_variant = "goals_96"` as a strictly opt-in challenger. Both team expected goals are scaled by a fixed factor; distributions, 1X2, goal totals, score suggestions and theoretical line probabilities use the same corrected means.
- Keep `baseline` as the default and do not write to any frozen historic prediction.
- No lineup analysis is applied and no missing bookmaker prices are fabricated.
- Preserve the release gate: `NO_CALL`, `production_ready=false`, no betting-value claim.
- **Do not promote** the candidate on these data: tiny and statistically uncertain 1X2 benefit, Brier slightly worse, variation by league, reused historical dataset with no independently authenticated pre-match evidence.

The experiment evaluates a possible correction to too-high total-goal expectations; it is not a proven improvement of live forecasting performance.
