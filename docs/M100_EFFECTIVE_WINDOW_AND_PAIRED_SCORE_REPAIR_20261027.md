# M100 P1 repair: effective parameter sensitivity and matched multi-market score evidence (2026-10-27)

## Two verified engineering flaws

1. **Pooled history window is not an estimation window.** Under the currently
   committed `research_dynamic_xg.estimate_dynamic` pooled algorithm, `window`
   caps only the baseline venue-history sufficiency check. Pooled team attack
   and concede strengths are computed from **all earlier-date eligible league
   records**, optionally exponentially time-decayed. Comparing `window=5,10,20`
   at fixed `shrinkage` as three *independent* parameter sensitivity tests
   exaggerates the evidence for stability. The nine nominal grid cells are
   three formula-effective shrinkage choices for each pooled candidate.

2. **Same sample size alone cannot prove paired score comparisons.** The
   retrospective multi-market grader previously accepted two 100-game scoring
   summaries even if match identities differed. Aggregate score summaries now
   attach a sorted (date, match_id) SHA-256 digest. Mismatched or partial
   identity fails closed. Scores with no identities remain descriptive and
   cannot receive a `research_broad_multimarket_improvement` label.

## Changes

- `forecast_robustness.py` keeps the published 3×3 parameter grid but
  exposes nominal and formula-effective cell counts, **actual distinct
  probability vectors**, repeated vectors, and the ignored pooled-window axis.
  A grid that produces just one distinct output is marked
  `NON_IDENTIFIABLE_GRID`, not as evidence of forecast stability.
- Home/away sample diagnostics now correctly mark **time decay applied** for
  `time_decay_pooled`, `time_decay_pooled_dc` and
  `time_decay_pooled_goals_94`. An alternative goal-mean factor is still
  clearly labeled as a retrospective candidate.
- `m100_multimarket_score_audit.py` validates and binds fixture identities
  before declaring a candidate broadly improved across exact score, totals
  and both-teams-to-score. Equal match count with differing IDs is rejected.
  Original score probabilities, actual outcomes, and mean estimates are not
  changed.
- Added five dedicated window-sensitivity tests (plus one non-identifiability
  regression) and seven fixture-hash tests. These tests **exist in GitHub**;
  no GitHub-hosted runner execution is claimed.

### Local focused reconstruction

A local extracted repository with the equivalent repairs passed:
- 7 robustness tests
- 11 historical-model tests
- 9 model entry-point tests
- 7 archive challenger tests
- 11 goal-distribution tests
- 5 adversarial score identity checks (repeated/substituted/missing identities)

Those local suites include older extracted code. The newly committed GitHub
tests are **not certified by these passes**. No global current-branch CI pass
is claimed, and a `NO TESTS RAN` discovery does not count as a pass.

GitHub Actions on the recent main branch still reports failures with
`runner_id=0` and no job steps, indicating jobs did not actually run; root
cause of runner nonallocation remains unknown.

## Interpretation and next real model upgrades

This repair makes robustness and backtest claims more correct; it does
**not** demonstrate improved 1X2 hit rate, xG skill, totals calibration,
betting ROI, or independent-source historical pre-match availability.
`production_ready=false`, `NO_CALL`, no starting-lineup analysis, and
the existing historical forecasts remain unchanged.

Next separate research milestone: test a *genuinely operative* recent-history
specification on a predeclared future cohort, and authenticate source-ready
timestamps, rather than interpreting old pooled window settings as having
been tested. Do not replace the baseline on previously inspected history.
