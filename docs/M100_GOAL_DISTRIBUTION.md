# M100 goal distributions: no automatic 2–3-goal bias

The research engine exposes `goal_distribution_audit` for **eligible**
historical-xG forecasts, explicitly showing:

- Exact model total-goal buckets 0, 1, 2, 3 and **4+**.
- Probability of 0–1, 2–3 and 4+ total goals.
- Both-teams-to-score model probability.
- Eight ranked scorelines and the mass captured by those scorelines.

The numbers are recomputed from the same normalized independent-xG Poisson
score matrix used in the research model. Market prices do not change the
distribution. No goals are defaulted, and high xG can legitimately place
most predicted mass in 4+ rather than repeatedly recommending 2–3.

This is a **descriptive and uncalibrated** goal forecast, not an accurate
historical scoreline claim, a strategy, or a totals/handicap recommendation.
The result still remains `NO_CALL` for production. A missing forecast or
a failed screenshot fixture identity returns no scoreline distribution.

The next validation step is comparing these frozen bins against a complete,
genuine untouched-outcome cohort and reporting tail calibration error and
uncertainty. Do not alter probabilities or advertise score accuracy until
that independent evaluation passes.
