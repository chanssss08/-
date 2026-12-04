"""M100 cup-phase decision guard: source-before-cutoff checks, no invented bonus weights.

This is not an odds/model predictive calibration. It prevents ordinary
same-competition xG research from issuing a directional recommendation in a
cup group-final or knockout leg without a separately validated cup model.
No starters are needed. A claimed source hash is not publisher attestation.
"""
from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import urlsplit
import re

_CUP_WORDS = ("cup", "trophy", "copa", "pokal", "taca", "杯", "英锦赛", "ルヴァン")
STAGES = frozenset(("group", "group_final", "first_leg", "second_leg", "single_elimination"))
STAKES = frozenset(("qualified", "eliminated", "contending", "unknown"))
FIELDS = ("stage", "home_stakes", "away_stakes")
_SHA = re.compile(r"[0-9a-f]{64}\Z")


def is_cup_competition(name):
    if not isinstance(name, str):
        return False
    norm = name.casefold()
    return any(word in norm for word in _CUP_WORDS)


def _instant(value):
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        return None
    return stamp.astimezone(timezone.utc)


def audit_cup_context(target, context, *, analysis_at_utc):
    """No goal/1X2 reweighting; reject vague 'must win', fatigue, injuries.

    Evidence is a list of separately dated source-field claims; an identical
    URL on several pages is not independent corroboration. The gate remains
    non-production even when every declared field agrees.
    """
    competition = target.get("competition") if isinstance(target, dict) else None
    if not is_cup_competition(competition):
        return {"status": "NOT_A_RECOGNIZED_CUP", "cup_applicability_guard_applied": False,
                "recommendation_authorized": False, "production_ready": False,
                "model_probability_adjustment_applied": False}
    issues = []
    target_id = target.get("match_id") if isinstance(target, dict) else None
    cutoff, kickoff = (_instant(analysis_at_utc),
                       _instant(target.get("kickoff_utc")))
    if cutoff is None or kickoff is None or cutoff >= kickoff:
        issues.append("invalid_or_post_kickoff_cutoff")
    if (not isinstance(context, dict) or set(context) != {"match_id", "claims"}
            or context.get("match_id") != target_id
            or not isinstance(context.get("claims"), list)
            or not 1 <= len(context["claims"]) <= 24):
        issues.append("missing_or_unbound_cup_phase_context")
        claims = []
    else:
        claims = context["claims"]
    agreed, accepted = {}, []
    for index, claim in enumerate(claims):
        if not isinstance(claim, dict):
            issues.append("malformed_cup_claim:" + str(index))
            continue
        field, value = claim.get("field"), claim.get("value")
        if (not isinstance(field, str) or field not in FIELDS or
                not isinstance(value, str) or
                (field == "stage" and value not in STAGES) or
                (field in ("home_stakes", "away_stakes") and value not in STAKES)):
            issues.append("invalid_cup_stage_or_stakes_claim:" + str(index))
            continue
        observed = _instant(claim.get("observed_at_utc"))
        retrieved = _instant(claim.get("retrieved_at_utc"))
        url, digest = claim.get("source_url"), claim.get("source_body_sha256")
        try:
            parsed = urlsplit(url) if isinstance(url, str) else None
            valid_url = bool(parsed and parsed.scheme == "https"
                             and parsed.hostname and parsed.username is None
                             and parsed.password is None)
        except ValueError:
            valid_url = False
        if (observed is None or retrieved is None or
                cutoff is None or kickoff is None or
                observed > retrieved or retrieved > cutoff or retrieved >= kickoff or
                not valid_url or
                not isinstance(digest, str) or _SHA.fullmatch(digest) is None):
            issues.append("missing_or_late_source_bound_cup_claim:" + str(index))
            continue
        if field in agreed and agreed[field] != value:
            issues.append("conflicting_cup_claim:" + field)
            continue
        agreed[field] = value
        accepted.append({"field": field, "value": value,
                         "source_url": url, "retrieved_at_utc": retrieved.isoformat(),
                         "publisher_identity_authenticated": False})
    for field in FIELDS:
        if field not in agreed:
            issues.append("missing_required_prematch_cup_claim:" + field)
    if agreed.get("stage") in ("first_leg", "second_leg"):
        # Leg one/leg two are NOT the same match objective as a final group
        # game. Never assign an automatic draw or under-goals bonus.
        phase = "TWO_LEG_MATCH_REQUIRES_AGGREGATE_STATE_AND_CONTEXT"
    elif agreed.get("stage") == "group_final":
        phase = "GROUP_FINAL_MUST_RECONCILE_QUALIFICATION_STAKES"
    else:
        phase = "OTHER_CUP_FORMAT_REQUIRES_INDEPENDENT_VALIDATION"
    if (agreed.get("home_stakes") == "unknown" or
            agreed.get("away_stakes") == "unknown"):
        issues.append("unresolved_cup_stakes_not_equivalent_to_winning_urgency")
    return {
        "status": ("PREMATCH_CUP_DECLARATIONS_CONSISTENT_RESEARCH_ONLY"
                   if not issues else "INSUFFICIENT_OR_CONFLICTING_PREMATCH_CUP_EVIDENCE"),
        "cup_applicability_guard_applied": True,
        "phase": phase,
        "declared_stakes": {k: agreed.get(k) for k in ("home_stakes", "away_stakes")},
        "source_claims_accepted": accepted,
        "issues": sorted(set(issues)),
        "declared_source_not_upstream_publisher_attestation": True,
        "rotation_inferred_from_result_or_lineup": False,
        "injury_claims_used_as_confirmed_absence": False,
        "group_qualification_does_not_imply_must_win": True,
        "fatigue_does_not_imply_fixed_goal_penalty": True,
        "historical_league_xg_not_independently_calibrated_for_cup_stage": True,
        "model_probability_adjustment_applied": False,
        "recommendation_authorized": False,
        "selection_recommendation": "NO_CALL",
        "production_ready": False,
    }
