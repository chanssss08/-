"""Auditable post-match scoring for conversation-reconstructed football picks.

This module never treats reconstructed picks as timestamp-attested M100 forecasts.
It scores 1X2, totals and quarter-line handicaps independently, and detects
logically incompatible selections without changing model weights.
"""
from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter
from pathlib import Path

OUTCOMES = ("H", "D", "A")
RESULTS = ("WIN", "HALF_WIN", "PUSH", "HALF_LOSS", "LOSS")
POSITIVE = {"WIN", "HALF_WIN"}


def _quarter_line(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and abs(value) <= 20
            and abs(value * 4 - round(value * 4)) < 1e-9)


def _legs(line):
    if not _quarter_line(line):
        raise ValueError("line must be a finite quarter-goal increment within +/-20")
    quarters = round(line * 4)
    if quarters % 2:
        return ((quarters - 1) / 4, (quarters + 1) / 4)
    return (float(line),)


def settle(market, side, line, home_goals, away_goals):
    """Classify the per-unit-stake outcome; no odds/ROI is inferred."""
    if type(home_goals) is not int or type(away_goals) is not int or min(home_goals, away_goals) < 0:
        raise ValueError("nonnegative integer goals required")
    if (market == "asian_handicap" and side not in ("home", "away")) or (
            market == "totals" and side not in ("over", "under")) or market not in (
            "asian_handicap", "totals"):
        raise ValueError("invalid market or side")
    observed = ((home_goals - away_goals) if side == "home" else (away_goals - home_goals)) \
        if market == "asian_handicap" else home_goals + away_goals
    outcomes = []
    for leg in _legs(line):
        margin = observed + leg if market == "asian_handicap" else (
            observed - leg if side == "over" else leg - observed)
        outcomes.append(1 if margin > 1e-9 else -1 if margin < -1e-9 else 0)
    if all(v == 1 for v in outcomes):
        return "WIN"
    if all(v == -1 for v in outcomes):
        return "LOSS"
    if all(v == 0 for v in outcomes):
        return "PUSH"
    if sorted(outcomes) == [0, 1]:
        return "HALF_WIN"
    if sorted(outcomes) == [-1, 0]:
        return "HALF_LOSS"
    raise ValueError("unexpected settlement for quarter line")


def _outcome(home, away):
    return "H" if home > away else "A" if home < away else "D"


def _selection(obj, market):
    if obj is None:
        return None
    if (not isinstance(obj, dict) or not _quarter_line(obj.get("line"))
            or obj.get("side") not in (("home", "away") if market == "asian_handicap" else ("over", "under"))):
        raise ValueError(f"invalid {market} selection")
    return (obj["side"], obj["line"])


def _parse_score(text):
    if not isinstance(text, str) or not re.fullmatch(r"(?:0|[1-9]\d?)-(?:0|[1-9]\d?)", text):
        raise ValueError(f"invalid score suggestion: {text!r}")
    return tuple(map(int, text.split("-")))


def audit_selection_consistency(pick, ah=None, total=None, score_picks=None):
    """Feasibility audit, not a betting/hedging prohibition.

    An H pick and away +1.5 are *not* inherently contradictory: a 1-goal
    home win satisfies both. An A pick and home +0.5 cannot both win.
    """
    if pick not in OUTCOMES:
        raise ValueError("primary outcome must be H, D or A")
    handicap = _selection(ah, "asian_handicap")
    totals = _selection(total, "totals")
    scores = [_parse_score(s) for s in (score_picks or [])]
    if score_picks is not None and not isinstance(score_picks, list):
        raise ValueError("score_picks must be a list")
    flags = []
    # Existence of an outcome that wins both selections is a logical check,
    # not a measure of its probability. 0..50 covers supported +/-20 lines.
    if handicap is not None:
        feasible = any(
            _outcome(h, a) == pick
            and settle("asian_handicap", *handicap, h, a) in POSITIVE
            for h in range(51) for a in range(51))
        if not feasible:
            flags.append("PRIMARY_1X2_AH_HARD_CONFLICT")
    if handicap is not None and totals is not None:
        feasible = any(
            settle("asian_handicap", *handicap, h, a) in POSITIVE
            and settle("totals", *totals, h, a) in POSITIVE
            for h in range(51) for a in range(51))
        if not feasible:
            flags.append("AH_TOTAL_HARD_CONFLICT")
    if scores and not any(_outcome(h, a) == pick for h, a in scores):
        flags.append("NO_SCORE_SUPPORTS_PRIMARY")
    # A backed-up correct scenario does not excuse a contradictory FIRST score.
    if scores and _outcome(*scores[0]) != pick:
        flags.append("FIRST_SCORE_CONFLICTS_PRIMARY")
    if scores and totals is not None and not any(
            settle("totals", *totals, h, a) in POSITIVE for h, a in scores):
        flags.append("NO_SCORE_SUPPORTS_TOTAL")
    return {"status": "CONFLICT" if flags else "CHECKED", "flags": flags,
            "scope": "logical compatibility only; no inferred probabilities or staking advice"}


