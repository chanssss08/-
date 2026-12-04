# European result coverage and official calendar reconciliation

`scripts.extract_espn_history.extract(capture_directory, league)` reads a saved ESPN scoreboard capture for one explicit UTC day. URL/date, byte length and hash, timestamps, source event/competition IDs, team IDs, sides and regulation full-time status are checked. Rejected records retain indexes and reasons. Only regulation scores enter `rows`; xG, historical prematch availability and whole-season coverage are not inferred.

`scripts.reconcile_uefa_calendar.parse_calendar(body, season)` parses match links and explicit dates from the English UEFA Europa League results article. Both weekday and knockout-leg headings are supported. Only HTTPS www.uefa.com Europa League match links are accepted. Source excerpts are retained and hashed. `reconcile(events, official, aliases)` uses reviewed explicit name aliases, date and home/away order; score is checked after identity joining. Ambiguities remain unresolved, duplicate IDs/reused fixtures fail, and AET/penalty notes do not authenticate regulation scores.

The caller must validate and retain the official article capture and its raw body hash. Alias mappings alone do not authenticate official club IDs or domestic league membership. Output flags deliberately retain this distinction.

## Actual 2025/26 research coverage

The current workspace contains 20 queried days, 189 unique events and 36 source team IDs. Each event was joined to the official article by date and reviewed team names; all 189 reported final scores agree. Of these, 184 regulation scores are cross-checked and five AET/penalty regulation outcomes remain unresolved. No unlabelled linescore array is silently interpreted as 90-minute evidence.

The two initially missing fixtures were Braga–Ferencvaros on March 18 and Braga–Real Betis on April 8. Day-level counts alone had not detected their identity; the corrected explicit calendar and fixture joins supply stronger evidence. Full raw captures and audit files are retained locally, not bundled in this code change.

These are retrospective result records, with current acquisition times. They do not constitute historical prematch features, independent xG, fitted cross-league strength, untouched validation, or evidence of profitable recommendations. The M100 forecast remains unchanged.
