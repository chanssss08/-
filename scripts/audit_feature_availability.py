#!/usr/bin/env python3
"""Audit availability of pre-match prediction features in imported historical results.

A result-only dataset is useful for descriptive statistics and score-based baselines,
but must not be treated as containing odds, xG, lineups, or injury data.
"""
from __future__ import annotations
import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/matches/openfootball_2018_2025.jsonl"
ODDS_DATA = ROOT / "data/matches/historical_odds_2018_2026.jsonl"
XG_DATA = ROOT / "data/matches/understat_xg_2018_2026.jsonl"
XG_JOIN_AUDIT = ROOT / "data/matches/understat_xg_join_audit.json"
OUT = ROOT / "data/matches/feature_availability_audit.json"
REQUIRED_RESULT_FIELDS = (
    "match_id", "date", "season", "league", "home_team", "away_team",
    "home_goals", "away_goals", "result",
)
PREMATCH_FEATURE_GROUPS = {
    "1x2_odds": ("home_odds", "draw_odds", "away_odds"),
    "asian_handicap_odds": ("handicap_line", "home_handicap_odds", "away_handicap_odds"),
    "over_under_odds": ("over_under_line", "over_odds", "under_odds"),
    "xg": ("home_xg", "away_xg"),
    "lineups": ("home_lineup", "away_lineup"),
    "injuries": ("home_injuries", "away_injuries"),
}


def prematch_feature_summary(archived_groups):
    """Archive coverage cannot establish historical pre-kickoff availability."""
    summary = {}
    for group, archived in archived_groups.items():
        count = archived["complete_rows"]
        status = ("NOT_AVAILABLE" if not count else "POST_MATCH_MEASUREMENT_ONLY"
                  if group == "xg" else "NOT_VERIFIED_FOR_PREMATCH")
        summary[group] = {
            "fields": list(archived["fields"]),
            "source_dataset": archived["source_dataset"],
            "records_checked": archived["records_checked"],
            "complete_rows": 0,
            "coverage": 0.0,
            "status": status,
            "archived_complete_rows": count,
            "archived_coverage": archived["coverage"],
            "pre_kickoff_availability_verified": False,
            "reason": ("Understat target-match xG measures the completed match; derive strictly prior-match features separately."
                       if group == "xg" else "Archive value coverage does not prove field-level availability before kickoff."),
        }
    return summary

