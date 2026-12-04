"""P0 post-match result/process separation, never a model reweight or a live bet.

Accepts the same freeze-bound records as postmatch_snapshot_audit with an
optional, separately declared postmatch_xg evidence object. A recorded
source hash is an integrity claim, not proof of source authenticity.
"""
from __future__ import annotations

from collections import Counter
from datetime import timedelta
import math

from postmatch_snapshot_audit import audit_frozen_predictions, _time


def _valid_xg(obj, *, match_id, kickoff, cutoff):
    if not isinstance(obj, dict) or set(obj) != {"match_id", "home", "away", "retrieved_at_utc", "source_body_sha256"}:
        return False
    if obj["match_id"] != match_id:
        return False
    for side in ("home", "away"):
        value = obj[side]
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 20:
            return False
    retrieved = _time(obj["retrieved_at_utc"])
    sha = obj["source_body_sha256"]
    return (retrieved is not None and kickoff + timedelta(hours=2) <= retrieved <= cutoff
            and isinstance(sha, str) and len(sha) == 64
            and all(ch in "0123456789abcdef" for ch in sha))


def audit_result_and_process(records, *, cutoff_utc, dominance_margin=0.25):
    """Fail closed for bad scoring/provenance, then score separately by xG.

    The cutoff must be after the matches. Missing xG stays UNASSESSED; it is
    never replaced by the actual score or league-wide average. Dominance is
    descriptive, not evidence that the pre-match probabilities were calibrated.
    """
    base = audit_frozen_predictions(records, cutoff_utc=cutoff_utc)
    if base["status"] == "BLOCKED":
        return {"status": "BLOCKED", "issues": base["issues"], "scored_matches": 0,
                "production_ready": False, "weights_modified": False}
    if type(dominance_margin) not in (int, float) or not math.isfinite(dominance_margin) or not 0 < dominance_margin <= 5:
        return {"status": "BLOCKED", "issues": ["invalid_dominance_margin"],
                "scored_matches": 0, "production_ready": False, "weights_modified": False}
    cutoff = _time(cutoff_utc)
    diagnostics = []
    counts = Counter()
    issues = []
    for index, record in enumerate(records):
        evidence = record.get("postmatch_xg")
        mid = record["match_id"]
        pick, actual = record["prediction"]["direction"], record["actual"]
        if evidence is None:
            diagnostics.append({"match_id": mid, "outcome_hit": pick == actual,
                                "process_status": "UNASSESSED_MISSING_XG", "xg_dominant": None})
            counts["unassessed_missing_xg"] += 1
            continue
        kickoff = _time(record["kickoff_utc"])
        if not _valid_xg(evidence, match_id=mid, kickoff=kickoff, cutoff=cutoff):
            issues.append({"index": index, "reason": "invalid_or_unbound_postmatch_xg_evidence"})
            continue
        difference = evidence["home"] - evidence["away"]
        dominant = "H" if difference > dominance_margin else "A" if difference < -dominance_margin else "D"
        if dominant == "D":
            process = "AMBIGUOUS_SIMILAR_XG"
        elif dominant == pick:
            process = "PROCESS_SUPPORTS_PICK"
        else:
            process = "PROCESS_DISAGREES_WITH_PICK"
        diagnostics.append({"match_id": mid, "outcome_hit": pick == actual,
                            "process_status": process, "xg_dominant": dominant})
        counts["assessed_xg"] += 1
        counts["hit_process_support"] += (pick == actual and process == "PROCESS_SUPPORTS_PICK")
        counts["hit_process_disagree"] += (pick == actual and process == "PROCESS_DISAGREES_WITH_PICK")
        counts["miss_process_support"] += (pick != actual and process == "PROCESS_SUPPORTS_PICK")
        counts["miss_process_disagree"] += (pick != actual and process == "PROCESS_DISAGREES_WITH_PICK")
        counts["ambiguous_similar_xg"] += process == "AMBIGUOUS_SIMILAR_XG"
    if issues:
        return {"status": "BLOCKED", "issues": issues, "scored_matches": 0,
                "production_ready": False, "weights_modified": False}
    return {"status": "UNVERIFIED_RESEARCH_PROCESS_AUDIT", "scored_matches": len(records),
            "draw_choice_diagnostics": base["draw_choice_diagnostics"],
            "direction_accuracy": base["accuracy"],
            "postmatch_xg_assessed": counts["assessed_xg"],
            "postmatch_xg_unassessed": counts["unassessed_missing_xg"],
            "full_process_coverage": counts["assessed_xg"] == len(records),
            "process_counts": {k: counts[k] for k in (
                "hit_process_support", "hit_process_disagree", "miss_process_support",
                "miss_process_disagree", "ambiguous_similar_xg")},
            "per_match_diagnostics": diagnostics,
            "source_identity_authenticated": False, "frozen_prediction_independently_attested": False,
            "prediction_changed": False, "weights_modified": False,
            "market_odds_used": False, "production_ready": False,
            "warning": "XG source hash is a declaration, not independent attestation; no model accuracy or ROI promotion."}
