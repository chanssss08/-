"""Recompute November 2026 four-match chat recap without hindsight scoring.

Source is pinned by Git blob SHA. This is a qualitative research audit, NOT a
certified frozen-time prediction, probability Brier score or ROI validation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

if __package__ in (None, ""):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.m100_p39_joint_market_replay import settle_asian

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "data/matches/m100_chat_recap_2026_11_19_brazil_001_004_research.json"
SOURCE_GIT_BLOB_SHA = "2ac19a41dce6019fa6585fa2248ae0c0c8dfa9db"
REQUIRED = {"001", "002", "003", "004"}
ASIAN = {
    "001": [("A", -.25, "SANTOS_MINUS_0_25_CAUTIOUS")],
    "002": [("H", -1.5, "FLAMENGO_MINUS_1_5_PREFERRED_OVER_MINUS_1_75"),
            ("H", -1.75, "FLAMENGO_MINUS_1_5_PREFERRED_OVER_MINUS_1_75")],
    "003": [("H", -.5, "CORINTHIANS_MINUS_0_5_CAUTIOUS")],
    "004": [("H", 0, "HOME_DRAW_NO_BET_PREFERRED_OVER_MINUS_0_25"),
            ("H", -.25, "HOME_DRAW_NO_BET_PREFERRED_OVER_MINUS_0_25")],
}


def audit_recap(obj):
    if not isinstance(obj, dict) or obj.get("scope") != "chat_postmatch_research_only":
        raise ValueError("p39_unrecognized_chat_recap_source")
    provenance = obj.get("prediction_provenance")
    if not isinstance(provenance, dict) or (
            provenance.get("raw_frozen_prediction_file_verified") is not False
            or provenance.get("original_prediction_signed_timestamp_verified") is not False
            or provenance.get("prediction_text_reconstructed_from_current_conversation") is not True
            or provenance.get("metrics_are_descriptive_only") is not True):
        raise ValueError("p39_chat_source_cannot_certify_frozen_prematch")
    rows = obj.get("matches")
    if (not isinstance(rows, list) or len(rows) != 4 or
            {r.get("number") for r in rows if isinstance(r, dict)} != REQUIRED):
        raise ValueError("p39_chat_four_match_registry_mismatch")
    graded, hits, total_hits, total_count, score_hits, ambiguous = [], 0, 0, 0, 0, 0
    for row in sorted(rows, key=lambda x: x["number"]):
        no = row["number"]
        actual = row["actual"]
        h, a = actual.get("home_goals"), actual.get("away_goals")
        if type(h) is not int or type(a) is not int or not 0 <= h <= 50 or not 0 <= a <= 50:
            raise ValueError("p39_invalid_score")
        outcome = "H" if h > a else "A" if a > h else "D"
        over = h + a >= 3
        btts = h > 0 and a > 0
        if any((actual.get("one_x_two") != outcome,
                actual.get("total_goals") != h+a,
                actual.get("over_2_5") is not over,
                actual.get("both_teams_score") is not btts)):
            raise ValueError("p39_outcome_label_mismatch")
        pick = row["final_chat_pre_match"]
        if pick.get("primary_direction") not in ("H", "D", "A"):
            raise ValueError("p39_missing_primary_direction")
        primary_hit = pick["primary_direction"] == outcome
        hits += primary_hit
        ambiguous += pick.get("direction_wording_ambiguous") is True
        label = pick.get("total")
        if label == "OVER_2_5_LEAN":
            total_count += 1
            total_hits += over
            graded_total = over
        elif label == "TWO_TO_THREE_GOALS_NO_STRONG_BINARY_OU_DIRECTION":
            graded_total = None
        else:
            raise ValueError("p39_unknown_or_posthoc_totals_choice")
        lines = pick.get("scorelines")
        if (not isinstance(lines, list) or not lines or
                any(not isinstance(s, str) or "-" not in s for s in lines)):
            raise ValueError("p39_missing_original_scorelines")
        try:
            options = [tuple(int(g) for g in s.split("-")) for s in lines]
        except ValueError as exc:
            raise ValueError("p39_bad_predicted_scoreline") from exc
        if any(len(pair) != 2 or any(g < 0 or g > 50 for g in pair) for pair in options):
            raise ValueError("p39_bad_predicted_scoreline")
        score_hit = (h, a) in options
        score_hits += score_hit
        settlements = []
        for side, line, original in ASIAN[no]:
            if pick.get("asian") != original:
                raise ValueError("p39_unrecognized_reference_asian_line")
            settlements.append({"side": side, "line": line,
                                "settlement": settle_asian(h, a, side=side, line=line)})
        graded.append({"number": no, "actual": f"{h}-{a}",
                       "primary_direction": pick["primary_direction"],
                       "primary_hit": bool(primary_hit),
                       "ambiguous_wording": pick.get("direction_wording_ambiguous") is True,
                       "explicit_over_2_5_hit": graded_total,
                       "scoreline_covered": bool(score_hit),
                       "asian_reference_settlement": settlements})
    if (obj.get("summary", {}).get("1x2_primary_hits") != hits or
            obj["summary"].get("strict_binary_over25_hits") != total_hits or
            obj["summary"].get("strict_binary_over25_decisions") != total_count or
            obj["summary"].get("exact_scoreline_covered") != score_hits):
        raise ValueError("p39_prior_recap_aggregate_mismatch")
    return {"status": "P39_CHAT_RECAP_RECOMPUTED_DESCRIPTIVE_ONLY",
            "matches": graded,
            "counts": {"primary_1x2": f"{hits}/4", "ambiguous_primary_wording": ambiguous,
                       "over_2_5_explicit": f"{total_hits}/{total_count}",
                       "scoreline_covered": f"{score_hits}/4"},
            "frozen_probability_matrix_available": False,
            "brier_scored": False, "postmatch_xg_used_to_predict": False,
            "independent_future_validation": False, "production_ready": False,
            "selection_recommendation": "NO_CALL"}


def git_blob_sha(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=ROOT / SOURCE)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        return 2
    try:
        raw = args.source.read_bytes()
        if git_blob_sha(raw) != SOURCE_GIT_BLOB_SHA:
            raise ValueError("p39_recap_source_git_blob_sha_mismatch")
        report = audit_recap(json.loads(raw.decode("utf-8")))
        report["source_git_blob_sha"] = SOURCE_GIT_BLOB_SHA
    except (OSError, ValueError, TypeError, KeyError, UnicodeError) as exc:
        report = {"status": "P39_CHAT_RECAP_RECHECK_BLOCKED", "reason": str(exc)[:200],
                  "production_ready": False, "selection_recommendation": "NO_CALL"}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    return 0 if report["status"].startswith("P39_CHAT_RECAP_RECOMPUTED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
