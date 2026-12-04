# Optional player availability reports

The M100 envelope optionally accepts `player_availability`, a list of declared reports. No lineup is required. Omitting this key preserves the existing output shape. Providing it adds `player_availability_audit`; the historical forecast and market comparison are not adjusted.

Each report requires match ID, side (`home`/`away`), exact target team name, namespaced player ID, player name, availability, observed/retrieved UTC timestamps, source URL, body SHA-256, source excerpt and excerpt SHA-256. Availability is one of `out`, `doubtful`, `available`, `training_absent`, `unknown`. These are different observations: training absence is not match unavailability, and missing information is not health.

The audit checks fixture/team consistency, declared timestamp order before analysis and kickoff, freshness (default 48 hours), excerpt hash, duplicate reports and contradictory out/available or cross-team player reports. If roster identity evidence is included, its player/team IDs, URL, raw hash and acquisition time must also agree and precede analysis. Conflicts are retained for review rather than resolved by list order. Empty lists remain missing; complete roster coverage is never inferred. Model absence count is unknown, not zero.

The audit alone checks declarations: body hash formatting does not prove the excerpt occurs in that body, and a namespaced ID does not prove roster membership. The raw-evidence binding function below adds those concrete source links, while preserving the distinction between source content and independently authenticated facts. Complete coverage, historical player-impact estimation and ablation remain required work. Injury semantics and player effects must not be fabricated from a headline or a list of missing names.

## Raw article and roster binding

`scripts.bind_player_availability.bind_report` accepts an article capture, an ESPN
roster capture, an explicit target/side/player ID, a reviewed state annotation,
an exact excerpt, league, season and analysis cutoff. Both raw bodies are checked
against receipt hashes and sizes. The roster URL, team ID/name, season and unique
player ID must agree; the roster's `Active` status and empty `injuries` arrays are
never interpreted as health or match availability.

The excerpt must occur verbatim after whitespace normalization in a deterministic
HTML text projection and contain the full roster player name with word boundaries.
Scripts, styles, templates and noscript content are excluded. Projection offsets
and hash are retained; this is not a browser-rendered visibility check. A single
URL-matched Article/NewsArticle JSON-LD record supplies declared publication and
modification times, checked against the article receipt. Both article and roster
acquisition must precede the analysis cutoff and kickoff. Unknown or ambiguous
metadata, player identity and missing excerpts fail rather than fuzzy-matching.

The result records article and roster hashes, roster JSON pointer, publication
metadata and the latest evidence availability time. `raw_excerpt_binding_verified`
and `roster_snapshot_binding_verified` mean the captured bytes matched those
claims. They do not authenticate upstream independence, publication timestamps,
article semantics, fixture applicability or complete squad coverage. The state
is explicitly a reviewed annotation; semantic authentication stays false.

## Real integration check

A 2026-10-22 Standard injury article and a separately captured Arsenal ESPN roster
were linked for Bukayo Saka (`espn:280555`) before the October 24 Everton fixture.
The short excerpt reports an injury concern following the Bayern match, without
confirming Everton availability; the annotation is `unknown`. The actual M100
entry accepted the evidence audit and produced the identical research forecast
before and after adding the record. The original frozen input/archive was not
rewritten. This is one source-binding example, not an injury-impact estimate.

Source: https://www.standard.co.uk/sport/football/arsenal-fc-injury-update-saka-hincapie-tzolis-latest-news-return-dates-b1301849.html
