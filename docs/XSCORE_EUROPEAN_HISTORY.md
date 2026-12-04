# European historical xG observations

`scripts.extract_xgscore_history.extract(capture_directory)` reads an immutable
raw capture made by `scripts/capture_source_snapshot.py`. It checks the raw hash,
byte count, receipt order, exact public page URLs and a single match metadata
response in the page's `serverApp-state` hydration JSON.

Only `homeTeamMetadata` / `awayTeamMetadata` game tables explicitly labeled
`type=tournament`, `name=european-cup` are used. Values come from each historical
game's `xG.s/c`, with `side=h/a` determining home and away. `forecastScore`, table
aggregate `goals`, current standings stats and recent/similar tables are ignored.
Missing xG cannot fall back to goals: its game ID and pointer are recorded in
`rejected`, while other valid games can still be extracted. A capture with no
valid observed games fails. Invalid numeric values still reject the capture.
Dates must precede the page event; UUIDs,
team identities, score and xG ranges are checked. Identical duplicate games retain
all pointers; conflicting duplicates reject the capture.

The extractor returns candidate observations, not model-ready verified fixtures.
Each row retains provider IDs, exact UTC kickoff, source URL, raw hash, hydration
pointer and actual current receipt time. Competition identity, regulation period
and historical prematch availability remain unverified. Join against independently
checked fixtures by explicit team mapping, exact date and sides before comparing
scores; do not use the score to choose an identity or match a nearby date.

## Real acquisition check, 2026-10-23 Beijing

The captured public Freiburg–Aston Villa final page supplied 14 preceding European
games for each team: 28 distinct observations. All 28 matched the existing ESPN
regulation fixtures and reviewed UEFA official calendar on date, sides, kickoff
and scores. The local evidence report preserves 18 reviewed provider team mappings
and input hashes. This is a finalist-selected subset, not broad European coverage
or untouched validation. No additional model evaluation is claimed.

Source: https://xgscore.io/europa-league/freiburg-aston-villa/xg-statistics

The final page itself reports xG 0.33/2.21, while the separately captured
ScoutingStats final page reports 0.24/1.93. Neither value is extracted from the
historical tables as the final's observation. Different providers' xG models and
upstream independence have not been established; do not average them or call the
values crossvalidated. Verifying the match score does not verify an xG measure.

This module does not change the M100 prediction engine or recommendation gates.

## Public metadata API expansion

`extract_metadata(api_capture_directory, parent_page_capture_directory, match_id)`
expands a historical game already observed in the parent page. The parent HTML is
re-extracted from its hash-checked raw capture on every call. The caller supplies
only an observed match ID, never target team names, side orientation or kickoff.
Both API receipt URLs must exactly match `https://api.xgscore.io/metadata/game/ID`,
and the JSON `gameId` must agree. Parent team names and IDs are checked against
metadata standings. The parent receipt must precede or equal the API receipt;
all new historical rows must precede the bound target kickoff.

Output includes the parent URL, raw hash, source pointers, IDs and receipt time.
API JSON pointers start at the response root; HTML pointers include the hydration
key and response body. Both modes use the same observed-value parser, preserving
the exclusions of predictions and aggregates. API expansion does not authenticate
upstream independence, xG period scope or historical prematch availability.

Expansion of the observed parent game IDs replayed 16 raw captures into 285
observations and 154 distinct games, with no conflicting duplicates. Exact
identity/kickoff joins followed by score checks retained 101 regulation fixtures
covering 35 teams in the reviewed 2025/26 Europa League calendar. The other 53
were excluded (38 lacked a reviewed competition-team mapping, 15 fell outside
the reviewed regulation calendar, including four unresolved extra-time/penalty
fixtures). These tables mix European competitions and previous seasons; the
`european-cup` label alone never proves Europa League season identity.

One historical observation had an empty xG object and is explicitly rejected.
One additional requested endpoint returned HTTP 404 and remains an acquisition
failure. No request failure is counted as a valid sample. The larger selected
corpus remains research evidence; it does not establish forecast performance.

Validation: `python -m unittest tests.test_xgscore_history -v` covers orientation,
forecast exclusion, corruption, redirects, missing/invalid xG, identity and time
conflicts, and duplicate reconciliation.
