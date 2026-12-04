# Guarded cross-competition prematch research

Run `python crosscompetition_prematch.py --input envelope.json --output new-report.json` from the repository root. The envelope requires target, history, optional boolean league_strength, use_domestic_xg and use_european_xg. Target requires match_id, competition_id, home_team_id, away_team_id and timezone-aware kickoff_utc. The input must omit analysis_at_utc: the CLI supplies actual local execution time, requires finishing before kickoff, verifies source files stayed unchanged during calculation, and writes a new file exclusively. Input and relevant source hashes are recorded. This is a research report, not an immutable prediction archive or externally timestamped commitment.

The Python `analyze` function accepts an explicit historical cutoff for diagnostic replay, but rejects future cutoffs. It checks source URL/body-hash declarations, duplicate/target match IDs, and availability timestamps. History from the analysis UTC date or later is excluded conservatively. Both result acquisition and measured-xG acquisition must precede the cutoff. Late xG is excluded without falling back to goals. Target outcomes and target-match xG are forbidden. Source timestamps and identities remain declarations, not independent attestations.

All output directions remain NO_CALL and production_ready is false. Optional domestic and European xG are checked independently: result availability never substitutes for measured-source availability. Both measurement modes require their own source URL and timely receipt; late observations are excluded without goals fallback. The candidate has partial coverage, limited inspected evaluation and no untouched validation or calibrated recommendation rule.

`history_recency` reports the latest eligible match date overall, the latest
eligible match date for each target team and its age in whole calendar days at
the UTC analysis date. Receipt freshness does not reset the age of a match.
These are coverage facts, not a calibrated maximum-age acceptance rule.

Actual local demonstration: a future Real Sociedad–Lyon fixture was acquired from the November 5 ESPN scoreboard. At the real execution cutoff, 565 historical records passed declared availability checks and produced a research calculation. Reusing those October-acquired records at a January diagnostic cutoff excluded all 565 and blocked history. Raw source times were retained. The normal M100 entry and existing frozen archives are unchanged.

Direct function callers must provide the same field structure as the CLI and inspect status; a valid source-shaped declaration alone does not authenticate the raw content. Existing M100 archive tools continue to require their exact preserved runtime. This entry does not bypass those archive checks.

The dual-xG actual-time replay used 381 domestic and 101 European observations,
all acquired before execution. It returned RESEARCH_ANALYZED/NO_CALL and separate
measurement counts. On 2026-10-22 UTC the Real Sociedad and Lyon histories ended
May 9 and May 17 (166 and 158 days old). This demonstrates the guarded calculation
path, not a sufficiently current match recommendation. New-season data and
prospective validation remain necessary.
