# M100 P2.2 — full current archive, matched-fixture goals-only vs xG vs fixed half-blend

## Actual on-archive arithmetic replay, 12 November 2026

A second, **new** retrospective experiment was run directly against
the GitHub original raw `data/matches/understat_xg_2018_2026.jsonl`
blob (SHA `5129d0b5e31e11bf983ac123f1440573b61849a0`).
This exact GitHub blob contains **14,635 match rows**, five European leagues
and nine season-start years 2018–2026.

Predeclared date criteria:
- Prior-history start: **2022-08-01**.
- Evaluation window: **2024-08-01 through 2026-10-31**.
- All fixtures on a single date evaluated **before** adding any same-date
  score or xG result to later history.
- Shrinkage: **8**, last **10** prior home and away venue observations,
  minimum **5** in each venue split, **50** prior league fixtures.
- Same base Poisson score-matrix model applied to three input choices:
  1. Unchanged **measured-xG** venue attack/defence means.
  2. **Goals-only**: exactly the same estimator but past actual 90-min
     goals instead of past match xG.
  3. Fixed arithmetic **50% xG mean / 50% goals-only mean** prior.
- No bookmaker odds, lineup feature, manual fixture selection or parameter
  search.

**3,854** fixtures fall within the chosen five-league date window,
of which **3,657** meet the common earlier-data requirements;
**197** are excluded because of insufficient historical source coverage.
Every scored case uses identical actual full-time results and
the exact same available prior-date history across all three candidates.

| Metric (lower is better unless noted) | Pure xG | Prior goals | Fixed 50:50 |
|---|---:|---:|---:|
| 1X2 Log Loss | **1.00678903** | 1.01924455 | 1.00857303 |
| 1X2 multiclass Brier | **0.60091095** | 0.60971124 | 0.60211639 |
| 1X2 top-choice hit rate (higher better) | 51.27% | 50.64% | **51.44%** |
| Over 2.5 Brier | 0.24635129 | 0.24908165 | **0.24525778** |
| Over 3.5 Brier | 0.21277520 | 0.21444909 | **0.21147305** |
| BTTS Brier | 0.24904581 | 0.24988981 | **0.24796637** |
| Total >=6 Brier | 0.06132167 | 0.06128894 | **0.06080667** |
| Exact score log loss | 2.95011190 | 2.97075999 | **2.94679258** |

The results indicate a **tradeoff**. On this new matched historical
sample the original xG model has the better 1X2 proper scores, while
the fixed mean-blend has slightly better evaluated total-goal, BTTS
and exact-score scores. The 0.16-percentage-point top-choice uplift
does not justify a promoted model without uncertainty validation.

By league, matched fixture counts are:
EPL **798**, La Liga **793**, Bundesliga **625**, Serie A **792**,
Ligue 1 **649**. Their respective excluded counts are
33, 56, 42, 39 and 27.

**Important method disclosure:** The numerical figures above were
independently evaluated *inside the GitHub connector's JavaScript/V8
runtime*, directly parsing the entire source blob and mirroring the
Python formulas. Source-level row counts and weighted league metrics
were cross-checked. The official **Python** full-archive runner, full
Windows suite, historical original publisher clock authentication and
the separate 45 compressed raw source body verifier have **not** been
executed in the current turn. The [V8 evidence record](../data/matches/m100_p22_full_archive_js_formula_replay_20261112.json)
does NOT substitute for that acceptance.

## Why P2.1 said the opposite

P2.1 documented a **different** older paired benchmark:
7,065 games, a 14,285-row source epoch, and a different
historical model method/period. On that study goals-only had lower
aggregate losses. P2.2 explicitly holds the **venue estimator**
identical for both features, uses a new 3,657-match source/period,
and runs all three variants on exactly the same fixtures.
Do not pool or compare raw loss values across the two cohorts to
claim an accuracy regression/improvement.

## Code modifications

- New `scripts/m100_p22_goals_candidates.py` supplies a strictly
  separate prior-goals history proxy and fixed equal-goal-mean
  challenger, with no xG field substitution outside research.
- Updated `scripts/m100_archive_challenger_benchmark.py`
  implements the two new opt-in variant names while retaining the
  original default four variants and untouched production engine.
  Candidate eligibility is *intersection-only*: if any candidate
  lacks prior observations, that fixture is excluded for ALL three.
- New `scripts/m100_p22_three_model_full_archive_replay.py`
  requires P1.6 integrity verification of **all 45 original source
  bodies and 14,635 rows** locally before running all five leagues;
  the complete fixture census and pairwise proper scores are
  checked, with 600-replicate calendar-day-block research confidence
  intervals for every scored market, including Asian handicap.
- Synthetic anti-leakage, fixture-census, reversibility, and
  no-source-shortcut tests added to the Windows offline suite.
  The tests are authored but the full Python suite is not
  falsely represented as executed.

## Windows reproduction — no Actions or starting lineups

Run in the real checked-out repository:

```bat
python -m unittest discover -s tests -p "test_m100_p22_three_model_full_archive_replay.py" -v
python scripts/m100_p22_three_model_full_archive_replay.py --data-root data/matches --output data/matches/m100_p22_windows_full_original_bytes_replay.json
python scripts/m100_schedule_offline_acceptance.py --report data/matches/m100_p22_windows_acceptance.json
```

Use unused output paths: the runner refuses overwriting reports.
Run times depend on Windows CPU and the already-present source archive.

## Promotion decision

**NO_CALL**, `production_ready=False`, no automatic change to the live
xG-goal blend, model weights, 1X2/Asian/total recommendations or confidence
rating. Even a favorable *inspected* historical metric is not an
independent forward result. Promotion requires authenticated
time-frozen predictions and properly predeclared untouched
evaluation, plus clear coverage and day-block uncertainty evidence.
