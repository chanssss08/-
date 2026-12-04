# M100 Historical Market Prematch Evidence Coverage

## Verified engineering status

The historical bookmaker archive contains **14,284** rows from **40**
declared league/season CSV source files in five leagues over eight seasons.
Existing archival coverage includes 14,284 complete 1X2 triples and 12,452
valid AH rows. The archive's recorded quote capture timestamps are missing in
**all 14,284 rows**, as are exact kickoff timestamps. These numbers reflect the
committed structural audit and are **not proof that the prices were available
before the match**.

The new source-level audit is generated in CI by:

1. `python scripts/audit_historical_odds.py`
2. `python scripts/m100_historical_market_gap_report.py`

The report is saved to
`data/matches/m100_historical_odds_evidence_gaps.json` and retained as an
artifact in the M99 release gate workflow. It covers each *season × league*
source, linking the declared CSV URL to timestamp omissions, invalid time
aliases, and unauthenticated claims. Totals must reconcile with the manifest and
the row-level timestamp audit; corruption is an **invalid audit**, not an
implicit success.

## Interpretation and authorization

A CSV SHA-256 digest proves local file byte identity only. A CSV publication
date, match calendar date, odds column name, current download time, and two
internally consistent self-declared timestamps do **not** independently
authenticate the bookmaker, original publication time, or official
opening/closing price.

The historical odds row audit retains its legacy
`VERIFIED_PRE_KICKOFF` timestamp-order label for compatibility with existing
M99 tests, but separately reports
`historical_source_timestamp_authenticated: false` and
`externally_authenticated_prematch_rows: 0`. The stronger M100 market
provenance gate stays blocked until verified source evidence is provided
through a separately audited collector. No missing historical timestamp will
be invented or backdated.

For future evidence acquisition, preserve fixture identity, independently
sourced kickoff time, provider-specific quote identifier, actual quote
observed/retrieved/archive times, original response bytes/hash, market
(1X2/AH/totals), period, bookmaker, line role and exact decimal prices.
Cross-check distinct providers without assuming different domains are
independent publishers. The current source gap queue is a prioritization
report, not proof of data recovery or an authorization to forecast or claim
CLV/ROI.

**M100 remains research only.** This release improves rejection and provenance
visibility, not empirical predictive accuracy or calibration.
