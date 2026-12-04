# M100.0.0 Football Analysis — research release

Independent historical-xG forecasts: `engine.analyze_m100(envelope)` or the
`target`/`history` schema in `engine.MODEL.predict`. Market quotes stay separate.
See [migration](docs/M100_ENTRY.md), [scope](docs/M100_UPGRADE.md) and
[real-data results](docs/M100_CALENDAR_EVALUATION.md).

The model beat a simple frequency baseline but did not beat the market on common
fixtures. Historical availability and untouched validation remain unverified.
Production readiness is false. The strict legacy entry remains available.

## November 14 P2.5 five-league chronological candidate validation (research only)

After P2.4 fragility diagnostics, P2.5 adds a stricter train/validation/later-period
screen over **identical archived fixture IDs** for the original xG, prior-goals-only,
and fixed 50:50 mean-blend candidates. It chooses on **2024–25 only**, checks
**2025–26** and **2026–27 through October 31** without later-period fitting,
reports log loss, Brier, draw bias, totals, 6+ tails, by-league regressions and
same-calendar-day paired uncertainty. The P2.2 full-archive runner exposes this
only via an explicit P2.3/P2.5 opt-in. A separate CLI enforces 45 original
Understat source bodies, 14,635 source rows and cross-reconciles P2.3 same
fixture scores; failures do not produce a success report.

Already-saved P2.3 real V8 research summaries (3,657 matches) show the original
xG baseline had **lower 1X2 log loss in all three periods** than the two
fixed challengers: for 2024–25, **0.99878166** vs **1.01341319** and
**1.00163286**; for 2025–26, **1.01702388** vs **1.02609690** and
**1.01743527**; for 2026–27 partial, **0.99327953** vs **1.01290370** and
**0.99691373**. These are previously inspected retrospective summaries,
**not** P2.5 Python/Windows acceptance or untouched live outcomes.
No new coefficient is trained, no original freeze is modified, and no market
odds or lineups enter the research model. Production continues **NO_CALL**.
See [P2.5 validation guide](docs/M100_2026_11_14_P25_CHRONOLOGICAL_VALIDATION.md).

## November 14 P2.4 predeclared score-matrix rate fragility (research only)

Following the November 13/14 conversation recap (002–011: 6/10 primary 1X2,
4/8 *explicitly lined* total-goal directions; not frozen M100 outputs), add
an **unfitted** xG goal-mean sensitivity audit. It independently stresses
both goal means up/down by 15%, and home-v-away comparative means by 15%,
using the **same** baseline/DC 31x31 score-matrix family for 1X2, draw,
O/U 2.5 and 3.5, 4+ and 6+ events. It reports directional flips and
probability ranges, rather than selecting an ex-post goal multiplier.

`engine.analyze_m100(...)` exposes `rate_robustness_audit` for eligible
research forecasts only. Invalid means or blocked screenshot/history
remain blocked; scenarios outside the 0–8 mean domain fail closed.
Neither odds, lineups, actual post-match scores nor source-unsupported
confidence figures enter this audit. **The core xG, weights, goals
distribution, market pricing, original freezes, and NO_CALL do not change.**

New `tests/test_m100_rate_robustness.py` is added to the Windows offline
test-discovery list. The authoring-session mathematical stub/syntax smoke
harness passed; **the full actual repository Python/Windows suite has not
been run**, and no prospective improvement, retraining or production
release is claimed. Details: [P2.4 robustness guide](docs/M100_2026_11_14_P24_RATE_ROBUSTNESS.md).

## November 12 P2.3 1X2 reliability and rare multi-goal distribution audit

The [P2.3 real-source five-league 3,657-match audit](docs/M100_2026_11_12_P23_MULTIGOAL_RELIABILITY.md)
documents a serious correction to recent "2–3 goals only" and
"just raise high-goal probability" heuristics. The ORIGINAL xG
model actually **overforecast 6+ goals**: **9.52% predicted
vs 6.54% observed (239 cases)**. Eight-plus goals were only
**27/3,657**, which is too sparse for a high-confidence
tail correction. The fixed 50:50 model still predicted 8.40%
for 6+ goals. This is NOT a basis to fit new goal weights.

Actual source-blob V8 replay and matched 1X2/O-U/BTTS scorecard
reconciliation are stored in
[data/matches/m100_p23_tail_reliability_v8_replay_20261112.json](data/matches/m100_p23_tail_reliability_v8_replay_20261112.json).
Code now provides opt-in identical-score-matrix bucket exports,
full five-league/three-period tail + 1X2 reliability validation,
paired calendar-day research intervals and an original 45-body
Python replay gate. `engine.health()` reports the observed
high-goal overforecast and blocks unsupported confidence claims.
**Python/Windows verification remains unexecuted**, no weights
are automatically changed and live release stays `NO_CALL`.

## November 12 P2.2 same-fixture 3-model archived research replay

The [P2.2 five-league comparison](docs/M100_2026_11_12_P22_CURRENT_ARCHIVE_PAIRED_CHALLENGERS.md)
adds **two new opt-in research candidates** to the existing
calendar replay: a separately calculated **prior-goals-only**
venue-attack/defence estimator, and a **fixed 50/50 xG+goals
goal-mean blend**. Both use the **identical** historical fixture
eligibility, original baseline estimator and full 31×31 score
matrix, with zero target-day leakage. The actual
[GitHub-source V8 formula replay](data/matches/m100_p22_full_archive_js_formula_replay_20261112.json)
examined **3,657 paired full-time outcomes** across all five leagues
(3,854 in the date window; 197 insufficient-history exclusions).
Historical xG had lower **1X2 log loss/Brier** (1.006789/0.600911)
than prior goals (1.019245/0.609711) or the equal hybrid
(1.008573/0.602116). The hybrid had slightly better O/U, BTTS,
6+ goal and exact score scores; these are **different source
period/methodology** than P2.1's older 7,065-case study.

The Python runner demands original-byte verification for all 45
Understat source bodies and 14,635 rows before it can reproduce
the full five-league paired benchmark and paired day-block
uncertainty. The **full private Python/Windows run has not yet been
executed**, and no original historical publisher timestamps or
untouched prospective validity is certified. No xG weights were
changed, no new winner selected, no GitHub Actions and no lineup
feature. Production and recommendation gate: `NO_CALL`.

