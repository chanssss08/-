# M100 durable original frozen forecast bundles

## Purpose

The ESPN result archive preserves the 15 first-scored source response/receipt
pairs. Reproducibility also requires the original pre-match forecast bundle;
an ESPN final score alone cannot reconstruct what the model knew before
kickoff. This archive retains the registered earliest freeze for every
distinct forecast in the M100 forward research cohort.

## Retained original bytes

For each earliest-frozen match, the archive records the original registered
run/index SHA, frozen archive label, original manifest SHA, original
`input.json`, `prediction.json`, and `source_code.zip` SHA-256 values.
Each distinct owner run's exact `frozen_research_index.json` is retained too.
The payloads are stored byte-exactly as deterministic gzip streams encoded
as text under:

- `data/matches/m100_durable_frozen_forecasts/index/<sha256>.gz.b64`
- `data/matches/m100_durable_frozen_forecasts/manifest/<sha256>.gz.b64`
- `data/matches/m100_durable_frozen_forecasts/input/<sha256>.gz.b64`
- `data/matches/m100_durable_frozen_forecasts/prediction/<sha256>.gz.b64`
- `data/matches/m100_durable_frozen_forecasts/source_code/<sha256>.gz.b64`

Identical source-code ZIPs and any other identical bytes are deduplicated by
content hash. Later model runs cannot replace the earliest frozen forecast.
If the original registered run index or any required bundle file is missing
or conflicts with its registered SHA, the archival job fails closed.

## Validation

`scripts/m100_durable_frozen_forecast_archive.py` checks the full cohort
against the frozen-run registry, original index, manifest file hashes,
forecast target ID/competition/kickoff, source-code ZIP members and original
prediction/input bundle. The scheduled postmatch workflow must preserve all
registered earliest forecasts before it publishes the refreshed research
status. The M99 release gate independently decodes and validates archived
bytes without a network fetch.

## Initial cohort migration completed, 2026-10-25

The first main-branch migration archived **all 34 distinct earliest-frozen
forecast bundles across 3 original registered run indexes**. The persisted
inventory contains 34 manifests, 34 inputs, 34 predictions, and 3 unique
source-code ZIPs, plus 3 original run indexes: **108 content-addressed
files total**. The scheduled workflow's archive audit reported
`complete_for_all_first_frozen_forecasts: true`, zero missing forecasts,
and `production_ready: false`. The bot commit was `b1e756c`.

The follow-up regression now requires 34/34 coverage, the exact unique-file
counts, and successful hash/decompression checks against the committed
files. A green test suite alone is not considered proof of the migration;
the live inventory must remain complete.

## Scope and limits

This is an immutable byte-retention and reproducibility measure, not proof
that a declared model commit or capture time was externally authenticated.
The manifest's declared commit hash remains a claim unless independently
verified. The archive does not create a genuine untouched holdout, change
predicted probabilities, produce bookmaker opening odds, or open the M100
production gate.
