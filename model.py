"""M99.7.8 diagnostic core; public pre-match analysis enters through engine.py.

Separates market-derived evidence from structural xG evidence. Missing team rates,
xG, odds, injuries and timestamps are never silently imputed; starting lineups are excluded.
"""
from __future__ import annotations
import math
from datetime import datetime
from typing import Any
from prematch_xg_gate import audit_rolling_xg

VERSION = "M100.0.0"
VALID_OUTCOMES = ("H", "D", "A")
VALUE_EDGE_MIN = 0.04
MAX_MARKET_BLEND = 0.25


def assess_input_quality(match: dict[str, Any]) -> dict[str, Any]:
    """Classify the evidence actually supplied for a fixture; never fills missing inputs."""
    if not isinstance(match, dict):
        return {"status": "INSUFFICIENT_DATA", "missing": ["match_object"],
                "team_data_status": "INSUFFICIENT_DATA", "sample_counts": {}}
    missing = []
    home, away = match.get("home_team"), match.get("away_team")
    if not isinstance(home, str) or not home.strip():
        missing.append("home_team")
    if not isinstance(away, str) or not away.strip():
        missing.append("away_team")
    if not isinstance(match.get("competition"), str) or not match.get("competition", "").strip():
        missing.append("competition")
    if not (isinstance(match.get("fixture_date"), str) or isinstance(match.get("kickoff"), str)):
        missing.append("fixture_date_or_kickoff")
    explicit_xg = all(isinstance(match.get(k), (int, float)) and not isinstance(match.get(k), bool)
                      and _finite_input(match[k]) and 0 <= match[k] <= 8
                      for k in ("xg_home", "xg_away"))
    # Goal-rate proxies are not observed xG. Only explicit, externally sourced
    # xG values may drive the structural score matrix.
    team_rates_goal_proxy = derive_xg_from_team_rates(match) is not None
    history_goal_proxy, history_audit = derive_xg_from_history(match)
    history_goal_proxy_available = history_goal_proxy is not None
    if not explicit_xg:
        missing.append("verified_xg")
    odds, _ = validate_1x2(match.get("odds_1x2"))
    if odds is None:
        missing.append("complete_1x2_odds")
    if not match.get("injuries"):
        missing.append("injuries")
    if not isinstance(match.get("historical_matches"), list):
        missing.append("historical_matches")
    if not isinstance(match.get("totals"), dict):
        missing.append("over_under_quotes")
    if not isinstance(match.get("asian_handicap"), dict):
        missing.append("asian_handicap_quotes")
    has_team_identity = isinstance(home, str) and bool(home.strip()) and isinstance(away, str) and bool(away.strip())
    has_any_core = odds is not None or explicit_xg
    status = "COMPLETE_UNVERIFIED" if has_team_identity and odds is not None and explicit_xg and not missing else "PARTIAL" if has_any_core else "INSUFFICIENT_DATA"
    return {
        "status": status,
        "team_data_status": "PROVIDED_UNVERIFIED" if has_team_identity and explicit_xg else "PARTIAL" if has_team_identity else "INSUFFICIENT_DATA",
        "missing": missing,
        "sample_counts": {
            "historical_matches_supplied": len(match.get("historical_matches", [])) if isinstance(match.get("historical_matches"), list) else 0,
            "eligible_prior_matches": history_audit.get("eligible_prior_matches", 0),
            "home_team_split_samples": history_audit.get("home_team_split_samples", 0),
            "away_team_split_samples": history_audit.get("away_team_split_samples", 0),
        },
        "evidence": {
            "complete_1x2_odds": odds is not None,
            "explicit_xg": explicit_xg,
            "verified_explicit_xg": False,
            "provenance_verification": "NOT_PERFORMED_BY_DIAGNOSTIC_CORE",
            "team_rates_goal_proxy_available": team_rates_goal_proxy,
            "history_goal_proxy_available": history_goal_proxy_available,
            "lineups_supplied": bool(match.get("lineups")),
            "injuries_supplied": bool(match.get("injuries")),
            "over_under_quotes_supplied": isinstance(match.get("totals"), dict),
            "asian_handicap_quotes_supplied": isinstance(match.get("asian_handicap"), dict),
        },
        "no_imputation": True,
    }


