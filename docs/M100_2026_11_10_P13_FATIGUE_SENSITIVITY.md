# M100 P1.3 — exact-rest evidence and UNFITTED fixture-load sensitivity

## Why this exists

The existing cross-competition schedule-congestion audit checks stable team
IDs, completed matches, last declared finish times, observed away streak and
source hash declarations. It intentionally does **not** make a fatigue xG
adjustment: fixture coverage is incomplete and historical publisher times
are not independently attested.

P1.3 adds the missing **sensitivity layer**, not a fitted fatigue coefficient.

## Implemented changes

- New `m100_schedule_fatigue_stress.py`. It consumes the **existing**
  `audit_schedule_congestion` output, not screenshot odds or invented rest.
  A fixture can activate a scenario only if a team's preceding match has a
  declared exact full-time completion and computed rest **less than 72 hours**.
  A later scoreboard-receipt upper-bound alone is insufficient.
- One factor at a time for an affected side:
  - Attack goal rate x **0.95** or x **0.90**.
  - Separately, the opposing attack goal rate x **1.05** or x **1.10**.
  - Never stack attack loss and defensive leakage as if independent evidence.
- The original model's goal means and score-matrix research variant are used
  as the unaltered baseline. Every independent *hypothetical* scenario
  recomputes a single 31x31 score matrix, full-time 1X2, over 2.5/3.5,
  both-sides-to-score, total-goal settlements and home Asian handicap
  -0.25 / 0 / +0.25. These projections **do not contain bookmaker prices**.
- `m100_engine.py` exposes `schedule_fatigue_stress_audit` only when
  `schedule_history` was supplied. Invalid/incomplete schedule evidence
  disables only this module; it does **not** skip an otherwise eligible
  match or change its independent forecast, 1X2, market comparisons or status.
- Scenario goal means are not learned, not applied to prediction coefficients,
  not treated as market value, and never selected to replace the research
  forecast. The output always keeps `NO_CALL` and `production_ready=False`.
- `tests/test_m100_schedule_fatigue_stress.py` adds 9 research/engine cases.

## Important interpretation

**72 hours is a predeclared trigger for examining sensitivity, not proof
of injury, travel burden, poor performance or a 5%/10% fatigue effect.**
Those percentages are hypothetical stress choices only. The module does
not conclude that an unlisted opponent is rested: missing cross-league/cup
fixtures cannot establish that.

A source digest in the existing schedule audit is a caller-declared hash;
the remote original source and capture clock remain unauthenticated. This
patch neither adds lineups nor changes the strict missing-xG and complete-1X2
checks, existing market contribution cap, or bookmaker direction rules.

## Validation completed, and NOT completed

A matching standalone local Python implementation was run through **14
synthetic stress/gating tests**, all passed, along with Python compilation.
The local harness used light mathematical stand-ins for the connected repo's
matrix/market dependencies, so these tests **do not** certify the entire
repository engine integration. The nine GitHub regression methods have been
committed but NOT executed against the full private repo in this turn.
No historical archive fatigue benchmark was run, no coefficient estimated,
and no predictive accuracy claim is made.

## Direct Windows validation, no GitHub Actions

From the repo root:

```bat
python -m unittest discover -s tests -p "test_m100_schedule_fatigue_stress.py" -v
python -m unittest discover -s tests -p "test_m100_schedule_congestion.py" -v
python -m unittest discover -s tests -p "test_m100_engine.py" -v
```

The forward validation gate still requires a comprehensive, authenticated,
historically available multi-competition fixture source and a predeclared,
untouched real held-out cohort to fit or reject any actual fatigue effect.
No parameter is promoted to M100 production.