def audit_review(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("fixtures"), list) or not payload["fixtures"]:
        raise ValueError("review must contain a nonempty fixtures array")
    seen = set()
    grades = []
    summary = Counter()
    for row in payload["fixtures"]:
        if not isinstance(row, dict):
            raise ValueError("fixture must be an object")
        identity = (row.get("match_date_local"), row.get("id"))
        if any(not isinstance(x, str) or not x.strip() for x in identity) or identity in seen:
            raise ValueError(f"duplicate or invalid fixture identity: {identity!r}")
        seen.add(identity)
        score = row.get("score")
        if (not isinstance(score, list) or len(score) != 2
                or any(type(x) is not int or not 0 <= x <= 50 for x in score)):
            raise ValueError(f"{identity}: invalid final score")
        h, a = score
        pick = row.get("pick")
        fallback = row.get("fallback", [])
        suggested = row.get("score_picks", [])
        if not isinstance(suggested, list):
            raise ValueError(f"{identity}: score_picks must be a list")
        if (pick not in OUTCOMES or not isinstance(fallback, list)
                or any(x not in OUTCOMES for x in fallback)):
            raise ValueError(f"{identity}: invalid primary/fallback outcomes")
        ah = _selection(row.get("ah"), "asian_handicap")
        total = _selection(row.get("total"), "totals")
        consistency = audit_selection_consistency(pick, row.get("ah"), row.get("total"), suggested)
        actual = _outcome(h, a)
        if "actual_1x2" in row and row["actual_1x2"] != actual:
            raise ValueError(f"{identity}: stored actual_1x2 conflicts with score")
        primary_hit = actual == pick
        fallback_hit = actual in fallback
        total_result = settle("totals", *total, h, a) if total else "NO_SELECTION"
        ah_result = settle("asian_handicap", *ah, h, a) if ah else "NO_SELECTION"
        score_hit = bool(suggested and _parse_score(suggested[0]) == (h, a))
        any_score_hit = any(_parse_score(s) == (h, a) for s in suggested)
        # Legacy derived fields must agree with recomputation. This blocks
        # score edits that silently leave outdated grading or summary numbers.
        legacy = {"primary_1x2_hit": primary_hit, "fallback_1x2_hit": fallback_hit,
                  "primary_score_hit": score_hit, "any_score_hit": any_score_hit}
        for key, calculated in legacy.items():
            if key in row and row[key] is not calculated:
                raise ValueError(f"{identity}: stale stored field {key}")
        for key, calculated in (("totals_grade", total_result), ("asian_handicap_grade", ah_result)):
            if key in row and row[key] not in (calculated, "NO_RECOMMENDATION" if calculated == "NO_SELECTION" else ""):
                raise ValueError(f"{identity}: stale stored field {key}")
        summary["matches"] += 1
        summary["primary_1x2_hits"] += primary_hit
        summary["fallback_1x2_hits"] += fallback_hit
        summary["primary_score_hits"] += score_hit
        summary["any_score_hits"] += any_score_hit
        summary["total_recommendations"] += total is not None
        summary["total_hits"] += total_result in POSITIVE
        summary["asian_recommendations"] += ah is not None
        summary["asian_hits"] += ah_result in POSITIVE
        summary["hard_conflict_matches"] += any("HARD_CONFLICT" in x for x in consistency["flags"])
        summary["score_scenario_mismatches"] += any(x.startswith("NO_SCORE") or x == "FIRST_SCORE_CONFLICTS_PRIMARY" for x in consistency["flags"])
        summary["first_score_direction_conflicts"] += "FIRST_SCORE_CONFLICTS_PRIMARY" in consistency["flags"]
        grades.append({"id": row["id"], "actual": actual, "primary_hit": primary_hit,
                       "fallback_hit": fallback_hit, "totals_grade": total_result,
                       "asian_grade": ah_result, "first_score_hit": score_hit,
                       "any_score_hit": any_score_hit, "selection_consistency": consistency})
    # The old roll-up is informational but must not contradict the raw rows.
    recorded_metrics = payload.get("metrics", {})
    if not isinstance(recorded_metrics, dict):
        raise ValueError("metrics must be an object")
    for key in ("matches", "primary_1x2_hits", "total_hits", "asian_recommendations",
                "asian_hits", "primary_score_hits", "any_score_hits", "first_score_direction_conflicts"):
        stored = recorded_metrics.get(key)
        if stored is not None and (type(stored) is not int or stored != summary[key]):
            raise ValueError(f"stale aggregate metric: {key}")
    return {"status": "REVIEW_AUDITED", "model_validation_status": "NOT_VALIDATED",
            "prediction_provenance": "CONVERSATION_RECONSTRUCTED_NOT_TIME_ATTESTED",
            "weight_changes_applied": False, "roi_estimated": False,
            "metrics": dict(summary), "fixtures": grades,
            "limitation": ("No authenticated pre-kickoff frozen model exports or "
                           "timestamped bookmaker quotes; do not promote this sample to a full-model backtest.")}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    result = audit_review(json.loads(args.input.read_text(encoding="utf-8-sig")))
    body = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(body)
    else:
        print(body, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
