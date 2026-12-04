#!/usr/bin/env python3
"""Backtest archived over/under 2.5 market probabilities against completed results."""
from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

try:
    from scripts.backtest_market_odds import fixture_identity_key, fixture_key
except ModuleNotFoundError:  # direct execution as `python scripts/backtest_over_under.py`
    from backtest_market_odds import fixture_identity_key, fixture_key

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/matches"
RESULTS = DATA / "openfootball_2018_2025.jsonl"
ODDS = DATA / "historical_odds_2018_2026.jsonl"
OUT = DATA / "over_under_market_backtest.json"


def valid_price(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 1.0


def over_under_probabilities(prices):
    if not isinstance(prices, dict):
        return None
    over, under = prices.get("over_2_5"), prices.get("under_2_5")
    if not valid_price(over) or not valid_price(under):
        return None
    inv_over, inv_under = 1.0 / over, 1.0 / under
    total = inv_over + inv_under
    if not math.isfinite(total) or total <= 0:
        return None
    return {"over": inv_over / total, "under": inv_under / total}


def binary_metrics(rows):
    if not rows:
        return {"matches": 0, "log_loss": None, "brier_score": None, "over_rate": None}
    n = len(rows)
    eps = 1e-15
    return {
        "matches": n,
        "log_loss": round(sum(-math.log(max(eps, r["p_over"])) if r["actual_over"] else -math.log(max(eps, 1-r["p_over"])) for r in rows) / n, 6),
        "brier_score": round(sum((r["p_over"] - float(r["actual_over"])) ** 2 for r in rows) / n, 6),
        "over_rate": round(sum(r["actual_over"] for r in rows) / n, 6),
    }


def backtest(results, odds_rows):
    index, identity_index = defaultdict(list), defaultdict(list)
    for row in results:
        index[fixture_key(row)].append(row)
        identity_index[fixture_identity_key(row)].append(row)
    eligible = [r for r in odds_rows if over_under_probabilities(r.get("odds_over_under_2_5")) is not None]
    scored, unmatched, ambiguous, date_mismatch_joins = [], [], [], []
    for row in eligible:
        candidates = index.get(fixture_key(row), [])
        exact_date = bool(candidates)
        if not candidates:
            candidates = identity_index.get(fixture_identity_key(row), [])
        if not candidates:
            unmatched.append({key: row.get(key) for key in ("odds_id", "date", "season", "league", "home_team", "away_team")})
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
        if not isinstance(hg, int) or isinstance(hg, bool) or not isinstance(ag, int) or isinstance(ag, bool) or hg < 0 or ag < 0:
            continue
        probs = over_under_probabilities(row.get("odds_over_under_2_5"))
        scored.append({
            "match_id": result.get("match_id"),
            "date": result.get("date"),
            "odds_date": row.get("date"),
            "join_method": "exact_date" if exact_date else "identity_without_date",
            "season": result.get("season"),
            "league": result.get("league"),
            "actual_over": (hg + ag) >= 3,
            "p_over": probs["over"],
            "p_under": probs["under"],
            "odds_source": (row.get("odds_over_under_2_5") or {}).get("source", "unknown"),
        })
    return {
        "eligible_odds_rows": len(eligible),
        "scored_rows": scored,
        "unmatched_odds_count": len(unmatched),
        "ambiguous_odds_count": len(ambiguous),
        "unmatched_odds_sample": unmatched[:100],
        "ambiguous_odds_sample": ambiguous[:100],
        "date_mismatch_join_count": len(date_mismatch_joins),
        "date_mismatch_join_sample": date_mismatch_joins[:100],
    }


def main() -> int:
    if not RESULTS.exists() or not ODDS.exists():
        raise SystemExit("Missing results or historical odds archive")
    results = [json.loads(line) for line in RESULTS.read_text(encoding="utf-8").splitlines() if line.strip()]
    odds_rows = [json.loads(line) for line in ODDS.read_text(encoding="utf-8").splitlines() if line.strip()]
    joined = backtest(results, odds_rows)
    rows = joined.pop("scored_rows")
    if not rows:
        raise SystemExit("No valid over/under 2.5 market rows could be joined")
    by_season, by_league, by_source = {}, {}, {}
    for key in sorted({r["season"] for r in rows}):
        by_season[key] = binary_metrics([r for r in rows if r["season"] == key])
    for key in sorted({r["league"] for r in rows}):
        by_league[key] = binary_metrics([r for r in rows if r["league"] == key])
    for key in sorted({r["odds_source"] for r in rows}):
        by_source[key] = binary_metrics([r for r in rows if r["odds_source"] == key])
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "OVER_UNDER_MARKET_BASELINE_DIAGNOSTIC_NOT_PROFITABILITY_VALIDATION",
        "results_records": len(results),
        "odds_records": len(odds_rows),
        "eligible_over_under_odds_rows": joined["eligible_odds_rows"],
        "unique_valid_matches_scored": len(rows),
        "match_join_coverage_of_eligible_over_under_rows": round(len(rows) / joined["eligible_odds_rows"], 6) if joined["eligible_odds_rows"] else 0.0,
        "market_metrics": binary_metrics(rows),
        "metrics_by_season": by_season,
        "metrics_by_league": by_league,
        "metrics_by_odds_source": by_source,
        "unmatched_odds_count": joined["unmatched_odds_count"],
        "ambiguous_odds_count": joined["ambiguous_odds_count"],
        "unmatched_odds_sample": joined["unmatched_odds_sample"],
        "ambiguous_odds_sample": joined["ambiguous_odds_sample"],
        "date_mismatch_join_count": joined["date_mismatch_join_count"],
        "date_mismatch_join_sample": joined["date_mismatch_join_sample"],
        "interpretation": "De-vigged archived O/U 2.5 odds evaluated against final scores. This is a market-probability diagnostic, not an ROI, closing-line-value, or full-M99-model validation.",
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("status", "eligible_over_under_odds_rows", "unique_valid_matches_scored", "match_join_coverage_of_eligible_over_under_rows", "market_metrics", "unmatched_odds_count", "ambiguous_odds_count")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
