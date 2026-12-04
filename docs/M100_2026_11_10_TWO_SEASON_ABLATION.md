# M100 P1.1 — complete five-variant two-season replication (2026-11-10)

## Purpose

P1 measured five fixed structural candidates on a 2025-26 retrospective cohort.
Before adjusting model weights, this step **requires the same five candidates
across two predeclared, distinct calendar seasons**, and evaluates all five
leagues and eight full-matrix proper scores without selecting favorable
competitions, winners or evaluation windows after seeing the scores.

This is a repository research tool, not an independent predictive validation
or official model change. It does not enable starting lineups or GitHub Actions.

## What this patch actually changes

- Adds `scripts/m100_component_temporal_replication.py`. It invokes the
  existing `evaluate_archive` with the same five research variants on
  Premier League, Ligue 1, Bundesliga, Serie A and La Liga for both periods.
- Predeclared periods:
  - Early: historical features since 2022-08-01; evaluated
    **2024-08-01 through 2025-07-31**.
  - Later: historical features since 2022-08-01; evaluated
    **2025-08-01 through 2026-07-31**.
- It reuses the exact P1 all-variant scorer to enforce fixture digests,
  finite 1X2 and scoreline/O-U/BTTS/four-Asian-line scores, no truncation,
  at least 60 eligible matches per league, and unchanged model parameters.
- It blocks a reused fixture digest across seasons and refuses any other
  evaluation dates. It reports full conditional component comparisons,
  1X2 loss deltas and all eight proper-score deltas in both seasons.
- A league-specific **1X2 log-loss regression or any one of eight market
  regressions** prevents an apparent all-metric nonworsening label, even if
  another league/season produces a larger gain.
- Nine deterministic synthetic tests cover dates, missing leagues,
  hidden single-league regressions, wrong hashes, denominators, malformed
  markets, fixed runner invocation, exclusive output and non-promotion.

## Offline Windows command, no Actions

From the Windows repository working directory:

```bat
python -m unittest discover -s tests -p "test_m100_component_temporal_replication.py" -v
python -m unittest discover -s tests -p "test_m100_component_ablation.py" -v
python scripts/m100_component_temporal_replication.py ^
  --input data/matches/understat_xg_2018_2026.jsonl ^
  --output data/matches/m100_two_season_ablation_new.json
```

Output is newly created and contains the SHA256 of the exact input archive.
An existing output is never overwritten.

## Existing historical results — not a new five-variant P1.1 run

Draft PR #125 contains an earlier executed retrospective Windows two-season
comparison of **baseline vs the complete time-decay+opponent+pooled composite
only**. It recorded:

| Period | Fixtures | Baseline 1X2 Log Loss | Full composite |
| --- | ---: | ---: | ---: |
| 2024-25 | 1,673 | 0.99878176 | 0.98129510 |
| 2025-26 | 1,693 | 1.01702404 | 0.99513758 |

These retrospective numbers do not establish that decay or opponent
adjustments cause the improvement: the 2025-26 P1 five-variant ablation
suggested the pooled estimator accounts for most of the gain, while adding
decay deteriorated all eight aggregate full-matrix proper scores.

**The new 2024-25 five-variant replay has NOT yet been executed and cannot
be assigned a sample score.** The full original-repository regression suite
also has not been run from this assistant environment. Source code and
regression tests are committed; no passed-test claim is made for this PR.

## Interpretation and next validation gate

This fixes an experimental verification gap; it **does not establish
independent out-of-time accuracy**, as both calendar periods have already
been inspected and Understat historical publication timestamps are not
authenticated. Rolling history for the later period may incorporate earlier
results, intentionally, but no evaluation result is used to tune variants.
The experiment estimates no causal feature weights, no odds value and no ROI.
No model parameter, production NO_CALL, odds blend cap, xG-missing fail-close
or no-lineup policy changes.

Before considering M100 feature promotion: execute and archive the new
Python five-variant report, run original repository tests, and collect a
genuinely frozen future cohort with timestamp-attested as-of inputs.
