"""Collect source-bound ESPN cross-competition schedule once for future fixtures.

This is an evidence acquisition/reporting batch, NOT a forecast, not a
complete-season schedule, and not a calibration result. Multiple upcoming
fixtures share one set of original scoreboard snapshots; missing sources and
missing past matches never count as rest, wins or low congestion.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from market_validation.common import _instant
from scripts.capture_espn_schedule_history import capture_window
from scripts.extract_espn_completed_schedule import extract_captures

HEX = re.compile(r"[0-9a-f]{64}\Z")
MATCH = re.compile(r"espn:([a-zA-Z0-9.]{2,40}):([0-9]+)\Z")


def _target_from_fixture(row, now):
    if not isinstance(row, dict):
        raise ValueError("invalid_fixture_entry")
    mid, kickoff = row.get("match_id"), _instant(row.get("kickoff_utc"))
    m = MATCH.fullmatch(mid) if isinstance(mid, str) else None
    if m is None or kickoff is None:
        raise ValueError("invalid_espn_match_id_or_kickoff")
    home, away = row.get("home_team"), row.get("away_team")
    if not isinstance(home, dict) or not isinstance(away, dict):
        raise ValueError("missing_original_espn_teams")
    home_id, away_id = home.get("id"), away.get("id")
    if (not all(isinstance(x, str) and x.isdecimal()
                for x in (home_id, away_id))
            or home_id == away_id):
        raise ValueError("invalid_original_espn_team_identity")
    evidence = row.get("observations")
    if not isinstance(evidence, list) or not evidence:
        raise ValueError("missing_original_fixture_capture_reference")
    has_prior = False
    for obs in evidence:
        if (not isinstance(obs, dict)
                or not isinstance(obs.get("raw_body_sha256"), str)
                or HEX.fullmatch(obs["raw_body_sha256"]) is None
                or _instant(obs.get("retrieved_at_utc")) is None):
            raise ValueError("invalid_original_fixture_capture_reference")
        observed_at = _instant(obs["retrieved_at_utc"])
        if observed_at >= min(now, kickoff):
            raise ValueError("nonprematch_fixture_index_observation")
        has_prior = True
    if not has_prior:
        raise ValueError("fixture_identity_not_observed_before_kickoff")
    return {
        "match_id": mid, "kickoff_utc": kickoff.isoformat().replace("+00:00", "Z"),
        "home_team_id": home_id, "away_team_id": away_id,
        "team_id_namespace": "espn",
    }


def select_upcoming(index, *, now, max_fixtures=12, min_lead_hours=2):
    if (not isinstance(index, dict) or not isinstance(index.get("fixtures"), list)
            or index.get("production_ready") is not False
            or type(index.get("scheduled_fixtures_observed")) is not int
            or index["scheduled_fixtures_observed"] != len(index["fixtures"])):
        raise ValueError("invalid_forward_fixture_index")
    if (not isinstance(now, datetime) or now.tzinfo is None
            or type(max_fixtures) is not int or not 1 <= max_fixtures <= 30
            or type(min_lead_hours) not in (int, float)
            or not 1 <= min_lead_hours <= 24):
        raise ValueError("invalid_selection_clock_or_limits")
    utc = now.astimezone(timezone.utc)
    seen, eligible, exclusions = set(), [], {}
    for row in index["fixtures"]:
        try:
            target = _target_from_fixture(row, utc)
            if target["match_id"] in seen:
                raise ValueError("duplicate_fixture_id")
            seen.add(target["match_id"])
            if _instant(target["kickoff_utc"]) <= utc + timedelta(hours=min_lead_hours):
                reason = "NOT_FUTURE_WITH_MIN_LEAD"
            else:
                eligible.append(target)
                continue
        except (ValueError, KeyError) as exc:
            reason = str(exc)
        exclusions[reason] = exclusions.get(reason, 0) + 1
    eligible.sort(key=lambda t: (t["kickoff_utc"], t["match_id"]))
    return {
        "targets": eligible[:max_fixtures],
        "eligible_total": len(eligible),
        "selection_truncated": len(eligible) > max_fixtures,
        "excluded_counts": dict(sorted(exclusions.items())),
        "selected_count": min(len(eligible), max_fixtures),
    }


def collect_batch(index, *, leagues, window_days, capture_root,
                  now_fn=lambda: datetime.now(timezone.utc),
                  capture_window_fn=capture_window, extract_fn=extract_captures,
                  max_fixtures=12):
    current = now_fn()
    selected = select_upcoming(index, now=current, max_fixtures=max_fixtures)
    if not selected["targets"]:
        return {
            "status": "NO_UPCOMING_FIXTURES_WITH_ELIGIBLE_PREMATCH_LEAD",
            "selected_fixtures": 0, "fixtures": [],
            "selection": selected,
            "raw_sources_captured": 0,
            "independent_publisher_attestation": False,
            "model_forecasts_updated": False,
            "probability_adjustment_applied": False,
            "schedule_coverage_verified": False,
            "production_ready": False,
        }
    first = selected["targets"][0]
    captured = capture_window_fn(
        first, leagues=leagues, window_days=window_days,
        capture_root=capture_root, now_fn=now_fn)
    if not isinstance(captured, dict) or not captured.get("raw_capture_directories"):
        raise ValueError("no_verified_raw_schedule_snapshot_paths")
    paths = captured["raw_capture_directories"]
    cutoff = captured["actual_analysis_cutoff_utc"]
    reports = []
    for target in selected["targets"]:
        if _instant(target["kickoff_utc"]) <= _instant(cutoff):
            reports.append({
                "match_id": target["match_id"], "status": "TARGET_ALREADY_STARTED",
                "research_only": True, "schedule_coverage_verified": False})
            continue
        data = extract_fn(paths, target, analysis_at_utc=cutoff)
        summary = data["schedule_congestion_audit"]
        reports.append({
            "match_id": target["match_id"],
            "kickoff_utc": target["kickoff_utc"],
            "team_id_namespace": "espn",
            "status": "SOURCE_BOUND_PARTIAL_SCHEDULE_DIAGNOSTIC",
            "completed_observations": data["completed_relevant_fixtures"],
            "home": summary["home"], "away": summary["away"],
            "schedule_history_input_sha256": summary["history_input_sha256"],
            "rest_from_exact_final_whistle_authorized": False,
            "schedule_coverage_verified": False,
            "probability_adjustment_applied": False,
        })
    return {
        "status": "SOURCE_BOUND_BATCH_SCHEDULE_RESEARCH_ONLY",
        "selection": selected,
        "selected_fixtures": len(reports),
        "fixtures": reports,
        "raw_sources_captured": captured["raw_captures_succeeded"],
        "failed_raw_captures": captured["failed_raw_captures"],
        "capture_status": captured["status"],
        "capture_analysis_at_utc": cutoff,
        "raw_capture_directories": paths,
        "independent_publisher_attestation": False,
        "exact_final_whistle_time_verified": False,
        "model_forecasts_updated": False,
        "probability_adjustment_applied": False,
        "schedule_coverage_verified": False,
        "production_ready": False,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fixture-index", type=Path, required=True)
    p.add_argument("--league", action="append", required=True)
    p.add_argument("--window-days", type=int, default=7)
    p.add_argument("--capture-root", type=Path, required=True)
    p.add_argument("--max-fixtures", type=int, default=12)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args(argv)
    try:
        if args.output.exists():
            raise ValueError("refusing_to_overwrite_evidence_report")
        raw = args.fixture_index.read_bytes()
        index = json.loads(raw)
        result = collect_batch(
            index, leagues=args.league, window_days=args.window_days,
            capture_root=args.capture_root, max_fixtures=args.max_fixtures)
        result["fixture_index_sha256"] = hashlib.sha256(raw).hexdigest()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        print("SCHEDULE_BATCH_BLOCKED: " + str(exc)[:320], file=sys.stderr)
        return 2
    print(json.dumps({
        "status": result["status"],
        "selected_fixtures": result["selected_fixtures"],
        "raw_sources_captured": result["raw_sources_captured"],
        "model_forecasts_updated": False,
        "schedule_coverage_verified": False,
        "production_ready": False,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
