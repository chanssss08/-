# 2026-10-24 M100 reliability incident: overconfident match directions

## Confirmed repository evidence

1. M100 is research-only. It does **not** provide a validated live/production
   win/draw/loss or handicap/totals recommendation; top-level `NO_CALL` is
   intentional. Postmatch evidence gate remains closed with 0 scored / 30
   planned fully eligible fixtures.
2. The real-data **chronological replay** in
   `docs/M100_CALENDAR_EVALUATION.md` reported 330 EPL fixtures:
   45.45% top-1 winner accuracy, Brier 0.642809 and log-loss 1.066272.
   The 280 same-fixture archive odds intersection reported model 45.71%,
   market reference 48.57%, model Brier 0.641581, market 0.621788.
   Historical price timestamps and xG publication availability are not
   independently proven. This is **not** independently certified recent
   predictions or market ROI.
3. `data/matches/m100_real_postmatch_latest.json` contains 32 distinct
   frozen fixture research cases but only 2 internally scored and 30
   unresolved (as of audit). Duplicated runs cannot increase unique case
   counts. That is too incomplete to compute an unbiased recent hit rate.
4. Previous chat-level match directions, scores and lines are NOT immutable
   M100 program output. Do not merge their match results into a M100 accuracy
   statistic. A selection like `主胜/平` is **two covered outcomes**;
   it must not be quietly counted as a correct single-class forecast.
5. The engine's fixture congestion count uses venue-only same-competition
   matches. It omits cross-competition rotation/travel and has no validated
   probability effect. Injury-source captures are not player injury
   assertions, and lineup assessment is deliberately not required.
6. The new market ledger holds local capture times and an ESPN `close` JSON
   label, neither of which certifies bookmaker opening/closing time, price
   independence or a market edge.

## Corrective change in this PR

Every `m100_engine.analyze` report now carries a
`prediction_confidence_audit`. On a valid research forecast it reports
the uncalibrated **top-class label, raw probability and difference to
the second-ranked class** as descriptive diagnostics. It explicitly
sets `confidence_level: UNVALIDATED`,
`recorded_forecast_accuracy: null`,
`success_rate_certified: false`,
`direction: NO_CALL` and `production_ready: false`.
Blocked research and invalid screenshot identity never expose a top-class
diagnostic. Injecting an alleged accuracy or calibration certificate into
this helper cannot open the production gate.

No invented performance gains are claimed and no model weights or rankings
are changed. This corrects **overconfident presentation**, not statistical
forecast quality.

## Requirements before tuning model weights

- Collect all previously frozen one-choice 1X2 forecasts and final 90-minute
  scores, with original source receipts, analysis and kick-off time proofs.
- Report single-choice 1X2, separately scored handicap and totals, exact
  score hit rate, proper Brier/log-loss, incomplete fixture count and
  confidence intervals. Never use multi-choice *coverage* as one-choice
  hit rate.
- Evaluate completed cohorts by league and date and compare on the SAME
  fixtures to an actual independently validated pre-kickoff market.
- Fit candidate parameters using earlier matches only. Reserve future
  and previously untouched outcomes; report whether changes beat the
  unchanged M100 baseline across multiple leagues, with uncertainty.
- Retain `NO_CALL` until calibration, independent source authentication,
  feature time eligibility and forward validation pass.

Live or ongoing October 24 fixtures must NOT be treated as finished, and
current-day preliminary score snippets cannot be promoted into official
performance statistics.