def _finite_input(value: Any) -> bool:
    try:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    except OverflowError:
        return False


def _valid_decimal(value: Any) -> bool:
    return _finite_input(value) and value > 1


def validate_1x2(odds: Any) -> tuple[dict[str, float] | None, list[str]]:
    if not isinstance(odds, dict):
        return None, ["missing_1x2_odds"]
    out, errors = {}, []
    for key in VALID_OUTCOMES:
        value = odds.get(key)
        if not _valid_decimal(value):
            errors.append(f"invalid_or_missing_odds_{key}")
        else:
            out[key] = float(value)
    return (out if not errors else None), errors


def devig(odds: dict[str, float]) -> dict[str, float]:
    if not odds or any(not _valid_decimal(v) for v in odds.values()):
        raise ValueError("complete decimal odds greater than 1 are required")
    raw = {k: 1.0 / v for k, v in odds.items()}
    total = sum(raw.values())
    return {k: raw[k] / total for k in raw}


def _poisson_pmf(lam: float, max_goals: int) -> list[float]:
    if not isinstance(lam, (int, float)) or isinstance(lam, bool) or not math.isfinite(lam) or not 0 <= lam <= 8:
        raise ValueError("xG must be finite and between 0 and 8")
    values = [math.exp(-lam)]
    for k in range(1, max_goals + 1):
        values.append(values[-1] * lam / k)
    values[-1] += max(0.0, 1.0 - sum(values))
    return values


def score_matrix(xg_home: float, xg_away: float, max_goals: int = 10) -> list[list[float]]:
    # Zero expected goals is valid; missing, negative or non-finite values are not.
    for value in (xg_home, xg_away):
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or not 0 <= value <= 8:
            raise ValueError("both xG inputs are required and must be between 0 and 8")
    home, away = _poisson_pmf(float(xg_home), max_goals), _poisson_pmf(float(xg_away), max_goals)
    matrix = [[h * a for a in away] for h in home]
    total = sum(sum(row) for row in matrix)
    return [[v / total for v in row] for row in matrix]


def _round_1x2_unit_mass(p: dict[str, float]) -> dict[str, float]:
    """Keep six-decimal class presentation at exactly one million units.

    Use largest remainders after flooring H/D/A, with a stable tie order.
    This is only serialization of an already-normalized three-way vector:
    it does not alter xG, calibrated weights, feature estimates, or historic
    immutable predictions. Existing frozen pre-upgrade snapshots are scored
    under their original probability bytes, never silently re-normalized.
    """
    scale = 1_000_000
    scaled = {key: p[key] * scale for key in VALID_OUTCOMES}
    units = {key: math.floor(scaled[key]) for key in VALID_OUTCOMES}
    residual = scale - sum(units.values())
    if residual < 0 or residual > len(VALID_OUTCOMES):
        raise ValueError("score_matrix_invalid_probability_mass")
    priority = sorted(
        VALID_OUTCOMES,
        key=lambda key: (-(scaled[key] - units[key]), VALID_OUTCOMES.index(key)))
    for key in priority[:residual]:
        units[key] += 1
    return {key: units[key] / scale for key in VALID_OUTCOMES}


def from_score_matrix(matrix: list[list[float]]) -> dict[str, Any]:
    p = {"H": 0.0, "D": 0.0, "A": 0.0}
    totals: dict[int, float] = {}
    scorelines = []
    for h, row in enumerate(matrix):
        for a, prob in enumerate(row):
            p["H" if h > a else "A" if h < a else "D"] += prob
            totals[h + a] = totals.get(h + a, 0.0) + prob
            scorelines.append((prob, h, a))
    mass = sum(totals.values())
    p = {k: v / sum(p.values()) for k, v in p.items()}
    over = {str(line): round(sum(v for goals, v in totals.items() if goals > line) / mass, 6)
            for line in (0.5, 1.5, 2.5, 3.5, 4.5)}
    under = {str(line): round(sum(v for goals, v in totals.items() if goals < line) / mass, 6)
             for line in (0.5, 1.5, 2.5, 3.5, 4.5)}
    best = sorted(scorelines, reverse=True)[:5]
    return {
        "probabilities": _round_1x2_unit_mass(p),
        "total_goals_over": over, "total_goals_under": under,
        "expected_goals": {
            "home": round(sum(h * sum(row) for h, row in enumerate(matrix)), 3),
            "away": round(sum(a * matrix[h][a] for h in range(len(matrix)) for a in range(len(matrix[h]))), 3),
        },
        "most_likely_scores": [{"score": f"{h}-{a}", "probability": round(prob / mass, 4)}
                               for prob, h, a in best],
    }


