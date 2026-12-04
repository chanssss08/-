# M100 P1: clean five-league fixed-component ablation (2026-11-10)

## Why a new, narrow PR

The earlier draft PR #125 combines component ablation, other historical audits,
Windows reports and unrelated freeze recovery. This branch extracts the
scientifically relevant **component comparison** on top of current main without
merging unrelated or user-skipped recovery work.

The existing M100 archive benchmark already supports these five fixed research
variants: baseline, time decay, pooled, pooled+decay, pooled+decay+opponent.
This new runner invokes it once per each of the five original Understat leagues
on the **same fixture set for every variant**. It never optimizes any coefficient
or chooses a deployable model.

## Code

- `scripts/m100_component_ablation.py`: fixed five leagues / five variants,
  same match identity digest per variant, no cap hit, matched evaluation
  windows, prior-day history guard, exactly eight available scoreline,
  over/under, both-teams-to-score and Asian quarter-handicap proper scores.
- Paired contrasts compare **baseline vs decay**, **baseline vs pooling**,
  **pooling vs pooled+decay**, and **pooled+decay vs opponent+pooled+decay**.
  Log loss, multiclass Brier and direction accuracy also appear.
- The "research nonworsening" marker is false if any proper score worsens
  either on the pooled total OR in ANY of the five leagues. It is **never**
  permission to release a fitted forecast.
- `tests/test_m100_component_ablation.py` contains seven focused regression
  tests including tests for an aggregate that hides one league's harm.
- Starting lineups, bookmaker quotes and the production model are excluded.

## Windows direct command (no GitHub Actions)

Run from the repository root:

    python -m unittest discover -s tests -p "test_m100_component_ablation.py" -v
    python scripts/m100_component_ablation.py ^
      --input data/matches/understat_xg_2018_2026.jsonl ^
      --history-start 2022-08-01 ^
      --evaluation-start 2025-08-01 ^
      --evaluation-end 2026-07-31 ^
      --output data/matches/component_ablation_new_run.json

The new report uses exclusive creation and cannot silently overwrite an
existing file. An incomplete league set or partial proper-score output is
blocked. Historical Understat source receipt times remain unverified.

## Previously executed reference — NOT a new run in this branch

Draft PR #125 carries a Windows 2026-11-10 retrospective report on 1,693
fixtures in five leagues, with the same fixed variants. It recorded:

| Variant | 1X2 Log Loss | Multiclass Brier | Direction accuracy |
| --- | ---: | ---: | ---: |
| Baseline | 1.01702404 | 0.60782227 | 50.50% |
| Time decay | 1.02320359 | 0.61219950 | 50.03% |
| Pooled | 0.99058864 | 0.58987029 | 51.51% |
| Decay + pooled | 0.99480700 | 0.59221155 | 52.69% |
| Decay + pooled + opponent | 0.99513758 | 0.59231746 | 52.57% |

**Lower probability loss is better; accuracy alone is insufficient.**
Pooling is associated with lower loss, while adding decay to pooled worsened
all eight pooled full-matrix scores in that inspected cohort. Adding opponent
adjustment has inconsistent incremental effects and harmed Italy while helping
Germany. Pooling changes the usable prior-history estimator formulation,
so this is NOT a causal weight attribution.

These numbers are historical inspected-data evidence from the draft, **not**
new independent model validation or a reproducibility claim for this PR.
The newly isolated script and regression tests have been committed, but the
complete private repository unittest suite and new Python archive replay have
NOT been executed from this assistant environment. Do not mark them passed.

## Production and next scientific gate

For production, require source-publication authenticity, an independent
prospectively frozen out-of-time cohort, paired log-loss/Brier across all
markets, confidence intervals, and a non-worsening per-league audit.
No automatic winner, prediction-parameter change, probability blending,
betting ROI claim or M100 production-ready promotion is authorized by this
step. The research deployment gate stays `NO_CALL`.
