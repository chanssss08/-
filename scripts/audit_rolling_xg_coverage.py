#!/usr/bin/env python3
"""Summarize rolling xG feature coverage without treating it as pre-kickoff verified."""
from __future__ import annotations
import argparse
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

try:
    from scripts.rolling_xg_contract import finite_nonnegative, fixture_identity, history_parameters, provenance
except ModuleNotFoundError:
    from rolling_xg_contract import finite_nonnegative, fixture_identity, history_parameters, provenance

FIELDS = ("home_xg_for_prev", "home_xg_against_prev", "away_xg_for_prev", "away_xg_against_prev")

def valid(value):
    return finite_nonnegative(value)

def summarize(rows):
    if not isinstance(rows, list):
        raise ValueError("rows must be a list of feature records")
    leagues = defaultdict(list)
    errors = [] if rows else [{"row": None, "error": "empty_feature_dataset"}]
    seen = {}
    seen_sources = {}
    eligible = set()
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            errors.append({"row": i, "error": "record_not_object"})
            leagues["unknown"].append((i, row))
            continue
        start_errors = len(errors)
        try:
            day, league, home, away = fixture_identity(row)
            key = (day, league.casefold(), home.casefold(), away.casefold())
            if key in seen:
                errors.append({"row": i, "error": "duplicate_fixture_key"})
                eligible.discard(seen[key])
            else:
                seen[key] = i
        except ValueError:
            errors.append({"row": i, "error": "invalid_fixture_identity_or_calendar_date"})
            day = None
            league = "UNKNOWN"
        try:
            source_id, _ = provenance(row)
            if source_id in seen_sources:
                eligible.discard(seen_sources[source_id])
                errors.append({"row": i, "error": "duplicate_source_match_id"})
            else:
                seen_sources[source_id] = i
        except ValueError:
            errors.append({"row": i, "error": "invalid_declared_provenance"})
        if row.get("feature_policy") != "strictly_earlier_calendar_dates_only":
            errors.append({"row": i, "error": "unexpected_feature_policy"})
        if day is None or row.get("history_cutoff_exclusive") != day:
            errors.append({"row": i, "error": "cutoff_date_mismatch"})
        parameters_valid = True
        try:
            history_parameters(row.get("history_window"), row.get("minimum_history"))
        except ValueError:
            parameters_valid = False
            errors.append({"row": i, "error": "invalid_history_parameters"})
        for side in ("home", "away"):
            count = row.get(side + "_prior_matches")
            if (not parameters_valid or type(count) is not int
                    or not 0 <= count <= row["history_window"]):
                errors.append({"row": i, "error": "invalid_prior_match_count", "side": side})
                continue
            side_values = [row.get(side + "_xg_for_prev"), row.get(side + "_xg_against_prev")]
            if count < row["minimum_history"] and any(value is not None for value in side_values):
                errors.append({"row": i, "error": "features_before_minimum_history", "side": side})
            elif count >= row["minimum_history"] and not all(valid(value) for value in side_values):
                errors.append({"row": i, "error": "ready_history_missing_valid_features", "side": side})
        for field in FIELDS:
            value = row.get(field)
            if value is not None and (not valid(value) or value < 0):
                errors.append({"row": i, "error": "invalid_feature_value", "field": field})
        if len(errors) == start_errors:
            eligible.add(i)
        leagues[league.casefold()].append((i, row))
    def stats(group):
        n = len(group)
        complete = sum(i in eligible and all(valid(r.get(f)) for f in FIELDS) for i, r in group)
        both_ready = sum(i in eligible and r["home_prior_matches"] >= r["minimum_history"]
                         and r["away_prior_matches"] >= r["minimum_history"] for i, r in group)
        return {
            "records": n,
            "all_four_features_complete": complete,
            "all_four_features_coverage": round(complete / n, 6) if n else 0.0,
            "both_teams_min_history_rows": both_ready,
            "both_teams_min_history_coverage": round(both_ready / n, 6) if n else 0.0,
            "null_by_feature": {f: sum(not isinstance(r, dict) or not valid(r.get(f)) for _, r in group) for f in FIELDS},
        }
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "AUDIT_PASS_WITH_LIMITATIONS" if not errors else "AUDIT_FAILED",
        "source_dataset": "understat_rolling_xg_features.jsonl",
        "total": stats(list(enumerate(rows, 1))),
        "by_league": {league: stats(group) for league, group in sorted(leagues.items())},
        "error_count": len(errors),
        "valid_records": len(eligible),
        "error_sample": errors[:20],
        "feature_policy": "strictly earlier calendar dates; same-day fixtures excluded",
        "historical_pre_kickoff_timestamp_verified": False,
        "prediction_engine_integrated": False,
        "interpretation": "Coverage and leakage-policy audit only; not a model backtest or proof of historical pre-kickoff availability."
    }

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="data/matches/understat_rolling_xg_features.jsonl")
    parser.add_argument("--output", default="data/matches/rolling_xg_coverage_audit.json")
    args = parser.parse_args()
    rows = []
    with Path(args.input).open(encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise SystemExit(f"{args.input}:{line_no}: invalid JSON: {exc}") from exc
    report = summarize(rows)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "records": report["total"]["records"],
                      "complete_coverage": report["total"]["all_four_features_coverage"],
                      "error_count": report["error_count"],
                      "historical_pre_kickoff_timestamp_verified": False,
                      "prediction_engine_integrated": False}, indent=2))
    return 0 if report["status"] == "AUDIT_PASS_WITH_LIMITATIONS" else 1

if __name__ == "__main__":
    raise SystemExit(main())
