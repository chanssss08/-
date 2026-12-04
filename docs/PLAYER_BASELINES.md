# Observed player season baselines

`scripts.extract_player_baseline.extract(understat_capture, roster_capture,
league_code=..., season=..., team_id=..., player_id=..., analysis_at_utc=...)`
joins a captured Understat league player aggregate to one ESPN roster player.
Supported league codes map explicitly to the five domestic league IDs. Both
captures must be available by the supplied cutoff, which cannot be in the future.
The existing measured-history extractor verifies the Understat URL, season, raw
integrity and match records; the roster URL, team and season are checked too.

The provider player IDs, full names and exact single-team labels are retained.
Duplicate IDs, ambiguous matches, combined transferred-player team aggregates,
missing measurements and conflicting available appearance/goal/shot totals fail.
No fuzzy name matching or zero-valued fallback is used. Completed team match dates
must strictly precede the analysis calendar date. Future or same-day aggregate
content is not accepted as earlier prematch information.

Returned fields include observed games, minutes, goals, shots, xG, non-penalty xG
and xA. Derived values are xG/npxG/xA per 90 minutes, the player's minutes divided
by `90 * team_completed_matches`, and player xG divided by the team's measured xG
sum. The minute fraction is individual playing-time exposure, not a fraction of
the eleven-player squad's total minutes. Zero denominators produce null rates.
The latest team match date and both raw source hashes, pointers and receipt times
are retained. Roster status and injury arrays do not determine availability.

These are season-to-capture descriptive features. They are not fitted player
effects and do not estimate the performance of a replacement, defensive value,
or how a particular absence changes a match probability. A season aggregate
captured after a historical match cannot be used to reconstruct that match's
prematch feature. Upstream independence and historical availability authentication
remain false; the prediction engine does not apply these values automatically.

## Real coverage check

The captured 2026 EPL player table and a 2026 Arsenal roster supplied 17 exact
player/team matches from 29 roster entries. Twelve remain excluded for identity
or coverage gaps. Their absence from the measured table is not interpreted as
zero contribution or confirmed injury. The local output records every exclusion.

For the source-bound Saka example, the two sources agree on seven appearances,
three goals and 17 shots. Understat reports 602 minutes and xG 4.594319, yielding
0.686858 xG per 90 and 95.56% of possible individual league minutes. Those figures
do not quantify an injury's effect. The availability annotation stays unknown
for the selected future fixture, and no probability adjustment follows.

Tests cover known derived rates, source preservation, after-cutoff acquisitions,
raw corruption, same-day records, ambiguous/transferred identities, conflicting
aggregates and inconsistent minutes.
