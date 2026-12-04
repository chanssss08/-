"""Extract ESPN full-time observations from locally captured ORIGINAL bytes.

Unlike a retrospective schedule table, a scoreboard snapshot does not say
when the final whistle occurred. We record completion OBSERVED BY capture
time, never a fabricated finish timestamp, injury, travel or bookmaker price.
Multiple league captures can be merged by stable ESPN team ID namespace.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from market_validation.common import _instant
from m100_schedule_congestion import audit_schedule_congestion
from scripts.extract_espn_outcome import unique_object

HOST = "site.api.espn.com"
PREFIX = "/apis/site/v2/sports/soccer/"
MAX_BODY_BYTES = 2_000_000


def _required(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("missing_" + label)
    return value


def _url_identity(url):
    if not isinstance(url, str):
        raise ValueError("missing_espn_url")
    x = urlsplit(url)
    if (x.scheme != "https" or x.hostname != HOST or x.username is not None
            or x.password is not None or x.port not in (None, 443)
            or x.fragment or not x.path.startswith(PREFIX)
            or not x.path.endswith("/scoreboard")):
        raise ValueError("incorrect_espn_scoreboard_source_url")
    league = x.path[len(PREFIX):-len("/scoreboard")]
    params = parse_qs(x.query, keep_blank_values=True)
    if (not re.fullmatch(r"[A-Za-z0-9.]{2,40}", league)
            or set(params) != {"dates"} or len(params["dates"]) != 1
            or not re.fullmatch(r"\d{8}", params["dates"][0])):
        raise ValueError("invalid_espn_league_or_scoreboard_date")
    return league, params["dates"][0]


def _capture(path, cutoff):
    root = Path(path)
    receipt_bytes = (root / "receipt.json").read_bytes()
    receipt = json.loads(receipt_bytes, object_pairs_hook=unique_object)
    if (not isinstance(receipt, dict) or receipt.get("schema_version") != 1
            or receipt.get("status") != "RAW_CAPTURE_ONLY"
            or receipt.get("http_status") != 200
            or receipt.get("body_file") != "response.bin"):
        raise ValueError("invalid_espn_capture_receipt")
    league, day = _url_identity(receipt.get("request_url"))
    if _url_identity(receipt.get("response_url")) != (league, day):
        raise ValueError("request_response_scoreboard_identity_mismatch")
    if receipt.get("provider_id") != "espn-" + league:
        raise ValueError("source_provider_identity_mismatch")
    started = _instant(receipt.get("request_started_at_utc"))
    observed = _instant(receipt.get("retrieved_at_utc"))
    if started is None or observed is None or not started <= observed <= cutoff:
        raise ValueError("capture_not_available_at_analysis_cutoff")
    body = (root / "response.bin").read_bytes()
    if (not body or len(body) > MAX_BODY_BYTES
            or type(receipt.get("body_bytes")) is not int
            or receipt["body_bytes"] != len(body)
            or receipt.get("body_sha256") != hashlib.sha256(body).hexdigest()):
        raise ValueError("raw_scoreboard_body_integrity_failure")
    data = json.loads(body, object_pairs_hook=unique_object)
    if (not isinstance(data, dict) or not isinstance(data.get("leagues"), list)
            or len(data["leagues"]) != 1 or not isinstance(data["leagues"][0], dict)
            or data["leagues"][0].get("slug") != league
            or not isinstance(data.get("events"), list)):
        raise ValueError("scoreboard_league_or_events_mismatch")
    return league, day, observed, receipt, data


def _team_sides(event):
    comps = event.get("competitions")
    if not isinstance(comps, list) or len(comps) != 1 or not isinstance(comps[0], dict):
        raise ValueError("invalid_single_competition")
    comp = comps[0]
    participants = comp.get("competitors")
    if not isinstance(participants, list) or len(participants) != 2:
        raise ValueError("not_two_team_competitors")
    result = {}
    for entry in participants:
        if not isinstance(entry, dict) or not isinstance(entry.get("team"), dict):
            raise ValueError("invalid_competitor_team")
        side = entry.get("homeAway")
        tid = entry["team"].get("id")
        if (side not in ("home", "away") or side in result or
                not isinstance(tid, str) or not tid.isdecimal()
                or entry.get("id") != tid):
            raise ValueError("invalid_espn_competitor_identity")
        result[side] = tid
    if len(result) != 2 or result["home"] == result["away"]:
        raise ValueError("invalid_home_away_pair")
    return comp, result


def _is_regulation_full_time(event, comp):
    states = [obj.get("status") for obj in (event, comp)]
    if any(not isinstance(s, dict) or not isinstance(s.get("type"), dict)
           for s in states):
        raise ValueError("missing_explicit_fulltime_status")
    for obj in (event, comp, *comp["competitors"]):
        if obj.get("shootout") is True or obj.get("shootoutScore") is not None:
            raise ValueError("shootout_not_regulation_source")
    flags = [(s["type"].get("completed"), s["type"].get("state"),
              s["type"].get("name"), s.get("period")) for s in states]
    if all(flag == (True, "post", "STATUS_FULL_TIME", 2) for flag in flags):
        return True
    if all(flag[0] is False for flag in flags):
        return False
    raise ValueError("ambiguous_or_nonregulation_full_time")


def extract_captures(capture_directories, target, *, analysis_at_utc):
    """Return only original-byte-bound completed ESPN fixture observations."""
    cutoff = _instant(analysis_at_utc)
    if (cutoff is None or not isinstance(target, dict)
            or target.get("team_id_namespace") != "espn"
            or not all(isinstance(target.get(k), str) and target[k].isdecimal()
                       for k in ("home_team_id", "away_team_id"))
            or not _required(target.get("match_id"), "target_match_id")
            or _instant(target.get("kickoff_utc")) is None
            or cutoff >= _instant(target["kickoff_utc"])):
        raise ValueError("target_requires_espn_team_ids_and_prematch_cutoff")
    if (not isinstance(capture_directories, (list, tuple))
            or not 1 <= len(capture_directories) <= 100):
        raise ValueError("one_to_100_original_capture_directories_required")
    seen_dirs, rows, ids = set(), {}, {}
    relevant = {target["home_team_id"], target["away_team_id"]}
    for directory in capture_directories:
        token = str(Path(directory).resolve())
        if token in seen_dirs:
            raise ValueError("duplicate_capture_directory")
        seen_dirs.add(token)
        league, provider_day, observed, receipt, data = _capture(directory, cutoff)
        for idx, event in enumerate(data["events"]):
            if not isinstance(event, dict):
                raise ValueError("invalid_scoreboard_event")
            # Parse competitor identities even when match is unrelated, to
            # prevent malformed ambiguous records from being silently matched.
            comp, sides = _team_sides(event)
            if not relevant.intersection(sides.values()):
                continue
            event_id = event.get("id")
            if (not isinstance(event_id, str) or not event_id.isdecimal()
                    or comp.get("id") != event_id or comp.get("timeValid") is not True):
                raise ValueError("invalid_relevant_fixture_identity")
            match_id = f"espn:{league}:{event_id}"
            # A current scoreboard commonly contains the *scheduled target*
            # and other future matches. Skip nonfinal fixtures before testing
            # historical eligibility; reject any completed target outright.
            if not _is_regulation_full_time(event, comp):
                continue
            if match_id == target["match_id"]:
                raise ValueError("target_match_must_not_be_in_schedule_history")
            kickoff = _instant(event.get("date"))
            if (kickoff is None or kickoff != _instant(comp.get("date"))
                    or abs((kickoff.date() - datetime.strptime(
                        provider_day, "%Y%m%d").date()).days) > 1
                    or not kickoff < observed or not kickoff < cutoff
                    or (observed - kickoff).total_seconds() < 90 * 60
                    or not kickoff < _instant(target["kickoff_utc"])):
                raise ValueError("invalid_historical_fixture_kickoff")
            if event_id in ids and ids[event_id] != match_id:
                raise ValueError("one_event_id_conflicts_across_leagues")
            ids[event_id] = match_id
            row = {
                "match_id": match_id,
                "home_team_id": sides["home"],
                "away_team_id": sides["away"],
                "competition_id": "espn:" + league,
                "kickoff_utc": kickoff.isoformat().replace("+00:00", "Z"),
                "completed_observed_at_utc": observed.isoformat().replace("+00:00", "Z"),
                "available_at_utc": observed.isoformat().replace("+00:00", "Z"),
                "completed": True, "source_url": receipt["response_url"],
                "source_body_sha256": receipt["body_sha256"],
                "source_pointer": f"/events/{idx}/competitions/0",
                "completion_time_semantics": "UPPER_BOUND_OBSERVED_IN_FULL_TIME_SCOREBOARD",
            }
            previous = rows.get(match_id)
            if previous is not None:
                for key in ("home_team_id", "away_team_id", "competition_id", "kickoff_utc"):
                    if row[key] != previous[key]:
                        raise ValueError("fixture_identity_conflicts_between_original_captures")
                if row["completed_observed_at_utc"] >= previous["completed_observed_at_utc"]:
                    continue
            rows[match_id] = row
    history = sorted(rows.values(), key=lambda x: (x["kickoff_utc"], x["match_id"]))
    report = audit_schedule_congestion(target, history, analysis_at_utc=analysis_at_utc)
    if report["status"] != "DESCRIPTIVE_SCHEDULE_AUDITED_UNVERIFIED_COVERAGE":
        raise ValueError("extracted_schedule_did_not_pass_prematch_audit")
    return {
        "status": "ESPN_RAW_COMPLETION_OBSERVATIONS_ONLY",
        "schedule_history": history,
        "schedule_congestion_audit": report,
        "captures_read": len(capture_directories),
        "completed_relevant_fixtures": len(history),
        "exact_final_whistle_times_available": False,
        "publisher_identity_authenticated": False,
        "independent_source_timestamps_authenticated": False,
        "cross_competition_source_coverage_verified": False,
        "model_training_or_weight_change_authorized": False,
        "production_ready": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-dir", type=Path, action="append", required=True)
    parser.add_argument("--target-file", type=Path, required=True)
    parser.add_argument("--analysis-at", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        raw_target = json.loads(args.target_file.read_bytes(), object_pairs_hook=unique_object)
        target = raw_target.get("target", raw_target)
        report = extract_captures(args.capture_dir, target, analysis_at_utc=args.analysis_at)
        with args.output.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print("ESPN_SCHEDULE_EXTRACT_BLOCKED: " + str(exc)[:240], file=sys.stderr)
        return 2
    print(json.dumps({
        "status": report["status"], "captures_read": report["captures_read"],
        "completed_relevant_fixtures": report["completed_relevant_fixtures"],
        "production_ready": False,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
