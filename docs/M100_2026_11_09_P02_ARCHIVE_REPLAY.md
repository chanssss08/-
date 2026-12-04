# M100 P0.2 real archived-xG draw replay — 2026-11-09

The previous P0.1 drew a bounded log-odds calibration *research candidate* but
did not evaluate the full score matrix on real archived football fixtures.
P0.2 adds a chronological replay of the repository's Understat archive.

## Actual code

1. Existing archive benchmark gains optional `capture_draw_replay_rows=True`
   (baseline only). It exports match identity, pre-match calendar-prior xG
   forecast means and H/D/A probabilities, plus observed scores. Normal
   benchmark output is unchanged when the option is off.
2. New `scripts/m100_draw_real_archive_replay.py` fits only in a declared
   early calendar period and scores the later matches on the exact same
   fixture set. It verifies source-score identity and that the exported
   probabilities match a rebuilt original 31-by-31 score matrix.
3. 1X2 log-loss, multiclass Brier, draw-only Brier and accuracy are compared
   alongside full scoreline log-loss, over 2.5/3.5 Brier, BTTS Brier and
   four Asian-handicap 5-way proper scores (-1, -0.25, +0.25, +1).
   Every comparison retains a same-fixture identity hash and reports
   worsened scores as well as improvements.
4. New `tests/test_m100_draw_real_archive_replay.py` includes fail-closed
   identity/provenance/duplicate/truncation checks.

## Run on Windows from the repository root (no GitHub Actions)

    python scripts/m100_draw_real_archive_replay.py ^
      --input data/matches/understat_xg_2018_2026.jsonl ^
      --league england_premier_league ^
      --history-start 2022-08-01 ^
      --calibration-start 2024-08-01 ^
      --evaluation-start 2025-08-01 ^
      --evaluation-end 2026-07-31 ^
      --output data/matches/draw_p02_2024_2026_replay.json

The output is written exclusively, not overwritten. Unit tests:

    python -m unittest discover -s tests -p "test_m100_draw_real_archive_replay.py" -v
    python -m unittest discover -s tests -p "test_m100_draw_calibration_challenger.py" -v

## Verification boundaries

This is a *retrospective* Understat archive, not authenticated pre-kickoff
source availability or genuine forward-frozen predictions. Historical calendar
splits protect against using the current match as an input but do not prove
historical publication clocks. Exact chronological holdout may have already
been examined during project development. This tool NEVER tunes its offset
on later evaluation results, updates the model coefficients or authorizes
betting value. The default production gate remains CLOSED; missing xG,
invalid odds and the user's no-lineup rule remain unchanged. No real replay
metrics may be claimed unless the real command actually runs successfully.
