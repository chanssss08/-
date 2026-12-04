"""Group full-time decimal AH/totals quotes by exact quarter-goal line."""
import math
from typing import Any

from .market_audit import _audit_quotes
from .common import _finite_number

MARKET_SIDES = {
    "asian_handicap": ("home_odds", "away_odds"),
    "totals": ("over_odds", "under_odds"),
}


def audit_line_quotes(quotes: Any, *, market: str, match_id: str,
                      kickoff_utc: str, analysis_at_utc: str,
                      allowed_bookmakers: list[str], max_age_seconds: int,
                      min_bookmakers: int = 2) -> dict:
    """Audit each line independently; eligibility means at least one line passes.

    Every row must declare market, period='full_time', odds_format='decimal'.
    Asian handicap rows additionally require line_basis='home'; a negative line
    always means a handicap applied to the home team. Alternative lines remain
    separate; no inference of the company's current main line is performed.
    """
    out = {"module_version": "M99.7.8-market-gate", "market": market, "match_id": match_id,
           "status": "REJECT", "eligible": False, "production_ready": False,
           "issues": [], "groups": [], "rejected_quotes": []}
    if not isinstance(market, str) or market not in MARKET_SIDES:
        out["issues"].append("unsupported_market")
        return out
    config = dict(match_id=match_id, kickoff_utc=kickoff_utc,
                  analysis_at_utc=analysis_at_utc, allowed_bookmakers=allowed_bookmakers,
                  max_age_seconds=max_age_seconds, min_bookmakers=min_bookmakers,
                  sides=MARKET_SIDES[market], price_issue="invalid_two_way_prices")
    probe = _audit_quotes([], **config)
    out["issues"] = [issue for issue in probe["issues"] if issue != "insufficient_eligible_bookmakers"]
    if not isinstance(quotes, list):
        out["issues"].append("quotes_must_be_list")
    if out["issues"]:
        return out

    grouped = {}
    for index, quote in enumerate(quotes):
        reasons = []
        if not isinstance(quote, dict):
            out["rejected_quotes"].append({"index": index, "reasons": ["invalid_quote_type"]})
            continue
        if quote.get("market") != market:
            reasons.append("market_mismatch")
        if quote.get("period") != "full_time":
            reasons.append("unsupported_or_missing_period")
        if quote.get("odds_format") != "decimal":
            reasons.append("unsupported_or_missing_odds_format")
        if market == "asian_handicap" and quote.get("line_basis") != "home":
            reasons.append("handicap_requires_home_line_basis")
        line = _finite_number(quote.get("line"))
        if (line is None or not math.isfinite(line * 4)
                or not (line * 4).is_integer() or (market == "totals" and line <= 0)):
            reasons.append("invalid_quarter_goal_line")
        if reasons:
            out["rejected_quotes"].append({"index": index, "reasons": reasons})
        else:
            grouped.setdefault(line, []).append((index, quote))

    for line, rows in sorted(grouped.items()):
        audit = _audit_quotes([row for _, row in rows], **config)
        audit["module_version"] = "M99.7.8-market-gate"
        audit["line"] = line
        audit["market"] = market
        # Translate subgroup positions back to original input positions.
        for selected in audit["selected_quotes"]:
            selected["input_index"] = rows[selected["input_index"]][0]
        for rejected in audit["rejected_quotes"]:
            rejected["index"] = rows[rejected["index"]][0]
        # Two-way Asian prices include push/half-win settlement; normalized
        # inverse prices are not unconditional match outcome probabilities.
        if audit["summary"]:
            audit["summary"]["mean_normalized_price_weights"] = audit["summary"].pop("mean_normalized_implied_probabilities")
        for selected in audit["selected_quotes"]:
            selected["normalized_price_weights"] = selected.pop("normalized_implied_probabilities")
        out["groups"].append(audit)
    out["eligible"] = any(group["eligible"] for group in out["groups"])
    if out["eligible"]:
        out["status"] = "PASS"
    else:
        out["issues"].append("no_line_has_enough_eligible_bookmakers")
    return out
