"""M100 research model: independent historical-xG venue attack/defence rates.

No bookmaker prices enter this model. Record timestamps are declarations, not
independently authenticated source evidence or historical holdout attestation.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date

from market_validation.common import _instant, _http_url
from model import score_matrix, from_score_matrix

DEFAULTS = {"window": 10, "min_team_history": 5, "min_league_history": 50, "shrinkage": 8.0}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _finite(value):
    try:
        return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)
    except OverflowError:
        return False


def _hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def forecast_history(target, history, *, analysis_at_utc, config=None):
    """Return a research distribution, or a structured blocked result.

    Each completed row needs canonical fixture identity, date, measured home/away
    xG, real source URL/body hash and a timezone-aware available_at_utc. Rows from
    the target UTC date are excluded conservatively. Do not backdate availability
    using a historical match date or source URL.
    """
    base = {"model": "M100_HISTORICAL_XG_V1", "prediction_scope": "HISTORICAL_XG_RESEARCH",
            "production_ready": False, "external_provenance_authenticated": False,
            "market_inputs_used": False, "injury_adjustment_applied": False,
            "lineup_adjustment_applied": False}
    def blocked(issues, **extra):
        return {**base, "status": "BLOCKED_HISTORY_FORECAST", "direction": "NO_CALL",
                "probabilities": None, "issues": issues, **extra}
    cfg = dict(DEFAULTS)
    variant = "baseline"
    if config is not None:
        variant = config.get("research_variant", "baseline") if isinstance(config, dict) else None
        if variant not in ("baseline", "pooled", "time_decay_pooled", "goals_96", "time_decay_pooled_dc", "time_decay_pooled_goals_94", "time_decay_opponent_pooled") or type(variant) is not str:
            return blocked(["unsupported_research_variant"])
        if not isinstance(config, dict) or set(config) - (set(cfg) | {"research_variant"}):
            return blocked(["invalid_config"])
        cfg.update({k: v for k, v in config.items() if k != "research_variant"})
    if (any(type(cfg[k]) is not int or cfg[k] < 1 for k in ("window", "min_team_history", "min_league_history"))
            or cfg["min_team_history"] > cfg["window"] or cfg["window"] > 100
            or isinstance(cfg["shrinkage"], bool) or not isinstance(cfg["shrinkage"], (int, float))
            or not _finite(cfg["shrinkage"]) or cfg["shrinkage"] <= 0):
        return blocked(["invalid_config"])
    cutoff = _instant(analysis_at_utc)
    row = target if isinstance(target, dict) else {}
    kickoff = _instant(row.get("kickoff_utc"))
    if (cutoff is None or kickoff is None or cutoff >= kickoff
            or not all(_text(row.get(k)) for k in ("match_id", "competition", "home_team", "away_team"))
            or row.get("home_team", "").strip().casefold() == row.get("away_team", "").strip().casefold()
            or any(k in row for k in ("actual", "home_goals", "away_goals", "result", "score", "home_xg", "away_xg", "xg_home", "xg_away"))):
        return blocked(["invalid_or_nonprematch_target"])
    if not isinstance(history, list):
        return blocked(["history_must_be_list"])
    eligible, invalid, excluded, seen = [], [], {"other_competition": 0, "not_prior_date": 0, "not_available_at_cutoff": 0}, set()
    for i, item in enumerate(history):
        try:
            if not isinstance(item, dict) or not all(_text(item.get(k)) for k in ("match_id", "competition", "home_team", "away_team")):
                raise ValueError("invalid_identity")
            day = date.fromisoformat(item["date"])
            if item["date"] != day.isoformat() or item.get("completed") is not True:
                raise ValueError("invalid_date_or_completion")
            available = _instant(item.get("available_at_utc"))
            if available is None or available.date() < day:
                raise ValueError("invalid_availability")
            if (not _http_url(item.get("source_url")) or not isinstance(item.get("source_body_sha256"), str)
                    or not re.fullmatch(r"[0-9a-f]{64}", item["source_body_sha256"])):
                raise ValueError("missing_source_binding")
            for key in ("home_xg", "away_xg"):
                value = item.get(key)
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 20:
                    raise ValueError("invalid_measured_xg")
            identity = (item["competition"].strip().casefold(), day,
                        item["home_team"].strip().casefold(), item["away_team"].strip().casefold())
            if item["match_id"] == row["match_id"]:
                raise ValueError("target_fixture_in_history")
            if identity[2] == identity[3] or identity in seen or item["match_id"] in seen:
                raise ValueError("duplicate_or_invalid_fixture")
            seen.add(identity)
            seen.add(item["match_id"])
            if item["competition"].strip().casefold() != row["competition"].strip().casefold():
                excluded["other_competition"] += 1
            elif day >= kickoff.date() or day >= cutoff.date():
                excluded["not_prior_date"] += 1
            elif available > cutoff:
                excluded["not_available_at_cutoff"] += 1
            else:
                canonical = {k: item[k] for k in ("match_id", "competition", "date", "home_team", "away_team",
                                 "home_xg", "away_xg", "completed", "available_at_utc", "source_url", "source_body_sha256")}
                eligible.append((day, item["match_id"], canonical))
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            invalid.append({"index": i, "reason": str(exc)})
    if invalid:
        return blocked(["invalid_history_records"], invalid_records=invalid, excluded=excluded)
    eligible.sort(key=lambda x: (x[0], x[1]))
    if variant in ("pooled", "time_decay_pooled", "time_decay_pooled_dc", "time_decay_pooled_goals_94", "time_decay_opponent_pooled"):
        from research_dynamic_xg import estimate_dynamic
        estimate = estimate_dynamic(
            eligible, {**row, "date": cutoff.date().isoformat()}, cfg,
            opponent_adjustment=variant == "time_decay_opponent_pooled", pooling=True,
            decay=variant in ("time_decay_pooled", "time_decay_pooled_dc", "time_decay_pooled_goals_94", "time_decay_opponent_pooled"))
    else:
        estimate = _estimate_prior_xg(eligible, row, cfg)
    # Opt-in opponent-adjusted candidate: use only measured, strictly prior
    # league xG. The 50-pass damped solver is experimental and must converge;
    # otherwise return INSUFFICIENT evidence, never fall back silently.
    if variant == "time_decay_opponent_pooled" and estimate["status"] == "ESTIMATED":
        rates = estimate.get("rates", {})
        change = rates.get("last_parameter_change")
        if (type(change) not in (int, float) or not math.isfinite(change)
                or change > 0.001 or rates.get("opponent_adjustment") is not True):
            return blocked(["opponent_adjustment_solver_not_converged"],
                           sample_counts=estimate.get("sample_counts"),
                           excluded=excluded, research_variant=variant)
    if estimate["status"] != "ESTIMATED":
        return blocked(estimate.get("issues", ["dynamic_xg_candidate_unavailable"]),
                       sample_counts=estimate.get("sample_counts", {}), excluded=excluded,
                       research_variant=variant)
    # Experimental goal mean correction selected on 2024-25 calendar replay.
    # The later historical archive is reused, not untouched prospective evidence.
    # This candidate is opt-in and must never modify the default engine.
    if variant in ("goals_96", "time_decay_pooled_goals_94"):
        raw_home, raw_away = estimate["home"], estimate["away"]
        factor = 0.94 if variant == "time_decay_pooled_goals_94" else 0.96
        corrected_home, corrected_away = raw_home * factor, raw_away * factor
        estimate = {**estimate, "home": corrected_home, "away": corrected_away,
                    "structural": from_score_matrix(
                        score_matrix(corrected_home, corrected_away, max_goals=30)),
                    "goal_mean_calibration": {
                        "status": "RESEARCH_ONLY_NOT_PROSPECTIVELY_VALIDATED",
                        "factor": factor, "original": {"home": raw_home, "away": raw_away},
                        "no_live_odds_used": True,
                        "production_ready": False}}
    # Research-only low-score correlation applies to the same xG goal means.
    # Opening/latest quotes and player/starting-lineup data never enter this.
    if variant == "time_decay_pooled_dc":
        from m100_score_dependence import research_score_matrix, RHO
        estimate = {**estimate, "structural": from_score_matrix(
            research_score_matrix(estimate["home"], estimate["away"], variant=variant))}
    counts, rates = estimate["sample_counts"], estimate["rates"]
    h, a, structural = estimate["home"], estimate["away"], estimate["structural"]
    home, away = estimate["home_rows"], estimate["away_rows"]
    snapshot = {"target": {k: row[k] for k in ("match_id", "competition", "home_team", "away_team", "kickoff_utc")},
                "analysis_at_utc": cutoff.isoformat(), "config": cfg, "score_matrix_cap": 30,
                "eligible_history": [x[2] for x in eligible]}
    if variant != "baseline":
        snapshot["research_variant"] = variant
    return {**base, "status": "RESEARCH_FORECAST", "research_variant": variant,
            "candidate_historical_benchmark_not_live_proof": variant != "baseline",
            **({"research_parameters": estimate["research_parameters"]}
               if variant in ("pooled", "time_decay_pooled", "time_decay_pooled_dc", "time_decay_pooled_goals_94", "time_decay_opponent_pooled") else {}),
            **({"goal_mean_calibration": estimate["goal_mean_calibration"]}
               if variant in ("goals_96", "time_decay_pooled_goals_94") else {}),
            **({"low_score_dependence": {"method": "dixon_coles_low_score_tau",
                                        "rho": RHO, "shrinkage": cfg["shrinkage"],
                                        "historical_replay_matches_selected_prior": cfg["shrinkage"] == 2.0,
                                        "status": "RETROSPECTIVE_RESEARCH_ONLY",
                                        "production_ready": False}}
               if variant == "time_decay_pooled_dc" else {}),
            "opponent_strength_adjustment_applied": variant == "time_decay_opponent_pooled",
            "opponent_adjustment_still_requires_independent_validation": True,
            "probabilities": structural["probabilities"],
            "direction": max(structural["probabilities"], key=structural["probabilities"].get),
            "goal_forecast": {"home": h, "away": a, "semantics": "forecast_from_prior_measured_xg"},
            "structural": structural, "rates": rates, "config": cfg, "sample_counts": counts,
            "excluded": excluded, "input_snapshot_sha256": _hash(snapshot),
            "eligible_history_ids": [x[1] for x in eligible],
            "used_team_history_ids": {"home": [x["match_id"] for x in home], "away": [x["match_id"] for x in away]},
            "history_latest_dates": {"home": home[-1]["date"], "away": away[-1]["date"], "league": eligible[-1][2]["date"]},
            "team_history_age_days_at_cutoff": {"home": (cutoff.date() - date.fromisoformat(home[-1]["date"])).days,
                                                "away": (cutoff.date() - date.fromisoformat(away[-1]["date"])).days},
            "fixture_congestion_diagnostic": {
                "window_days": 14,
                "home_matches": sum(0 <= (cutoff.date() - date.fromisoformat(x["date"])).days <= 14 for x in home),
                "away_matches": sum(0 <= (cutoff.date() - date.fromisoformat(x["date"])).days <= 14 for x in away),
                "probability_adjustment_applied": False,
                "limitations": "Venue-only competition history; other competitions and travel not counted."
            },
            "limitations": ["source availability declarations not independently authenticated",
                            "venue attack/defence specification and shrinkage require untouched temporal evaluation",
                            "injuries and lineup effects not estimated; current squad and season drift unmodeled"]}


def _estimate_prior_xg(eligible, row, cfg):
    """Shared numerical core; callers must validate and exclude target-day rows.

    Calendar replay calls this with date-prior rows and explicitly makes no
    historical availability attestation. Live research uses the strict wrapper.
    """
    counts = {"league": len(eligible)}
    home = [x[2] for x in eligible if x[2]["home_team"].strip().casefold() == row["home_team"].strip().casefold()][-cfg["window"]:]
    away = [x[2] for x in eligible if x[2]["away_team"].strip().casefold() == row["away_team"].strip().casefold()][-cfg["window"]:]
    counts.update(home_venue=len(home), away_venue=len(away))
    if counts["league"] < cfg["min_league_history"] or min(len(home), len(away)) < cfg["min_team_history"]:
        return {"status": "BLOCKED", "issues": ["insufficient_prior_history"], "sample_counts": counts}
    lh = math.fsum(x[2]["home_xg"] for x in eligible) / len(eligible)
    la = math.fsum(x[2]["away_xg"] for x in eligible) / len(eligible)
    if min(lh, la) <= 0:
        return {"status": "BLOCKED", "issues": ["zero_league_rate"], "sample_counts": counts}
    def shrunk(items, key, prior):
        return (math.fsum(x[key] for x in items) + cfg["shrinkage"] * prior) / (len(items) + cfg["shrinkage"])
    rates = {"league_home": lh, "league_away": la,
             "home_attack": shrunk(home, "home_xg", lh), "home_defence": shrunk(home, "away_xg", la),
             "away_attack": shrunk(away, "away_xg", la), "away_defence": shrunk(away, "home_xg", lh)}
    h = rates["home_attack"] * rates["away_defence"] / lh
    a = rates["away_attack"] * rates["home_defence"] / la
    if not 0 <= h <= 8 or not 0 <= a <= 8:
        return {"status": "BLOCKED", "issues": ["forecast_outside_supported_range"], "sample_counts": counts}
    structural = from_score_matrix(score_matrix(h, a, max_goals=30))
    return {"status": "ESTIMATED", "sample_counts": counts, "rates": rates, "home": h, "away": a,
            "structural": structural, "home_rows": home, "away_rows": away}
