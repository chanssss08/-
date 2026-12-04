# Per-fixture sample and parameter audit

M100's unified entry now returns `forecast_robustness_audit` after all source/archive/fixture gates. Blocked forecasts expose no diagnostic probability. This explains the historical-xG model; it does not claim that odds, injuries, player contributions or schedule load already have fitted effects.

The audit reports selected home/away sample ages and counts within 30 days, older than 90 and 180 days; the exact sample/prior fractions in each rate formula; and observed source-host concentration. Host counts do not establish publisher independence. Age buckets do not claim season identity.

The same input and cutoff are evaluated on a fixed 5/10/20-match window by 4/8/16-prior grid. The baseline is included even if outside the grid. Incompatible or blocked variants stay visible. Ranges are parameter sensitivity, not confidence intervals. No best-looking variant is selected and no probabilities are averaged or reweighted.

A span of at least 15 percentage points or a changed top outcome sets `UNSTABLE_REQUIRES_REVIEW`. The 15-point rule is an explicit unvalidated review heuristic, not a learned threshold. A complete grid with smaller changes does not establish calibrated confidence or authorize a strong direction. Missing grid coverage, old samples and a single source host are also disclosed.

This is the first corrective step for single-factor dependence. Fitted injury/replacement effects, comparative model selection, independent market evidence and untouched forward validation remain required. Existing production gates stay closed.

Run `python -m unittest discover -s tests -p test_m100_forecast_robustness.py -v`. Tests cover rate fractions, unchanged predictions/inputs, unavailable future observations, missing/duplicate history, old samples, a direction-flip review, public-entry integration and blocked-forecast non-revival.
