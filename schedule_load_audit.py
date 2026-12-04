"""Multi-competition rest/congestion audit for M100, without feature inflation.

Every observed completed fixture is bound to retained raw JSON bytes. Input is
explicitly restricted to the target teams' preceding matches in ALL competitions.
The roster of fixtures and remote observation clocks are not independently
authenticated; therefore observed counts are LOWER bounds and estimated rest
from the last OBSERVED match is an UPPER bound. No fatigue weight is applied.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
from collections import defaultdict
from datetime import timedelta

from market_validation.common import _instant, _http_url

FIELDS = ("match_id", "competition", "kickoff_utc", "ended_at_utc",
          "home_team", "away_team", "completed", "provider_id",
          "upstream_group", "source_url", "observed_at_utc",
          "retrieved_at_utc")
MAX_FIXTURES = 160
MAX_SOURCE_BYTES = 250_000


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _unique_json(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("duplicate_json_key")
        result[name] = value
    return result


def _nonfinite(_):
    raise ValueError("nonfinite_json_value")


def _source_bytes(archive, capture_id):
    value = archive.get(capture_id)
    if not isinstance(value, str) or len(value) > (4 * MAX_SOURCE_BYTES // 3 + 8):
        raise ValueError("missing_or_oversized_source_b64")
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("invalid_source_b64") from exc
    if not raw or len(raw) > MAX_SOURCE_BYTES:
        raise ValueError("source_bytes_size_invalid")
    if base64.b64encode(raw).decode("ascii") != value:
        raise ValueError("noncanonical_source_b64")
    return raw


def _verify_row(row, archive, team_names, *, cutoff, target_kickoff, start):
    if not isinstance(row, dict):
        raise ValueError("invalid_fixture_row")
    capture_id = row.get("capture_id")
    mid = row.get("match_id")
    if not _text(capture_id) or not _text(mid):
        raise ValueError("missing_capture_or_fixture_id")
    raw = _source_bytes(archive, capture_id)
    sha = hashlib.sha256(raw).hexdigest()
    if row.get("source_body_sha256") != sha:
        raise ValueError("source_sha256_mismatch")
    try:
        original = json.loads(raw.decode("utf-8"),
            object_pairs_hook=_unique_json, parse_constant=_nonfinite)
    except (UnicodeDecodeError, ValueError, TypeError, RecursionError) as exc:
        raise ValueError("invalid_source_json") from exc
    if not isinstance(original, dict):
        raise ValueError("raw_fixture_not_object")
    if any(type(original.get(field)) is not type(row.get(field)) or
           original.get(field) != row.get(field) for field in FIELDS):
        raise ValueError("source_fixture_fields_do_not_match_raw_bytes")
    if (not all(_text(row.get(k)) for k in ("competition", "home_team",
           "away_team", "provider_id", "upstream_group", "source_url"))
        or not _http_url(row["source_url"])
        or not row["source_url"].startswith("https://")
        or row["home_team"].casefold() == row["away_team"].casefold()
        or row.get("completed") is not True):
        raise ValueError("invalid_source_identity_or_completion")
    home, away = row["home_team"], row["away_team"]
    if home not in team_names and away not in team_names:
        raise ValueError("unrelated_fixture_in_schedule")
    kickoff, ended, observed, retrieved = (
        _instant(row.get("kickoff_utc")), _instant(row.get("ended_at_utc")),
        _instant(row.get("observed_at_utc")), _instant(row.get("retrieved_at_utc")))
    if not all((kickoff, ended, observed, retrieved)) or not (
            start <= kickoff < ended <= observed <= retrieved <= cutoff < target_kickoff):
        raise ValueError("invalid_or_post_cutoff_fixture_timeline")
    # All times are parsed and bound to bytes but not independently attested.
    return {
        "match_id": mid, "capture_id": capture_id,
        "competition": row["competition"], "home_team": home, "away_team": away,
        "kickoff": kickoff, "ended": ended, "observed": observed,
        "source_body_sha256": sha,
    }


def audit_schedule_load(target, fixtures, *, raw_bodies, analysis_at_utc,
                        max_history_days=30):
    """Audit cross-competition observed rest and fixture density for BOTH teams.

    Returns BLOCKED on any unbound/conflicting input, INSUFFICIENT_DATA if either
    side has no observed fixture. Success does not attest completeness, game
    strength, travel distance, kick-off source clocks, or all competitive games.
    """
    result = {
        "status": "BLOCKED", "eligible": False, "production_ready": False,
        "feature_weight_applied": 0.0, "lineup_analysis_applied": False,
        "source_identity_authenticated": False,
        "fixture_completeness_authenticated": False,
        "historical_observation_clock_authenticated": False,
        "rest_and_fixture_counts_are_observed_only": True,
        "issues": [], "teams": {},
    }
    row = target if isinstance(target, dict) else {}
    home, away = row.get("home_team"), row.get("away_team")
    cutoff, kickoff = _instant(analysis_at_utc), _instant(row.get("kickoff_utc"))
    if (not _text(row.get("match_id")) or not _text(home) or not _text(away)
            or home.casefold() == away.casefold()
            or cutoff is None or kickoff is None or cutoff >= kickoff
            or not isinstance(fixtures, list) or len(fixtures) > MAX_FIXTURES
            or not isinstance(raw_bodies, dict)
            or type(max_history_days) is not int
            or not 7 <= max_history_days <= 90):
        result["issues"].append("invalid_schedule_input_or_target")
        return result
    start = kickoff - timedelta(days=max_history_days)
    observed = []
    seen_mid, seen_capture, seen_fixture = set(), set(), set()
    for i, item in enumerate(fixtures):
        try:
            verified = _verify_row(
                item, raw_bodies, {home, away}, cutoff=cutoff,
                target_kickoff=kickoff, start=start)
            mid, cid = verified["match_id"], verified["capture_id"]
            fingerprint = (verified["kickoff"], verified["home_team"], verified["away_team"])
            if mid in seen_mid or cid in seen_capture or fingerprint in seen_fixture:
                raise ValueError("duplicate_match_capture_or_fixture")
            seen_mid.add(mid); seen_capture.add(cid); seen_fixture.add(fingerprint)
            observed.append(verified)
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            result["issues"].append({"index": i, "reason": str(exc)})
    if set(raw_bodies) != seen_capture:
        result["issues"].append("unused_or_missing_archive_source_bytes")
    if result["issues"]:
        return result
    by_team = defaultdict(list)
    for item in observed:
        if item["home_team"] == home or item["away_team"] == home:
            by_team[home].append(item)
        if item["home_team"] == away or item["away_team"] == away:
            by_team[away].append(item)
    if not by_team[home] or not by_team[away]:
        result["status"] = "INSUFFICIENT_DATA"
        result["issues"] = ["at_least_one_prior_observed_match_per_target_team_required"]
        return result

    for team in (home, away):
        history = sorted(by_team[team], key=lambda r: r["ended"], reverse=True)
        last = history[0]
        hours_since_last = (kickoff-last["ended"]).total_seconds()/3600
        consecutive_away = 0
        for item in history:
            if item["away_team"] != team:
                break
            consecutive_away += 1
        counts = {
            f"{days}d": sum(0 < (kickoff-item["kickoff"]).total_seconds() <= days*86400
                            for item in history)
            for days in (7, 14, 30)
        }
        result["teams"][team] = {
            "last_observed_match_id": last["match_id"],
            "last_observed_match_competition": last["competition"],
            "last_observed_end_utc": last["ended"].isoformat(),
            "hours_since_last_observed_final_whistle_upper_bound": round(hours_since_last, 3),
            "observed_fixtures_lower_bound": counts,
            "observed_consecutive_away_lower_bound": consecutive_away,
            "observed_competitions": sorted({x["competition"] for x in history}),
            "source_capture_count": len(history),
            "data_window_completeness": "NOT_AUTHENTICATED",
            "rest_or_fatigue_probability_adjustment_applied": False,
        }
    result.update(
        status="OBSERVED_MULTICOMP_REST_DIAGNOSTIC_NOT_AUTHENTICATED",
        eligible=True,
        source_capture_count=len(observed),
        warning="Fixture counts are lower bounds and time since most recent observed end is an upper bound. Missing cup/international games, false clocks or unverifiable providers can bias fatigue. No M100 probability or market weights changed."
    )
    return result
