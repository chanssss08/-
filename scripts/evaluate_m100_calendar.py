"""Chronological M100 research replay, explicitly not verified pre-match testing.

Shared numerical core, prior calendar dates only, unchanged receipt availability.
Current target goals are used only for scoring; target xG never enters prediction.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from historical_model import DEFAULTS, _estimate_prior_xg, _finite, _text
from market_validation.common import _instant, _http_url
from scripts.backtest_market_odds import normalize_team

CLASSES = ("H", "D", "A")
CANDIDATES = ("baseline", "time_decay", "pooled", "time_decay_pooled", "pooled_opponent", "time_decay_opponent")


def identity(row):
    return (row["competition"].strip().casefold(), row["date"],
            normalize_team(row["home_team"]), normalize_team(row["away_team"]))


def metrics(cases, key):
    if not cases:
        return None
    loss = brier = correct = 0
    for item in cases:
        p, y = item[key], item["actual"]
        loss -= math.log(max(p[y], 1e-15))
        brier += sum((p[k] - (k == y)) ** 2 for k in CLASSES)
        correct += max(CLASSES, key=p.get) == y
    n = len(cases)
    return {"matches": n, "log_loss": loss/n, "brier_sum_three_classes": brier/n,
            "top_choice_accuracy": correct/n}


def evaluate(history, outcomes, market_rows=None, *, candidate="baseline"):
    if candidate not in CANDIDATES:
        raise ValueError("unknown research candidate")
    if not isinstance(history, list) or not isinstance(outcomes, list):
        raise ValueError("history and outcomes must be arrays")
    rows, ids, keys = [], set(), set()
    for i, row in enumerate(history):
        if not isinstance(row, dict) or not all(_text(row.get(k)) for k in ("match_id", "competition", "home_team", "away_team")):
            raise ValueError(f"history {i}: invalid identity")
        day = date.fromisoformat(row["date"])
        key = identity(row)
        if row["date"] != day.isoformat() or row.get("completed") is not True or key[2] == key[3] or key in keys or row["match_id"] in ids:
            raise ValueError(f"history {i}: invalid or duplicate fixture")
        if (_instant(row.get("available_at_utc")) is None or _instant(row["available_at_utc"]).date() < day
                or not _http_url(row.get("source_url")) or not isinstance(row.get("source_body_sha256"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", row["source_body_sha256"])):
            raise ValueError(f"history {i}: missing current source receipt binding")
        if any(not _finite(row.get(k)) or not 0 <= row[k] <= 20 for k in ("home_xg", "away_xg")):
            raise ValueError(f"history {i}: invalid measured xG")
        ids.add(row["match_id"]); keys.add(key)
        rows.append((day, row["match_id"], row))
    by_id = {x[1]: x[2] for x in rows}
    actuals = {}
    for i, row in enumerate(outcomes):
        if not isinstance(row, dict) or row.get("match_id") not in by_id or row["match_id"] in actuals:
            raise ValueError(f"outcome {i}: unmatched or duplicate ID")
        if not all(_text(row.get(k)) for k in ("competition", "date", "home_team", "away_team")):
            raise ValueError(f"outcome {i}: invalid fixture identity")
        if identity(row) != identity(by_id[row["match_id"]]):
            raise ValueError(f"outcome {i}: fixture identity mismatch")
        if any(type(row.get(k)) is not int or not 0 <= row[k] <= 50 for k in ("home_goals", "away_goals")):
            raise ValueError(f"outcome {i}: invalid goals")
        actuals[row["match_id"]] = row
    if market_rows is not None and not isinstance(market_rows, list):
        raise ValueError("market rows must be an array")
    market_map = defaultdict(list)
    for row in market_rows or []:
        if not isinstance(row, dict):
            raise ValueError("invalid market row")
        key = (str(row.get("league", "")).strip().casefold(), row.get("date"),
               normalize_team(row.get("home_team", "")), normalize_team(row.get("away_team", "")))
        market_map[key].append(row)
    batches = defaultdict(list)
    for item in rows:
        batches[item[0]].append(item)
    prior, cases, skipped, market_excluded = defaultdict(list), [], Counter(), Counter()
    for day, batch in sorted(batches.items()):
        # No fixture from this date enters prior until every prediction is made.
        for _, match_id, row in sorted(batch, key=lambda x: x[1]):
            if match_id not in actuals:
                skipped["missing_outcome"] += 1
                continue
            league = row["competition"].strip().casefold()
            if candidate == "baseline":
                estimate = _estimate_prior_xg(prior[league], row, DEFAULTS)
            else:
                from research_dynamic_xg import estimate_dynamic
                estimate = estimate_dynamic(prior[league], row, DEFAULTS,
                                            opponent_adjustment=candidate in ("pooled_opponent", "time_decay_opponent"),
                                            pooling=candidate != "time_decay", decay=candidate.startswith("time_decay"))
            if estimate["status"] != "ESTIMATED":
                skipped[estimate["issues"][0]] += 1
                continue
            historical_results = [actuals[x[1]] for x in prior[league] if x[1] in actuals]
            frequencies = Counter("H" if x["home_goals"] > x["away_goals"] else "A" if x["home_goals"] < x["away_goals"] else "D" for x in historical_results)
            baseline = {k: (frequencies[k] + 1)/(len(historical_results) + 3) for k in CLASSES}
            result = actuals[match_id]
            hg, ag = result["home_goals"], result["away_goals"]
            actual = "H" if hg > ag else "A" if hg < ag else "D"
            structural = estimate["structural"]
            case = {"match_id": match_id, "date": row["date"], "competition": row["competition"],
                    "actual": actual, "actual_score": f"{hg}-{ag}", "model": structural["probabilities"],
                    "league_frequency_baseline": baseline, "sample_counts": estimate["sample_counts"],
                    "under25_probability": structural["total_goals_under"]["2.5"], "actual_under25": hg+ag < 3,
                    "top_score": structural["most_likely_scores"][0]["score"],
                    "max_predictor_date": max(x[0] for x in prior[league]).isoformat(),
                    "home_history_ids": [x["match_id"] for x in estimate["home_rows"]],
                    "away_history_ids": [x["match_id"] for x in estimate["away_rows"]]}
            candidates = market_map[identity(row)]
            if len(candidates) != 1:
                market_excluded["missing_or_ambiguous_identity"] += 1
            else:
                q = candidates[0]
                p = q.get("odds_1x2")
                if (type(q.get("home_goals")) is not int or type(q.get("away_goals")) is not int
                        or q["home_goals"] != hg or q["away_goals"] != ag):
                    market_excluded["score_conflict"] += 1
                elif not isinstance(p, dict) or any(not _finite(p.get(k)) or p[k] <= 1 for k in ("home", "draw", "away")):
                    market_excluded["invalid_prices"] += 1
                else:
                    inv = [1/p[k] for k in ("home", "draw", "away")]
                    case["market_archive"] = dict(zip(CLASSES, (x/sum(inv) for x in inv)))
            cases.append(case)
        for item in sorted(batch, key=lambda x: x[1]):
            prior[item[2]["competition"].strip().casefold()].append(item)
    paired = [x for x in cases if "market_archive" in x]
    model = metrics(cases, "model")
    baseline = metrics(cases, "league_frequency_baseline")
    calibration = {k: [] for k in CLASSES}
    for k in CLASSES:
        for b in range(10):
            group = [x for x in cases if min(9, int(x["model"][k]*10)) == b]
            if group:
                calibration[k].append({"bin": b, "count": len(group), "mean_prediction": sum(x["model"][k] for x in group)/len(group),
                                       "observed_frequency": sum(x["actual"] == k for x in group)/len(group)})
    return {"status": "CALENDAR_REPLAY_DIAGNOSTIC_NOT_PREMATCH_OR_UNTOUCHED_VALIDATION",
            "candidate": candidate, "config": dict(DEFAULTS), "history_records": len(history), "outcome_records": len(outcomes),
            "evaluated_matches": len(cases), "skipped": dict(skipped), "model": model, "league_frequency_baseline": baseline,
            "under25_brier": sum((x["under25_probability"] - x["actual_under25"])**2 for x in cases)/len(cases) if cases else None,
            "exact_top_score_accuracy": sum(x["top_score"] == x["actual_score"] for x in cases)/len(cases) if cases else None,
            "market_same_fixture_comparison": {"matches": len(paired), "model": metrics(paired, "model"),
                                               "market": metrics(paired, "market_archive"), "excluded": dict(market_excluded),
                                               "prematch_odds_timestamps_verified": False},
            "calibration_diagnostic": calibration, "cases": cases,
            "historical_availability_verified": False, "untouched_holdout": False, "production_ready": False,
            "interpretation": "Only calendar ordering is enforced. Current source receipt times are retained, not backdated. No historical prematch feature-time or market-time authenticity, tuned calibration, profitability or full-model promotion is established."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", nargs="+", required=True, type=Path)
    parser.add_argument("--market", type=Path)
    parser.add_argument("--candidate", choices=CANDIDATES, default="baseline")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        history, outcomes, hashes = [], [], {}
        for path in args.history:
            raw = path.read_bytes(); data = json.loads(raw)
            history.extend(data["rows"]); outcomes.extend(data["outcomes"])
            hashes[str(path)] = hashlib.sha256(raw).hexdigest()
        market = json.loads(args.market.read_bytes()) if args.market else None
        if args.market:
            hashes[str(args.market)] = hashlib.sha256(args.market.read_bytes()).hexdigest()
        result = evaluate(history, outcomes, market, candidate=args.candidate)
        result["input_sha256"] = hashes
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(f"EVALUATION_BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({k: result[k] for k in ("status", "evaluated_matches", "model", "league_frequency_baseline")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
