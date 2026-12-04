# M100 upgrade acceptance plan

M100 introduces an independent historical-xG research forecast and an auditable
comparison to market information. The M99 public entry and diagnostics remain
available during migration. Version promotion happens after integration and
release checks, not by renaming the existing 75/25 blend.

## Required delivery

1. Historical-xG attack/defence model with explicit information cutoff, venue
   samples, prior shrinkage and reproducible input hashes. Never use target-match
   xG, current/future outcomes or unavailable rows as predictive features.
2. Real raw-source acquisition and measured-history extraction. Keep actual local
   acquisition time separate from source match dates and historical availability.
3. Source/fixture reconciliation and conflict reporting. Multiple websites or
   bookmaker labels do not establish independent source provenance.
4. A public M100 interface that returns direction, goal totals, score scenarios,
   sample counts, source limitations and market comparison. Preserve explicit
   diagnostic and blocked modes; do not generate unverifiable evidence bindings.
5. Meaningful numerical, leakage and end-to-end tests; real-data diagnostic
   evaluation with source/time limitations; main-branch CI and report provenance.
6. Updated version, migration guide and roadmap describing the actual feature
   scope. Production promotion requires separate authentic pre-match data and
   untouched full-model validation; release tooling must continue to show missing
   evidence rather than waive it.

## First implementation: historical_model.py

The model uses the latest eligible home-venue records for the home team and
away-venue records for the away team, within one declared competition. Each
attack/concession mean is shrunk towards the corresponding league venue mean.
The home goal forecast is home-attack × away-concessions / league-home-mean;
the away forecast uses the analogous away attack/home concessions. Independent
Poisson score probabilities are calculated with the existing score-matrix core.
Bookmaker odds never enter these rate estimates.

Defaults are fixed research choices: ten venue records, at least five per team,
at least fifty league records, eight prior-equivalent matches. These choices are
not learned or validated optimal coefficients. Report the latest history date
and its age, as old-season samples may not describe the current squad.

Each history row requires identity, completed date, measured xG, source URL/raw
body hash and timezone-aware availability. Target-date/current-day records are
excluded conservatively. Invalid/duplicate records block rather than inflate
coverage. Source declarations and local receipt time are not trusted timestamps.

## Real-data progress

The first capture extracted 380 completed 2025-26 EPL records from Understat's
public league data. The server returned gzip despite the identity request, so
raw compressed bytes remain hashed and decompression is bounded in the adapter.
The receipt time becomes current availability; historical match dates never
become invented past availability times. A page-shell response and a failed
endpoint request are not counted as successful xG data retrieval.

A local Arsenal–Everton research calculation used this history without odds.
It is a functional end-to-end check, not an independently validated prediction:
current-season data, squad changes, injuries and untouched evaluation remain to
be addressed. The prior 2025-26 holdout must not be presented as untouched after
development has inspected it.

Current status: M100.0.0 implements the historical core, raw acquisition and
extraction, source reconciliation, public dispatch, market comparison and calendar
evaluation. Main-branch CI and report provenance must pass before release is
reported complete. Production promotion remains separate and blocked.
Current-season records are included; squad, injury and lineup effects remain
unestimated and independent calibration remains unvalidated.
See M100_CALENDAR_EVALUATION.md and M100_ENTRY.md.
