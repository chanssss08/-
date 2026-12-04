# M100 P1.4 — exact rest-clock boundary and fixture-overlap integrity

## Actual defects fixed

1. The descriptive schedule audit rounded rest to two decimal **hours** before
   deciding whether the interval was strictly under 72 hours. A legitimate
   71h59m59s interval was displayed as 72.00h and incorrectly classified as
   *not* short rest. The former fatigue helper also read that rounded value.
2. Independent competition feeds could submit overlapping/simultaneous
   completed fixtures for the *same canonical team*, causing the last-match
   identity, rest interval and away streak to rely on impossible source data.
3. The optional scenario helper accepted internally inconsistent short-rest
   flags, rounded hours and missing precise clocks, rather than rejecting a
   contradictory derived summary.

## Implementation

- `m100_schedule_congestion.py` retains
  `rest_hours_since_last_known_full_time` for human-readable display but adds
  `rest_seconds_since_last_known_full_time`, and computes the strict
  `<72h` indicator from **unrounded seconds**. Exactly 72h does not trigger.
- For every canonical team across supplied competitions, reject two fixtures
  with the same kickoff or a new kickoff preceding the previous
  **declared exact** finish. If the previous completed status is documented
  only by a later scoreboard-receipt timestamp, **do not** mistake that
  receipt for an actual final whistle or assert an overlap.
- `m100_schedule_fatigue_stress.py` requires the exact rest clock,
  rounded-hour display and boolean flags to agree. Invalid/missing clocks
  disable only the optional scenario; they do not fabricate fatigue effects,
  skip a valid fixture or change the original model forecast.
- New regression cases in `tests/test_m100_schedule_congestion.py` and
  `tests/test_m100_schedule_fatigue_stress.py` cover 71h59m59s vs
  72h00m01s, same-time and provably overlapping matches, receipt-only
  uncertainty and contradictory summary flags.

## Research scope and validation requirements

This is an **integrity correction**, not evidence that short rest causes a
5% or 10% goal-mean change. There is no estimated fatigue coefficient, no
new injury or lineup factor, no market price inference, no weights promotion
and no production betting recommendation. Partial source coverage and
upstream publication times remain unauthenticated. Production readiness
remains false and `NO_CALL` is unchanged.

GitHub source changes and tests are committed, but this assistant environment
has **not run the full private-repository Python test suite**, the full
historical archive or an untouched forward holdout. Do not claim an
accuracy increase or acceptance pass from the code diff alone.

### Windows direct test commands (no GitHub Actions)

From the repository root:

```bat
python -m unittest discover -s tests -p "test_m100_schedule_congestion.py" -v
python -m unittest discover -s tests -p "test_m100_schedule_fatigue_stress.py" -v
python -m unittest discover -s tests -p "test_m100_engine.py" -v
python scripts/run_offline_acceptance.py --help
```

The last command only displays offline acceptance options: it is **not** a
passing acceptance report. Actual execution, fixture coverage and
out-of-sample performance must be recorded separately.
