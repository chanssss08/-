# ESPN captured-scoreboard adapter

First capture a public ESPN soccer scoreboard response with the raw acquisition
tool. Then extract fields from those exact bytes:

```text
python scripts/extract_espn_snapshot.py --capture-dir captures/espn-capture --league eng.1 --output extracted.json
```

The output must not exist. The adapter verifies body size/SHA-256 against the
receipt, ESPN endpoint path, league slug, receipt time ordering, explicit
scheduled status, consistent event/competition kickoff and unique home/away
team sides. Captures at or after kickoff and live/post-match events are excluded.
Rejections are reported explicitly; an empty result does not mean no fixtures
exist in the competition.

Fixture names, team IDs and kickoff retain JSON pointers and raw-value hashes.
Quotes are extracted independently within each provider and market. American
odds are explicitly converted to decimal. Totals require matching over/under
lines, and spread sides must be opposite. Invalid market groups are omitted
with reasons. Competitor score placeholders, current results, records, form and
player-leader statistics are never included in the fixture output.

The source field named `close` is only a feed label, not evidence of a final
closing price. Publisher observation time and market period remain null.
Acquisition time is not substituted for either. This adapter does not generate
the strict public-engine envelope, infer xG/injuries or claim model eligibility.

Provider labels and ESPN-hosted URLs do not independently authenticate the
publisher or establish upstream independence. Raw receipts are local evidence,
not signatures. Compare fixture identities against official schedules and
prices against separate bookmakers before use. Schema changes require an
adapter revision and new fixture tests rather than permissive guessing.

The first real local capture (2026-10-20) yielded four candidate fixtures for
2026-10-24 and twelve complete single-provider market groups. These demonstrate
working acquisition/extraction only; no verified pre-match coverage or model
performance claim follows from that count.
