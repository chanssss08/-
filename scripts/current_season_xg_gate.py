"""Fail-closed audit for an actually fetched current Understat season.

Historical imports and source digests are RESEARCH ONLY. They do not attest
that a published xG value was available before any prior fixture's kickoff.
"""
from __future__ import annotations

from collections import Counter
from datetime import date
import math
import re

from market_validation.common import _instant


def audit_current_season(rows, sources, *, season, leagues, previous_archive_rows=0):
    """Require nonempty, source-linked completed xG in every configured league.

    Raises no exceptions on untrusted inputs. An ineligible result must NEVER
    replace an existing archive. Fixture time, publisher clock, and raw response
    bytes still need an independent archival verifier.
    """
    report = {
        "status": "BLOCKED_CURRENT_SEASON_XG", "eligible": False, "issues": [],
        "season_start_year": season, "production_ready": False,
        "historical_prematch_availability_verified": False,
        "provider_identity_authenticated": False,
        "source_body_bytes_retained_in_archive": False,
        "required_leagues": leagues,
        "records_by_league": {},
    }
    problems = report["issues"]
    if (type(season) is not int or not 2000 <= season <= 2100
            or not isinstance(leagues, dict) or not leagues
            or not all(isinstance(k, str) and k and isinstance(v, str) and v for k, v in leagues.items())
            or not isinstance(rows, list) or not isinstance(sources, list)
            or type(previous_archive_rows) is not int or previous_archive_rows < 0):
        problems.append("invalid_inputs")
        return report
    wanted = set(leagues.values())
    counts = Counter()
    ids = set()
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            problems.append("invalid_xg_row:" + str(i))
            continue
        if row.get("season_start_year") != season:
            continue
        league = row.get("league")
        if league not in wanted:
            problems.append("unexpected_current_season_league")
            continue
        source_id = row.get("source_match_id")
        key = (league, source_id)
        if not isinstance(source_id, str) or not source_id or key in ids:
            problems.append("missing_or_duplicate_source_match_id")
            continue
        ids.add(key)
        try:
            day = date.fromisoformat(row["date"])
        except (KeyError, TypeError, ValueError):
            problems.append("invalid_match_date")
            continue
        captured = _instant(row.get("fetched_at_utc"))
        if (day.year not in (season, season + 1) or captured is None
                or day > captured.date()):
            problems.append("future_or_unverifiable_completed_match")
            continue
        if (not all(isinstance(row.get(k), str) and row[k].strip()
                    for k in ("home_team", "away_team", "source_url"))
                or row["home_team"].casefold() == row["away_team"].casefold()
                or any(type(row.get(k)) not in (int, float)
                       or not math.isfinite(row[k]) or not 0 <= row[k] <= 20
                       for k in ("home_xg", "away_xg"))):
            problems.append("invalid_measured_xg_or_identity")
            continue
        counts[league] += 1
    report["records_by_league"] = {k: counts[k] for k in sorted(wanted)}
    selected = {}
    for src in sources:
        if not isinstance(src, dict) or src.get("season_start_year") != season:
            continue
        league = src.get("league")
        if league not in wanted or league in selected:
            problems.append("duplicate_or_unexpected_current_season_source")
            continue
        selected[league] = src
    for code, league in leagues.items():
        src = selected.get(league)
        expected_url = "https://understat.com/getLeagueData/" + code + "/" + str(season)
        if not src or src.get("status") != "imported":
            problems.append("missing_current_season_source:" + league)
            continue
        digest = src.get("sha256")
        if (src.get("league_code") != code or src.get("url") != expected_url
                or not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest)
                or type(src.get("source_bytes")) is not int or src["source_bytes"] <= 0
                or type(src.get("records_imported")) is not int
                or src["records_imported"] != counts[league] or counts[league] <= 0):
            problems.append("unmatched_or_empty_source:" + league)
    report["previous_archive_rows"] = previous_archive_rows
    report["new_total_rows"] = len(rows)
    if len(rows) < previous_archive_rows:
        problems.append("archive_row_count_regressed")
    if not problems:
        report.update(status="CURRENT_SEASON_ROWS_DECLARED_NOT_AUTHENTICATED", eligible=True)
    return report