## November 12 P2.1 real historical baseline regression (research only)

A fresh [P2.1 baseline regression integrity gate](docs/M100_2026_11_12_P21_GOALS_BASELINE_REGRESSION.md)
revisits the **existing 7,065 same-fixture paired retrospective
predictions**. Historical xG has slightly higher 1X2 top-choice
accuracy, but **worse log loss (1.018896 vs 1.017843) and worse
multiclass Brier (0.609376 vs 0.608714)** than the simpler goals-only
model, in every recorded season and league. The reported 2025–26
paired 95% loss-delta intervals cross zero. In addition, the old paired
report's 14,285 Understat rows lag the current 14,635-row manifest
by 350. The [pinned research summary](data/matches/m100_p21_goals_baseline_pair_audit_20261112.json)
and `engine.health()` now display this caveat. No current-cohort
retrain, live accuracy improvement, numerical weight change, automatic
simple-baseline replacement or production promotion is claimed.

## November 12 P2.0 six-match cup recap and decision-scope adjustment

The [P2.0 evidence-based cup postmatch review](docs/M100_2026_11_12_P20_CUP_ERROR_CORRECTION.md)
regrades the six November 11 Japanese League Cup and English Trophy
ChatGPT predictions against **official final-time outcomes**. The
[raw recap](data/matches/m100_2026_11_11_six_cup_chat_recap.json) records
4/6 primary 1X2 directions, 5/6 O/U 2.5 directions and only 1/6
primary exact scores. These are reconstructed chat picks, **not**
cryptographically frozen M100 engine forecasts or validated ROI.

The new `m100_cup_context_guard.py` and its integration in
`m100_engine.analyze` now **suppress an unvalidated cup match's
research top-choice direction and market comparison**. Match phase
and both teams' qualification stakes must be tied to prior, dated
source claims before even being described as cup context; unknown
or contradictory facts never become "must win", rotation or
fatigue goal bonuses. Independent xG probabilities and all numerical
model weights remain unchanged. No lineup requirement and no
GitHub Actions. Model production gate stays `NO_CALL`, and
full repository offline tests plus independent cup OOS validation
remain unexecuted.

## November 11 P1.9 Windows restore of original oldest-owner evidence

A new [P1.9 Windows source-recovery runbook](docs/M100_2026_11_11_P19_WINDOWS_ORIGINAL_OWNER_RECOVERY.md)
fixes a **real** stale-archive regression: the registry now owns 50 distinct
earliest-frozen fixtures across four owner runs, but the prior Git archive
still contains 34 exact original forecast bundles across three owner runs.
The original 34 can be source-verified and restored **without pretending
the new 16 exist**. Full current-registry archive verification still
fails closed, and the 2026-11-01 owner run remains an explicit missing
source. The Windows postmatch runner's new `--owner-registry` mode only
replays verified earliest-owner run indices; it never substitutes later
forecasts, exposes missing local original evidence and withholds ALL
partial accuracy claims. See the [real GitHub metadata recovery plan](data/matches/m100_p19_original_owner_recovery_plan_20261111.json).
No Windows full archive/test execution or fresh ESPN scoreboard capture
is claimed here; production `NO_CALL` stays unchanged.

## November 10 P1.8 real oldest-freeze forward backlog reconciliation

The [P1.8 registry/lifecycle reconciliation](docs/M100_2026_11_10_P18_FORWARD_BACKLOG_RECONCILIATION.md)
identifies an actual stale denominator in GitHub evidence: the current
15-run registry contains **50 unique earliest-frozen fixtures**, but the
October 25 published result lifecycle covered only 34: **15** had
unauthenticated internal scores, **19** are now past the original
kickoff-plus-two-hour source-recheck guard, and **16** later registered
fixtures have no matching lifecycle/kickoff evidence in that older report.
The [immutable metadata-only source queue](data/matches/m100_p18_forward_recovery_snapshot_20261110.json)
records exactly which IDs need source capture versus original-freeze
recovery. No fresh original ESPN outcomes or full Windows acceptance have
been verified here, so **NO aggregate accuracy** is reported and
production remains `NO_CALL`.

## November 10 P1.7 H/D/A and goal-event bias replay (research only)

The [P1.7 class and goal-event bias audit](docs/M100_2026_11_10_P17_CLASS_GOAL_BIAS_REPLAY.md)
requires the P1.6 **full original-source-byte xG gate** before replaying
five leagues across the two predeclared historical seasons. It reports
observed-versus-predicted home/draw/away, O/U 2.5/3.5, BTTS and 0–1/2–3/4+
goal frequencies; refuses partial, duplicate, relabelled, or malformed
fixture outcomes, reconciles scored cases and excluded cases against the full archived league-season fixture census, and rebuilds benchmark 1X2 aggregate scores.
Eleven synthetic checks passed in an isolated local harness, **not** the
full private-repository historical replay. The findings cannot change
live weights, prove an untouched future cohort or lift production
`NO_CALL`.

## November 10 P1.6 historical xG original-byte integrity gate

The [P1.6 full-archive verifier](docs/M100_2026_11_10_P16_XG_ORIGINAL_BYTES_ACCEPTANCE.md)
enforces a complete 45-source 2018–2026 five-league grid, validates
source/import/current-season counts and replays every local archived
Understat source body against all extracted fixture xG records. The
existing GitHub manifest metadata agrees on 14,635 imported matches and
350 current-season matches; this metadata check does **not** establish
that the full byte replay has run. The Windows runner produces a new,
non-overwriting research-only report, never authenticates a historical
publisher clock and never promotes production `NO_CALL`.

## November 10 P1.5 Windows offline acceptance coverage and skip guard

The [P1.5 offline acceptance hardening](docs/M100_2026_11_10_P15_OFFLINE_ACCEPTANCE_GUARDS.md)
includes the recent fatigue and fixed-component regression suites in focused
acceptance. Both offline runners now refuse empty or skipped regression
execution; the broad runner also blocks unsubstantiated empty release
blocker lists and preserves prior report files. **Committing a test is not
executing it**: the full private-repository and independent forward
validation remain unverified, with production `NO_CALL` unchanged.

