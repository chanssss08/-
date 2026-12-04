# M100 P1.5 — offline regression acceptance is not a production release

## Audit finding

The fixed-file Windows/schedule acceptance command did not include the new
P1.3/P1.4 rest sensitivity regression suite nor the P1.1/P1.2 component
ablation and paired-uncertainty regression suites. A green targeted report
therefore was not evidence that those recently changed code paths ran.

The broader `run_offline_acceptance.py` used standard `unittest` exit status;
a suite consisting of skipped tests can exit zero, meaning intentionally
unexecuted checks could contribute to `all_checks_passed=true`. It also
overwrote an existing acceptance report and only required a `blockers`
field to be a list, even when empty.

## Actual changes

1. `scripts/m100_schedule_offline_acceptance.py`: add the specific rest,
   fixed-component temporal replication and day-block uncertainty test files
   to `PATTERNS`, and their source modules to `COMPILE`.
2. Focused acceptance now refuses empty, duplicate or path-like pattern
   selectors and never reports a pass if zero unit tests executed.
3. `scripts/run_offline_acceptance.py`: execute discovered unittests through
   an explicit runner that requires **testsRun > 0**, zero discovery errors,
   zero skips, zero test errors and zero failures.
4. The release report still must state `PRODUCTION_GATE_CLOSED` with a
   strictly positive valid prospective cohort denominator and a **nonempty
   list of named blockers**. Claims of a complete cohort admission with
   fewer scored than planned fixtures are rejected.
5. Full acceptance reports now use create-only writes. A duplicate report
   path produces exit code 2 without changing earlier evidence.
6. Two existing regression modules gain synthetic tests for the P1 suite
   registration, empty/unsafe patterns, skipped tests, blocker authenticity,
   and immutable output paths.

## Direct Windows commands, no Actions

From the **full real repository checkout**, using two fresh filenames:

```bat
python scripts/m100_schedule_offline_acceptance.py --report data/matches/m100_p15_focused_20261110.json
python scripts/run_offline_acceptance.py --output data/matches/m100_p15_full_20261110.json
```

If either reports blocked, inspect the JSON `issues`, `steps`,
`failures`, `errors` or `skipped` fields. Do not turn a missing test
module into a skip. Use fresh report filenames on reruns.

## Important limitations

- The source and regression tests are committed, **not a recorded full
  private-repository test execution**. No fabricated test-pass counts,
  no GitHub Actions success and no unperformed Windows check is claimed.
- An offline regression pass, if later independently produced, certifies
  only the selected local code checks. It does **not** authenticate remote
  xG, official bookmaker opening/latest prices, source publication clocks,
  complete schedule coverage, independent holdout calibration or realized
  betting accuracy.
- Prediction model coefficients, no-lineup policy, source gates,
  `NO_CALL` and `production_ready=False` are unchanged.
