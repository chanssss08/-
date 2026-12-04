# M100 P0.3 — Five-league draw calibration audit (2026-11-09)

This stage changes the **opt-in research challenger**, not the production model.
It does not use starting-lineup data or GitHub Actions.

## Implemented

1. P0.1 calibration candidate grid refined from five values (-0.8, -0.4,
   0, +0.4, +0.8) to **17 predeclared values at 0.1 intervals** from
   -0.8 to +0.8. The original **0.002 fit-period log-loss improvement floor**
   remains; the evaluation period is not used to select the offset.
2. New `scripts/m100_draw_multileague_replay.py` requires the **entire**
   five-league archive cohort: Premier League, Ligue 1, Bundesliga,
   Serie A and La Liga. No post-hoc dropping unfavorable leagues.
3. The aggregation validates each league's paired fixture-identity SHA,
   equal evaluation denominators, calibrated period, 1X2 metrics,
   8 full-matrix proper scores (exact score, O/U 2.5 and 3.5, BTTS,
   four five-way Asian lines), and precomputed delta consistency.
4. All calculated output includes positive *and* negative candidate-vs-baseline
   differences, plus unconditional non-promotion flags.
5. New tests verify source-score pairing, mandatory full cohort, stable
   date ranges, partial-market rejection, stale-metric rejection and
   non-promotion whenever even one metric or league deteriorates.

## Research check on actual archived data — independent JS mirror

The GitHub-connected source archive
`data/matches/understat_xg_2018_2026.jsonl` contains 14,635 stored
Understat rows (Git blob SHA `5129d0b5e31e11bf983ac123f1440573b61849a0`).

An **independent JavaScript reproduction** of the research algorithm processed
calendar-prior venue xG for 2022-08-01 onward; calibrated on eligible games
from 2024-08-01 to 2025-07-31 and evaluated 2025-08-01 to 2026-07-31.
It found **1,673 calibration fixtures** and **1,693 evaluation fixtures**
across all five leagues. This is *not* an execution of the repository's
Python runner or an authenticated live/forward backtest.

| League | Eval | Selected research draw offset | Base 1X2 log loss | New log loss |
| --- | ---: | ---: | ---: | ---: |
| Premier League | 370 | 0 | 1.042384 | 1.042384 |
| Ligue 1 | 296 | 0 | 1.005395 | 1.005395 |
| Bundesliga | 296 | +0.2 | 1.008991 | 1.008094 |
| Serie A | 370 | +0.2 | 1.028002 | 1.030901 |
| La Liga | 361 | 0 | 0.995902 | 0.995902 |

Weighted over 1,693 evaluated fixtures:

| Proper score (lower is better) | Baseline | Candidate | Delta new minus base |
| --- | ---: | ---: | ---: |
| 1X2 log loss | 1.01702388 | 1.01750078 | **+0.00047690 worse** |
| Multiclass Brier | 0.60782215 | 0.60845733 | **+0.00063518 worse** |
| Draw binary Brier | 0.18915162 | 0.18936986 | **+0.00021824 worse** |

The mirror's paired 31-by-31 score-matrix calculation also found
aggregate deterioration in BTTS Brier (approximately +0.000393),
Asian home -0.25 Brier (approximately +0.000635), Asian home +0.25
Brier (approximately +0.000635), and Asian home +1 Brier
(approximately +0.000768). Some total-goal metrics improved. All
individual market deltas are stored in
`data/matches/m100_p03_js_mirror_replay_2026_11_09.json`.

**Research verdict: reject automatic adoption of the finer-grid draw
candidate.** Germany's 1X2 log loss improved slightly but several O/U
and Asian scores deteriorated; Italy's 1X2 log loss and Brier deteriorated.
No probability changes were deployed.

## Direct Windows reproduction (no Actions)

Run from a clean copy of the repository:

```bat
python -m unittest discover -s tests -p "test_m100_draw_multileague_replay.py" -v
python -m unittest discover -s tests -p "test_m100_draw_real_archive_replay.py" -v
python -m unittest discover -s tests -p "test_m100_draw_calibration_challenger.py" -v
python scripts/m100_draw_multileague_replay.py --input data/matches/understat_xg_2018_2026.jsonl --output data/matches/m100_p03_python_replay_NEW.json
```

The offline Python runner is a reproducibility path, **not a task the user
must perform**: the code and historical data are already in the repository.
However, because this execution environment cannot directly mount the linked
GitHub repository bytes into the Python container, the complete Python
regression suite and the official Python replay have not been run in this turn.
Do not label these tests passed.

## Model validation remains blocked

- Understat history was acquired retrospectively, so individual **as-of**
  publication and transfer times are not independently established.
- This 2025-26 cohort has been inspected before and is **not untouched**.
- Independent future frozen forecasts, official provider bytes and
  full live odds verification are still required.
- The earlier conversation's November 8 thirty-match recap is not
  cryptographically linked to frozen pre-kickoff model probabilities.
- No historical evidence here authorizes betting, ROI, released prediction
  accuracy or an M100 production promotion. The existing missing-team/xG
  block and no-lineup policy remain.

Next research goal: investigate *why* draw top-choice is rarely selected
without forcing a fixed draw fraction, using opponent-adjusted attack and
Dixon-Coles low-score dependence, strictly same-fixture and with probability
proper scores across all markets.
