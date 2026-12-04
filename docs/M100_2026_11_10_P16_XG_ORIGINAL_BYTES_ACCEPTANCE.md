# M100 P1.6 — verify local original xG bodies against all extracted rows

## Why this stage matters

The archived 2026-10-24 Understat metadata **declares** 45 sources
(five leagues, 2018–2026), 14,635 imported fixtures and 350 current
2026–27 rows. Manual reconciliation of the three GitHub metadata JSONs
finds zero internal source-count disagreements. **That is not yet a
verification of the gzip source bytes, all extracted JSONL rows, current
publisher identity, original publication time, or future prediction quality.**

## Code written

New `scripts/m100_xg_source_integrity_gate.py`:

- Requires the fixed five-league × nine-season source grid, exactly 45
  source entries and a complete 45-body archive, with no duplicate source keys.
- Binds **all** imported JSONL records (not a selected match sample) to
  declared aggregate counts by league, season and individual source body;
  rejects duplicate match IDs, malformed JSON, duplicate JSON object keys,
  out-of-scope records, missing rows and file-size abuse.
- Verifies the latest-season count against the separately retained
  `current_season_xg_audit.json`; rejects stale or contradictory summaries.
- Calls the existing `scripts.understat_source_archive.verify_source_archive`
  with `require_all=True`. That independently re-parses each *local*
  source body, checks compressed/uncompressed hashes and extracted fixture
  identity, goals and both xG measurements. Also compares the source/archive
  metadata and refuses false declarations of upstream authentication.
- Writes an immutable JSON report. Failure gives a clear blocked status
  and nonzero exit, never silent missing-xG substitution.
- Adds seven synthetic regression tests and registers them plus related
  source compilation in the focused Windows acceptance suite.

## Metadata inspection actually performed

| Declared field | Observed from GitHub metadata |
| --- | ---: |
| Source entries, unique league-season keys | 45 / 45 |
| Archived-source manifest entries | 45 |
| Declared imported rows | 14,635 |
| Sum of all source row counts | 14,635 |
| Sum of league row counts | 14,635 |
| 2026 season rows | 350 |
| Current-season independent count sum | 350 |
| Source archive versus import metadata mismatches | 0 |

These are **metadata consistency checks**, not the full local source-body
verification. No previously stored audit report has been silently upgraded
to a newer `PASS`.

## Windows direct commands (no GitHub Actions)

From a complete up-to-date repository checkout, use fresh report names:

```bat
python -m unittest discover -s tests -p "test_m100_xg_source_integrity_gate.py" -v
python scripts/m100_xg_source_integrity_gate.py --data-root data/matches --report data/matches/m100_p16_xg_byte_audit_20261110.json
python scripts/m100_schedule_offline_acceptance.py --report data/matches/m100_p16_focused_regression_20261110.json
```

The exit code of the xG gate is 0 **only** for
`LOCAL_XG_BYTES_AND_EXTRACTED_ROWS_MATCH_RESEARCH_ONLY`, and 1/2
for archive failure or report-path collision. The command must actually
execute before counting this historical data as byte-verified.

## Validation disclosure and release limits

A standalone locally copied implementation was compiled and its
seven synthetic regression methods passed (7/7); the harness used a
fixture-compatible **stub** for the private repository's underlying
source-archive helper. **The full private repo integration tests and full
45-body / 14,635-row replay were not executed here**, and this result
cannot certify them.

Authenticity of the external publisher, whether the recorded xG was
historically available before each fixture, injuries, bookmaker opening
and live prices, market calibration and an untouched future holdout
remain unresolved. Full model weights, NO_CALL, source gate policy,
lineup exclusion and `production_ready=False` are unchanged.
