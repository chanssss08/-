# Reproducible competition diagnostics

Run `python scripts/evaluate_m100_multileague.py --manifest inputs.json --output new-report.json`.
The schema_version 1 manifest contains competitions, each with its competition ID,
history file bindings and an optional market file binding. Every binding has a
relative path and SHA-256. Input paths stay under the manifest directory; changed
bytes and mixed competition history are rejected. Outputs are never overwritten.

Each competition is evaluated separately using the existing fixed-parameter
calendar replay. Real receipt times are preserved; this is not authenticated
historical pre-match testing or untouched validation. The tool does not fit
parameters or pool leagues in a way that hides missing coverage.

## Captured-data diagnostic, 2026-10-21

| Competition | Historical rows | Evaluated | Model Brier | Frequency baseline Brier |
| --- | ---: | ---: | ---: | ---: |
| EPL | 450 | 330 | 0.642809 | 0.671696 |
| La Liga | 468 | 337 | 0.597730 | 0.635200 |
| Bundesliga | 360 | 248 | 0.604283 | 0.648187 |

There are 1,278 history records and 915 evaluated cases, but comparisons remain
per competition. The model improves over the simple frequency baseline in these
diagnostics. Only EPL has a market comparison here: on 280 matched fixtures,
model Brier 0.641581 is worse than market 0.621788. Spain/Germany market performance
is unknown. Insufficient-history cases remain excluded and reported.

Raw Understat responses and hash-pinned evaluation inputs/results are retained in
the task outputs directory. Current capture time is never backdated to match time.
European cup evaluation, more leagues, independent calibration and an untouched
future sample remain outstanding. These data have now been inspected.
