# M100 P2.1 — comparative accuracy problem: xG model versus goals-only

## Actual baseline comparison retrieved from GitHub

The repository's existing historical **same-fixture** \`xg_paired_backtest.json\`
contains **7,065** scored predictions from five leagues in four seasons.
It is **retrospective**, with declared date-ordering but no independent
attestation of historical original source receipt time.

| Proper score / selection statistic | Goals-only baseline | Historical xG challenger | Interpretation |
|---|---:|---:|---|
| Multiclass log loss | **1.017843** | 1.018896 | xG **worse** by 0.001053 |
| Multiclass Brier | **0.608714** | 0.609376 | xG **worse** by 0.000662 |
| Top-choice 1X2 accuracy | 50.7006% | **50.8563%** | xG +0.1557 percentage points; not the same as calibration |

Both proper loss functions prefer the simpler goals-only reference in
**each** of the four recorded seasons and **each** of five leagues.
That is a genuine failure of the claim that historical xG **necessarily**
gives more accurate calibrated probabilities. The two research
methods are NOT necessarily identical to the current frozen M100
production-facing score matrix. Neither the absolute hit rate nor
the tiny differences above represent a validated future trading edge.

The report's supposedly *independent holdout* 2025–26 cohort had
**1,743** cases. Its **reported** paired 95% confidence intervals for
*goals-only minus xG* were:

- Log loss: \`[-0.001755, 0.000997]\`
- Brier: \`[-0.001157, 0.000833]\`

**Both cross zero.** The observed comparison does not establish a
statistically reliable 2025–26 advantage for either candidate, even
before taking unverified original publisher clocks into account.

## Source epoch gap

The historical paired comparison was created from **14,285** Understat
rows. The repository's newer current Understat manifest contains
**14,635** rows, which is **350 more**. These are NOT automatically
350 additional scored or missing eligible games; only the row
denominator differs. The earlier comparison cannot serve as a full
evaluation of the expanded source archive. The new
[metadata-reconciled snapshot](../data/matches/m100_p21_goals_baseline_pair_audit_20261112.json)
stores GitHub blob SHAs of both exact input documents and
the 4-season / 5-league comparisons.

## Changes implemented

1. New \`scripts/m100_p21_baseline_dominance_gate.py\` validates all
   7,065 previously published paired comparisons against **both**
   season and league denominators, recomputes weighted proper-score
   means, validates paired differences, uncertainty sign/interval
   semantics, original manifest declarations and the stale
   14,285-to-14,635 source denominator. It fails closed if counts,
   source declarations or results disagree.
2. \`engine.health()\` now **surfaces the actual simpler-baseline
   regression** instead of describing M100 as merely 'degraded' or
   hiding the relevant comparator. A missing or inconsistent local
   scorecard cannot be interpreted as baseline superiority.
3. Two new offline regression test modules cover the source/score
   gates and the live health diagnostic. Windows offline acceptance
   discovers both automatically.
4. Model confidence policy: **do not promote xG-only directions,
   do not claim improvement, and do not automatically switch to the
   goals-only baseline** based on these already-inspected results.
   All learned numerical parameters and the previously added cup
   suppression gate remain untouched.

## Offline Windows commands

From the updated checkout, without Actions:

\`\`\`bat
python -m unittest discover -s tests -p "test_m100_p21_baseline_dominance_gate.py" -v
python -m unittest discover -s tests -p "test_m100_p21_engine_baseline_health.py" -v
python scripts/m100_p21_baseline_dominance_gate.py --paired data/matches/xg_paired_backtest.json --manifest data/matches/understat_xg_manifest.json --output data/matches/m100_p21_local_baseline_audit_20261112.json
python scripts/m100_schedule_offline_acceptance.py --report data/matches/m100_p21_offline_acceptance_20261112.json
\`\`\`

Use a fresh output file path; the tool refuses to overwrite.

**Actual work performed in this chat:** read the stored GitHub
scorecard and current manifest, independently reconciled the matching
7,065 paired denominators and weighted overall metrics across both
breakdown axes, checked the two reported uncertainty cohorts,
committed the resulting factual snapshot, changed source code,
and added tests. **Not performed:** executing the complete private
Python suites, full raw Understat replay on 14,635 records, untouched
cup OOS or Windows local integration. The stored historical
bootstrap intervals were inspected, not recalculated from original
per-fixture losses during this turn.

## Next quantitative improvement candidate

Run the existing **goals-only and xG engines on precisely the same
new source-verified chronological fixtures**, with competition
phase, 1X2/O-U/BTTS/AH proper scores, field availability, calibration
and missing source coverage independently audited. Consider a
predeclared challenger (goals-only / simple blend / league-season
calibration), fit **only prior dates**, freeze the coefficients, and
evaluate a genuine later **untouched** period. A candidate has not
improved merely because it has more winning-class hits.

There are no GitHub Actions, mandatory starting lineups, invented
odds, automatic weight changes, new betting selections or production
promotion. \`NO_CALL\` and \`production_ready=False\` persist.
