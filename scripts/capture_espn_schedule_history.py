"""Capture multi-league ESPN scoreboards and audit source-bound prior fixtures.

Collects *current* original raw bytes through existing capture_source_snapshot.
Dates are real UTC past days, NEVER backdated as historical retrieval times.
The target is future-only and must declare ESPN stable-ID namespace. A source
failure remains an explicit gap; it never implies a team was well rested.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from market_validation.common import _instant
from scripts.capture_source_snapshot import capture
from scripts.extract_espn_completed_schedule import extract_captures

MAX_REQUESTS = 100


def capture_window(target, *, leagues, window_days, capture_root,
                   capture_fn=capture, now_fn=lambda: datetime.now(timezone.utc)):
    """Capture only real raw responses and re-extract all observed completed fixtures."""
    current = now_fn()
    if not isinstance(current, datetime) or current.tzinfo is None:
        raise ValueError("timezone_aware_live_clock_required")
    current = current.astimezone(timezone.utc)
    if (not isinstance(target, dict) or target.get("team_id_namespace") != "espn"
            or _instant(target.get("kickoff_utc")) is None
            or current >= _instant(target["kickoff_utc"])):
        raise ValueError("target_must_be_future_with_espn_team_ids")
    if (type(window_days) is not int or not 1 <= window_days <= 21
            or not isinstance(leagues, (list, tuple)) or not leagues
            or len(set(leagues)) != len(leagues)
            or any(not isinstance(league, str)
                   or not re.fullmatch(r"[A-Za-z0-9.]{2,40}", league)
                   for league in leagues)
            or (window_days + 1) * len(leagues) > MAX_REQUESTS):
        raise ValueError("invalid_leagues_window_or_over_100_requests")
    # Earliest current-date plus previous days; nearby timezone-boundary
    # fixtures require cross-calendar captures from explicitly supplied leagues.
    dates = [(current - timedelta(days=d)).strftime("%Y%m%d")
             for d in range(window_days, -1, -1)]
    directories = []
    errors = []
    attempts = 0
    for league in leagues:
        for day in dates:
            attempts += 1
            url = ("https://site.api.espn.com/apis/site/v2/sports/soccer/"
                   + league + "/scoreboard?dates=" + day)
            try:
                directory, receipt = capture_fn(
                    url, capture_root, provider_id="espn-" + league,
                    upstream_group="espn", timeout=20,
                    max_bytes=2_000_000)
                if receipt.get("status") != "RAW_CAPTURE_ONLY":
                    raise ValueError("non_raw_capture_receipt")
                directories.append(Path(directory))
            except (OSError, ValueError, KeyError, TypeError) as exc:
                errors.append({"league": league, "provider_date": day,
                               "reason": str(exc)[:150]})
    if not directories:
        raise ValueError("no_eligible_original_raw_scoreboard_captures")
    # The actual clock reading is after, not before, all source acquisitions.
    # If the user-requested target began during the capture, fail entirely.
    cutoff = now_fn()
    if (not isinstance(cutoff, datetime) or cutoff.tzinfo is None
            or cutoff >= _instant(target["kickoff_utc"])):
        raise ValueError("capture_crossed_target_kickoff")
    report = extract_captures(
        directories, target, analysis_at_utc=cutoff.isoformat())
    return {
        **report,
        "status": ("PARTIAL_CAPTURE_WITH_EXPLICIT_MISSING_SOURCES"
                   if errors else "CAPTURED_ESPN_SCHEDULE_UNVERIFIED_COVERAGE"),
        "window_days_requested": window_days,
        "leagues_requested": list(leagues),
        "provider_date_requests_attempted": attempts,
        "raw_captures_succeeded": len(directories),
        "failed_raw_captures": errors,
        "actual_analysis_cutoff_utc": cutoff.isoformat().replace("+00:00", "Z"),
        "raw_capture_directories": [str(p) for p in directories],
        "complete_schedule_coverage_verified": False,
        "publisher_authentication_verified": False,
        "production_ready": False,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--target-file", type=Path, required=True)
    p.add_argument("--league", action="append", required=True)
    p.add_argument("--window-days", type=int, default=14)
    p.add_argument("--capture-root", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args(argv)
    try:
        if args.output.exists():
            raise ValueError("output_already_exists_refusing_to_overwrite")
        obj = json.loads(args.target_file.read_text(encoding="utf-8-sig"))
        target = obj.get("target", obj)
        result = capture_window(
            target, leagues=args.league, window_days=args.window_days,
            capture_root=args.capture_root)
        with args.output.open("x", encoding="utf-8") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2,
                      allow_nan=False)
            handle.write("\n")
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print("ESPN_SCHEDULE_CAPTURE_BLOCKED: " + str(exc)[:260],
              file=sys.stderr)
        return 2
    print(json.dumps({
        "status": result["status"],
        "raw_captures_succeeded": result["raw_captures_succeeded"],
        "failed_raw_captures": len(result["failed_raw_captures"]),
        "completed_relevant_fixtures": result["completed_relevant_fixtures"],
        "production_ready": False,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
