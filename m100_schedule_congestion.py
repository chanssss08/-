"""Cross-competition completed-fixture congestion: evidence-bound diagnostics only.

Uses stable team identifiers across tournaments; does not infer travel time,
injuries, starting lineups, validated fatigue effects, or betting edges.
"""
from __future__ import annotations

import hashlib
import json
import re
from market_validation.common import _instant, _http_url


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _blocked(issues, count=0):
    return {"status": "REJECT", "issues": issues, "records_checked": count,
            "source_authentication_verified": False,
            "complete_schedule_coverage_verified": False,
            "rest_or_congestion_weight_applied": False,
            "probability_adjustment_applied": False, "production_ready": False}


def audit_schedule_congestion(target, schedule_history, *, analysis_at_utc):
    """Only completed, pre-cutoff, source-bound fixtures can affect diagnostics.

    Rows require match_id, home_team_id, away_team_id, competition_id,
    kickoff_utc, finished_at_utc, available_at_utc, completed=true,
    source_url and source_body_sha256. IDs must be canonical across competitions.
    """
    if not isinstance(target, dict):
        return _blocked(["invalid_target"])
    if not all(_text(target.get(k)) for k in ("match_id", "home_team_id", "away_team_id")):
        return _blocked(["target_requires_stable_team_ids"])
    if target["home_team_id"] == target["away_team_id"]:
        return _blocked(["same_home_away_team_id"])
    cutoff, kickoff = _instant(analysis_at_utc), _instant(target.get("kickoff_utc"))
    if cutoff is None or kickoff is None or cutoff >= kickoff:
        return _blocked(["invalid_analysis_cutoff_or_target_kickoff"])
    if not isinstance(schedule_history, list) or len(schedule_history) > 10000:
        return _blocked(["schedule_history_must_be_bounded_list"])
    seen, rows, issues = set(), [], []
    for n, item in enumerate(schedule_history):
        if not isinstance(item, dict):
            issues.append(f"row_{n}_not_object")
            continue
        if not all(_text(item.get(k)) for k in (
                "match_id", "home_team_id", "away_team_id", "competition_id")):
            issues.append(f"row_{n}_missing_canonical_identity")
            continue
        mid = item["match_id"]
        if mid in seen:
            issues.append(f"row_{n}_duplicate_match_id")
            continue
        seen.add(mid)
        if mid == target["match_id"] or item["home_team_id"] == item["away_team_id"]:
            issues.append(f"row_{n}_target_or_invalid_fixture_identity")
            continue
        started = _instant(item.get("kickoff_utc"))
        # A full-time scoreboard snapshot is an upper bound on completion,
        # not proof of the actual final whistle. Keep the two clocks separate.
        exact = item.get("finished_at_utc")
        observed = item.get("completed_observed_at_utc")
        finished = _instant(exact) if exact is not None else None
        observed_by = _instant(observed) if observed is not None else None
        available = _instant(item.get("available_at_utc"))
        finish_upper = finished if finished is not None else observed_by
        if (item.get("completed") is not True or started is None or available is None
                or finish_upper is None
                or (exact is not None and finished is None)
                or (observed is not None and observed_by is None)
                or not started < finish_upper <= available <= cutoff
                or (observed_by is not None and observed_by > available)
                or (observed_by is not None and finished is not None and observed_by < finished)
                or started >= kickoff):
            issues.append(f"row_{n}_nonprematch_or_invalid_time_evidence")
            continue
        if (not _http_url(item.get("source_url"))
                or not isinstance(item.get("source_body_sha256"), str)
                or not re.fullmatch(r"[a-f0-9]{64}", item["source_body_sha256"])):
            issues.append(f"row_{n}_missing_source_binding")
            continue
        rows.append((started, finished, finish_upper, item))
    if issues:
        return _blocked(issues, len(schedule_history))
    rows.sort(key=lambda r: (r[0], r[3]["match_id"]))
    # A team cannot start two different recorded matches simultaneously, or
    # begin another before the preceding DECLARED exact finish. A scoreboard
    # receipt is merely an upper bound and must not be treated as full-time.
    prior_by_team = {}
    for started, finished, _, item in rows:
        for team_id in (item["home_team_id"], item["away_team_id"]):
            prior = prior_by_team.get(team_id)
            if prior is not None:
                prior_start, prior_exact_finish = prior
                if (started <= prior_start or
                        (prior_exact_finish is not None and started < prior_exact_finish)):
                    return _blocked(
                        [f"overlapping_or_simultaneous_team_fixtures:{team_id}"],
                        len(schedule_history))
            prior_by_team[team_id] = (started, finished)
    teams = {}
    for side in ("home", "away"):
        team_id = target[f"{side}_team_id"]
        played = [record for record in rows if team_id in (
            record[3]["home_team_id"], record[3]["away_team_id"])]
        # Latest is by match kickoff, not by date of retrospective capture.
        latest = played[-1] if played else None
        # Keep exact seconds for the strict 72h predicate; rounding to 0.01h
        # is display-only and can turn 71h59m59s into a false 72.00h.
        rest_seconds = ((kickoff-latest[1]).total_seconds()
                        if latest and latest[1] is not None else None)
        rest_hours = (round(rest_seconds / 3600, 2)
                      if rest_seconds is not None else None)
        rest_lower_bound = (round((kickoff-latest[2]).total_seconds()/3600, 2)
                            if latest else None)
        away_streak = 0
        for _, _, _, item in reversed(played):
            if item["away_team_id"] == team_id:
                away_streak += 1
            else:
                break
        teams[side] = {
            "team_id": team_id,
            "observed_completed_matches": len(played),
            **{f"matches_within_{days}_days": sum(
                0 < (kickoff-start).total_seconds() <= days*86400
                for start, _, _, _ in played) for days in (7, 14, 21)},
            "rest_hours_since_last_known_full_time": rest_hours,
            "rest_seconds_since_last_known_full_time": rest_seconds,
            "rest_hours_lower_bound_since_last_known_completion": rest_lower_bound,
            "latest_finish_evidence_semantics": (
                "DECLARED_EXACT_FINISH" if latest and latest[1] is not None
                else "FULL_TIME_OBSERVED_BY_RECEIPT_ONLY" if latest
                else "NO_PRIOR_MATCH_OBSERVED"),
            "consecutive_away_matches_in_supplied_history": away_streak,
            # A short *lower* bound does not prove rest was under 72 hours.
            "short_rest_under_72h_observed": (
                rest_seconds is not None and rest_seconds < 72 * 3600),
            "short_rest_under_72h_evaluable": rest_seconds is not None,
            "last_known_match_id": latest[3]["match_id"] if latest else None,
            "evidence_coverage_cannot_be_inferred_from_zero_matches": True}
    snapshot = {
        "target_match_id": target["match_id"], "analysis_at_utc": cutoff.isoformat(),
        "rows": [{key: item[key] for key in (
            "match_id", "home_team_id", "away_team_id", "competition_id",
            "kickoff_utc", "available_at_utc",
            "source_url", "source_body_sha256")}
                 | {key: item[key] for key in ("finished_at_utc", "completed_observed_at_utc")
                    if key in item}
                 for _, _, _, item in rows]}
    digest = hashlib.sha256(json.dumps(
        snapshot, ensure_ascii=False, sort_keys=True,
        separators=(",", ":")).encode()).hexdigest()
    # Cross-competition coverage is an observed fact, never a default True.
    relevant_competitions = sorted({
        item["competition_id"] for _, _, _, item in rows
        if target["home_team_id"] in (item["home_team_id"], item["away_team_id"])
        or target["away_team_id"] in (item["home_team_id"], item["away_team_id"])
    })
    target_competition = target.get("competition_id")
    if not _text(target_competition) and target["match_id"].startswith("espn:"):
        parts = target["match_id"].split(":")
        if len(parts) == 3:
            target_competition = "espn:" + parts[1]
    cross_competition_observed = (
        len(relevant_competitions) > 1
        or (_text(target_competition)
            and any(comp != target_competition for comp in relevant_competitions))
    )
    return {
        "status": "DESCRIPTIVE_SCHEDULE_AUDITED_UNVERIFIED_COVERAGE",
        "issues": [], "records_checked": len(schedule_history),
        "source_bound_rows": len(rows),
        "source_competitions_observed_for_target_teams": relevant_competitions,
        "cross_competition_included": bool(cross_competition_observed),
        "home": teams["home"], "away": teams["away"],
        "history_input_sha256": digest,
        "source_authentication_verified": False,
        "complete_schedule_coverage_verified": False,
        "travel_load_estimated": False,
        "rest_or_congestion_weight_applied": False,
        "probability_adjustment_applied": False,
        "injury_or_lineup_effect_applied": False,
        "production_ready": False,
        "interpretation": ("Observed fixtures only; partial schedules cannot "
                           "prove the absence of other matches. A post-match "
                           "capture is only an upper bound for completion; "
                           "a short lower rest bound does NOT establish short "
                           "actual rest. No validated fatigue adjustments.")}