def _market_lines(lines: Any) -> dict[str, Any]:
    if not isinstance(lines, dict):
        return {"status": "UNASSESSED", "lines": {}}
    result = {}
    for line, quotes in lines.items():
        if not isinstance(quotes, dict):
            result[str(line)] = {"status": "UNASSESSED", "reason": "invalid_quote_shape"}
            continue
        over, under = quotes.get("over"), quotes.get("under")
        if not (_valid_decimal(over) and _valid_decimal(under)):
            result[str(line)] = {"status": "UNASSESSED", "reason": "both_over_under_prices_required"}
            continue
        implied = devig({"over": float(over), "under": float(under)})
        result[str(line)] = {"status": "ASSESSED",
            "market_probability": {k: round(v, 4) for k, v in implied.items()},
            "prices": {"over": float(over), "under": float(under)}}
    return {"status": "ASSESSED" if any(x.get("status") == "ASSESSED" for x in result.values()) else "UNASSESSED",
            "lines": result}


def derive_xg_from_team_rates(match: dict[str, Any]) -> dict[str, float] | None:
    """Derive xG only from explicitly supplied team rates and league scoring baselines.

    Expected keys:
      team_rates.home.home_scored_per_match / home_conceded_per_match
      team_rates.away.away_scored_per_match / away_conceded_per_match
      league_rates.home_goals_per_match / away_goals_per_match
    Missing/invalid rates return None; no league-default fallback is applied.
    """
    teams, league = match.get("team_rates"), match.get("league_rates")
    if not isinstance(teams, dict) or not isinstance(league, dict):
        return None
    home, away = teams.get("home"), teams.get("away")
    if not isinstance(home, dict) or not isinstance(away, dict):
        return None
    needed = [
        (home, "home_scored_per_match"), (home, "home_conceded_per_match"),
        (away, "away_scored_per_match"), (away, "away_conceded_per_match"),
        (league, "home_goals_per_match"), (league, "away_goals_per_match"),
    ]
    values = {}
    for obj, key in needed:
        value = obj.get(key)
        if (not isinstance(value, (int, float)) or isinstance(value, bool)
                or not math.isfinite(value) or value < 0):
            return None
        values[key] = float(value)
    lh, la = values["home_goals_per_match"], values["away_goals_per_match"]
    if lh <= 0 or la <= 0:
        return None
    xg_home = values["home_scored_per_match"] * values["away_conceded_per_match"] / lh
    xg_away = values["away_scored_per_match"] * values["home_conceded_per_match"] / la
    if not all(math.isfinite(v) and 0 <= v <= 8 for v in (xg_home, xg_away)):
        return None
    return {"home": round(xg_home, 4), "away": round(xg_away, 4)}



