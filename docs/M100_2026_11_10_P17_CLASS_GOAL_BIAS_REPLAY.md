# M100 P1.7 — full-source-gated 1X2 and goal-event bias replay

## Scope of code actually added

New `scripts/m100_class_event_bias_audit.py` links the P1.6 original-source-
byte gate to an existing fixed benchmark (`evaluate_archive`) and reports
research calibration diagnostics without reweighting or fitting anything.

Every run **must first** verify the original archive's 45 gzip source bodies
and all 14,635 extracted historical xG rows using the P1.6 verifier. The
exact JSONL SHA-256 is checked again after byte validation, so it cannot be
silently replaced while the research replay reads it.

It predeclares **five leagues × two disjoint seasons** as in P1.1:

- Earlier evaluation: August 1, 2024 – July 31, 2025.
- Later evaluation: August 1, 2025 – July 31, 2026.
- Each uses historical inputs from August 1, 2022 onward, with strictly
  earlier **calendar dates** excluded from same-day target features.

The unchanged baseline-only `evaluate_archive` exports fixture-level
probabilities and actual goals (with bookmaker inputs excluded). The bias
audit reports, **per league and period**, observed vs predicted frequencies
and binary Brier scores for home/draw/away, Over 2.5/3.5, both teams score,
and total-goal buckets 0–1, 2–3, 4+. It separately shows each top-choice
outcome count, 1X2 Log Loss, multiclass Brier and top-choice accuracy.

## Fail-closed evidence checks

- Every league-period requires at least 60 fixture cases and no evaluation
  cap exhaustion. A missing league, season, or case export blocks the run.
- Each H/D/A vector must sum to one, and the 0–1/2–3/4+ goal probabilities
  must sum to one. Related totals-event probabilities must be coherent.
- Every baseline report must account for its **full archived evaluation-window fixture census**: scored cases plus explicitly excluded insufficient-history/blocked cases must equal the original league-season count. The report discloses coverage and every exclusion category.
- Each case is deduplicated and matched to the exact original archive
  match ID, match date, league, final home/away goals, 1X2 outcome and
  six goal-event outcomes. No selected subset can relabel a loss as a win.
- The fixture identity hash must reconstruct the independent existing
  benchmark's hash. Its three 1X2 aggregate metrics must be rebuilt from
  exact per-fixture scores rather than accepted as opaque numbers.
- The script never overwrites a pre-existing report. Unsupported or
  internally inconsistent evidence returns nonzero rather than emitting
  invented outcomes or assumed xG.
- Eleven synthetic unit tests cover the score/class math, event simplex,
  duplicates, false final scores, missing fixtures, benchmark mismatch,
  original-byte gate, and immutable output.

## Windows direct run (no GitHub Actions)

From a **complete checkout** of the actual repository and with new output
filenames:

```bat
python -m unittest discover -s tests -p "test_m100_class_event_bias_audit.py" -v
python scripts/m100_class_event_bias_audit.py --data-root data/matches --output data/matches/m100_p17_class_goal_bias_20261110.json
python scripts/m100_schedule_offline_acceptance.py --report data/matches/m100_p17_focused_tests_20261110.json
```

The second command internally invokes the P1.6 full source verifier before
reporting real historical diagnostic metrics. The report has detailed
`per_league_period` figures. **Only the actual generated report** may be
used to claim numeric calibration, league or season bias.

## What was and was not measured here

A local isolated Python harness with dependency stubs exercised the
**same eleven P1.7 synthetic regression cases**, with 11/11 passing. The
actual private repository's historical evaluator and original-byte
verifier were not available as a complete checkout in that local
harness. Consequently neither the full 45-source byte replay nor the
real 10 league-season bias report was executed here. No new actual
historical accuracy, improvement or calibrated directional call is claimed.

This is **already-inspected retrospective** evidence even if a subsequent
Windows run succeeds. Original publication-time/source authenticity,
untouched future holdout, injuries and reliable opening/latest bookmaker
quotations remain missing. Do not tune baseline probabilities on these
same periods and then advertise an independent win. The actual engine
retains its original forecast weights, no-lineups policy, `NO_CALL`,
and `production_ready=False` throughout.
