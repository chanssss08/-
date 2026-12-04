"""Regrade a recorded cup-chat batch with existing M100 line settlement rules.

The source is a conversation recap, NOT original pre-kickoff M100 forecast
bytes, calibrated accuracy or authenticated bookmaker prices.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from scripts.audit_conversation_reviews import audit_review, settle


def validate_chat_cup_recap(data):
    if (not isinstance(data, dict) or
            data.get("status") != "SIX_MATCH_PREVIOUS_CHAT_CALLS_GRADED_NOT_M100_FROZEN_ENGINE" or
            data.get("production_ready") is not False or
            data.get("model_probability_snapshots_verified") is not False or
            data.get("bookmaker_bets_or_prices_verified") is not False or
            data.get("model_output_accuracy_improvement_claimed") is not False or
            not isinstance(data.get("fixtures"), list) or
            type(data.get("match_count")) is not int or
            len(data["fixtures"]) != data["match_count"] or
            not 1 <= len(data["fixtures"]) <= 100):
        raise ValueError("invalid_conversation_recap_status_or_denominator")
    rows, btts_count, btts_hits, under35_count, under35_hits = [], 0, 0, 0, 0
    seen = set()
    for fx in data["fixtures"]:
        if not isinstance(fx, dict):
            raise ValueError("invalid_recorded_match")
        fid, teams, score, pick = fx.get("id"), (fx.get("home"), fx.get("away")), fx.get("score"), fx.get("pre")
        if (not isinstance(fid, str) or len(fid) < 15 or fid in seen
                or any(not isinstance(t, str) or not t.strip() for t in teams)
                or teams[0].casefold() == teams[1].casefold()
                or not isinstance(score, list) or len(score) != 2
                or any(type(n) is not int or not 0 <= n <= 50 for n in score)
                or not isinstance(pick, dict)
                or pick.get("one_x_two") not in ("H", "D", "A")
                or pick.get("backup") not in ("H", "D", "A")
                or not isinstance(fx.get("source_urls"), list)
                or len(fx["source_urls"]) < 1
                or any(not isinstance(u, str) or not u.startswith("https://")
                       for u in fx["source_urls"])):
            raise ValueError("invalid_or_duplicate_fixture_or_public_source")
        seen.add(fid)
        if any(field in pick for field in ("actual", "actual_goals", "score", "postmatch_xg", "lineups")):
            raise ValueError("postmatch_target_leaked_into_chat_prematch_pick")
        ah = pick.get("asian")
        if ah is not None and (not isinstance(ah, dict)
                               or ah.get("side") not in ("home", "away")):
            raise ValueError("invalid_declared_asian_side")
        total = pick.get("total_2_5")
        if total not in ("OVER", "UNDER"):
            raise ValueError("missing_explicit_two_point_five_direction")
        primary, secondary = pick.get("primary_score"), pick.get("secondary_score")
        case = {"match_date_local": fid[:10], "id": fid, "score": score,
                "pick": pick["one_x_two"], "fallback": [pick["backup"]],
                "score_picks": [primary, secondary],
                "ah": ah, "total": {"side": total.lower(), "line": 2.5}}
        rows.append(case)
        grades = fx.get("recomputed_recommendation_grade")
        if not isinstance(grades, dict):
            raise ValueError("missing_original_recorded_settlement")
        actual = "H" if score[0] > score[1] else "A" if score[0] < score[1] else "D"
        expected = {
            "one_x_two": "WIN" if actual == pick["one_x_two"] else "LOSS",
            "backup_contains_actual": actual == pick["backup"],
            "total_2_5": settle("totals", total.lower(), 2.5, *score),
            "asian": settle("asian_handicap", ah["side"], ah["line"], *score)
                     if ah is not None else "NOT_SELECTED",
            "total_3_5": settle("totals", pick["total_3_5"].lower(), 3.5, *score)
                          if pick.get("total_3_5") is not None else "NOT_SELECTED",
            "btts": ("WIN" if (score[0] > 0 and score[1] > 0) ==
                     (pick["btts"] == "YES") else "LOSS")
                    if pick.get("btts") is not None else "NOT_SELECTED",
            "exact_primary": primary == f"{score[0]}-{score[1]}",
            "exact_any_top_two": f"{score[0]}-{score[1]}" in (primary, secondary)
        }
        if grades != expected:
            raise ValueError("stored_chat_market_grade_disagrees_with_90min_score:" + fid)
        if expected["btts"] != "NOT_SELECTED":
            btts_count += 1
            btts_hits += expected["btts"] == "WIN"
        if expected["total_3_5"] != "NOT_SELECTED":
            under35_count += 1
            under35_hits += expected["total_3_5"] == "WIN"
    audit = audit_review({"fixtures": rows})
    stats = audit["metrics"]
    stated = data.get("summary")
    expected_summary = {
        "n": stats["matches"], "win1x2": stats["primary_1x2_hits"],
        "backup_included": stats["fallback_1x2_hits"],
        "overunder2_5": stats["total_hits"],
        "total_3_5_n": under35_count, "total_3_5_w": under35_hits,
        "btts_n": btts_count, "btts_w": btts_hits,
        "asian_n": stats["asian_recommendations"],
        "asian_w": stats["asian_hits"],
        "primary_score_exact": stats["primary_score_hits"],
        "top_two_score_exact": stats["any_score_hits"]
    }
    if stated != expected_summary:
        raise ValueError("stored_chat_recap_summary_disagrees_with_recomputed_denominator")
    return {
        "status": "SIX_CUP_CHAT_RECAP_RECOMPUTED_RESEARCH_ONLY",
        "six_match_summary": expected_summary,
        "fixture_ids": sorted(seen),
        "hard_conflicts_between_chat_draft_markets": stats.get("hard_conflict_matches", 0),
        "first_score_vs_primary_direction_conflicts": stats.get("first_score_direction_conflicts", 0),
        "original_engine_forecast_provenance_verified": False,
        "bookmaker_prices_and_rois_verified": False,
        "current_model_accuracy_validated": False,
        "weights_modified": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args(argv)
    if a.output.exists():
        print("RECAP_REPORT_ALREADY_EXISTS")
        return 2
    try:
        raw = a.input.read_bytes()
        source = json.loads(raw)
        report = validate_chat_cup_recap(source)
        report["source_recap_sha256"] = hashlib.sha256(raw).hexdigest()
        a.output.parent.mkdir(parents=True, exist_ok=True)
        with a.output.open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
        print(json.dumps(report, ensure_ascii=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print("CUP_RECAP_BLOCKED:" + str(exc)[:200])
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
