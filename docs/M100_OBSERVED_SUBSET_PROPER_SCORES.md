# M100 observed-subset proper-score diagnostic — never official accuracy

## Current source-bound observed cases (2026-10-25)

The persisted **first-scored** research ledger contains 15 fixtures out of
34 distinct earliest-frozen M100 forecasts. The remaining 19 are **not**
counted as predictions that succeeded or failed. Both original ESPN
regulation-time responses/receipts and the original 1X2 prediction bundles
are retained and their score/frozen identity is rechecked by
`scripts/m100_cold_revalidate_outcomes.py`.

| Research-only statistic | 15 retained first-scored cases |
|---|---:|
| Top predicted 1X2 outcome matched the actual result | **7/15 (46.7%)** |
| Mean three-class Brier sum | **0.635171** |
| Mean multiclass log loss | **1.053594** |
| Uniform H/D/A=1/3 Brier sum | 0.666667 |
| Uniform H/D/A=1/3 log loss | 1.098612 |
| Missing first regulation results in full 34-match cohort | **19** |
| Official M100 accuracy / production-ready | **WITHHELD / false** |

Smaller Brier and log-loss are better. The observed cases marginally
outperform a **naive uniform reference** on those proper scores, but that
reference is not a market consensus, not a tuned league prior and not an
independently validated baseline. This diagnostic does **not** establish
model skill or predictive value; 15 cases selectively observed because they
have completed and been recorded are too few and not the whole cohort.

## Exploratory split by league

| League | Scored / frozen | Research-only top-choice correct | Brier sum |
|---|---:|---:|---:|
| English Premier League | 3/7 | 1/3 | 0.625767 |
| Spain La Liga | 2/7 | 1/2 | 0.652253 |
| France Ligue 1 | 2/7 | 1/2 | 0.616914 |
| Germany Bundesliga | 4/6 | 1/4 | 0.835006 |
| Italy Serie A | 4/7 | 3/4 | 0.442975 |

The German 1/4 and Italian 3/4 subgroups should not prompt league-specific
weights: each is **four observations**. Differences are descriptive and
have large sampling uncertainty; there is no justified league ranking.

## Implementation and release boundaries

`scripts/m100_forward_observed_subset_diagnostic.py` calls the existing
cold verifier, verifying all committed original ESPN bodies/receipts and
all original forecast input/prediction manifests **before** computing
each metric from unmodified earliest-run H/D/A probabilities and 90-minute
goals. It independently recomputes the first-scored top-choice decision,
three-class Brier and log loss, rejecting any mismatch.

The report is namespaced under
`observed_subset_exploratory_only`; individual leagues are stored under
`by_league_exploratory_only`. Fields `official_M100_accuracy` and
`official_M100_calibration` remain **null**, `production_ready`
**false**, and `model_weight_optimization_authorized` **false**. The
research workflow regenerates this file after native postmatch verification;
the release gate archives an independent generated copy for audit.

This upgrade neither changes frozen forecasts nor retroactively adjusts
scores. In particular, **do not use the provisional 46.7% as the official
prediction accuracy** or select weights based on the observed cases.

## CI environment limitation

GitHub Actions has been failing before allocating a runner, producing
zero executed test steps. Until that external execution issue is resolved,
this numerical audit is an additional research artifact but cannot be called
a passed full-suite CI or production certification.
