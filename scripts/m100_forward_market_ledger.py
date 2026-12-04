"""Persist research-only market observations from ORIGINAL ESPN response bytes.

Never interpret ESPN's field called 'close' as an authenticated closing price.
All timestamp values are LOCAL HTTP capture times, not bookmaker observation
times. No implied bookmaker agreement, value/ROI or live recommendation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.extract_espn_snapshot import extract, instant

SCHEMA_VERSION = 1
MAX_STORED = 50000
MARKET_TYPES = {"moneyline", "total", "pointSpread"}


def canonical(record):
    return json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _bool_false(report, key):
    return report.get(key) is False


def _old_rows(path):
    path = Path(path)
    if not path.exists():
        return []
    obj = json.loads(path.read_bytes())
    if (not isinstance(obj, dict) or obj.get("schema_version") != SCHEMA_VERSION
            or obj.get("status") != "CAPTURED_MARKET_OBSERVATIONS_UNAUTHENTICATED"
            or not _bool_false(obj, "production_ready")
            or not isinstance(obj.get("observations"), list)):
        raise ValueError("invalid_prior_market_ledger")
    rows = obj["observations"]
    if len(rows) > MAX_STORED:
        raise ValueError("prior_market_ledger_oversized")
    ids = set()
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("observation_sha256"), str):
            raise ValueError("invalid_prior_market_observation")
        ident = row["observation_sha256"]
        if ident in ids or ident != digest(canonical({k:v for k,v in row.items() if k != "observation_sha256"})):
            raise ValueError("duplicated_or_modified_prior_market_observation")
        ids.add(ident)
        if (row.get("publisher_observed_at_utc") is not None
                or row.get("period_verified") is not False
                or row.get("production_eligible") is not False
                or row.get("opening_or_closing_verified") is not False):
            raise ValueError("prior_market_ledger_promoted_unverified_prices")
    return rows


def _snapshot(candidate, fixture, capture, book):
    if (book.get("market") not in MARKET_TYPES
            or book.get("market_period") is not None
            or book.get("publisher_observed_at_utc") is not None
            or book.get("production_eligible") is not False
            or book.get("source_snapshot_label") != "close"):
        raise ValueError("unexpected_espn_market_time_or_semantics")
    prices = book.get("decimal_prices")
    if (not isinstance(prices, dict) or
            any(type(v) not in (int, float) or not math.isfinite(v) or not 1 < v < 10001
                for v in prices.values()) or
            set(prices) != ({"home", "draw", "away"} if book["market"] == "moneyline"
                            else {"over", "under"} if book["market"] == "total"
                            else {"home", "away"})):
        raise ValueError("invalid_extracted_market_prices")
    provider = book.get("provider")
    if (not isinstance(provider, dict) or
            any(not isinstance(provider.get(k), str) or not provider[k].strip()
                for k in ("id", "name"))):
        raise ValueError("missing_market_provider_identity")
    start = instant(capture["retrieved_at_utc"])
    kickoff = instant(candidate["kickoff_utc"])
    if start >= kickoff:
        raise ValueError("quote_snapshot_was_captured_after_kickoff")
    for side in ("home", "away"):
        if candidate["teams"][side] != fixture[side + "_team"]:
            raise ValueError("market_quote_fixture_team_identity_mismatch")
    row = {
        "fixture_id": fixture["match_id"],
        "competition": fixture["competition"],
        "kickoff_utc": fixture["kickoff_utc"],
        "home_team_id": fixture["home_team"]["id"],
        "away_team_id": fixture["away_team"]["id"],
        "market_type": book["market"],
        "bookmaker_provider_id": provider["id"],
        "bookmaker_provider_name": provider["name"],
        "provider_source": "ESPN_SCOREBOARD_SINGLE_AGGREGATOR",
        "capture_dir": capture["raw_capture_dir"],
        "capture_retrieved_at_utc": start.isoformat(),
        "raw_body_sha256": capture["raw_body_sha256"],
        "receipt_sha256": capture["receipt_sha256"],
        "extracted_decimal_prices": prices,
        "extracted_side_lines": book.get("side_lines"),
        "original_json_field_label": "close",
        "original_quote_pointers": {
            side: raw["json_pointer"] for side, raw in book.get("raw_sides", {}).items()},
        "publisher_observed_at_utc": None,
        "period_verified": False,
        "opening_or_closing_verified": False,
        "independent_bookmaker_source_verified": False,
        "production_eligible": False,
    }
    row["observation_sha256"] = digest(canonical(row))
    return row


def build(root, *, previous_path=None):
    """Requires a passed audit of the exact original forward index and bytes."""
    root = Path(root)
    index_raw = (root / "forward_index.json").read_bytes()
    index = json.loads(index_raw)
    audit = json.loads((root / "fixture_raw_provenance_audit.json").read_bytes())
    if (not isinstance(index, dict) or index.get("schema_version") != SCHEMA_VERSION
            or not isinstance(index.get("source_captures"), list)
            or not isinstance(index.get("fixtures"), list)
            or not isinstance(audit, dict)
            or audit.get("status") != "LOCAL_RAW_BYTES_VERIFIED_SOURCE_UNAUTHENTICATED"
            or audit.get("source_index_sha256") != digest(index_raw)
            or audit.get("byte_bound_source_captures") != len(index["source_captures"])
            or audit.get("byte_bound_fixtures") != len(index["fixtures"])):
        raise ValueError("current_index_not_original_byte_audited")
    old = _old_rows(previous_path) if previous_path is not None else []
    fixtures = {f["match_id"]: f for f in index["fixtures"]}
    if len(fixtures) != len(index["fixtures"]):
        raise ValueError("duplicate_provider_fixture_identity")
    current, identifiers = [], {r["observation_sha256"] for r in old}
    # Use only the audited capture-directory references, never screenshot odds.
    for capture in index["source_captures"]:
        league = capture["league"]
        reference = capture["raw_capture_dir"]
        if (not isinstance(reference, str) or not reference.startswith("captures/")
                or not isinstance(league, str)):
            raise ValueError("invalid_market_source_capture_reference")
        extracted = extract(root / reference, league)
        if (extracted["source_body_sha256"] != capture["raw_body_sha256"]
                or extracted["source_receipt_sha256"] != capture["receipt_sha256"]
                or instant(extracted["retrieved_at_utc"]) != instant(capture["retrieved_at_utc"])):
            raise ValueError("market_original_byte_identity_mismatch")
        for candidate in extracted["records"]:
            fixture = fixtures.get(candidate["match_id"])
            if fixture is None:
                continue
            if (candidate["competition"] != fixture["competition"]
                    or instant(candidate["kickoff_utc"]) != instant(fixture["kickoff_utc"])
                    or not any(r.get("raw_capture_dir") == reference for r in fixture["observations"])):
                raise ValueError("quote_attached_to_wrong_fixture_or_capture")
            for book in candidate.get("markets", []):
                row = _snapshot(candidate, fixture, capture, book)
                if row["observation_sha256"] not in identifiers:
                    identifiers.add(row["observation_sha256"])
                    current.append(row)
    observations = sorted(old + current, key=lambda r: (
        r["capture_retrieved_at_utc"], r["fixture_id"],
        r["market_type"], r["bookmaker_provider_id"], r["observation_sha256"]))
    if len(observations) > MAX_STORED:
        raise ValueError("market_observation_ledger_capacity_exceeded_without_safe_archival")
    market_counts = {name: sum(x["market_type"] == name for x in observations) for name in sorted(MARKET_TYPES)}
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "CAPTURED_MARKET_OBSERVATIONS_UNAUTHENTICATED",
        "current_forward_index_sha256": digest(index_raw),
        "source_byte_audit_status": audit["status"],
        "observations_added_this_capture": len(current),
        "observations_total": len(observations),
        "fixtures_with_observations": len(set(x["fixture_id"] for x in observations)),
        "observations_by_market": market_counts,
        "observations": observations,
        "source_timestamp_semantics": "LOCAL_CAPTURE_TIME_NOT_BOOKMAKER_QUOTE_TIME",
        "field_named_close_is_not_certified_closing_price": True,
        "true_opening_latest_quote_verified": False,
        "independent_bookmaker_consensus_verified": False,
        "historical_clv_eligible": False,
        "production_ready": False,
        "interpretation": "Byte-bound ESPN locally captured price candidates; not independently timed or bookmaker-authenticated and not sufficient for market movement, CLV or value recommendations.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        print("refusing to overwrite the market observation output", file=sys.stderr)
        return 2
    try:
        report = build(args.root, previous_path=args.previous)
        args.output.write_bytes(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False).encode() + b"\n")
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        print("MARKET_CAPTURE_BLOCKED: " + str(exc)[:200], file=sys.stderr)
        return 2
    print(json.dumps({key: report[key] for key in (
        "status", "observations_added_this_capture", "observations_total",
        "fixtures_with_observations", "production_ready")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
