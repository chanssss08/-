# M100 earliest-frozen forecast deterministic replay

## Verified research result — 2026-10-25

The initial audited full-cohort replay ran in GitHub Actions on PR #106,
release-gate job `40173245721`. The actual audit output was:

| Check | Observed |
| --- | ---: |
| Earliest-frozen fixtures registered | 34 |
| Original forecasts re-executed | 34 |
| Canonical JSON matches against original predictions | 34 |
| Prediction mismatches | 0 |
| Execution errors | 0 |
| Complete replay cohort | true |
| Official M100 accuracy authorized | false |
| Production ready | false |

This is a reproducibility verification, **not** the prediction win rate.
The original 34 forecasts were already frozen before the post-match results,
and 15 original post-match ESPN native response records have been archived.
The remaining 19 fixtures were unresolved when this check ran. Neither
original archive byte hashes nor self-declared freeze timestamps by themselves
establish independent source authentication.

## Reproducibility procedure

`scripts/m100_frozen_forecast_replay.py` first requires a complete,
content-addressed archive
(`data/matches/m100_durable_frozen_forecasts_index.json`). It checks the
registered earliest-owner run for every distinct fixture, restores the
exact `source_code.zip`, and validates each ZIP member against original
manifest SHA-256. It then launches the captured `analyze_m100.py` in a fresh,
isolated Python subprocess, using the archived `input.json` with file writes
restricted to a temporary workspace. Python auditing rejects socket events,
process spawning, and writes outside the workspace; the runner omits inherited
environment secrets. It compares the output against the original frozen
`prediction.json` using a canonical JSON digest rather than superficial
whitespace or key ordering.

The CI release gate fails if even one original forecast cannot be reproduced
or source/code/input hashes disagree. Its complete fixture-level report is
saved as the `m100_frozen_forecast_replay_ci.json` Actions artifact.

## Limitations and production barrier

The Python audit hook is a defense-in-depth check for these captured Python
source capsules, not an operating-system-level network sandbox or
independent security attestation. Source and capture-clock identity are not
authenticated by a third party. The replay verifies that the same model
inputs yield the same model outputs, **not** that those outputs are useful,
well-calibrated, predictive, or independently out of sample.

The forward scorecard requires all earliest-fixture results and verified
historical pre-match availability before official probability calibration or
production certification. `production_ready` remains `false`.
