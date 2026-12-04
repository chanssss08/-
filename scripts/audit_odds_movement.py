#!/usr/bin/env python3
"""M99.7.4 odds-snapshot audit.

This tool does not infer opening/closing prices from untimestamped odds. It reports
coverage and only computes movement for records with explicit, parseable snapshot
timestamps and stable fixture identity. It is an audit, not a betting signal.
"""
from __future__ import annotations
import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/matches"
INPUT = DATA / "historical_odds_2018_2026.jsonl"
OUTPUT = DATA / "odds_snapshot_movement_audit.json"
TIME_KEYS = ("snapshot_timestamp", "odds_timestamp", "captured_at", "timestamp")
FIXTURE_KEYS = ("season", "league", "date", "home_team", "away_team")


def parse_timestamp(value):
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    try:
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        parsed = datetime.fromisoformat(raw)
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None


def valid_price(value):
    try:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 1
    except OverflowError:
        return False


def fixture_key(row):
    if not isinstance(row, dict) or any(not isinstance(row.get(k), str) or not row[k].strip() for k in FIXTURE_KEYS):
        return None
    return tuple(row[k].strip().casefold() for k in FIXTURE_KEYS)


def snapshot_time_detail(row):
    """Supported timestamp aliases must all describe one observation instant.

    Empty aliases are absent; any populated invalid alias rejects the row.
    These fields are treated as aliases, not observation/retrieval pairs.
    """
    parsed = []
    for key in TIME_KEYS:
        raw = row.get(key)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            continue
        value = parse_timestamp(raw)
        if value is None:
            return None, None, "invalid"
        parsed.append((value, key))
    if not parsed:
        return None, None, "missing"
    if any(value != parsed[0][0] for value, _ in parsed):
        return None, None, "conflicting"
    return parsed[0][0], parsed[0][1], None


def snapshot_time(row):
    stamp, key, _ = snapshot_time_detail(row)
    return stamp, key


def quote_source(row, odds):
    """Keep provider identity separate from bookmaker/aggregate price identity."""
    values = (row.get("source"), odds.get("source"))
    if any(not isinstance(value, str) or not value.strip() for value in values):
        return None
    return tuple(value.strip().casefold() for value in values)


def audit(rows):
    groups = defaultdict(list)
    timestamped = missing_identity = invalid_prices = 0
    duplicate_snapshots = conflicting_series = missing_source = 0
    conflicting_fixture_keys = set()
    timestamp_field_counts = defaultdict(int)
    timestamp_rejections = defaultdict(int)
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        key = fixture_key(row)
        if key is None:
            missing_identity += 1
            continue
        stamp, stamp_key, time_issue = snapshot_time_detail(row)
        if stamp is None:
            timestamp_rejections[time_issue] += 1
            continue
        timestamped += 1
        timestamp_field_counts[stamp_key] += 1
        odds = row.get("odds_1x2")
        if not isinstance(odds, dict) or any(not valid_price(odds.get(k)) for k in ("home", "draw", "away")):
            invalid_prices += 1
            continue
        source = quote_source(row, odds)
        if source is None:
            missing_source += 1
            continue
        groups[(key, source)].append((stamp, index, odds, row.get("odds_id")))
    movements = []
    for (key, source), snapshots in sorted(groups.items()):
        snapshots.sort(key=lambda item: (item[0], item[1]))
        unique = {}
        conflict = False
        for snapshot in snapshots:
            previous = unique.get(snapshot[0])
            if previous is None:
                unique[snapshot[0]] = snapshot
            elif any(previous[2][side] != snapshot[2][side] for side in ("home", "draw", "away")):
                conflict = True
            else:
                duplicate_snapshots += 1
        if conflict:
            conflicting_series += 1
            conflicting_fixture_keys.add(key)
            continue
        snapshots = list(unique.values())
        if len(snapshots) < 2:
            continue
        first, last = snapshots[0], snapshots[-1]
        movements.append({
            "fixture": dict(zip(FIXTURE_KEYS, key)),
            "quote_source": {"provider": source[0], "price_source": source[1]},
            "snapshot_count": len(snapshots),
            "first_timestamp_utc": first[0].isoformat(),
            "last_timestamp_utc": last[0].isoformat(),
            "first_odds_id": first[3],
            "last_odds_id": last[3],
            "first_1x2": first[2],
            "last_1x2": last[2],
            "decimal_change": {k: round(last[2][k] - first[2][k], 4) for k in ("home", "draw", "away")},
        })
    status = "TIMESTAMPED_MOVEMENT_AUDIT_AVAILABLE" if timestamped and movements else "NO_VERIFIABLE_MOVEMENT_SERIES"
    warnings = []
    if not timestamped:
        warnings.append("No consistent valid timezone-aware snapshot timestamp was found; opening/closing odds, CLV, and time-ordered movement remain unverified.")
    elif not movements:
        warnings.append("Timestamped rows exist, but no conflict-free fixture has valid 1X2 snapshots at two distinct times.")
    if conflicting_series:
        warnings.append("Source series with different 1X2 prices at the same instant were excluded; other sources remain independent.")
    if missing_source:
        warnings.append("Timestamped valid-price rows missing provider or price-source identity were excluded from movement series.")
    if timestamp_rejections["invalid"] or timestamp_rejections["conflicting"]:
        warnings.append("Rows with invalid or conflicting populated timestamp aliases were excluded; no fallback timestamp was substituted.")
    warnings.append("Snapshot timestamps are syntactically checked only; source provenance and pre-kickoff semantics require independent attestation.")
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "schema_version": "M99.7.4",
        "status": status,
        "input_rows": len(rows),
        "timestamped_rows": timestamped,
        "timestamp_coverage": round(timestamped / len(rows), 6) if rows else 0.0,
        "timestamp_fields": dict(sorted(timestamp_field_counts.items())),
        "rows_missing_snapshot_timestamp": timestamp_rejections["missing"],
        "rows_with_invalid_timestamp_fields": timestamp_rejections["invalid"],
        "rows_with_conflicting_timestamp_fields": timestamp_rejections["conflicting"],
        "rows_missing_fixture_identity": missing_identity,
        "timestamped_rows_with_invalid_1x2": invalid_prices,
        "duplicate_snapshots_ignored": duplicate_snapshots,
        "fixtures_with_conflicting_snapshots": len(conflicting_fixture_keys),
        "source_series_with_conflicting_snapshots": conflicting_series,
        "timestamped_rows_missing_quote_source": missing_source,
        "source_series_with_two_or_more_valid_snapshots": len(movements),
        "fixtures_with_two_or_more_valid_snapshots": len({tuple(m["fixture"][k] for k in FIXTURE_KEYS) for m in movements}),
        "movement_samples": movements[:500],
        "warnings": warnings,
        "production_ready": False,
        "interpretation": "Audit only. No timestamped movement evidence is not equivalent to zero movement; it means movement cannot be measured from this archive."
    }


def main():
    if not INPUT.exists():
        raise SystemExit(f"Missing odds archive: {INPUT}")
    rows = []
    for number, line in enumerate(INPUT.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"Invalid JSONL at line {number}: {exc}") from exc
    report = audit(rows)
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("schema_version", "status", "input_rows", "timestamped_rows", "timestamp_coverage", "fixtures_with_two_or_more_valid_snapshots", "warnings", "production_ready")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

