# M100 model repair: do not optimize 1X2 by degrading goal-score markets (2026-10-27)

## Problem confirmed on 3,366 identical historical fixtures

The previously added opt-in `time_decay_pooled_dc` low-score adjustment
fixed some 1X2 draw bias **but** made exact-score likelihood and
BTTS probability scoring worse in both inspected seasons. It therefore
does **not** count as a comprehensive model-quality improvement.

The existing retrospective benchmark only gave 1X2 log loss, Brier and
top-one accuracy; consequently the above regression was previously invisible.

This change adds proper-score evaluation on the **same 31x31 score matrix**
for exact 90-minute score (negative log likelihood), O/U 2.5 and 3.5
(binary Brier) and both-teams-to-score (binary Brier). It exposes
`relative_multimarket_tradeoffs` relative to unchanged
`time_decay_pooled` with explicit improved/worsened metrics and
`production_promotion_authorized=false`.

## Research goal-rate candidate

New opt-in `history_config={"research_variant":
"time_decay_pooled_goals_94","shrinkage":2.0}` multiplies both estimated
team goal means by **0.94** before constructing all subsequent score and
market probabilities. This does **not** adjust relative strength, fit
league-specific weights or make any bookmaker claims. The normal
`baseline` and previously frozen research outputs are unchanged.

The candidate is another *post-hoc* explored option: **both** date
ranges below were previously inspected. No claim of independent validation
or statistical significance is authorized.

Archive SHA-256:
`76aa01611b4e368c81e775c90bdb631345d51f9ff962e56dd7cbee14c1e0a2d9`.
Five European leagues; measured earlier-calendar xG only, from source
retrieved after historic games. Pooled prior strength 2 in every column,
and all candidates on the identical valid fixture identity sets.
Lower numbers indicate better forecasts.

### 2024–25: 1,673 retrospective fixtures

| Method | 1X2 log loss | Exact score log loss | O2.5 Brier | O3.5 Brier | BTTS Brier |
|---|---:|---:|---:|---:|---:|
| pooled time-decay | 0.974041 | 2.909831 | 0.243597 | 0.209865 | 0.248202 |
| pooled + Dixon–Coles -0.12 | 0.971391 | 2.912395 | 0.243597 | 0.209865 | 0.248588 |
| pooled + goal-means x0.94 | 0.973391 | 2.901641 | 0.241581 | 0.207872 | 0.248352 |

### 2025–26: 1,693 retrospective fixtures

| Method | 1X2 log loss | Exact score log loss | O2.5 Brier | O3.5 Brier | BTTS Brier |
|---|---:|---:|---:|---:|---:|
| pooled time-decay | 0.991938 | 2.900602 | 0.247701 | 0.208054 | 0.247047 |
| pooled + Dixon–Coles -0.12 | 0.989290 | 2.903270 | 0.247701 | 0.208054 | 0.247741 |
| pooled + goal-means x0.94 | 0.991234 | 2.891284 | 0.245880 | 0.204918 | 0.246516 |

**Critical caveat:** The 0.94 candidate improves exact score and OU
metrics in the retrospective sample, but 2024–25 BTTS Brier is worse
by +0.000150. That mixed result must stay visible and prevents describing
the candidate as a universal improvement. Earlier study also found goal
scaling can degrade some leagues; no automatic rollout.

### Scope, tests and next acceptance

Files:
- `m100_multimarket_score_audit.py`: fixed actual-score and multi-market
  proper scores, with a probability floor and full mass validation;
- `historical_model.py`: optional goal scaling for pooled model;
- `forecast_robustness.py`: correctly labels applied shrinkage/decay/scale;
- `scripts/m100_archive_challenger_benchmark.py`: fair same-fixture
  retrospective comparison across candidate distributions;
- tests for shared score/projection probabilities, blocked inputs and
  misleading one-dimensional model improvements.

These changes do not authenticate historical publisher times, change
bookmaker opening/current evidence, repair cross-competition schedule data,
fit injury impact or analyze lineups. Pre-kickoff immutable forecasts,
independent upcoming matches and calibrated outcome comparisons are still
required. `NO_CALL` and `production_ready=false` remain unchanged.
