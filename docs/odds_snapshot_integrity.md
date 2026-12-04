# Distinct timestamps required for odds movement

Repeated rows at the same instant no longer establish a time series. For each
fixture and declared source pair, identical 1X2 prices at a shared UTC instant are counted once. Equivalent
timezone representations compare as the same instant. Different prices at a
shared instant exclude that source series rather than selecting prices by input
order. Other conflict-free sources and fixtures remain available for audit.

The report adds `duplicate_snapshots_ignored` (duplicates matching the first
snapshot at that instant) and `fixtures_with_conflicting_snapshots`. Its existing
schema version and output keys are retained; snapshot counts now mean distinct
instants in each reported series. Oversized numeric prices are rejected safely.

Validation: twelve new regression tests cover duplicate/conflict, numeric
overflow and source isolation. Six additional tests cover timestamp alias
consistency; all twenty-two movement-audit tests pass.
The core PR workflow now runs for movement-audit changes as well as push events.

Rows must declare nonempty strings for row-level `source` (provider) and
`odds_1x2.source` (bookmaker or aggregate quote family). Their trimmed, casefolded
values partition each fixture into independent series. Avg and B365 quotes do
not form one series. Missing identifiers are excluded and counted in
`timestamped_rows_missing_quote_source`; no unknown-source bucket is fabricated.
Reports include `quote_source` for each movement and separate source-series and
unique-fixture counts. One fixture may produce multiple source series, and the
same fixture may have both a conflicted source and a valid source.

This checks declared identifiers, not real-world bookmaker identity. Aliases,
syndicated feeds, snapshot provenance and pre-kickoff availability still require attestation.
No historical movement can be inferred when the archive lacks timestamps.
`production_ready` remains false. Existing archived reports are not regenerated
by this source change.

## Timestamp aliases

`snapshot_timestamp`, `odds_timestamp`, `captured_at`, and `timestamp` are
treated as aliases for the same observation instant. All populated aliases
must parse as timezone-aware timestamps and normalize to the same UTC instant.
Blank strings and nulls are absent. A malformed populated alias cannot be
overridden by a valid alternative; conflicting valid instants also reject the
row. Counters distinguish missing, invalid, and conflicting timestamp rows,
after fixture identity validation. Invalid aliases take precedence when a row
has both invalid and conflicting fields, so each rejected row is counted once.

Providers whose fields mean different events (such as observation and retrieval)
must map them explicitly before import; this audit does not guess semantics.
The existing two-value `snapshot_time` helper remains available with strict
selection semantics. Timestamp syntax and consistency still do not establish
authenticity or pre-kickoff availability.
