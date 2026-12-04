"""Fixed experimental time-decay/opponent adjustment, not a promoted live model."""
import math
from datetime import date
from historical_model import _estimate_prior_xg
from model import score_matrix, from_score_matrix

HALF_LIFE_DAYS = 180.0
ITERATIONS = 50


def estimate_dynamic(eligible, target, config, *, opponent_adjustment=False, pooling=False, decay=True):
    base = _estimate_prior_xg(eligible, target, config)
    if base["status"] != "ESTIMATED":
        return base
    day = date.fromisoformat(target["date"])
    if any(d >= day for d, _, _ in eligible):
        raise ValueError("candidate requires strictly prior calendar records")
    # Previously the pooled model silently used a fixed prior of 8 regardless
    # of the requested shrinkage, making sensitivity sweeps misleading.
    # Default config remains 8 and therefore preserves published replay values.
    prior_exposure = float(config["shrinkage"])
    weighted = [(r, 2 ** (-(day-d).days / HALF_LIFE_DAYS) if decay else 1.0) for d, _, r in eligible]
    total = math.fsum(w for _, w in weighted)
    if total <= 0:
        return {"status": "BLOCKED", "issues": ["zero_effective_history_weight"]}
    lh = math.fsum(w*r["home_xg"] for r, w in weighted)/total
    la = math.fsum(w*r["away_xg"] for r, w in weighted)/total
    if min(lh, la) <= 0:
        return {"status": "BLOCKED", "issues": ["zero_league_rate"]}
    def key(s):
        return s.strip().casefold()
    if not opponent_adjustment and not pooling:
        def rate(rows, field, prior):
            ids = {r["match_id"] for r in rows}
            subset = [(r, w) for r, w in weighted if r["match_id"] in ids]
            return (sum(w*r[field] for r, w in subset)+config["shrinkage"]*prior)/(sum(w for _, w in subset)+config["shrinkage"])
        h = rate(base["home_rows"], "home_xg", lh)*rate(base["away_rows"], "home_xg", lh)/lh
        a = rate(base["away_rows"], "away_xg", la)*rate(base["home_rows"], "away_xg", la)/la
        details = {"opponent_adjustment": False}
    else:
        observations = []
        teams = set()
        for r, w in weighted:
            home, away = key(r["home_team"]), key(r["away_team"])
            teams.update((home, away))
            observations.extend(((home, away, lh, r["home_xg"], w), (away, home, la, r["away_xg"], w)))
        attack, concede = dict.fromkeys(teams, 1.0), dict.fromkeys(teams, 1.0)
        iterations = ITERATIONS if opponent_adjustment else 1
        for _ in range(iterations):
            an, ad = dict.fromkeys(teams, prior_exposure), dict.fromkeys(teams, prior_exposure)
            dn, dd = dict.fromkeys(teams, prior_exposure), dict.fromkeys(teams, prior_exposure)
            for team, opponent, venue, measured, w in observations:
                an[team] += w*measured; ad[team] += w*venue*concede[opponent]
                dn[opponent] += w*measured; dd[opponent] += w*venue*attack[team]
            damping = .5 if opponent_adjustment else 0.0
            new_a = {t: damping*attack[t]+(1-damping)*an[t]/ad[t] for t in teams}
            new_d = {t: damping*concede[t]+(1-damping)*dn[t]/dd[t] for t in teams}
            change = max(abs(new_a[t]-attack[t])+abs(new_d[t]-concede[t]) for t in teams)
            attack, concede = new_a, new_d
        home, away = key(target["home_team"]), key(target["away_team"])
        h, a = lh*attack[home]*concede[away], la*attack[away]*concede[home]
        details = {"opponent_adjustment": opponent_adjustment, "iterations": iterations, "last_parameter_change": change,
                   "home_attack": attack[home], "away_attack": attack[away],
                   "home_concede": concede[home], "away_concede": concede[away]}
    if not all(math.isfinite(x) and 0 <= x <= 8 for x in (h, a)):
        return {"status": "BLOCKED", "issues": ["forecast_outside_supported_range"]}
    return {**base, "home": h, "away": a,
            "structural": from_score_matrix(score_matrix(h, a, max_goals=30)),
            "rates": {"league_home": lh, "league_away": la, **details},
            "research_parameters": {"half_life_days": HALF_LIFE_DAYS if decay else None, "prior_exposure": prior_exposure,
                                    "pooling": pooling or opponent_adjustment,
                                    "history_window_effect": ("eligibility_only_for_pooled"
                                        if pooling or opponent_adjustment else "rate_window_limit"),
                                    "pooled_formula_uses": ("all_eligible_prior_competition_rows"
                                        if pooling or opponent_adjustment else None)},
            "production_ready": False}