## November 10 P1.4 strict rest clock and impossible-schedule guard

The [P1.4 rest-clock integrity fix](docs/M100_2026_11_10_P14_REST_CLOCK_INTEGRITY.md)
keeps exact rest seconds for strict <72h classification, rejects provably
overlapping/simultaneous matches for one canonical team across competitions,
and disables hypothetical fatigue scenarios if display hours, precise clocks
or boolean flags contradict. A scoreboard receipt is **not** treated as the
actual final whistle. The original M100 prediction, no-lineups policy,
production `NO_CALL` and all weights remain unchanged. The full private
repository test suite and forward validation have not been executed here.

## November 9 P0.3 multi-league draw calibration audit

The [P0.3 five-league draw audit](docs/M100_2026_11_09_P03_FIVE_LEAGUE_DRAW_AUDIT.md)
connects all five major league retrospective cohorts to a fixed finer
draw-offset research grid and requires paired 1X2, scoreline, totals, BTTS
and Asian handicap comparisons. An independent archived-data JS mirror
over 1,693 evaluation fixtures reports **worse** aggregate log loss and
Brier for the candidate. The original M100 forecast remains unchanged;
no market weights are retrained, and production validation remains blocked.

## November 10 P1.3 cross-competition rest sensitivity (research only)

The [schedule-fatigue sensitivity guide](docs/M100_2026_11_10_P13_FATIGUE_SENSITIVITY.md)
adds one-factor, uncalibrated 5% / 10% goal-rate what-if checks for a
source-declared previous match with exact finish and less than 72h rest.
It uses one score matrix per scenario for 1X2, over/under, BTTS and
quarter-line settlements, and **never** changes the independent forecast.
No lineups, inferred bookmaker prices, trained fatigue weights or production
model promotion are involved. Missing schedules skip just the fatigue audit.

## November 10 P1.2 paired day-block proper-score uncertainty

The [paired market uncertainty guide](docs/M100_2026_11_10_P12_PAIRED_UNCERTAINTY.md)
adds optional fixture-level 1X2 and eight-market proper-score export, and
calendar-day-block bootstrap ranges for the five fixed component contrasts
in both historical seasons. Raw per-fixture scores must recreate the existing
aggregates and their identity hashes, or the research run fails closed.
Inspected retrospective samples cannot establish live improvement or
authorize production parameter changes. No Actions or starting lineups are used.

## November 10 P1.1 two-season fixed-variant replication

The [P1.1 two-season replication guide](docs/M100_2026_11_10_TWO_SEASON_ABLATION.md)
adds a five-league 2024-25 **and** 2025-26 same-fixture research comparison
for all five fixed attack/defence pooling, time-decay and opponent-adjusted
estimators. Even one adverse league's 1X2 loss or market proper score is
explicitly reported; historical calendar dates are not authenticated
publisher receipt times. Code and synthetic tests are provided without
changing live prediction weights, starting-lineup policy or production NO_CALL.

## November 10 P1 fixed-component ablation (no model promotion)

The [standalone five-league ablation](docs/M100_2026_11_10_CLEAN_ABLATION.md)
runs five predeclared retrospective research variants on matched archived
Understat fixtures. It separately examines pooling, time decay and opponent
strength and refuses to hide regression on any of eight full-matrix proper
scores or unfavorable leagues. Its code is independent of draft PR #125's
unrelated freeze-recovery work. Existing model weights and NO_CALL remain
unchanged; no GitHub Actions or lineups are required.

## November 10 corrected three-way observed 1X2 movements

The [market-timeline three-way correction](docs/M100_2026_11_10_THREEWAY_MARKET_TIMELINE.md)
evaluates **home, draw and away normalized relative implied shares** rather
than deciding bookmaker direction from home decimal odds alone. Bookmaker
overround-only changes are not labeled as genuine class-direction changes.
This is a raw-byte-bound research quote audit, not a change to xG predictions,
market blend weights, source authenticity or production readiness.

## November 9 P0.2 historical replay connector

The [P0.2 archived xG replay](docs/M100_2026_11_09_P02_ARCHIVE_REPLAY.md)
now connects the existing Understat history to chronological draw-fit research,
and checks the **same** later fixture set on 1X2, full-score, O/U, BTTS and
four Asian handicap settlement proper scores. Use the direct Python command
in that guide from the Windows/offline copy; GitHub Actions are unnecessary.
No historical source-clock authentication, forward accuracy certification,
default-parameter change or production release is claimed.

## November 9 P0.1 research draw challenger

The new [draw-calibration challenger](docs/M100_2026_11_09_DRAW_CHALLENGER.md)
fits an opt-in draw log-odds offset on *earlier calendar dates* and compares
with unchanged H/D/A forecasts on later dates. The full 31x31 score-matrix
application preserves mathematical coherence across 1X2, totals and Asian
lines, but does **not** establish that those other markets improved.
Input source timestamps and future validation remain unverified, and no
model weights, default predictions or production release status were changed.
The earlier [P0 post-match audit](docs/M100_2026_11_09_P0_AUDIT.md)
is separate from research calibration.


# M99-6-Football--Analysis

## M99.7 integrated analysis workflow

This repository contains an in-chat project companion for historical football-data ingestion, data-quality auditing, leakage-safe result-only backtesting, market-odds import, and post-match review. Changes are committed to this repository and verified with GitHub Actions; a successful code commit is not treated as proof that the data or model is production-ready.

## Data and evaluation

The M99.7.12 public entry `engine.analyze` now blocks records without complete,
value-bound pre-match evidence and validated market quotes. See
[the entry contract and migration guide](docs/PREMATCH_ENTRY.md).
Intentional legacy calculations use `engine.analyze_diagnostic`; passing the
record gate never asserts independently authenticated sources or production
readiness.

