#!/usr/bin/env python3
"""Build leakage-safe rolling xG features from historical Understat match records.

Only matches on strictly earlier calendar dates are eligible. Same-day records are
excluded because the archive does not guarantee reliable kickoff timestamps.
This is a feature-generation diagnostic; it does not claim the xG was available
to a historical bettor at a verified pre-kickoff timestamp.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

try:
    from scripts.rolling_xg_contract import finite_nonnegative, fixture_identity, history_parameters, identifier, provenance
except ModuleNotFoundError:
    from rolling_xg_contract import finite_nonnegative, fixture_identity, history_parameters, identifier, provenance


def _valid_xg(value: Any) -> bool:
    return finite_nonnegative(value)


def build_features(rows: list[dict[str, Any]], window: int = 5, min_history: int = 3) -> list[dict[str, Any]]:
    history_parameters(window, min_history)
    if not isinstance(rows, list):
        raise ValueError("rows must be a list of match objects")
    normalized = []
    seen = set()
    seen_source_ids = set()
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"row {index}: record must be an object")
        try:
            date, league, home, away = fixture_identity(row)
            source_id, source_url = provenance(row)
            match_id = identifier(row["match_id"]) if row.get("match_id") is not None else source_id
        except ValueError as exc:
            raise ValueError(f"row {index}: {exc}") from exc
        if not (_valid_xg(row.get("home_xg")) and _valid_xg(row.get("away_xg"))):
            raise ValueError(f"row {index}: invalid xG")
        key = (date, league.casefold(), home.casefold(), away.casefold())
        if key in seen:
            raise ValueError(f"duplicate fixture key: {key}")
        seen.add(key)
        if source_id in seen_source_ids:
            raise ValueError(f"row {index}: duplicate source_match_id")
        seen_source_ids.add(source_id)
        normalized_row = {**row, "match_id": match_id, "source_match_id": source_id, "source_url": source_url}
        normalized.append((date, index, normalized_row, league, home, away))

    # A team history is isolated by league to avoid blending competitions.
    histories: dict[tuple[str, str], deque[tuple[float, float, str]]] = defaultdict(lambda: deque(maxlen=window))
    output: list[dict[str, Any] | None] = [None] * len(rows)
    by_date: dict[str, list[tuple[int, dict[str, Any], str, str, str]]] = defaultdict(list)
    for date, index, row, league, home, away in normalized:
        by_date[date].append((index, row, league, home, away))

    for date in sorted(by_date):
        day_rows = by_date[date]
        # Snapshot is taken before processing any match on this date, excluding
        # both the target match and every other same-day match.
        for index, row, league, home, away in day_rows:
            h_hist = list(histories[(league.casefold(), home.casefold())])
            a_hist = list(histories[(league.casefold(), away.casefold())])
            def mean_col(hist: list[tuple[float, float, str]], col: int) -> float | None:
                if len(hist) < min_history:
                    return None
                # Scale before summing so finite inputs cannot overflow in sum.
                largest = max(item[col] for item in hist)
                return round(math.fsum(item[col] / largest for item in hist) / len(hist) * largest, 4) if largest else 0.0
            output[index] = {
                "match_id": row.get("match_id") or row.get("source_match_id"),
                "date": date,
                "league": league,
                "home_team": home,
                "away_team": away,
                "home_xg_for_prev": mean_col(h_hist, 0),
                "home_xg_against_prev": mean_col(h_hist, 1),
                "away_xg_for_prev": mean_col(a_hist, 0),
                "away_xg_against_prev": mean_col(a_hist, 1),
                "home_prior_matches": len(h_hist),
                "away_prior_matches": len(a_hist),
                "history_window": window,
                "minimum_history": min_history,
                "history_cutoff_exclusive": date,
                "feature_policy": "strictly_earlier_calendar_dates_only",
                "source": "Understat",
                "source_match_id": row.get("source_match_id"),
                "source_url": row.get("source_url"),
            }
        # Add today's results only after all same-day features have been made.
        for _, row, league, home, away in day_rows:
            histories[(league.casefold(), home.casefold())].append((float(row["home_xg"]), float(row["away_xg"]), date))
            histories[(league.casefold(), away.casefold())].append((float(row["away_xg"]), float(row["home_xg"]), date))
    return [item for item in output if item is not None]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="data/matches/understat_xg_2018_2026.jsonl")
    parser.add_argument("--output", default="data/matches/understat_rolling_xg_features.jsonl")
    parser.add_argument("--window", type=int, default=5)
    parser.add_argument("--min-history", type=int, default=3)
    args = parser.parse_args()
    source = Path(args.input)
    destination = Path(args.output)
    rows = []
    with source.open(encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise SystemExit(f"{source}:{line_no}: invalid JSON: {exc}") from exc
    if not rows:
        raise SystemExit("No xG records; refusing to overwrite existing rolling features")
    features = build_features(rows, args.window, args.min_history)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8") as handle:
        for row in features:
            handle.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    ready = sum(row["home_xg_for_prev"] is not None and row["away_xg_for_prev"] is not None for row in features)
    print(json.dumps({
        "status": "GENERATED_DIAGNOSTIC_ONLY",
        "input_rows": len(rows),
        "output_rows": len(features),
        "both_teams_min_history_rows": ready,
        "window": args.window,
        "min_history": args.min_history,
        "leakage_policy": "strictly earlier calendar dates; same-day excluded",
        "timestamp_verification": "NOT_ESTABLISHED_BY_DATE_ONLY_ARCHIVE",
        "prediction_engine_integrated": False,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
