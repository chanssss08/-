# M100 P1.2 — paired calendar-day uncertainty for archived xG experiments

## What changed

The P1/P1.1 research runners compared historical model variants on identical
fixtures but their full-market scores did **not** include paired uncertainty
intervals. Small changes in 1X2 Log Loss, BTTS, O/U or Asian settlement proper
scores could be mistakenly treated as stable improvements.

This update adds an **opt-in** complete per-fixture research score export from
`scripts/m100_archive_challenger_benchmark.py`. P1.1's two-season runner can
then compute day-block bootstrap intervals for fixed component contrasts on
every one of five leagues, separately in **both** predeclared seasons.

**These are descriptive intervals on inspected retrospective data**, not
valid post-selection significance tests, official forward betting performance
or a reason to modify production parameters.

## Implementation

1. `m100_paired_block_uncertainty.py` validates exact fixture identities,
   canonical dates, 1X2 log loss/Brier/binary top-choice accuracy and all
   eight exact-score/total-goal/BTTS/Asian proper-score fields. It fails closed
   if a fixture or required class is missing, non-finite or duplicated.
2. At least 60 paired fixtures and 20 distinct calendar days are required.
   Whole **calendar days**, not individual fixtures, are resampled to retain
   within-day statistical dependence. The reference and challenger are scored
   on the same row and use a fixed RNG seed and 600 resamples by default.
3. The archive benchmark exports full-market fixture scores **only** when
   `capture_case_full_market_scores=True` is explicitly supplied together
   with `grade_asian_handicap_proper_scores=True`. Its default output and
   forecast weights are unchanged.
4. `scripts/m100_component_temporal_replication.py` adds
   `--with-paired-uncertainty`. It validates that every league and both
   seasons have matching fixture hashes, full case counts, and that averaging
   per-match 1X2 and all eight full-matrix scores recreates the existing
   six-decimal report aggregates (within numeric rounding tolerance).
   Partial availability or tampered aggregates block the complete run.
5. Output retains all adverse league/market changes and interval ranges,
   including those that contain zero. The optional diagnostic never
   authorizes tuning, promotions or live picks.

## Windows direct reproduction, no GitHub Actions

Run from the repository root (only the existing Python runtime):

```bat
python -m unittest discover -s tests -p "test_m100_paired_block_uncertainty.py" -v
python -m unittest discover -s tests -p "test_m100_archive_challenger_benchmark.py" -v
python -m unittest discover -s tests -p "test_m100_component_temporal_replication.py" -v

python scripts/m100_component_temporal_replication.py ^
  --input data/matches/understat_xg_2018_2026.jsonl ^
  --with-paired-uncertainty ^
  --output data/matches/m100_two_seasons_paired_uncertainty_new.json
```

This computes **five variants × five leagues × two seasons**, and five
predeclared pairwise contrasts per league/season, on the same base fixtures.
The output path uses exclusive creation. Omit `--with-paired-uncertainty`
to retain the earlier P1.1 output format.

## Checks honestly completed

- The standalone mathematical resampler was implemented in the local
  Python execution environment; **12 isolated synthetic regression tests
  passed**, and Python compilation succeeded. The tests cover deterministic
  pairing, day clustering, malformed/duplicate cases, false positives,
  fractional per-fixture accuracy, missing Asian markets and illegal settings.
- Matching regression files for the connected GitHub repository were
  committed, plus opt-in archive-export and two-season cross-check tests.
  **The full connected GitHub repository suite and the actual complete
  two-season source-archive run were not executed in this step.** Do not
  treat unexecuted repository tests as passed.
- Previous 2024–25 and 2025–26 historical comparisons were already
  inspected; this patch provides a method to estimate sampling uncertainty,
  but cannot turn those cohorts into an untouched holdout.

## No automatic model promotion

Proper scores are lower-is-better; top-choice accuracy is higher-is-better.
Bootstrap ranges are descriptive and may be invalid after retrospective
candidate inspection or multiple comparisons. They have no threshold that
can lift `NO_CALL` to a betting recommendation. The M100 market weighting,
missing-xG fail-close, no-lineup instruction, and production_ready=false are
unchanged. Original source publication times and independent forward data
remain to be authenticated.
