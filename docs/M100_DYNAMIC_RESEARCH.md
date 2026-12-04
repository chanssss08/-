# Dynamic xG candidates: exploratory comparison

The default live historical model remains unchanged. Calendar evaluation accepts
`--candidate baseline`, `time_decay`, or `time_decay_opponent`. Candidate code
only receives validated prior calendar records and never uses target outcomes.

Time decay uses a fixed 180-day half-life, the existing venue window and shrinkage.
The opponent candidate uses all prior home/away observations with weighted league
venue means, attack/concession ratios, an eight-unit prior exposure and 50 damped
simultaneous update iterations. These are fixed exploratory choices, not fitted
optimal hyperparameters. Because it changes both opponent adjustment and venue
pooling, the comparison cannot isolate either change's causal contribution.
Insufficient-history eligibility stays unchanged; promoted teams are not silently
assigned a supposedly validated strength. Cross-season drift is only approximated
by age weighting. Injury/lineup features remain absent.

| League / cases | Baseline Brier | Decay only | Decay + opponent/pooling |
| --- | ---: | ---: | ---: |
| EPL / 330 | 0.642809 | 0.647114 | 0.632863 |
| La Liga / 337 | 0.597730 | 0.601059 | 0.588265 |
| Bundesliga / 248 | 0.604283 | 0.606146 | 0.585887 |

These are inspected-data calendar diagnostics. All three cohorts retain the same
counts here; no parameter search was performed. Improvement on these periods is
not independent validation or superiority over market. Decay alone worsened Brier
in all three leagues. The joint candidate is retained for further ablation,
calibration and a new held-out evaluation rather than promoted to production.
Raw detailed results remain in the task output artifact
`M100_时间衰减对手修正探索评估.json`.

## Six-candidate ablation

Additional CLI candidates: `pooled`, `time_decay_pooled`, `pooled_opponent`.
Pooled models use both venues with league venue normalization and the same prior
exposure. Opponent-off uses direct shrunk ratios; opponent-on iteratively adjusts
against opponents. The no-decay variants assign unit weights to all prior rows.

| League | Pooled | Decay pooled | Pooled opponent | Decay opponent |
| --- | ---: | ---: | ---: | ---: |
| EPL | 0.631588 | 0.633498 | 0.630958 | 0.632863 |
| La Liga | 0.585883 | 0.587904 | 0.586470 | 0.588265 |
| Bundesliga | 0.584375 | 0.586223 | 0.584346 | 0.585887 |

Most observed improvement is already present in the pooled specification, which
also changes the window/rate parameterization relative to baseline. Conditional
on pooling, opponent adjustment adds little here and worsens La Liga Brier.
Decay worsens every corresponding comparison in these inspected samples.
No significance, generalization, best-model selection or profitability claim is
supported by this table. Full cases and input/code hashes are retained locally
in M100_六候选拆分评估.json. All candidates use identical eligible cohorts here;
subsequent calibration and validation must report separate time intervals.
