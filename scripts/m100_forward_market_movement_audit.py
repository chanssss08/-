"""Research-only movement of locally captured ESPN aggregator market observations.

This is NOT a bookmaker opening/closing-line analysis: ESPN's source field is
named 'close' but the ledger captures are local receipt snapshots without an
authenticated bookmaker publication timestamp, independent bookmaker feed or
confirmed market period. The source bytes are validated at capture time by
m100_forward_market_ledger; this offline audit validates only committed ledger
content and internally linked hashes, never independently re-fetches raw bytes.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from market_validation.common import _instant
from scripts.m100_forward_market_ledger import (
    MARKET_TYPES, MAX_STORED, SCHEMA_VERSION, canonical, digest,
)

PRICE_SIDES = {
    "moneyline": ("home", "draw", "away"),
    "pointSpread": ("home", "away"),
    "total": ("over", "under"),
}
HASH = re.compile(r"[0-9a-f]{64}\Z")
MAX_MOVEMENT_SAMPLES = 300


def _hash(value):
    return isinstance(value, str) and HASH.fullmatch(value) is not None


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _line_value(value):
    return (type(value) in (int, float) and math.isfinite(value)
            and -20 <= value <= 20 and float(value * 4).is_integer())


def _validate_row(row, position, capture_refs, seen_ids, fixture_identities):
    if not isinstance(row, dict):
        raise ValueError("invalid_market_observation_row:" + str(position))
    quoted_hash = row.get("observation_sha256")
    if (not _hash(quoted_hash)
            or quoted_hash != digest(canonical({
                key: value for key, value in row.items()
                if key != "observation_sha256"
            })) or quoted_hash in seen_ids):
        raise ValueError("invalid_or_duplicate_observation_digest")
    seen_ids.add(quoted_hash)
    market = row.get("market_type")
    if market not in MARKET_TYPES:
        raise ValueError("unsupported_market_type")
    fixture_id = row.get("fixture_id")
    fields = ("fixture_id", "competition", "kickoff_utc", "home_team_id",
              "away_team_id", "bookmaker_provider_id", "bookmaker_provider_name")
    if any(not _text(row.get(x)) for x in fields):
        raise ValueError("missing_market_fixture_or_provider_identity")
    key = (row["competition"], row["kickoff_utc"],
           row["home_team_id"], row["away_team_id"])
    if key[2] == key[3] or (
            fixture_id in fixture_identities
            and fixture_identities[fixture_id] != key):
        raise ValueError("fixture_identity_changed_between_captures")
    fixture_identities[fixture_id] = key
    stamp = _instant(row.get("capture_retrieved_at_utc"))
    kickoff = _instant(row.get("kickoff_utc"))
    if stamp is None or kickoff is None or not stamp < kickoff:
        raise ValueError("observation_not_captured_before_fixture_kickoff")
    if (row.get("provider_source") != "ESPN_SCOREBOARD_SINGLE_AGGREGATOR"
            or row.get("original_json_field_label") != "close"
            or row.get("publisher_observed_at_utc") is not None
            or any(row.get(x) is not False for x in (
                "period_verified", "opening_or_closing_verified",
                "independent_bookmaker_source_verified", "production_eligible"))):
        raise ValueError("unverified_bookmaker_data_promoted")
    if (not _text(row.get("capture_dir"))
            or not row["capture_dir"].startswith("captures/")
            or not _hash(row.get("raw_body_sha256"))
            or not _hash(row.get("receipt_sha256"))):
        raise ValueError("invalid_raw_capture_reference")
    receipt_key = (row["capture_retrieved_at_utc"], row["raw_body_sha256"],
                   row["receipt_sha256"])
    old = capture_refs.setdefault(row["capture_dir"], receipt_key)
    if old != receipt_key:
        raise ValueError("capture_reference_changed_between_markets")
    prices = row.get("extracted_decimal_prices")
    sides = PRICE_SIDES[market]
    if (not isinstance(prices, dict) or set(prices) != set(sides)
            or any(type(prices[x]) not in (int, float)
                   or not math.isfinite(prices[x]) or not 1 < prices[x] <= 10000
                   for x in sides)):
        raise ValueError("invalid_market_price_pair")
    lines = row.get("extracted_side_lines")
    if market == "moneyline":
        if lines is not None:
            raise ValueError("unexpected_moneyline_handicap")
        line = None
    else:
        if (not isinstance(lines, dict) or set(lines) != set(sides)
                or not all(_line_value(lines[s]) for s in sides)):
            raise ValueError("invalid_or_missing_quarter_line")
        if market == "pointSpread":
            if abs(lines["home"] + lines["away"]) > 1e-9:
                raise ValueError("opposing_handicap_lines_disagree")
            line = lines["home"]
        else:
            if lines["over"] <= 0 or lines["over"] != lines["under"]:
                raise ValueError("totals_line_sides_disagree")
            line = lines["over"]
    pointers = row.get("original_quote_pointers")
    if (not isinstance(pointers, dict) or set(pointers) != set(sides)
            or any(not isinstance(pointers[s], str)
                   or not pointers[s].startswith("/events/")
                   for s in sides)):
        raise ValueError("invalid_source_quote_pointers")
    return {
        "fixture_id": fixture_id,
        "bookmaker_provider_id": row["bookmaker_provider_id"],
        "market_type": market,
        "competition": row["competition"],
        "observed_local_at": stamp,
        "capture_dir": row["capture_dir"],
        "observation_sha256": quoted_hash,
        "raw_body_sha256": row["raw_body_sha256"],
        "prices": dict(prices),
        "line": line,
    }


def audit(ledger):
    """Validate all self-hashed observations and report local capture deltas.

    A valid report is never a production eligibility check, and its prices
    always remain unverified as actual bookmaker event-time quotations.
    """
    if (not isinstance(ledger, dict)
            or ledger.get("schema_version") != SCHEMA_VERSION
            or ledger.get("status") != "CAPTURED_MARKET_OBSERVATIONS_UNAUTHENTICATED"
            or ledger.get("production_ready") is not False
            or ledger.get("true_opening_latest_quote_verified") is not False
            or ledger.get("independent_bookmaker_consensus_verified") is not False
            or ledger.get("historical_clv_eligible") is not False
            or ledger.get("source_timestamp_semantics")
               != "LOCAL_CAPTURE_TIME_NOT_BOOKMAKER_QUOTE_TIME"
            or ledger.get("field_named_close_is_not_certified_closing_price") is not True
            or not isinstance(ledger.get("observations"), list)
            or len(ledger["observations"]) > MAX_STORED):
        raise ValueError("invalid_market_observation_ledger_contract")
    rows = ledger["observations"]
    if type(ledger.get("observations_total")) is not int or ledger["observations_total"] != len(rows):
        raise ValueError("market_observation_total_disagrees")
    refs, hashes, fixtures = {}, set(), {}
    grouped = defaultdict(list)
    counts = Counter()
    for idx, row in enumerate(rows):
        event = _validate_row(row, idx, refs, hashes, fixtures)
        grouped[(event["fixture_id"], event["market_type"],
                 event["bookmaker_provider_id"])].append(event)
        counts[event["market_type"]] += 1
    if (ledger.get("observations_by_market") != {
            kind: counts[kind] for kind in sorted(MARKET_TYPES)}
            or ledger.get("fixtures_with_observations") != len(fixtures)):
        raise ValueError("market_observation_summary_disagrees")
    groups_with_pairs = 0
    unchanged, changed = 0, 0
    skipped_single = 0
    samples = []
    for group_key, events in sorted(grouped.items()):
        events.sort(key=lambda e: (e["observed_local_at"], e["observation_sha256"]))
        by_time = {}
        capture_dirs = set()
        for event in events:
            stamp = event["observed_local_at"]
            if stamp in by_time:
                raise ValueError("duplicated_market_fixture_provider_capture_time")
            if event["capture_dir"] in capture_dirs:
                raise ValueError("same_capture_reused_across_distinct_quote_times")
            by_time[stamp] = event
            capture_dirs.add(event["capture_dir"])
        if len(events) < 2:
            skipped_single += 1
            continue
        first, last = events[0], events[-1]
        if first["competition"] != last["competition"]:
            raise ValueError("market_competition_changed_during_series")
        deltas = {
            side: round(last["prices"][side] - first["prices"][side], 8)
            for side in PRICE_SIDES[first["market_type"]]
        }
        shifted = first["line"] != last["line"]
        price_shifted = any(delta != 0 for delta in deltas.values())
        groups_with_pairs += 1
        if shifted or price_shifted:
            changed += 1
        else:
            unchanged += 1
        if len(samples) < MAX_MOVEMENT_SAMPLES:
            samples.append({
                "fixture_id": first["fixture_id"],
                "market_type": first["market_type"],
                "bookmaker_provider_id": first["bookmaker_provider_id"],
                "provider_source": "ESPN_SCOREBOARD_SINGLE_AGGREGATOR",
                "capture_count": len(events),
                "first_local_capture_utc": first["observed_local_at"].isoformat(),
                "last_local_capture_utc": last["observed_local_at"].isoformat(),
                "first_local_prices": first["prices"],
                "last_local_prices": last["prices"],
                "price_delta_last_minus_first": deltas,
                "first_recorded_line": first["line"],
                "last_recorded_line": last["line"],
                "line_delta": (round(last["line"] - first["line"], 8)
                               if first["line"] is not None else None),
                "locally_observed_change": shifted or price_shifted,
                "first_observation_sha256": first["observation_sha256"],
                "last_observation_sha256": last["observation_sha256"],
                "actual_bookmaker_quote_time_verified": False,
                "official_opening_or_closing_verified": False,
            })
    return {
        "status": "LOCAL_CAPTURE_DELTAS_RESEARCH_UNAUTHENTICATED",
        "schema_version": 1,
        "observations_checked": len(rows),
        "fixtures_checked": len(fixtures),
        "capture_directories_checked": len(refs),
        "fixture_provider_market_groups": len(grouped),
        "groups_with_two_or_more_captures": groups_with_pairs,
        "groups_with_single_capture": skipped_single,
        "groups_with_locally_observed_change": changed,
        "groups_without_locally_observed_change": unchanged,
        "movement_samples_truncated": groups_with_pairs > MAX_MOVEMENT_SAMPLES,
        "movement_samples": samples,
        "local_ledger_hashes_recomputed": True,
        "original_raw_response_bytes_rechecked": False,
        "bookmaker_quote_clock_authenticated": False,
        "market_period_authenticated": False,
        "independent_bookmaker_source_verified": False,
        "actual_opening_closing_prices_verified": False,
        "historical_clv_eligible": False,
        "production_ready": False,
        "interpretation": "Local ESPN aggregator snapshots at different receipt times show only observed numeric changes, not independently authenticated bookmaker odds movement, opening/closing prices, CLV, ROI or model value.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.output.exists():
        print("refusing_to_overwrite_market_movement_audit", file=sys.stderr)
        return 2
    try:
        raw = args.ledger.read_bytes()
        ledger = json.loads(raw)
        report = audit(ledger)
        report["ledger_file_sha256"] = hashlib.sha256(raw).hexdigest()
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
        print(json.dumps({key: report[key] for key in (
            "status", "observations_checked", "fixtures_checked",
            "groups_with_two_or_more_captures",
            "groups_with_locally_observed_change", "production_ready")}))
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print("MARKET_MOVEMENT_AUDIT_BLOCKED: " + str(exc)[:240], file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