def main() -> int:
    if not DATA.exists():
        raise SystemExit("Missing imported JSONL dataset")
    total = 0
    field_present = Counter()
    field_non_null = Counter()
    schema_counts = Counter()
    complete_group_rows = Counter()
    errors = []
    with DATA.open(encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                errors.append({"line": line_no, "error": str(exc)})
                continue
            total += 1
            schema_counts[tuple(sorted(row.keys()))] += 1
            for field in REQUIRED_RESULT_FIELDS:
                if field in row:
                    field_present[field] += 1
                if row.get(field) is not None:
                    field_non_null[field] += 1
            for group, fields in PREMATCH_FEATURE_GROUPS.items():
                if all(row.get(field) is not None for field in fields):
                    complete_group_rows[group] += 1
                for field in fields:
                    if field in row:
                        field_present[field] += 1
                    if row.get(field) is not None:
                        field_non_null[field] += 1

    result_fields = {
        field: {"present": field_present[field], "non_null": field_non_null[field],
                "coverage": round(field_non_null[field] / total, 6) if total else 0}
        for field in REQUIRED_RESULT_FIELDS
    }
    feature_groups = {}
    # Results-only fields are audited against the results archive; market fields
    # must be audited against the separate historical odds archive, not mislabeled
    # absent merely because OpenFootball contains scores and fixtures only.
    for group, fields in PREMATCH_FEATURE_GROUPS.items():
        if group in ("1x2_odds", "asian_handicap_odds", "over_under_odds") and ODDS_DATA.exists():
            continue
        non_null_counts = {field: field_non_null[field] for field in fields}
        complete_rows = complete_group_rows[group]
        any_values = any(non_null_counts.values())
        feature_groups[group] = {
            "fields": list(fields), "source_dataset": DATA.name,
            "records_checked": total, "non_null_by_field": non_null_counts,
            "complete_rows": complete_rows,
            "coverage": round(complete_rows / total, 6) if total else 0.0,
            "status": "AVAILABLE" if complete_rows else "PARTIAL" if any_values else "NOT_AVAILABLE",
        }

    if ODDS_DATA.exists():
        odds_total = 0
        odds_non_null = Counter()
        odds_complete = Counter()
        odds_errors = []
        with ODDS_DATA.open(encoding="utf-8") as odds_file:
            for line_no, line in enumerate(odds_file, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as exc:
                    odds_errors.append({"line": line_no, "error": str(exc)})
                    continue
                odds_total += 1
                market = row.get("odds_1x2") if isinstance(row, dict) else None
                prices = [market.get(k) for k in ("home", "draw", "away")] if isinstance(market, dict) else []
                if len(prices) == 3:
                    for field, value in zip(PREMATCH_FEATURE_GROUPS["1x2_odds"], prices):
                        if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 1:
                            odds_non_null[field] += 1
                    if all(isinstance(v, (int, float)) and not isinstance(v, bool) and v > 1 for v in prices):
                        odds_complete["1x2_odds"] += 1
                handicap = row.get("odds_asian_handicap") if isinstance(row, dict) else None
                hline = handicap.get("line_home") if isinstance(handicap, dict) else None
                hhome = handicap.get("home") if isinstance(handicap, dict) else None
                haway = handicap.get("away") if isinstance(handicap, dict) else None
                for field, value in zip(PREMATCH_FEATURE_GROUPS["asian_handicap_odds"], (hline, hhome, haway)):
                    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
                        odds_non_null[field] += 1
                if (
                    isinstance(hline, (int, float)) and not isinstance(hline, bool) and math.isfinite(hline) and abs(hline) <= 20
                    and isinstance(hhome, (int, float)) and not isinstance(hhome, bool) and math.isfinite(hhome) and hhome > 1
                    and isinstance(haway, (int, float)) and not isinstance(haway, bool) and math.isfinite(haway) and haway > 1
                ):
                    odds_complete["asian_handicap_odds"] += 1

                totals = row.get("odds_over_under_2_5") if isinstance(row, dict) else None
                over = totals.get("over_2_5") if isinstance(totals, dict) else None
                under = totals.get("under_2_5") if isinstance(totals, dict) else None
                line_value = 2.5 if isinstance(totals, dict) and over is not None and under is not None else None
                for field, value in zip(PREMATCH_FEATURE_GROUPS["over_under_odds"], (line_value, over, under)):
                    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 1:
                        odds_non_null[field] += 1
                if line_value is not None and all(isinstance(v, (int, float)) and not isinstance(v, bool) and v > 1 for v in (over, under)):
                    odds_complete["over_under_odds"] += 1
        for group in ("1x2_odds", "asian_handicap_odds", "over_under_odds"):
            fields = PREMATCH_FEATURE_GROUPS[group]
            complete_rows = odds_complete[group]
            counts = {field: odds_non_null[field] for field in fields}
            any_values = any(counts.values())
            feature_groups[group] = {
                "fields": list(fields), "source_dataset": ODDS_DATA.name,
                "records_checked": odds_total, "non_null_by_field": counts,
                "complete_rows": complete_rows,
                "coverage": round(complete_rows / odds_total, 6) if odds_total else 0.0,
                "status": "AVAILABLE" if complete_rows else "PARTIAL" if any_values else "NOT_AVAILABLE",
                "parse_error_count": len(odds_errors),
            }
        errors.extend([{"dataset": ODDS_DATA.name, **item} for item in odds_errors])
    # xG is imported separately from Understat; audit that archive directly rather
    # than falsely reporting zero coverage from the results-only fixture file.
    xg_summary = {
        "fields": ["home_xg", "away_xg"],
        "source_dataset": XG_DATA.name,
        "records_checked": 0,
        "non_null_by_field": {"home_xg": 0, "away_xg": 0},
        "complete_rows": 0,
        "coverage": 0.0,
        "status": "NOT_AVAILABLE",
        "source": "Understat",
    }
    if XG_DATA.exists():
        xg_total = 0
        xg_complete = 0
        xg_errors = []
        xg_ids = set()
        with XG_DATA.open(encoding="utf-8") as xg_file:
            for line_no, line in enumerate(xg_file, 1):
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as exc:
                    xg_errors.append({"dataset": XG_DATA.name, "line": line_no, "error": str(exc)})
                    continue
                xg_total += 1
                if isinstance(row, dict):
                    for field in ("home_xg", "away_xg"):
                        value = row.get(field)
                        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
                            xg_summary["non_null_by_field"][field] += 1
                    valid = all(
                        isinstance(row.get(field), (int, float))
                        and not isinstance(row.get(field), bool)
                        and math.isfinite(row[field]) and row[field] >= 0
                        for field in ("home_xg", "away_xg")
                    )
                    if valid and row.get("source") == "Understat" and row.get("source_match_id") and row.get("source_url"):
                        xg_complete += 1
                    elif valid:
                        xg_errors.append({"dataset": XG_DATA.name, "line": line_no, "error": "missing source provenance"})
                    source_id = row.get("source_match_id")
                    if source_id:
                        if source_id in xg_ids:
                            xg_errors.append({"dataset": XG_DATA.name, "line": line_no, "error": "duplicate source_match_id"})
                        xg_ids.add(source_id)
                else:
                    xg_errors.append({"dataset": XG_DATA.name, "line": line_no, "error": "row is not an object"})
        xg_summary.update({
            "records_checked": xg_total,
            "complete_rows": xg_complete,
            # A ratio of *archive rows* to result rows can exceed 100% when
            # the xG archive covers extra seasons. It is archive density, NOT
            # coverage: use the archive itself as denominator, and separately
            # report the exact-identity join coverage of historical results.
            "coverage": round(xg_complete / xg_total, 6) if xg_total else 0.0,
            "archive_row_completeness": round(xg_complete / xg_total, 6) if xg_total else 0.0,
            "archive_to_result_row_ratio_not_coverage": round(xg_complete / total, 6) if total else None,
            "coverage_denominator": "xg_archive_rows",
            "status": "AVAILABLE" if xg_complete else "PARTIAL" if xg_total else "NOT_AVAILABLE",
            "parse_error_count": len(xg_errors),
            "unique_source_match_ids": len(xg_ids),
        })
        errors.extend(xg_errors)
        if XG_JOIN_AUDIT.exists():
            try:
                join_audit = json.loads(XG_JOIN_AUDIT.read_text(encoding="utf-8"))
                xg_summary["exact_fixture_key_matches"] = join_audit.get("exact_fixture_key_matches", 0)
                xg_summary["matched_result_coverage"] = join_audit.get("matched_result_coverage", 0.0)
                xg_summary["matched_result_coverage_denominator"] = "historical_result_rows"
                xg_summary["matched_result_coverage_is_prematch"] = False
                xg_summary["coverage_by_league"] = join_audit.get("coverage_by_league", {})
            except (OSError, json.JSONDecodeError) as exc:
                errors.append({"dataset": XG_JOIN_AUDIT.name, "error": f"invalid join audit: {exc}"})
                xg_summary["join_audit_status"] = "INVALID"
    feature_groups["xg"] = xg_summary

    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset": DATA.name,
        "odds_dataset": ODDS_DATA.name if ODDS_DATA.exists() else None,
        "xg_dataset": XG_DATA.name if XG_DATA.exists() else None,
        "records_checked": total,
        "distinct_row_schemas": len(schema_counts),
        "most_common_schema_fields": list(schema_counts.most_common(1)[0][0]) if schema_counts else [],
        "result_field_coverage": result_fields,
        "feature_availability_schema_version": 2,
        "archived_feature_groups": feature_groups,
        "pre_match_feature_groups": prematch_feature_summary(feature_groups),
        "historical_pre_kickoff_availability_verified": False,
        "parse_error_count": len(errors),
        "parse_errors_sample": errors[:20],
        "status": "FAIL" if errors or total == 0 else "RESULTS_ONLY_LIMITED_FOR_PREDICTION",
        "interpretation": (
            "The results archive contains completed scores and fixture metadata. 1X2 and over/under "
            "coverage, when an odds archive exists, is measured separately against that archive. "
            "Archive coverage is reported in archived_feature_groups and must not be interpreted as pre-match availability. "
            "Understat target-match xG is a post-match measurement, not that fixture's pre-match input. "
            "xG archive-row completeness and exact-fixture match coverage have different denominators; archive-to-results density is not coverage. " 
            "Strictly prior-match rolling xG remains a separate diagnostic and requires historical availability evidence. "
            "Any result-only baseline must be time-split and labelled as limited."
        ),
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": report["status"], "records_checked": total,
        "distinct_row_schemas": len(schema_counts),
        "result_field_coverage": result_fields,
        "archived_feature_groups": feature_groups,
        "pre_match_feature_groups": report["pre_match_feature_groups"],
        "parse_error_count": len(errors),
    }, ensure_ascii=False, indent=2))
    return 1 if errors or total == 0 else 0

if __name__ == "__main__":
    raise SystemExit(main())

