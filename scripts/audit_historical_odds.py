#!/usr/bin/env python3
"""Strict structural audit for imported historical football-data.co.uk odds."""
from __future__ import annotations

import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/matches"
ODDS = DATA / "historical_odds_2018_2026.jsonl"
MANIFEST = DATA / "historical_odds_manifest.json"
OUTPUT = DATA / "historical_odds_quality_audit.json"
CLASSES = ("H", "D", "A")
TIMESTAMP_POLICY = "strictly_before_kickoff_consistent_aliases_v1"


def timestamp_aliases(row, keys):
    """Return one UTC instant only if all populated aliases are valid and agree."""
    values = []
    invalid = 0
    for key in keys:
        raw = row.get(key)
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            continue
        try:
            if not isinstance(raw, str):
                raise ValueError("timestamp must be a string")
            value = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError("timestamp must include timezone")
            values.append(value.astimezone(timezone.utc))
        except (TypeError, ValueError, OverflowError):
            invalid += 1
    conflict = len(set(values)) > 1
    return (values[0] if values and not invalid and not conflict else None), invalid, conflict


def valid_price(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and value > 1.0
    )


def audit(rows, manifest):
    blockers, warnings = [], []
    expected_source_count = len(manifest.get("seasons_requested", [])) * len(manifest.get("leagues_requested", {}))
    sources = manifest.get("sources_imported", [])
    if not isinstance(sources, list) or len(sources) != expected_source_count:
        blockers.append(f"source coverage mismatch: expected {expected_source_count}, got {len(sources) if isinstance(sources, list) else 'invalid'}")

    source_total = 0
    seen_source_keys = set()
    for source in sources if isinstance(sources, list) else []:
        if not isinstance(source, dict):
            blockers.append("malformed source manifest entry")
            continue
        key = (source.get("season"), source.get("league"))
        if key in seen_source_keys:
            blockers.append(f"duplicate source manifest key: {key}")
        seen_source_keys.add(key)
        digest = source.get("sha256")
        if source.get("status") != "imported" or not source.get("url") or not isinstance(digest, str) or len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest.lower()):
            blockers.append(f"invalid source metadata: {key}")
        count = source.get("odds_rows_imported")
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            blockers.append(f"invalid source row count: {key}")
        else:
            source_total += count

    if len(rows) != manifest.get("records_imported"):
        blockers.append(f"dataset/manifest count mismatch: data={len(rows)}, manifest={manifest.get('records_imported')}")
    if source_total != len(rows):
        blockers.append(f"source/dataset count mismatch: sources={source_total}, data={len(rows)}")

    seen_ids = set()
    duplicate_ids = 0
    invalid_odds = 0
    invalid_handicap = 0
    handicap_records = 0
    missing_result = 0
    malformed = 0
    rows_with_quote_timestamp = 0
    rows_with_kickoff_timestamp = 0
    rows_with_both_timestamps = 0
    missing_quote_timestamp_rows = 0
    missing_kickoff_timestamp_rows = 0
    verified_pre_kickoff_rows = 0
    quote_after_kickoff = 0
    quote_at_kickoff = conflicting_timestamp_aliases = 0
    invalid_timestamp_pairs = 0
    by_season = Counter()
    by_league = Counter()
    # Report chronology by the actual league/season cohort, not only globally.
    # A complete odds record without quote + kickoff provenance is NOT a
    # historical pre-match market observation.
    chronology_by_cohort = {}
    for i, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            malformed += 1
            continue
        odds_id = row.get("odds_id")
        if not odds_id or odds_id in seen_ids:
            duplicate_ids += 1
        seen_ids.add(odds_id)
        if not row.get("date") or not row.get("season") or not row.get("league") or not row.get("home_team") or not row.get("away_team"):
            malformed += 1
        cohort = (str(row.get("season")), str(row.get("league")))
        cohort_counts = chronology_by_cohort.setdefault(cohort, Counter())
        cohort_counts["records"] += 1
        # The source archive currently has match dates but no per-quote capture
        # timestamp or kickoff timestamp. Never infer either from the import time.
        parsed_quote, invalid_quote, quote_conflict = timestamp_aliases(
            row, ("odds_timestamp_utc", "quote_timestamp_utc", "captured_at_utc"))
        parsed_kickoff, invalid_kickoff, kickoff_conflict = timestamp_aliases(
            row, ("kickoff_utc", "kickoff_timestamp_utc"))
        invalid_timestamp_pairs += invalid_quote + invalid_kickoff
        conflicting_timestamp_aliases += int(quote_conflict or kickoff_conflict)
        missing_quote_timestamp_rows += int(parsed_quote is None and not invalid_quote and not quote_conflict)
        missing_kickoff_timestamp_rows += int(parsed_kickoff is None and not invalid_kickoff and not kickoff_conflict)
        cohort_counts["quote_timestamp_present"] += int(parsed_quote is not None)
        cohort_counts["kickoff_timestamp_present"] += int(parsed_kickoff is not None)
        cohort_counts["missing_quote_timestamp"] += int(parsed_quote is None and not invalid_quote and not quote_conflict)
        cohort_counts["missing_kickoff_timestamp"] += int(parsed_kickoff is None and not invalid_kickoff and not kickoff_conflict)
        cohort_counts["invalid_time_fields"] += invalid_quote + invalid_kickoff
        cohort_counts["conflicting_aliases"] += int(quote_conflict or kickoff_conflict)
        rows_with_quote_timestamp += int(parsed_quote is not None)
        rows_with_kickoff_timestamp += int(parsed_kickoff is not None)
        if parsed_quote is not None and parsed_kickoff is not None:
            rows_with_both_timestamps += 1
            cohort_counts["both_timestamp_fields_present"] += 1
            if parsed_quote > parsed_kickoff:
                quote_after_kickoff += 1
                cohort_counts["quote_after_kickoff"] += 1
            elif parsed_quote == parsed_kickoff:
                quote_at_kickoff += 1
                cohort_counts["quote_at_kickoff"] += 1
            else:
                verified_pre_kickoff_rows += 1
                cohort_counts["declared_quote_before_kickoff"] += 1
        odds = row.get("odds_1x2")
        if not isinstance(odds, dict) or any(not valid_price(odds.get(k)) for k in ("home", "draw", "away")):
            invalid_odds += 1
        handicap = row.get("odds_asian_handicap")
        if handicap is not None:
            line = handicap.get("line_home") if isinstance(handicap, dict) else None
            home_price = handicap.get("home") if isinstance(handicap, dict) else None
            away_price = handicap.get("away") if isinstance(handicap, dict) else None
            valid_line = isinstance(line, (int, float)) and not isinstance(line, bool) and math.isfinite(line) and abs(line) <= 20
            if valid_line and valid_price(home_price) and valid_price(away_price):
                handicap_records += 1
            else:
                invalid_handicap += 1
        result = row.get("result")
        if result not in CLASSES:
            missing_result += 1
        elif row.get("home_goals") is not None and row.get("away_goals") is not None:
            hg, ag = row["home_goals"], row["away_goals"]
            if not isinstance(hg, int) or isinstance(hg, bool) or not isinstance(ag, int) or isinstance(ag, bool) or hg < 0 or ag < 0:
                malformed += 1
            else:
                expected = "H" if hg > ag else "A" if hg < ag else "D"
                if expected != result:
                    blockers.append(f"result/score conflict at record {i}")
        by_season[str(row.get("season"))] += 1
        by_league[str(row.get("league"))] += 1

    if duplicate_ids:
        blockers.append(f"duplicate/missing odds IDs: {duplicate_ids}")
    if invalid_odds:
        blockers.append(f"incomplete or invalid 1X2 prices: {invalid_odds}")
    if invalid_handicap:
        blockers.append(f"incomplete or invalid Asian handicap rows: {invalid_handicap}")
    if malformed:
        blockers.append(f"malformed records: {malformed}")
    if missing_result:
        warnings.append(f"records without valid final result: {missing_result}")
    if manifest.get("timestamped_pre_match_odds_verified") is not True:
        warnings.append("source does not attest reliable timestamped pre-match/closing odds; do not use for CLV or ROI claims")
    if rows_with_quote_timestamp != len(rows) or rows_with_kickoff_timestamp != len(rows):
        warnings.append("per-record quote and kickoff timestamps are incomplete; pre-kickoff availability cannot be verified")
    if invalid_timestamp_pairs:
        warnings.append(f"invalid or timezone-naive timestamp fields: {invalid_timestamp_pairs}")
        blockers.append(f"invalid or timezone-naive timestamp fields: {invalid_timestamp_pairs}")
    if conflicting_timestamp_aliases:
        blockers.append(f"conflicting timestamp aliases: {conflicting_timestamp_aliases}")
    if quote_after_kickoff:
        blockers.append(f"quote timestamps after kickoff: {quote_after_kickoff}")
    if quote_at_kickoff:
        blockers.append(f"quote timestamps at kickoff are not pre-match: {quote_at_kickoff}")

    # Counter leaves absent keys missing. Give every cohort the same stable
    # schema and include explicit zero-eligible counts. No archive supplies
    # independent proof of historical publication times.
    breakdown_fields = ("records", "quote_timestamp_present", "kickoff_timestamp_present",
                        "missing_quote_timestamp", "missing_kickoff_timestamp",
                        "both_timestamp_fields_present", "declared_quote_before_kickoff",
                        "quote_after_kickoff", "quote_at_kickoff",
                        "invalid_time_fields", "conflicting_aliases")
    cohorts = {
        season + "|" + league: {
            **{field: counts[field] for field in breakdown_fields},
            "externally_authenticated_prematch_rows": 0,
            "historical_source_timestamp_authenticated": False,
        }
        for (season, league), counts in sorted(chronology_by_cohort.items())
    }

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "STRUCTURAL_AUDIT_FAILED" if blockers else "STRUCTURAL_AUDIT_PASS_WITH_LIMITATIONS" if warnings else "STRUCTURAL_AUDIT_PASS",
        "records": len(rows),
        "source_files_expected": expected_source_count,
        "source_files_listed": len(sources) if isinstance(sources, list) else 0,
        "source_row_total": source_total,
        "duplicate_or_missing_ids": duplicate_ids,
        "invalid_1x2_rows": invalid_odds,
        "asian_handicap_rows": handicap_records,
        "invalid_asian_handicap_rows": invalid_handicap,
        "malformed_rows": malformed,
        "rows_without_valid_result": missing_result,
        "timestamp_audit": {
            "policy": TIMESTAMP_POLICY,
            "rows_with_quote_timestamp": rows_with_quote_timestamp,
            "rows_with_kickoff_timestamp": rows_with_kickoff_timestamp,
            "rows_with_both_timestamps": rows_with_both_timestamps,
            "missing_quote_timestamp_rows": missing_quote_timestamp_rows,
            "missing_kickoff_timestamp_rows": missing_kickoff_timestamp_rows,
            "verified_pre_kickoff_rows": verified_pre_kickoff_rows,
            # The legacy count above certifies only the *declared ordering* of
            # two timestamps, never externally authenticated availability.
            "declared_quote_before_kickoff_rows": verified_pre_kickoff_rows,
            "externally_authenticated_prematch_rows": 0,
            "historical_source_timestamp_authenticated": False,
            "prematch_evidence_gate": "BLOCKED_UNAUTHENTICATED_HISTORICAL_TIMESTAMPS",
            "by_season_league": cohorts,
            "invalid_or_timezone_naive_timestamp_fields": invalid_timestamp_pairs,
            "quote_after_kickoff_rows": quote_after_kickoff,
            "quote_at_kickoff_rows": quote_at_kickoff,
            "conflicting_timestamp_alias_rows": conflicting_timestamp_aliases,
            "status": "VERIFIED_PRE_KICKOFF" if len(rows) and rows_with_both_timestamps == len(rows) and invalid_timestamp_pairs == 0 and conflicting_timestamp_aliases == 0 and quote_after_kickoff == 0 and quote_at_kickoff == 0 else "NOT_VERIFIABLE",
        },
        "records_by_season": dict(sorted(by_season.items())),
        "records_by_league": dict(sorted(by_league.items())),
        "blockers": sorted(set(blockers)),
        "warnings": sorted(set(warnings)),
        "interpretation": "Structural integrity audit only. The legacy VERIFIED_PRE_KICKOFF label denotes declared timestamp order only and NOT independently authenticated historical market availability. Cohort evidence lists all missing time fields; independently authenticated pre-match rows remain zero. Import time and match date cannot substitute; no closing-odds, profitability or production claims are authorized.",
    }


def main() -> int:
    if not ODDS.exists() or not MANIFEST.exists():
        raise SystemExit("Missing historical odds data or manifest")
    rows = []
    for line_number, line in enumerate(ODDS.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise SystemExit(f"Invalid JSONL at line {line_number}: {exc}") from exc
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    report = audit(rows, manifest)
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("status", "records", "source_files_expected", "source_files_listed", "source_row_total", "duplicate_or_missing_ids", "invalid_1x2_rows", "asian_handicap_rows", "invalid_asian_handicap_rows", "malformed_rows", "rows_without_valid_result", "blockers", "warnings")}, ensure_ascii=False, indent=2))
    # A completed diagnostic should not prevent downstream reports from being generated.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

