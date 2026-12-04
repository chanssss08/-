#!/usr/bin/env python3
"""Audit historical Asian handicap settlement with quarter-line and push handling.

Archived prices are not verified as timestamped pre-match/closing odds. Results
are therefore a mechanical settlement diagnostic, not a deployable ROI claim.
"""
from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

try:
    from scripts.backtest_market_odds import fixture_identity_key, fixture_key, normalize_team
except ModuleNotFoundError:
    from backtest_market_odds import fixture_identity_key, fixture_key, normalize_team

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/matches"
RESULTS = DATA / "openfootball_2018_2025.jsonl"
ODDS = DATA / "historical_odds_2018_2026.jsonl"
OUT = DATA / "asian_handicap_market_backtest.json"


def valid_price(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 1.0


def handicap_components(line):
    """Return one line for half/whole handicaps, or two adjacent half-lines for quarter lines."""
    if not isinstance(line, (int, float)) or isinstance(line, bool) or not math.isfinite(line) or abs(line) > 20:
        return None
    doubled = line * 2
    if math.isclose(doubled, round(doubled), abs_tol=1e-8):
        return [round(doubled / 2, 4)]
    quarter = line * 4
    if not math.isclose(quarter, round(quarter), abs_tol=1e-8) or int(round(quarter)) % 2 == 0:
        return None
    lower = math.floor(doubled + 1e-9) / 2
    upper = math.ceil(doubled - 1e-9) / 2
    return [round(lower, 4), round(upper, 4)]


def settle_leg(goal_margin, line, price):
    adjusted = goal_margin + line
    if adjusted > 1e-9:
        return "win", price - 1.0
    if adjusted < -1e-9:
        return "loss", -1.0
    return "push", 0.0


def settle_handicap(home_goals, away_goals, line_home, price_home, price_away):
    """Return per-unit home/away net profit; quarter-lines split stake equally."""
    components = handicap_components(line_home)
    if components is None or not valid_price(price_home) or not valid_price(price_away):
        return None
    margin = home_goals - away_goals
    home_legs = [settle_leg(margin, line, price_home) for line in components]
    away_legs = [settle_leg(-margin, -line, price_away) for line in components]
    home_profit = sum(profit for _, profit in home_legs) / len(home_legs)
    away_profit = sum(profit for _, profit in away_legs) / len(away_legs)
    home_labels = [label for label, _ in home_legs]
    if all(label == "win" for label in home_labels):
        outcome = "win"
    elif "win" in home_labels and "push" in home_labels:
        outcome = "half_win"
    elif all(label == "push" for label in home_labels):
        outcome = "push"
    elif "loss" in home_labels and "push" in home_labels:
        outcome = "half_loss"
    else:
        outcome = "loss"
    return {
        "home_profit_per_unit": round(home_profit, 6),
        "away_profit_per_unit": round(away_profit, 6),
        "home_settlement": outcome,
        "home_leg_settlements": home_labels,
    }


def unmatched_team_audit(unmatched_rows):
    grouped = defaultdict(Counter)
    for row in unmatched_rows:
        for side in ("home", "away"):
            raw = str(row.get(f"{side}_team") or "").strip()
            if raw:
                grouped[(str(row.get("season") or ""), str(row.get("league") or ""), side, normalize_team(raw))][raw] += 1
    return [
        {"season": season, "league": league, "side": side, "normalized_name": normalized,
         "source_names": [{"name": name, "unmatched_occurrences": count}
                          for name, count in sorted(names.items(), key=lambda item: (-item[1], item[0]))]}
        for (season, league, side, normalized), names in sorted(grouped.items())
    ]


def backtest(results, odds_rows):
    index, identity_index = defaultdict(list), defaultdict(list)
    for row in results:
        index[fixture_key(row)].append(row)
        identity_index[fixture_identity_key(row)].append(row)
    eligible = []
    for row in odds_rows:
        handicap = row.get("odds_asian_handicap")
        if not isinstance(handicap, dict) or handicap_components(handicap.get("line_home")) is None:
            continue
        if valid_price(handicap.get("home")) and valid_price(handicap.get("away")):
            eligible.append(row)
    scored, unmatched, ambiguous, invalid_scores, date_mismatch_joins = [], [], [], [], []
    for row in eligible:
        candidates = index.get(fixture_key(row), [])
        exact_date = bool(candidates)
        if not candidates:
            candidates = identity_index.get(fixture_identity_key(row), [])
        if not candidates:
            unmatched.append({key: row.get(key) for key in
                              ("odds_id", "date", "season", "league", "home_team", "away_team")})
            continue
        if len(candidates) != 1:
            ambiguous.append({"odds_id": row.get("odds_id"), "candidate_count": len(candidates),
                              "date": row.get("date"), "season": row.get("season"),
                              "league": row.get("league"), "home_team": row.get("home_team"),
                              "away_team": row.get("away_team")})
            continue
        result = candidates[0]
        if not exact_date:
            date_mismatch_joins.append({
                "odds_id": row.get("odds_id"), "odds_date": row.get("date"),
                "result_date": result.get("date"), "season": row.get("season"),
                "league": row.get("league"), "home_team": row.get("home_team"),
                "away_team": row.get("away_team"), "match_id": result.get("match_id"),
            })
        hg, ag = result.get("home_goals"), result.get("away_goals")
        if not isinstance(hg, int) or isinstance(hg, bool) or hg < 0 or not isinstance(ag, int) or isinstance(ag, bool) or ag < 0:
            invalid_scores.append(row.get("odds_id"))
            continue
        handicap = row["odds_asian_handicap"]
        settlement = settle_handicap(hg, ag, handicap["line_home"], handicap["home"], handicap["away"])
        if settlement is None:
            continue
        scored.append({
            "odds_id": row.get("odds_id"), "match_id": result.get("match_id"),
            "date": result.get("date"), "odds_date": row.get("date"),
            "season": result.get("season"), "league": result.get("league"),
            "line_home": handicap["line_home"], "home_goals": hg, "away_goals": ag,
            "home_price": handicap["home"], "away_price": handicap["away"],
            "odds_source": handicap.get("source", "unknown"),
            "join_method": "exact_date" if exact_date else "identity_without_date",
            **settlement,
        })
    return {
        "eligible_odds_rows": len(eligible), "scored_rows": scored,
        "unmatched_odds_count": len(unmatched), "ambiguous_odds_count": len(ambiguous),
        "invalid_score_count": len(invalid_scores), "date_mismatch_join_count": len(date_mismatch_joins),
        "unmatched_odds_sample": unmatched[:100], "unmatched_team_name_audit": unmatched_team_audit(unmatched),
        "ambiguous_odds_sample": ambiguous[:100], "date_mismatch_join_sample": date_mismatch_joins[:100],
    }


def metrics(rows):
    if not rows:
        return {"matches": 0, "home_net_units": 0.0, "away_net_units": 0.0, "home_yield_per_unit_staked": None, "away_yield_per_unit_staked": None, "settlements": {}}
    home_profit = sum(row["home_profit_per_unit"] for row in rows)
    away_profit = sum(row["away_profit_per_unit"] for row in rows)
    counts = Counter(row["home_settlement"] for row in rows)
    return {
        "matches": len(rows),
        "home_net_units": round(home_profit, 4),
        "away_net_units": round(away_profit, 4),
        "home_yield_per_unit_staked": round(home_profit / len(rows), 6),
        "away_yield_per_unit_staked": round(away_profit / len(rows), 6),
        "settlements": dict(sorted(counts.items())),
    }


def main():
    if not RESULTS.exists() or not ODDS.exists():
        raise SystemExit("Missing results or historical odds archive")
    results = [json.loads(line) for line in RESULTS.read_text(encoding="utf-8").splitlines() if line.strip()]
    odds_rows = [json.loads(line) for line in ODDS.read_text(encoding="utf-8").splitlines() if line.strip()]
    joined = backtest(results, odds_rows)
    rows = joined.pop("scored_rows")
    if not rows:
        raise SystemExit("No valid Asian handicap rows could be joined")
    by_season = {key: metrics([row for row in rows if row["season"] == key]) for key in sorted({r["season"] for r in rows})}
    by_league = {key: metrics([row for row in rows if row["league"] == key]) for key in sorted({r["league"] for r in rows})}
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "ASIAN_HANDICAP_SETTLEMENT_DIAGNOSTIC_UNVERIFIED_ODDS_TIMESTAMPS_NOT_PROFITABILITY_VALIDATION",
        "results_records": len(results),
        "odds_records": len(odds_rows),
        "eligible_asian_handicap_odds_rows": joined["eligible_odds_rows"],
        "unique_valid_matches_scored": len(rows),
        "match_join_coverage_of_eligible_handicap_rows": round(len(rows) / joined["eligible_odds_rows"], 6) if joined["eligible_odds_rows"] else 0.0,
        "settlement_metrics": metrics(rows),
        "metrics_by_season": by_season,
        "metrics_by_league": by_league,
        "unmatched_odds_count": joined["unmatched_odds_count"],
        "ambiguous_odds_count": joined["ambiguous_odds_count"],
        "invalid_score_count": joined["invalid_score_count"],
        "unmatched_odds_sample": joined["unmatched_odds_sample"],
        "unmatched_team_name_audit": joined["unmatched_team_name_audit"],
        "ambiguous_odds_sample": joined["ambiguous_odds_sample"],
        "date_mismatch_join_count": joined["date_mismatch_join_count"],
        "date_mismatch_join_sample": joined["date_mismatch_join_sample"],
        "interpretation": "Quarter Asian handicap lines are split into adjacent half-lines; push, half-win, and half-loss are settled explicitly. Since source odds are not verified as timestamped pre-match or closing prices, yields are retrospective arithmetic diagnostics only, not evidence of a repeatable betting strategy or full-M99 performance.",
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("status", "eligible_asian_handicap_odds_rows", "unique_valid_matches_scored", "match_join_coverage_of_eligible_handicap_rows", "settlement_metrics", "unmatched_odds_count", "ambiguous_odds_count", "date_mismatch_join_count")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
