"""Capture prospective player-injury *source bytes* without using lineups.

An HTTP 200 and SHA256 receipt are NOT an authenticated injury report.
No player states, exclusions or impacts are inferred without roster linkage,
field provenance and a separately reviewed injury parser.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import re
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.capture_source_snapshot import capture
from scripts.extract_espn_snapshot import instant

MAX_TEAMS = 24
LEAGUE_ID = re.compile(r"^[a-z]+\.[0-9]+$")
TEAM_ID = re.compile(r"^[0-9]+$")


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def describe_payload(obj):
    """Describe observed JSON coverage only, never interpret player health."""
    if not isinstance(obj, (dict, list)):
        raise ValueError('unrecognized_injury_endpoint_body')
    if not obj:
        state = 'EMPTY_RESPONSE'
    elif isinstance(obj, dict) and isinstance(obj.get('injuries'), list) and not obj['injuries']:
        state = 'DECLARED_EMPTY_INJURIES_UNVERIFIED'
    else:
        state = 'NONEMPTY_UNREVIEWED_PAYLOAD'
    return {'payload_state': state,
            'additional_source_required': True,
            'absence_of_injuries_established': False,
            'verified_player_injury_records': 0}


def acquire_injury_sources(root, *, capture_root, now_utc=None,
                           max_teams=MAX_TEAMS, capture_fn=capture):
    root, capture_root = Path(root), Path(capture_root)
    now = (datetime.now(timezone.utc) if now_utc is None else
           instant(now_utc.isoformat() if isinstance(now_utc, datetime) else now_utc))
    if type(max_teams) is not int or not 1 <= max_teams <= MAX_TEAMS:
        raise ValueError("invalid_injury_source_capture_limit")
    index_bytes = (root / "forward_index.json").read_bytes()
    index = json.loads(index_bytes)
    audit = json.loads((root / "fixture_raw_provenance_audit.json").read_bytes())
    if (not isinstance(index, dict) or index.get("schema_version") != 1
            or not isinstance(index.get("fixtures"), list)
            or not isinstance(audit, dict)
            or audit.get("status") != "LOCAL_RAW_BYTES_VERIFIED_SOURCE_UNAUTHENTICATED"
            or audit.get("source_index_sha256") != _hash(index_bytes)):
        raise ValueError("missing_verified_source_fixture_index")
    if capture_root.exists():
        raise ValueError("injury_capture_destination_already_exists")
    capture_root.mkdir(parents=True)
    teams = {}
    for fixture in sorted(index["fixtures"], key=lambda r: (r.get("kickoff_utc", ""), r.get("match_id", ""))):
        if not isinstance(fixture, dict):
            continue
        mid = fixture.get("match_id")
        if not isinstance(mid, str) or len(mid.split(":")) != 3:
            continue
        prefix, league, event = mid.split(":")
        kickoff = instant(fixture.get("kickoff_utc"))
        if prefix != "espn" or not LEAGUE_ID.fullmatch(league) or not event.isdecimal() or kickoff <= now:
            continue
        for side in ("home", "away"):
            team = fixture.get(side + "_team")
            if not isinstance(team, dict):
                continue
            ident = team.get("id")
            if (not isinstance(ident, str) or not TEAM_ID.fullmatch(ident)
                    or not isinstance(team.get("name"), str) or not team["name"].strip()):
                continue
            key = (league, ident)
            if key not in teams:
                teams[key] = {"team_name": team["name"], "fixture_id": mid,
                              "kickoff_utc": fixture["kickoff_utc"], "side": side}
            if len(teams) >= max_teams:
                break
        if len(teams) >= max_teams:
            break
    captured, errors = [], []
    for (league, team_id), context in teams.items():
        url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/teams/{team_id}/injuries"
        try:
            path, receipt = capture_fn(url, capture_root, provider_id="espn-injuries-" + league,
                                       upstream_group="espn", timeout=15, max_bytes=1_000_000)
            path = Path(path)
            raw_receipt, raw_body = (path / "receipt.json").read_bytes(), (path / "response.bin").read_bytes()
            if (not raw_body or _hash(raw_body) != receipt.get("body_sha256")
                    or receipt.get("request_url") != url or receipt.get("response_url") != url
                    or receipt.get("http_status") != 200
                    or receipt.get("schema_version") != 1
                    or receipt.get("status") != "RAW_CAPTURE_ONLY"
                    or receipt.get("body_file") != "response.bin"
                    or _hash(raw_receipt) != _hash(json.dumps(receipt, ensure_ascii=False, indent=2).encode()+b"\n")):
                raise ValueError("injury_capture_bytes_or_url_invalid")
            when = instant(receipt["retrieved_at_utc"])
            if when > datetime.now(timezone.utc) or when >= instant(context["kickoff_utc"]):
                raise ValueError("injury_source_snapshot_outside_prematch_cutoff")
            # We require parseable JSON only; ESPN's injury report semantics
            # and player roster identity have NOT been verified.
            obj = json.loads(raw_body)
            coverage = describe_payload(obj)
            captured.append({**context, "league": league, "team_id": team_id,
                             "source_url": url, "retrieved_at_utc": receipt["retrieved_at_utc"],
                             "raw_capture_dir": str(path.relative_to(capture_root)),
                             "body_sha256": _hash(raw_body),
                             "receipt_sha256": _hash(raw_receipt),
                             "source_semantics_authenticated": False,
                             **coverage})
        except (ValueError, KeyError, OSError, TypeError, OverflowError) as exc:
            errors.append({**context, "league": league, "team_id": team_id,
                           "status": "SOURCE_NOT_VERIFIED",
                           "reason": str(exc)[:150]})
    return {
        "schema_version": 1,
        "status": "INJURY_SOURCE_RAW_CAPTURED_NOT_VALIDATED" if captured else "NO_VERIFIED_INJURY_SOURCE_CAPTURE",
        "forward_fixture_index_sha256": _hash(index_bytes),
        "requested_teams": len(teams), "captured_raw_responses": len(captured),
        "payload_state_counts": {state: sum(s['payload_state'] == state for s in captured)
            for state in ('EMPTY_RESPONSE', 'DECLARED_EMPTY_INJURIES_UNVERIFIED', 'NONEMPTY_UNREVIEWED_PAYLOAD')},
        "teams_requiring_additional_evidence": [
            {'league': league, 'team_id': team_id, **context} for (league, team_id), context in teams.items()],
        "capture_errors": errors, "sources": captured,
        "roster_player_id_binding_verified": False,
        "injury_assertion_semantics_verified": False,
        "verified_injury_records_for_model": 0,
        "lineups_requested_or_required": False,
        "fixture_forecast_blocked_by_missing_injuries": False,
        "source_upstream_independently_authenticated": False,
        "production_ready": False,
        "interpretation": "Raw injury endpoint JSON receipts only; never infer no injuries from missing or empty reports, do not alter xG or prediction probabilities.",
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--captures", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args(argv)
    if args.output.exists():
        print("refusing to overwrite injury capture summary", file=sys.stderr)
        return 2
    try:
        result = acquire_injury_sources(args.root, capture_root=args.captures)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    except (ValueError, TypeError, OSError, KeyError) as exc:
        print("INJURY_SOURCE_COLLECTION_BLOCKED: " + str(exc)[:150], file=sys.stderr)
        return 2
    print(json.dumps({k:result[k] for k in ("status", "requested_teams",
                                          "captured_raw_responses","verified_injury_records_for_model")}))
    # Unavailable provider data must not cancel match capture / analysis.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

