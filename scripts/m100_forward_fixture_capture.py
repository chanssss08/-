"""Prospective real ESPN fixture discovery and raw pre-kickoff evidence retention.

This collector does NOT generate predictions or market recommendations.
Observed fixture identity is one unauthenticated upstream view, not independent
fixture consensus. The raw responses and receipts are retained as CI artifacts,
while the committed index contains hash links and NO invented xG or odds.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.capture_source_snapshot import capture
from scripts.extract_espn_snapshot import extract, instant

# ESPN competition slugs (provider coverage varies by day and league).
ALLOWED_LEAGUES = ("eng.1", "eng.2", "ger.1", "esp.1", "ita.1",
                   "fra.1", "por.1", "ned.1", "aus.1")
LOOKUP_OFFSETS = (-1, 0, 1, 2)


def _utc(value):
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timezone-aware current time required")
    return value.astimezone(timezone.utc)


def _identity(record):
    if not isinstance(record, dict) or not isinstance(record.get("teams"), dict):
        raise ValueError("invalid_extracted_fixture")
    teams = record["teams"]
    home, away = teams.get("home"), teams.get("away")
    if (not isinstance(home, dict) or not isinstance(away, dict)
            or any(not isinstance(team.get(field), str) or not team[field].strip()
                   for team in (home, away) for field in ("id", "name"))
            or home["id"] == away["id"]
            or home["name"].casefold() == away["name"].casefold()
            or not isinstance(record.get("match_id"), str)
            or not isinstance(record.get("competition"), str)):
        raise ValueError("invalid_unique_fixture_identity")
    kickoff = instant(record["kickoff_utc"])
    return (record["competition"], kickoff.isoformat(),
            home["id"], home["name"], away["id"], away["name"])


def prospective_index(root, *, now_utc=None, leagues=ALLOWED_LEAGUES,
                      horizon_hours=48, capture_fn=capture, extract_fn=extract):
    """Collect exact raw bytes from scheduled future scoreboard snapshots.

    A source outage is recorded, never replaced by another date, simulated
    future matches, or a match probability. One league failing cannot silently
    become a fully-verified capture of all leagues.
    """
    current = _utc(now_utc if now_utc is not None else datetime.now(timezone.utc))
    if (not isinstance(leagues, (list, tuple)) or not leagues
            or any(not isinstance(c, str) or c not in ALLOWED_LEAGUES for c in leagues)
            or len(set(leagues)) != len(leagues)
            or type(horizon_hours) is not int or not 1 <= horizon_hours <= 72):
        raise ValueError("invalid_prospective_league_or_horizon")
    work = Path(root)
    captures = work / "captures"
    captures.mkdir(parents=True, exist_ok=False)
    observed, conflicts, errors, receipts = {}, set(), [], []
    lookups = 0
    for league in leagues:
        for offset in LOOKUP_OFFSETS:
            day = (current + timedelta(days=offset)).strftime("%Y%m%d")
            url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/scoreboard?dates={day}"
            lookups += 1
            try:
                path, receipt = capture_fn(
                    url, captures, provider_id="espn-" + league,
                    upstream_group="espn", timeout=20, max_bytes=2_000_000)
                decoded = extract_fn(path, league)
                if (not isinstance(decoded, dict)
                        or decoded.get("source_body_sha256") != receipt["body_sha256"]
                        or decoded.get("source_url") != receipt["response_url"]
                        or decoded.get("retrieved_at_utc") != receipt["retrieved_at_utc"]
                        or decoded.get("status") != "EXTRACTED_UNVERIFIED_SOURCE_FIELDS"
                        or decoded.get("production_ready") is not False
                        or not isinstance(decoded.get("records"), list)
                        or not isinstance(decoded.get("rejected_events"), list)):
                    raise ValueError("fixture_extraction_does_not_bind_raw_receipt")
                sha_receipt = hashlib.sha256((Path(path) / "receipt.json").read_bytes()).hexdigest()
                reference = {
                    "raw_capture_dir": str(Path(path).relative_to(work).as_posix()),
                    "raw_body_sha256": receipt["body_sha256"],
                    "receipt_sha256": sha_receipt,
                    "retrieved_at_utc": receipt["retrieved_at_utc"],
                    "requested_provider_date": day,
                }
                receipts.append({**reference, "league": league,
                                 "provider_records": len(decoded["records"]),
                                 "rejected_event_count": len(decoded["rejected_events"])})
                retrieved = instant(receipt["retrieved_at_utc"])
                for candidate in decoded["records"]:
                    try:
                        ident = _identity(candidate)
                        kickoff = instant(candidate["kickoff_utc"])
                        if (not current < kickoff <= current + timedelta(hours=horizon_hours)
                                or not retrieved < kickoff):
                            continue
                        match_id = candidate["match_id"]
                        if not match_id.startswith(f"espn:{league}:"):
                            raise ValueError("fixture_identity_league_disagrees")
                        saved = {
                            "match_id": match_id,
                            "competition": candidate["competition"],
                            "kickoff_utc": candidate["kickoff_utc"],
                            "home_team": candidate["teams"]["home"],
                            "away_team": candidate["teams"]["away"],
                            "fixture_source_evidence": candidate["fixture_evidence"],
                            "observations": [reference],
                            "provider_count": 1,
                            "independently_corroborated": False,
                            "historical_xg_validated_for_fixture": False,
                            "forecast_frozen": False,
                            "m100_direction": "NO_CALL",
                        }
                        if match_id in observed:
                            if observed[match_id]["_identity"] != ident:
                                conflicts.add(match_id)
                            elif reference not in observed[match_id]["observations"]:
                                observed[match_id]["observations"].append(reference)
                        else:
                            saved["_identity"] = ident
                            observed[match_id] = saved
                    except (ValueError, KeyError, TypeError, OverflowError) as exc:
                        errors.append({"league": league, "requested_date": day,
                                       "stage": "fixture_identity", "reason": str(exc)[:200]})
            except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
                errors.append({"league": league, "requested_date": day,
                               "stage": "capture_or_extract", "reason": str(exc)[:240]})
    valid = []
    for match_id, fixture in sorted(observed.items(), key=lambda x: (x[1]["kickoff_utc"], x[0])):
        if match_id not in conflicts:
            fixture.pop("_identity")
            valid.append(fixture)
    if conflicts:
        errors.append({"stage": "conflicting_fixture_identity",
                       "match_ids": sorted(conflicts)})
    result = {
        "schema_version": 1, "status": (
            "ALL_REQUESTED_SNAPSHOTS_CAPTURED_RESEARCH_ONLY"
            if len(receipts) == lookups and not errors
            else "PARTIAL_CAPTURE_WITH_EXPLICIT_ERRORS" if receipts
            else "SOURCE_CAPTURE_UNAVAILABLE"),
        "collection_started_utc": current.isoformat(),
        "horizon_hours": horizon_hours,
        "requested_leagues": list(leagues),
        "provider_lookups_requested": lookups,
        "raw_captures_saved": len(receipts),
        "missing_or_rejected_snapshots": lookups - len(receipts),
        "scheduled_fixtures_observed": len(valid),
        "fixture_identity_conflicts_suppressed": sorted(conflicts),
        "source_captures": receipts,
        "fixtures": valid,
        "errors": errors,
        "time_class": "LOCAL_ACQUISITION_NOT_PUBLISHER_ATTESTED",
        "verified_prematch_fixture_consensus": False,
        "publisher_identity_independently_authenticated": False,
        "market_period_verified": False,
        "market_quote_time_verified": False,
        "historical_xg_prematch_eligibility_verified": False,
        "forecast_count": 0, "formally_scored_predictions": 0,
        "predeclared_frozen_prediction_cohort": False,
        "production_ready": False,
        "note": "This is a real acquisition-ledger index only, NOT M100 forecasts or a valid M100 evidence cohort. Original raw HTTP response.bin and receipt.json files are retained with the workflow artifact; report URL and SHA do not authenticate external clocks or providers.",
    }
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--horizon-hours", type=int, default=48)
    parser.add_argument("--leagues", nargs="+", default=list(ALLOWED_LEAGUES),
                        choices=ALLOWED_LEAGUES)
    args = parser.parse_args(argv)
    try:
        root = args.output_dir
        if root.exists():
            raise ValueError("output directory already exists")
        index = prospective_index(root, leagues=args.leagues, horizon_hours=args.horizon_hours)
        index["github_run_id"] = os.environ.get("GITHUB_RUN_ID")
        index["github_commit_sha"] = os.environ.get("GITHUB_SHA")
        (root / "forward_index.json").write_text(
            json.dumps(index, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
        print(json.dumps({"status": index["status"],
                          "raw_captures_saved": index["raw_captures_saved"],
                          "scheduled_fixtures_observed": index["scheduled_fixtures_observed"],
                          "errors": len(index["errors"]), "forecast_count": 0}))
        return 0 if index["raw_captures_saved"] else 2
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"status": "NO_FORWARD_FIXTURE_EVIDENCE",
                          "reason": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