- **Results source:** [OpenFootball football.json](https://github.com/openfootball/football.json), seasons 2018-19 through 2025-26, across the English Premier League, Bundesliga, La Liga, Serie A, and Ligue 1.
- **Historical odds source:** [football-data.co.uk](https://www.football-data.co.uk/). 1X2 odds, over/under 2.5 odds, and Asian handicap line plus both side prices are retained when present; each market is separately audited and missing values remain null.
- **Source corrections:** the import manifest records the 66 known 2019-20 Premier League July-date corrections, verified score overrides, and any secondary-source score supplements. These corrections are auditable and scoped; they are not generic date rewrites.
- **Independent temporal holdout:** 2025-26 is evaluated separately by `scripts/evaluate_independent_holdout.py`. `scripts/audit_holdout_uncertainty.py` adds a paired calendar-date cluster bootstrap for the score-only versus team-Poisson loss difference. It quantifies uncertainty on the existing result-only baseline holdout; it does not tune the models or validate the full M99 engine. Do not tune the model on this season and continue calling it an untouched holdout.
- **Market baselines:** `scripts/backtest_market_odds.py` de-vigs 1X2 decimal odds; `scripts/backtest_over_under.py` de-vigs over/under 2.5 prices and scores the binary outcome from final goals. `scripts/backtest_asian_handicap.py` evaluates two-way handicap settlement, including quarter-line split stakes, pushes, half-wins, and half-losses. The over/under and Asian handicap reports separately expose exact-date joins versus identity-only date-mismatch joins, ambiguous joins, and unmatched fixtures; the Asian handicap report also includes unmatched team-label audit groups. Identity-only matches are explicitly flagged rather than counted as exact-date matches. These scripts do not force-match fixtures with unresolved identities. Asian handicap yields are mechanical historical diagnostics only because the archive's odds timestamps are not verified, and must not be presented as a repeatable strategy ROI.

## Automated workflows

- **Import historical football results:** fetches the requested OpenFootball seasons, applies scoped verified corrections, supplements missing scores from the odds archive only when the fixture identity is unique, validates, and commits the source dataset/manifest.
- **Import historical bookmaker odds:** imports the football-data.co.uk CSV archives, runs unit tests, and rebuilds the market-odds probability baseline.
- **M99 integrated report rebuild:** rebuilds structural quality, season coverage, team-alias, feature availability, score-only baseline, team Poisson baseline, calibration comparison, and independent holdout reports in one atomic report commit.

Generated reports live under `data/matches/`, including:

- `import_manifest.json`, `quality_audit.json`, `season_coverage_audit.json`
- `feature_availability_audit.json` (result-only fields and market features audited against their respective archives), `team_alias_candidates.json`
- `score_only_baseline_backtest.json`, `team_poisson_backtest.json`
- `baseline_comparison_calibration.json`, `independent_holdout_2025_26.json`, `holdout_paired_uncertainty.json`
- `historical_odds_manifest.json`, `historical_odds_quality_audit.json`, `market_odds_backtest.json`, `over_under_market_backtest.json`, `asian_handicap_market_backtest.json`

The feature-availability audit now checks 1X2, Asian handicap, and over/under prices in the separate odds archive rather than falsely counting them as absent from the result-only archive. The current imported archive has complete 1X2 prices for 14,284 records and complete O/U 2.5 prices for 12,457 records (87.21% of odds rows). This does not mean every match has Asian handicap prices, or that xG, lineups, or injury snapshots exist.

## Frozen prediction regression audit

`scripts/compare_frozen_m99_predictions.py` compares two versioned prediction exports on the exact same fixtures. Each evaluated JSONL row must contain `match_id`, `actual` (`H`, `D`, or `A`), and `probabilities` with exactly `H`, `D`, and `A` values summing to 1. Example:

```json
{"match_id":"league:season:date:home:away","actual":"H","probabilities":{"H":0.55,"D":0.27,"A":0.18}}
```

Run `python scripts/compare_frozen_m99_predictions.py --old old_evaluated.jsonl --new new_evaluated.jsonl`. The script rejects duplicate IDs, invalid probabilities, different fixture sets, and conflicting actual outcomes. It reports log loss, multiclass Brier score, top-choice accuracy, and new-minus-old deltas. Lower log loss/Brier and higher accuracy are preferable. Keep the pre-kickoff frozen prediction artifact and the post-match evaluation export separate: outcomes must not be inserted into the original frozen pre-match record. The comparison is only credible when both versions were generated before kickoff from the same information cutoff; the tool cannot independently attest that timing. It does not measure ROI or prove profitability.

The comparator has a dedicated GitHub Actions workflow and unit tests at `tests/test_frozen_prediction_comparison.py`. A green comparator test only validates the comparison tooling, not the model's predictive performance.

## Current limitations (must remain visible)

1. The results dataset does **not** contain historical xG, lineups, injuries, player availability, or archived pre-match model predictions.
2. Historical odds availability and result-join coverage vary. Inspect the odds manifest and market report before using the market baseline.
3. Probability metrics are not betting ROI, closing-line value, or proof of profitability. No ROI claim is supported without reliable timestamped odds and a predeclared staking/cost protocol.
4. The score-only and team Poisson models are baselines, not the full M99 production engine. The full module must not be marked production-validated until its required pre-match inputs and an untouched holdout are verified.
5. Team-name alias candidates are review aids. Automatic merging of ambiguous historical identities is prohibited.

## Release gate (M99.7.1)

After the integrated reports are rebuilt, run `python scripts/validate_release_gate.py`. It writes `data/matches/release_gate_audit.json` and lists explicit blockers and warnings. The script deliberately returns a successful process status when the audit runs—even when `production_gate_open` is false—so the diagnostic can be generated without falsely marking the module production-ready. It checks historical result availability, source-level odds manifest integrity (including row-count reconciliation), timestamped pre-match odds attestation, same-fixture market/model metrics, at least 90% odds-to-result join coverage, pre-match feature coverage, and a frozen full-M99-engine temporal holdout. The currently committed odds manifest does not attest timestamped closing odds, and the holdout report evaluates result-only baselines; these are deliberate blockers, not silently waived limitations. A mechanical gate pass is not proof of profitability or deployment safety.

The `M99 release evidence gate` GitHub Actions workflow runs the release-gate and odds-audit unit tests, validates the historical odds archive structure, rebuilds the market-odds join from committed raw records, then generates and uploads the odds-quality, market-backtest, and release-gate reports on relevant pushes, pull requests, or manual dispatch. The release-gate tests cover missing-feature blocking, odds-source row-count reconciliation, malformed manifests, same-fixture comparison integrity, full-engine holdout attestation, zero-odds blocking, 1X2/O-U/AH date-mismatch join visibility, and the distinction between a mechanical evidence pass and a profitability claim. The historical-odds audit tests cover invalid prices, source-count mismatches, duplicate IDs, score/result conflicts, and explicit timestamp limitations. Market-baseline regression tests also cover probability normalization, invalid prices, fixture identity keys, and audited team-name aliases. CI execution must be checked before describing the tests as passed.

## Frozen prediction provenance audit (M99.7.2)

`scripts/audit_prediction_provenance.py` audits the proposed immutable full-M99 holdout snapshot (`data/matches/frozen_m99_predictions_2025_26.jsonl`) against `data/matches/frozen_m99_prediction_manifest.json`. It checks the model commit pin, freeze attestation, snapshot SHA-256, row count, unique match IDs, timezone-aware timestamps strictly before kickoff, normalized H/D/A probabilities, and absence of outcome fields in prediction rows. It writes `data/matches/prediction_provenance_audit.json`; missing snapshot files are reported as blockers, not passes. A structural pass is not trusted timestamping and does not independently prove the manifest truthful.

## Validation

Run the **M99 integrated report rebuild** workflow to regenerate all reports against the current committed data, or use the individual import workflows for results and odds. Then run `python scripts/validate_release_gate.py` to produce the explicit readiness decision. Unit tests are run in CI for source-date normalization, score parsing, odds parsing, probability validity, market joins, calibration, and post-match review.


### Freezing genuine pre-match evidence

Use `scripts/freeze_m99_predictions.py` immediately after the full M99 engine exports its predictions and the exact input snapshot used for those predictions, and **before any fixture kicks off**. The utility validates each row, rejects outcome leakage and timestamps at/after kickoff, pins the engine Git SHA, hashes the raw prediction export and input snapshot, and writes a manifest only if the provenance audit has no structural blockers.

```bash
python scripts/freeze_m99_predictions.py \
  --predictions data/matches/frozen_m99_predictions_2025_26.jsonl \
  --input-snapshot data/matches/m99_prematch_inputs_2025_26.json \
  --model-commit FULL_40_CHARACTER_ENGINE_GIT_SHA \
  --frozen-at 2025-08-01T09:00:00Z \
  --manifest-out data/matches/frozen_m99_prediction_manifest.json
python scripts/audit_prediction_provenance.py
```

The prediction JSONL must contain one object per fixture with `match_id`, timezone-aware `kickoff_utc`, timezone-aware `predicted_at_utc`, and exactly `probabilities: {H, D, A}`; do not include final scores or outcomes. The input snapshot must be the actual pre-match data consumed by the engine, not a later reconstruction. Keep the files and manifest in version control or immutable storage and use trusted external timestamping/signatures for stronger provenance.

**Important current limitation:** a retrospective run cannot recreate proof that predictions were frozen before historical kickoffs. The repository does not yet contain the required genuine full-M99 frozen prediction JSONL and its exact input snapshot. This utility completes the freeze-and-audit path for future predictions; it does not fabricate those missing historical artifacts or turn the result-only holdout into full-M99 validation.

## Current core version — M99.7.3 (2026-10-14)

The executable core is in `model.py`; `engine.py` exposes the public facade. The dedicated workflow `M99.7.3 core engine regression` compiles both modules and runs strict-input regression tests. The core returns a direction, de-vigged 1X2 probabilities, scoreline/goal-total diagnostics when both explicit xG values are present, market O/U diagnostics when both side prices are present, and a cautious Asian-handicap market-side diagnostic.

**Important:** this is a core integration milestone, not production promotion. Missing xG and missing odds are not invented. Market-only probabilities are not treated as value bets. The 25% market blend cap applies only when structural xG is supplied. The current repository does not configure a live odds/xG/lineup/injury feed, and the full M99 feature stack has not passed an untouched chronological OOS evaluation. Production readiness therefore remains `false`.

## M99.7.4 odds snapshot audit

M99.7.4 adds `scripts/audit_odds_movement.py` to audit whether the imported odds archive contains timezone-aware snapshots that can support an observed opening-to-later-price comparison. It does not assume the existing per-match odds row is an opening or closing quote. The report is written to `data/matches/odds_snapshot_movement_audit.json`; absent timestamps yield `NO_VERIFIABLE_MOVEMENT_SERIES`, not fabricated zero movement. Run `python scripts/audit_odds_movement.py` and `python -m unittest discover -s tests -p 'test_odds_movement.py' -v`. This audit is limited to 1X2 snapshots and does not change production readiness, which remains false until timestamp provenance and full-engine temporal holdout evidence are independently verified.

## M99.7.7 post-match signal audit diagnostics

The core now emits `signal_audit` alongside the existing prediction output. It explicitly flags elevated draw risk using the current probability margin/draw probability and reports whether the market-led direction conflicts with the structural xG-led direction. These are review diagnostics only: they do not alter the prediction probabilities, do not add empirically unvalidated feature weights, and are not calibrated betting recommendations. If either structural xG or complete 1X2 odds are missing, the market/structure comparison is explicitly marked unassessed. Regression tests live in `tests/test_signal_audit.py`.

This update responds to the October 16 post-match review: a direction can be correct while totals are wrong, and market/structure disagreement or draw risk should be visible rather than hidden in a single pick. It does **not** claim that the module has been retrained, that historical xG/lineup/injury feeds were imported, or that production readiness has changed. Production gate remains closed pending real pre-match feature integration and untouched full-engine temporal OOS validation.

## M99.7.7 signal-audit follow-up (2026-10-17)

The core emits a diagnostic `signal_audit` with draw-risk flag, direction margin, and a market-versus-structural disagreement flag. The disagreement check compares the raw de-vigged market favorite with the structural xG favorite; it does not compare the blended final pick against the structural pick, which could conceal a market disagreement after blending. These flags are review aids only and do not alter probabilities or represent calibrated risk estimates.

Regression coverage is in `tests/test_signal_audit.py`; the dedicated workflow `.github/workflows/m99-signal-audit.yml` compiles `model.py` and `engine.py` and runs those tests on relevant pushes, pull requests, and manual dispatch.

### Evidence status after this change

- Historical results: 14,285 records across five leagues and seasons 2018-19 through 2025-26 in the committed import manifest.
- Historical odds: 14,284 records; 1X2 prices present on all archived odds rows; Asian handicap prices on 12,452 rows (87.17%); O/U prices on 12,457 rows (87.21%). The archive does not attest reliable pre-match/closing timestamps, so no CLV or ROI claim is supported.
- Historical xG: 14,285 records, 14,266 exact fixture-key matches (99.867% reported coverage) in the committed xG join audit. This is historical match xG, not a complete archived pre-match xG forecast feed.
- Independent 2025-26 result-only holdout: 1,752 matches; score-only log loss 1.072077 and team-Poisson log loss 1.017188; Brier scores 0.648249 and 0.608335 respectively. This compares result-only baselines and does not validate the full M99 engine.
- Production gate remains closed: historical lineup/injury snapshots, trustworthy timestamped pre-match odds, and genuine frozen full-engine pre-match predictions/input snapshots are not present in the committed evidence. Do not freeze M100 or describe the core as production-validated based on this diagnostic update.
- CI status must be read from the actual workflow run. Adding a workflow or test file is not evidence that tests passed.


## M100 development pipeline

The independent historical-xG research entry is available at `analyze_m100.py`.
It separates model probabilities from declared source reconciliation and audited
market comparisons, including quarter-line settlement. See
[the M100 entry guide](docs/M100_ENTRY.md) and
[upgrade acceptance plan](docs/M100_UPGRADE.md). This development entry does not
promote M99 production readiness or claim untouched full-model validation.


## M100 / P2.6 (2026-11-16) — original-score-matrix direction-bias research audit

P2.6 adds an **opt-in** class-frequency and 1X2 choice-margin diagnostic across five leagues, three chronological historical periods, and all three fixed candidates. It explicitly checks H/D/A probability-vs-outcome drift, excess home-win first choices, close-match accuracy and draw incidence, and reconciles its proper scores and fixture checksum against the original P2.5 cases. The P2.5 archival runner accepts `--include-p26-bias`; the existing 45-body/14,635-row original archive integrity gate and no-overwrite rules apply. Two new P2.6 Python test files are auto-discovered by the Windows offline runner. See [P2.6 research and verification guide](docs/M100_P26_DIRECTION_BIAS.md).

**No M100 production promotion:** the P2.6 full-original-byte Python retrospective replay, full-repository unit suite, source-as-of verification, independent prospective validation, and Windows acceptance remain unverified here. No model coefficients or first-choice probabilities are silently changed; no lineup requirement or GitHub Actions added. Official forecast status stays `NO_CALL` with `production_ready=false`. The existing 3,657-fixture P2.3 V8 result was not rerun as P2.6 and is not evidence of a new accuracy improvement.


## M100 P2.7 (2026-11-16): compressed source evidence and strict full-archive Python replay gate

The connected GitHub repository was directly checked against the archived-source manifest: **45 of 45 original `understat_source_archive/*.json.gz` blobs were fetched and SHA-256 + compressed-byte length verified in four batches** (3,668,108 bytes in total). The archive and xG manifests agree on 14,635 **declared** imported records, but the JSONL and original gzip contents were **not** decompressed and reconciled row by row in that online check. Evidence: `data/matches/m100_p27_github_compressed_bytes_audit_20261116.json`.

New `scripts/m100_p27_archive_acceptance.py` is the *executable* research-only full-source Python acceptance path. It first checks the 6,321,404-byte JSONL's exact Git blob SHA (`5129d0b5...`) against the existing V8 reference, then requires the earlier P1.6 compressed and decompressed original-body verification, the P2.2/P2.3/P2.5/P2.6 five-league replay and fixed denominator reconciliation (3,854 original, 3,657 matched, 197 history exclusions), and an explicit 8-market/metric comparison for all three candidates against the unchanged archived mirror. It writes a new immutable success-or-blocked report; it cannot turn an incomplete source replay into success. A dedicated P2.7 test suite and `engine.health()["historical_compressed_source_integrity"]` distinguish recorded gzip hash checks from still-unverified full Python replay.

From a complete Windows checkout:
```powershell
python -m unittest discover -s tests -p "test_m100_p27_*.py" -v
python scripts/m100_p27_archive_acceptance.py --data-root data/matches --output data/matches/m100_p27_original_source_replay_new.json
python scripts/run_offline_acceptance.py --output offline_acceptance_p27_new.json
```

**Validation boundary:** The 45 compressed bodies were verified through GitHub connector bytes this turn; the actual private Python 14,635-row decompression/replay, 3,657-case cross-language acceptance, new P2.7 unit tests in a full checkout and Windows real-machine acceptance have **not** run in this conversation. No new accuracy, ROI, calibrated live probabilities, parameter tuning, or production promotion is claimed. Continue to enforce `NO_CALL`, `production_ready=False`, no lineup dependency, no screenshot prices and no GitHub Actions. See [P2.7 acceptance details](docs/M100_P27_ARCHIVE_ACCEPTANCE.md).


## M100 P2.8 (2026-11-16): chronological 1X2 class-bias **shadow** research

P2.8 adds a source-gated, opt-in three-candidate 1X2 class-intercept calibration *experiment*. Fit bounded home/draw intercepts using **2024–25 outcomes only**; freeze coefficients before assessing 2025–26 and 2026–27 partial. This explicitly tests persistent home-pick inflation and draw underforecast in identical fixture records. The original 31×31 score matrices, O/U, BTTS, Asian handicap, actual official win/draw/loss probabilities and model weights are not altered.

New `scripts/m100_p28_shadow_calibration.py` does fixed-hyperparameter training, by-period / by-league Log Loss and Brier comparisons, class-level frequencies, a fixed 8pp weak-direction abstention research slice, and paired day-block uncertainty. New `scripts/m100_p28_full_archive_shadow_replay.py` requires all earlier P2.7 **45 source gzip / 14,635 row** original-byte Python gates, the unchanged 3,657-case V8 scoring reference and P2.5/P2.6 identical-case IDs; failure produces only a blocked research audit. Two regression suites and a health regression are added and auto-discovered by the existing Windows offline runner. See [P2.8 guide](docs/M100_P28_SHADOW_CALIBRATION.md).

**Critical market consistency caveat:** A standalone tilted 1X2 shadow vector does *not* imply a coherent new score matrix or matching total-goals/Asian probabilities. Never output such shadow probabilities as a live combination with original goal/handicap picks, never claim validated profitability or deploy these fitted coefficients. The source archive is historical and already inspected, not an untouched live holdout. **The actual private full Python replay, synthetic unit tests in the full checkout and Windows offline acceptance have not been executed in this authoring turn.** Production remains `NO_CALL`/`production_ready=False`, no lineup dependency or Actions introduced.

From a complete offline checkout:
```powershell
python -m unittest discover -s tests -p "test_m100_p28_*.py" -v
python scripts/m100_p28_full_archive_shadow_replay.py --data-root data/matches --output data/matches/m100_p28_shadow_calibration_replay_new.json
python scripts/run_offline_acceptance.py --output offline_acceptance_p28_new.json
```


## M100 P2.9 (2026-11-16): coherent all-market 31x31 score-matrix audit

P2.8's standalone 1X2 recalibration **cannot** be combined with the prior goals and handicap probabilities without losing the same-distribution guarantee. New `scripts/m100_p29_joint_score_matrix.py` therefore applies P2.8's frozen, train-2024–25-only H/D class intercepts **to the original 961 score cells**, then recomputes **every** original and transformed 1X2, exact score, O/U, BTTS and four fixed **home-side Asian handicap** settlement/Brier scores from one coherent matrix. Replayed source estimates originate only from prior-calendar-day team history; today's true result is used exclusively as a retrospective grading label. No screenshot prices, third-party tips, starting lineups or betting stakes are inputs.

`scripts/m100_archive_challenger_benchmark.py` exports only original forecast goal means in an explicit P2.9 mode (rather than huge serialized matrices). `scripts/m100_p22_three_model_full_archive_replay.py` adds opt-in `include_p29_joint_matrix`, strictly dependent on complete original P2.3/P2.5/P2.6/P2.8 rows. The new `scripts/m100_p29_full_archive_joint_replay.py` requires previous P2.7 source-verified 45 gzip / 14,635-row Python gates plus the unchanged 3,657-case V8 reference and same-fixture 11-metric P2.2 scoring before it accepts any P2.9 multi-market conclusions. Original case probabilities, scores and candidate counts must match. Source/betting/forward/time gates remain closed. New P2.9 regression suites and a health status reflect this.

Run from a full offline checkout:
```powershell
python -m unittest discover -s tests -p "test_m100_p29_*.py" -v
python scripts/m100_p29_full_archive_joint_replay.py --data-root data/matches --output data/matches/m100_p29_joint_market_replay_new.json
python scripts/run_offline_acceptance.py --output offline_acceptance_p29_new.json
```

**Actual execution boundary:** P2.9 code, tests and docs are committed, but the full original Python gzip+JSONL replay, 3,657-case matrix scoring, targeted/new unit test execution and Windows real-machine acceptance have **not been performed in this authoring session**. Do not claim improved predictive accuracy, coordinated bookmaker odds, ROI or model promotion. Research remains `NO_CALL`/`production_ready=False`. See [P2.9 complete scope and limitations](docs/M100_P29_JOINT_MARKET_CONSISTENCY.md).


## M100 P3.0 (2026-11-17): one-sided high-score, Over/BTTS decomposition

The Nov 16 eight-game Nations League conversation-postmatch audit found **four one-sided 3+ scorelines** (3-0, 4-0, 5-0, 0-3). All four were Over 2.5 with BTTS No. This small, postmatch-only sample is evidence of an **analysis blind spot**, not statistical justification for higher tail weights.

New pure `m100_goal_shape_risk.py` computes the complete **Over2.5 & BTTS Yes vs Over2.5 & BTTS No** partition, unconditional/conditional BTTS, unilateral 3+/5+, one-sided big-score cells, 3+ winning margins, and 4+/5+/6+ totals **from the exact same existing score matrix** used for scoreline, 1X2 and market research. Zero new learned parameters, no tipster input, no model price interpolation, no lineup dependency. New `m100_engine.analyze()["goal_shape_risk_audit"]` is emitted **only** when the prior independent source/fixture/history/screenshot gates passed; blocked forecasts expose no goal cells. Health remains `NO_CALL` and `production_ready=False`.

The new mathematical helper was **actually executed locally** in a Python isolated harness: 10 deterministic tests passed. The GitHub private full-checkout integration tests, P2.9 3,657-match replay and Windows acceptance **have not been executed in this authoring turn**; no accuracy or ROI improvement is claimed. Inspect [P3.0 detailed methodology and postmatch evidence](docs/M100_P30_GOAL_SHAPE_POSTMATCH.md) and the audited eight-match score shapes in `data/matches/reviews/m100_p30_2026_11_16_goal_shape_postmatch_audit.json`.

Full offline repo smoke:
```powershell
python -m unittest discover -s tests -p "test_m100_p30_goal_shape*.py" -v
```


## M100 P3.1 (2026-11-17): original-case four-way Over/BTTS goal-shape reliability

P3.0 computes unilateral 3+/5+ goal risk. **P3.1 now grades whether those projections work** using same-fixture original versus P2.9 frozen-class-tilted research score matrices, not the 8 reviewed games. The eight reported events, including Over2.5-with-BTTS-No, are partitioned into **four mutually exclusive Over/Under × BTTS categories**. The historical grader computes 4-class Brier/log-loss, event-specific Brier, forecast vs observed counts, fixed calendar-day paired intervals, and all 5 leagues × 3 historical periods × 3 candidates. Rare cohorts with fewer than 50 actual positives are flagged rather than trusted.

The opt-in P3.1 source runner requires unchanged full P2.7/P2.8/P2.9 original 45 gzip and 14,635 JSONL row integrity, matching 3,657 original cases and the exact P2.9 1X2/goals/BTTS/Asian original scores. It refuses to overwrite reports. **No model coefficient or official market prediction is changed.** Existing P2.9 replay and all default model behavior stay unchanged.

```powershell
python -m unittest discover -s tests -p "test_m100_p31_*.py" -v
python scripts/m100_p31_full_archive_goal_shape_replay.py --data-root data/matches --output data/matches/m100_p31_goal_shape_full_archive_NEW.json
```

**Executed evidence:** 16 isolated P3.1 Python synthetic tests and 10 isolated P3.0 score-grid tests passed (26/26); these are artificial 500-case mathematical tests, not 500 real matches. The full original GitHub private repo, 45 archive source bodies, 3,657 historical cases and complete Windows integration have **not been replayed in this authoring session**. Research retains `NO_CALL` and `production_ready=False`. See [P3.1 methodology, blockers, and integrity requirements](docs/M100_P31_GOAL_SHAPE_RELIABILITY.md).


## M100 P3.2 (2026-11-17): same-score-matrix event invariant

Discovered and fixed a P3.1 audit integrity bug: the four-way Over × BTTS partition could pass while `P(home wins by 3+) = 0.99` and `P(over 2.5) = 0.70`, an impossible score-matrix event combination. New required inequality: `P(one-sided 3+) <= P(home wins by 3+) + P(away wins by 3+) <= P(over 2.5)`. A valid 4-1 win is still allowed. Four new regression methods are committed. Six focused tests were run locally on an isolated **adapted** copy of the Python module (including 500 synthetic cases, 250 Poisson matrices, 75 randomized normalized matrices); this is not the original full private repository Python suite. See `docs/M100_P31_GOAL_SHAPE_RELIABILITY.md` and `data/matches/m100_p32_isolated_margin_invariant_validation_20261117.json`. All live weights unchanged, `NO_CALL`, production closed.


## M100 P3.3 (2026-11-17): quantified historical big-goal overforecast in *existing* V8 replay

The fixed original 3,657 **historical**, five-league, three-period V8 formula-mirror cohort (14,635 Understat rows, 197 historical insufficiencies) already shows a **pooled overforecast** in the original xG baseline: Over 2.5 predicted 58.41% vs 53.98% observed (**+4.43 percentage points**); BTTS-Yes 58.77% vs 54.99% (**+3.78 pp**); 5+ goals 19.88% vs 15.45% (**+4.43 pp**). The 291-game 2026/27 partial period actually flips baseline Over2.5 bias to **-1.42 pp**. Consequently, the eight international postmatch blowouts alone do **not** justify globally raising big-score/BTTS weights.

An immutable [P3.3 research-method note](docs/M100_P33_EMPIRICAL_TAIL_BIAS.md) and `data/matches/m100_p33_v8_3657_tail_bias_reconciliation_20261117.json` cross-reconcile existing P2.2/P2.3 reports across all three predeclared models, three time windows, five leagues and 162 event cells. The exact-Git-blob-matched `scripts/m100_p33_v8_reliability_gate.py` completed six **actually run** isolated Python integrity tests; two additional full-repository saved-artifact/health tests were committed but not executed here. `engine.health()['research_p33_recorded_v8_bias']` fails closed if the saved historical evidence changes. **This is not a fresh Python run of the original 45 gzip source bodies or the original 3,657 cases**; historical source availability before match kickoff and forward performance are not authenticated. No production coefficients/picks are changed, and `NO_CALL` remains in place.


## M100 P3.4 (2026-11-17): one-command original-source offline acceptance

The regular `python scripts/run_offline_acceptance.py` retains normal offline code/regression and correctly-closed release gate checks. Pass `--p31-full-replay` to **also execute** the actual original 45-gzip/14,635-JSONL-row/3,657-matched-fixture P3.1 Python runner (internally requiring the earlier P2.7–P2.9 five-market consistency chain) **only after** all baseline code checks pass. A new JSON child-receipt validator requires the exact research-only P3.1 completion status, original source counts, same-case candidate/time-period scorecards, zero process exit, closed production and no fake publisher-time attestation. Failed checks never trigger expensive replay; existing reports cannot be overwritten.

```powershell
python scripts/run_offline_acceptance.py --p31-full-replay --output data/matches/m100_p34_acceptance_NEW.json --p31-output data/matches/m100_p31_original_3657_replay_NEW.json
```

**Execution evidence:** in an isolated Python3.13 environment, 27 focused tests (20 new P3.4 and 7 existing end-to-end runner regressions) were **actually run and passed**, with all five relevant source/test Git blob SHA values byte-identical to the repo and `compileall` successful; the child original-source success path was *mocked*, not actually executed against the historical sources. No complete private-repo or Windows validation, 45-gzip decompression or 3,657-case original Python replay has been executed in this environment. Production remains `NO_CALL`. See [P3.4 scope and evidence](docs/M100_P34_INTEGRATED_ORIGINAL_SOURCE_OFFLINE_ACCEPTANCE.md).


## M100 P3.5 (2026-11-17): recovered actual original P2.9 Windows replay evidence

Correction to earlier status messages: **a real full 45-original-gzip/14,635-Understat-row/3,657-case P2.9 Python replay DID pass on the separately verified PR #149 Windows source snapshot**. The final integrated offline run exited 0 after 1,631 regression tests passed with the exact P2.9 success status. We independently decoded process exit codes and child stdout from PR149's gzip+base64 provenance. **This is not** current main or P3.1 replay and is not prospective source-time/production approval.

P3.5 ports the missing P2.2 matched-case denominator and P2.3 missing-period fail-closed fixes, plus nine source-reviewed Windows test corrections, without merging the divergent research PR149 branch or changing model weights. The current main forward cohort independently contains 50 registered distinct fixtures but only 34 archived original frozen forecasts; the 16 missing records remain blocked. See [P3.5 prior-source evidence and remaining blockers](docs/M100_P35_RECOVERED_P29_WINDOWS_EVIDENCE_AND_BLOCKERS.md) and `validation/m100_p35_recovered_pr149_windows_p29_evidence_20261117.json`. A fresh current-main/Windows P3.1 full Python source replay is still unverified; production remains `NO_CALL`.