def derive_xg_from_history(match: dict[str, Any]) -> tuple[dict[str, float] | None, dict[str, Any]]:
    """Leakage-safe rolling rates from explicitly supplied completed fixtures.

    Only records with a valid ISO date strictly before fixture_date are eligible.
    Requires >=3 prior home/away observations for each corresponding team split.
    Rows with missing/invalid scores or incomplete identity are ignored.
    """
    target_date = match.get("fixture_date")
    home_name, away_name = match.get("home_team"), match.get("away_team")
    history = match.get("historical_matches")
    if not isinstance(target_date, str) or not isinstance(home_name, str) or not isinstance(away_name, str) or not isinstance(history, list):
        return None, {"status": "UNAVAILABLE", "reason": "fixture_date_team_names_and_history_required"}
    try:
        target = datetime.strptime(target_date[:10], "%Y-%m-%d").date()
    except ValueError:
        return None, {"status": "UNAVAILABLE", "reason": "invalid_fixture_date"}
    eligible = []
    for row in history:
        if not isinstance(row, dict):
            continue
        try:
            d = datetime.strptime(str(row.get("date", ""))[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
        if d >= target:
            continue
        if not isinstance(row.get("home_team"), str) or not isinstance(row.get("away_team"), str):
            continue
        hg, ag = row.get("home_goals"), row.get("away_goals")
        if any(not isinstance(v, int) or isinstance(v, bool) or v < 0 for v in (hg, ag)):
            continue
        if match.get("competition") and row.get("league") != match.get("competition"):
            continue
        eligible.append((d, row))
    def rates(team, side):
        selected = []
        for d, row in eligible:
            if side == "home" and row["home_team"].casefold() == team.casefold():
                selected.append((row["home_goals"], row["away_goals"]))
            elif side == "away" and row["away_team"].casefold() == team.casefold():
                selected.append((row["away_goals"], row["home_goals"]))
        if len(selected) < 3:
            return None
        return (sum(x for x, _ in selected) / len(selected), sum(y for _, y in selected) / len(selected), len(selected))
    hr, ar = rates(home_name, "home"), rates(away_name, "away")
    league_rows = [r for _, r in eligible]
    if hr is None or ar is None or len(league_rows) < 10:
        return None, {"status": "INSUFFICIENT_HISTORY", "eligible_prior_matches": len(eligible),
                      "home_team_split_samples": hr[2] if hr else 0, "away_team_split_samples": ar[2] if ar else 0,
                      "minimum_team_split_samples": 3, "minimum_league_samples": 10}
    league_home = sum(r["home_goals"] for r in league_rows) / len(league_rows)
    league_away = sum(r["away_goals"] for r in league_rows) / len(league_rows)
    if league_home <= 0 or league_away <= 0:
        return None, {"status": "INSUFFICIENT_HISTORY", "reason": "zero_league_baseline"}
    xh = hr[0] * ar[1] / league_home
    xa = ar[0] * hr[1] / league_away
    if not all(math.isfinite(v) and 0 <= v <= 8 for v in (xh, xa)):
        return None, {"status": "INVALID_DERIVED_RATES"}
    return {"home": round(xh, 4), "away": round(xa, 4)}, {
        "status": "DERIVED_FROM_PRIOR_RESULTS", "eligible_prior_matches": len(eligible),
        "home_team_split_samples": hr[2], "away_team_split_samples": ar[2],
        "league_baseline_samples": len(league_rows), "strictly_pre_fixture": True
    }

def derive_recent_goal_features(match: dict[str, Any]) -> dict[str, Any]:
    """Leakage-safe recent scoring/conceding diagnostics; deliberately not a prediction adjustment yet."""
    target_date = match.get("fixture_date")
    home_name, away_name = match.get("home_team"), match.get("away_team")
    history = match.get("historical_matches")
    if (not isinstance(target_date, str) or not isinstance(home_name, str)
            or not isinstance(away_name, str) or not isinstance(history, list)):
        return {"status": "UNAVAILABLE", "reason": "fixture_date_team_names_and_history_required"}
    try:
        target = datetime.strptime(target_date[:10], "%Y-%m-%d").date()
    except ValueError:
        return {"status": "UNAVAILABLE", "reason": "invalid_fixture_date"}
    rows = []
    for row in history:
        if not isinstance(row, dict):
            continue
        try:
            date = datetime.strptime(str(row.get("date", ""))[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
        if date >= target:
            continue
        if match.get("competition") and row.get("league") != match.get("competition"):
            continue
        if not isinstance(row.get("home_team"), str) or not isinstance(row.get("away_team"), str):
            continue
        hg, ag = row.get("home_goals"), row.get("away_goals")
        if any(not isinstance(v, int) or isinstance(v, bool) or v < 0 for v in (hg, ag)):
            continue
        rows.append((date, row))
    rows.sort(key=lambda item: item[0], reverse=True)

    def team_summary(team: str, venue: str) -> dict[str, Any]:
        selected = []
        for date, row in rows:
            if venue == "home" and row["home_team"].casefold() == team.casefold():
                selected.append((row["home_goals"], row["away_goals"]))
            elif venue == "away" and row["away_team"].casefold() == team.casefold():
                selected.append((row["away_goals"], row["home_goals"]))
            elif venue == "all" and row["home_team"].casefold() == team.casefold():
                selected.append((row["home_goals"], row["away_goals"]))
            elif venue == "all" and row["away_team"].casefold() == team.casefold():
                selected.append((row["away_goals"], row["home_goals"]))
        def average(pairs):
            if not pairs:
                return None
            return {"scored": round(sum(x for x, _ in pairs) / len(pairs), 3),
                    "conceded": round(sum(y for _, y in pairs) / len(pairs), 3),
                    "goal_difference": round(sum(x-y for x, y in pairs) / len(pairs), 3),
                    "sample_size": len(pairs)}
        return {"last5": average(selected[:5]), "last10": average(selected[:10]),
                "available_samples": len(selected)}

    home_all = team_summary(home_name, "all")
    away_all = team_summary(away_name, "all")
    home_split = team_summary(home_name, "home")
    away_split = team_summary(away_name, "away")
    enough = home_all["available_samples"] >= 5 and away_all["available_samples"] >= 5
    return {
        "status": "ASSESSED" if enough else "PARTIAL",
        "strictly_pre_fixture": True,
        "competition_scoped": bool(match.get("competition")),
        "eligible_history_rows": len(rows),
        "home_team": {"all_venues": home_all, "home_split": home_split},
        "away_team": {"all_venues": away_all, "away_split": away_split},
        "prediction_adjustment_applied": False,
        "note": "Recent-form features are diagnostic only until temporal out-of-sample validation supports weights."
    }


def analyze(match: dict[str, Any]) -> dict[str, Any]:
    """Fields: odds_1x2={H,D,A}, xg_home, xg_away, totals={2.5:{over,under}},
    asian_handicap={line,home,away}, and optional fixture metadata.
    """
    if not isinstance(match, dict):
        return {"module": "M99 MultiSource Football Analysis", "version": VERSION,
                "status": "INSUFFICIENT_DATA", "errors": ["match_input_must_be_object"],
                "analysis_mode": "DIAGNOSTIC_ONLY", "model_eligible": False, "production_ready": False}
    input_quality = assess_input_quality(match)
    recent_goal_features = derive_recent_goal_features(match)
    rolling_xg_audit = audit_rolling_xg(match)
    odds, odds_errors = validate_1x2(match.get("odds_1x2"))
    errors = list(odds_errors)
    have_explicit_xg = all(isinstance(match.get(k), (int, float)) and not isinstance(match.get(k), bool)
                           and _finite_input(match[k]) and 0 <= match[k] <= 8 for k in ("xg_home", "xg_away"))
    # Never convert goals scored/conceded into a value labelled xG. Rolling
    # goal rates remain diagnostics; structural probabilities require sourced xG.
    history_audit = {"status": "NOT_USED_AS_XG", "reason": "goal_results_are_not_observed_xg"}
    have_xg = have_explicit_xg
    xg_home = float(match["xg_home"]) if have_explicit_xg else None
    xg_away = float(match["xg_away"]) if have_explicit_xg else None
    structural = from_score_matrix(score_matrix(xg_home, xg_away)) if have_xg else None
    market = devig(odds) if odds else None
    if structural is None and market is None:
        return {"module": "M99 MultiSource Football Analysis", "version": VERSION,
                "status": "INSUFFICIENT_DATA", "direction": "NO_CALL", "errors": errors,
                "input_quality": input_quality, "production_ready": False,
                "analysis_mode": "DIAGNOSTIC_ONLY", "model_eligible": False,
                "reason": "need complete valid 1X2 odds or both explicit xG inputs; no synthetic fallback"}
    if structural and market:
        probs = {k: 0.75 * structural["probabilities"][k] + MAX_MARKET_BLEND * market[k] for k in VALID_OUTCOMES}
        basis = "xG_structure_plus_de_vigged_market"
    elif structural:
        probs, basis = dict(structural["probabilities"]), "xG_structure_only"
    else:
        probs, basis = dict(market), "de_vigged_market_only"
    norm = sum(probs.values())
    # Serialize all three probabilities together: independent four-place
    # rounding can produce 0.9999/1.0001 and contaminate outcome scoring.
    # Largest-remainder six-place presentation conserves exactly unit mass.
    # No weights, xG or immutable historical predictions are modified.
    probs = _round_1x2_unit_mass({k: v / norm for k, v in probs.items()})
    ranked = sorted(probs.items(), key=lambda item: item[1], reverse=True)
    direction = {"H": "主胜", "D": "平局", "A": "客胜"}[ranked[0][0]]
    margin = round(ranked[0][1] - ranked[1][1], 4)
    confidence = "高" if margin >= 0.20 else "中" if margin >= 0.09 else "低"
    # Post-match review findings motivated an explicit conflict audit. This is diagnostic
    # only: it does not silently alter probabilities or claim validated new weights.
    signal_audit = {
        "status": "ASSESSED",
        "draw_risk": "ELEVATED" if probs["D"] >= 0.27 or margin < 0.06 else "STANDARD",
        "direction_margin": margin,
        "market_structural_conflict": (
            "MARKET_AND_STRUCTURE_DISAGREE"
            if structural is not None and market is not None
            and max(market, key=market.get) != max(structural["probabilities"], key=structural["probabilities"].get)
            else "NOT_DETECTED" if structural is not None and market is not None
            else "UNASSESSED_REQUIRES_BOTH_MARKET_AND_XG"
        ),
        "probability_adjustment_applied": False,
        "note": "Conflict and draw-risk flags are diagnostics only; do not treat them as calibrated probabilities."
    }
    value_candidates = []
    # Market-only output cannot be called value against the same market used to price it.
    if structural is not None and odds is not None:
        for key in VALID_OUTCOMES:
            roi = probs[key] * odds[key] - 1
            if roi >= VALUE_EDGE_MIN:
                value_candidates.append({"selection": key, "odds": odds[key],
                    "estimated_roi": round(roi, 4), "status": "CANDIDATE_REQUIRES_OOS_VALIDATION"})
    totals = _market_lines(match.get("totals"))
    totals["structural_probabilities"] = (
        {"over": structural["total_goals_over"], "under": structural["total_goals_under"]}
        if structural else None)
    ah = match.get("asian_handicap")
    handicap = {"status": "UNASSESSED", "reason": "complete line and both prices required"}
    if isinstance(ah, dict) and _valid_decimal(ah.get("home")) and _valid_decimal(ah.get("away")) and isinstance(ah.get("line"), (int, float)):
        ahp = devig({"home": float(ah["home"]), "away": float(ah["away"])})
        handicap = {"status": "MARKET_ONLY_DIAGNOSTIC", "line": ah["line"],
            "prices": {"home": ah["home"], "away": ah["away"]},
            "market_probability": {k: round(v, 4) for k, v in ahp.items()},
            "market_lean": "主队盘口侧" if ahp["home"] > ahp["away"] else "客队盘口侧",
            "warning": "no handicap cover probability without a calibrated score model and settlement-specific evaluation"}
    return {
        "module": "M99 MultiSource Football Analysis", "version": VERSION,
        "status": "ANALYZED", "production_ready": False,
        "analysis_mode": "DIAGNOSTIC_ONLY", "model_eligible": False,
        "match": {k: match.get(k) for k in ("competition", "kickoff", "home_team", "away_team")},
        "direction": direction, "direction_code": ranked[0][0], "confidence": confidence,
        "direction_margin": margin, "probabilities": probs, "basis": basis, "structural": structural, "signal_audit": signal_audit,
        "market_1x2": {"status": "ASSESSED" if market else "UNASSESSED",
            "de_vigged_probabilities": {k: round(v, 4) for k, v in market.items()} if market else None,
            "errors": odds_errors},
        "totals": totals, "asian_handicap": handicap, "value_candidates": value_candidates,
        "input_quality": input_quality, "recent_goal_features": recent_goal_features,
        "rolling_xg_audit": rolling_xg_audit,
        "data_quality": {"xg_available": have_xg, "xg_source": "explicit" if have_explicit_xg else "missing",
            "goal_rate_proxies_used_as_xg": False, "history_rate_audit": history_audit, "complete_1x2_available": odds is not None,
            "market_blend_cap": MAX_MARKET_BLEND, "missing_inputs_are_not_imputed": True},
        "production_blockers": ["full M99 feature stack not empirically validated",
            "untouched temporal OOS validation and calibration required",
            "injury evidence and real-time odds timestamps must be provided and audited"],
        "errors": errors,
    }


class PredictionModel:
    """Legacy diagnostic wrapper. Use engine.MODEL for gated pre-match analysis."""
    def predict(self, features: dict[str, Any]) -> dict[str, Any]:
        return analyze(features)
