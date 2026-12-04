# Chronologically separated probability calibration

`python scripts/calibrate_m100.py --input calendar-report.json --output new-report.json --calibration-start 2025-11-01 --evaluation-start 2026-03-01 --evaluation-end 2026-10-20`

The input contains a single competition's calendar cases. Earlier cases alone
select temperature from the fixed grid 0.75,1,1.25,1.5,2 by log loss. Ties prefer
the value closest to1. Evaluation labels cannot change the fit or its digest.
At least30 cases are required in each interval. Duplicate IDs, mixed leagues,
nonfinite probabilities and malformed dates are rejected. Six-decimal rounding
errors up to2e-6 are explicitly normalized; materially wrong mass is rejected.
Input files and prior outputs are never overwritten.

Temperature scaling applies only to H/D/A probabilities. It does not recalibrate
goals or score distributions and is not integrated into the live model.

## Inspected-data diagnostic

Fit interval: 2025-11-01 through2026-02-28. Evaluation: 2026-03-01 through2026-10-20.
These dates were specified before this calibration run, but the underlying
periods were previously inspected during model research. This is not untouched
validation or proof of historical availability.

| League / candidate | Fit / evaluation N | Temperature | Raw Brier | Calibrated Brier |
| --- | ---: | ---: | ---: | ---: |
| EPL baseline |177 /153|1.5|0.639698|0.640197|
| EPL pooled |177 /153|1.5|0.624184|0.625336|
| EPL pooled opponent |177 /153|1.25|0.624270|0.623762|
| La Liga baseline |148 /188|0.75|0.598301|0.601006|
| La Liga pooled |148 /188|0.75|0.588869|0.592504|
| La Liga pooled opponent |148 /188|0.75|0.589321|0.592080|
| Bundesliga baseline |117 /131|1|0.604104|0.604104|
| Bundesliga pooled |117 /131|1|0.576091|0.576091|
| Bundesliga pooled opponent |117 /131|1|0.576779|0.576779|

There is no consistent improvement. Preserve these negative results; do not
reselect dates/temperatures against evaluation outcomes and relabel them held out.
The full local artifact is M100_按日期分离校准诊断.json. The production gate remains
closed pending independently verified data and a genuinely new evaluation cycle.
