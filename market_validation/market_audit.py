"""Audit declared bookmaker 1X2 snapshots; descriptive only, no prediction."""
from collections import defaultdict
from typing import Any

from .common import _instant, _finite_number, _http_url, _text

SIDES = ("home", "draw", "away")


def _audit_quotes(quotes: Any, *, match_id: str, kickoff_utc: str,
                     analysis_at_utc: str, allowed_bookmakers: list[str],
                     max_age_seconds: int, min_bookmakers: int = 2,
                     sides: tuple[str, ...] = SIDES,
                     price_issue: str = "invalid_1x2_prices") -> dict:
    """Select latest consistent eligible snapshot per configured bookmaker.

    Quote schema: match_id, bookmaker_id, observed_at_utc, retrieved_at_utc,
    source_url, home, draw, away. Both timestamps must precede the cutoff.
    Caller supplies the bookmaker allowlist; identities are not authenticated.
    """
    issues = []
    cutoff, kickoff = _instant(analysis_at_utc), _instant(kickoff_utc)
    if not _text(match_id):
        issues.append("invalid_match_id")
    if cutoff is None or kickoff is None or cutoff >= kickoff:
        issues.append("invalid_prematch_window")
    if (type(max_age_seconds) is not int or max_age_seconds <= 0):
        issues.append("invalid_max_age_seconds")
    if type(min_bookmakers) is not int or min_bookmakers < 2:
        issues.append("invalid_min_bookmakers")
    allowlist_valid = (isinstance(allowed_bookmakers, list) and bool(allowed_bookmakers)
                       and all(_text(x) for x in allowed_bookmakers))
    allowed = {x.strip().casefold() for x in allowed_bookmakers} if allowlist_valid else set()
    if not allowed:
        issues.append("invalid_bookmaker_allowlist")
    if not isinstance(quotes, list):
        issues.append("quotes_must_be_list")
    result = {"module_version": "M99.7.8-market-gate", "match_id": match_id,
              "status": "REJECT" if issues else "PASS", "issues": issues,
              "eligible": False, "production_ready": False,
              "selected_quotes": [], "rejected_quotes": [],
              "excluded_bookmakers": [], "summary": None}
    if issues:
        return result

    candidates = defaultdict(list)
    for index, quote in enumerate(quotes):
        reasons = []
        if not isinstance(quote, dict):
            result["rejected_quotes"].append({"index": index, "reasons": ["invalid_quote_type"]})
            continue
        name = quote.get("bookmaker_id")
        canonical = name.strip().casefold() if _text(name) else ""
        observed = _instant(quote.get("observed_at_utc"))
        retrieved = _instant(quote.get("retrieved_at_utc"))
        prices = [_finite_number(quote.get(side)) for side in sides]
        if quote.get("match_id") != match_id:
            reasons.append("match_id_mismatch")
        if canonical not in allowed:
            reasons.append("bookmaker_not_allowed")
        if not _http_url(quote.get("source_url")):
            reasons.append("invalid_source_url")
        if not all(p is not None and p > 1 for p in prices):
            reasons.append(price_issue)
        if observed is None or retrieved is None:
            reasons.append("invalid_quote_timestamp")
        else:
            if observed > retrieved:
                reasons.append("observed_after_retrieved")
            if observed > cutoff or retrieved > cutoff:
                reasons.append("quote_after_cutoff")
            if (cutoff - observed).total_seconds() > max_age_seconds:
                reasons.append("stale_quote")
        if reasons:
            result["rejected_quotes"].append({"index": index, "reasons": reasons})
        else:
            candidates[canonical].append((observed, index, prices, quote))

    for bookmaker, rows in sorted(candidates.items()):
        # Any conflicting snapshot at a shared observation time invalidates the
        # company; do not silently pick whichever row appeared last in the file.
        by_time = defaultdict(set)
        for observed, _, prices, _ in rows:
            by_time[observed].add(tuple(prices))
        if any(len(values) > 1 for values in by_time.values()):
            result["excluded_bookmakers"].append({"bookmaker_id": bookmaker,
                                                   "reason": "conflicting_snapshot"})
            continue
        observed, index, prices, quote = max(rows, key=lambda row: (row[0], -row[1]))
        inverse = [1 / price for price in prices]
        total = sum(inverse)
        result["selected_quotes"].append({
            "bookmaker_id": bookmaker, "input_index": index,
            "observed_at_utc": observed.isoformat(),
            "retrieved_at_utc": _instant(quote["retrieved_at_utc"]).isoformat(),
            "source_url": quote["source_url"],
            "prices": dict(zip(sides, prices)),
            "overround": total - 1,
            "normalized_implied_probabilities": dict(zip(sides, [x / total for x in inverse])),
        })
    selected = result["selected_quotes"]
    result["eligible"] = len(selected) >= min_bookmakers
    if not result["eligible"]:
        result["issues"].append("insufficient_eligible_bookmakers")
        result["status"] = "REJECT"
    if selected:
        result["summary"] = {
            "bookmaker_count": len(selected),
            "mean_normalized_implied_probabilities": {
                side: sum(q["normalized_implied_probabilities"][side] for q in selected) / len(selected)
                for side in sides},
            "price_ranges": {side: {"min": min(q["prices"][side] for q in selected),
                                     "max": max(q["prices"][side] for q in selected)} for side in sides},
        }
    return result


def audit_1x2_quotes(quotes: Any, *, match_id: str, kickoff_utc: str,
                     analysis_at_utc: str, allowed_bookmakers: list[str],
                     max_age_seconds: int, min_bookmakers: int = 2) -> dict:
    """Audit 1X2 snapshots using the existing 99.6.22 public interface."""
    return _audit_quotes(quotes, match_id=match_id, kickoff_utc=kickoff_utc,
                         analysis_at_utc=analysis_at_utc,
                         allowed_bookmakers=allowed_bookmakers,
                         max_age_seconds=max_age_seconds, min_bookmakers=min_bookmakers)
