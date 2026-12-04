"""Cross-check ordinary M100 market comparisons with optional byte-bound timelines.

If the caller supplied a timeline for a market, research comparisons for that
market must match the timeline's latest *observed* snapshot exactly, including
bookmaker identity, price, line, source URL and time. This does not authenticate
external bookmakers, upstream providers, archive clocks, or an opening price.
The independent xG forecast is never changed by this descriptive market gate.
"""
from __future__ import annotations

from market_validation.common import _instant

MARKETS = ("1x2", "asian_handicap", "totals")


def _selections(market, audit):
    if not isinstance(audit, dict) or not audit.get("eligible"):
        return None
    if market == "1x2":
        return [(None, q) for q in audit.get("selected_quotes", [])]
    selected = []
    for group in audit.get("groups", []):
        if group.get("eligible"):
            selected.extend((group.get("line"), q) for q in group.get("selected_quotes", []))
    return selected


def _same_snapshot(line, q, latest, market):
    """Compare values and timestamps, never unverified provider reputation."""
    if not isinstance(latest, dict) or not isinstance(q, dict):
        return False
    if line != latest.get("line"):
        return False
    for field in ("source_url", "retrieved_at_utc", "observed_at_utc"):
        if field.endswith("_utc"):
            if _instant(q.get(field)) is None or _instant(q.get(field)) != _instant(latest.get(field)):
                return False
        elif q.get(field) != latest.get(field):
            return False
    prices, raw_prices = q.get("prices"), latest.get("prices")
    if not isinstance(prices, dict) or not isinstance(raw_prices, dict) or prices.keys() != raw_prices.keys():
        return False
    return all(type(prices[k]) in (int, float) and type(raw_prices[k]) in (int, float)
               and prices[k] == raw_prices[k] for k in prices)


def crosscheck_market_timelines(audits, timeline_audits, submitted):
    """Return fail-closed per-market evidence checks; never infer production approval.

    NOT_PROVIDED means no byte-bound check was requested. When evidence IS
    submitted, its failure or disagreement blocks that market's comparison.
    """
    out = {"status": "NO_TIMELINE_SUBMITTED", "production_ready": False,
           "external_provenance_authenticated": False, "markets": {}}
    if not isinstance(submitted, dict) or not isinstance(timeline_audits, dict) or any(
            k not in MARKETS for k in submitted):
        out["status"] = "BLOCKED_INVALID_TIMELINE_INPUT"
        out["markets"] = {m: {"status": "BLOCKED", "matched": False,
                                "reason": "invalid_timeline_input"} for m in MARKETS}
        return out
    for market in MARKETS:
        if market not in submitted:
            out["markets"][market] = {"status": "NOT_PROVIDED", "matched": False}
            continue
        audit = timeline_audits.get(market)
        if not isinstance(audit, dict) or audit.get("eligible") is not True:
            out["markets"][market] = {"status": "BLOCKED", "matched": False,
                                      "reason": "timeline_archive_not_eligible"}
            continue
        choices = _selections(market, audits.get(market))
        if not choices:
            out["markets"][market] = {"status": "BLOCKED", "matched": False,
                                      "reason": "no_eligible_market_quotes"}
            continue
        by_bookmaker = {}
        duplicated = False
        for line, quote in choices:
            book = quote.get("bookmaker_id")
            if not isinstance(book, str) or book in by_bookmaker:
                duplicated = True
                break
            by_bookmaker[book] = (line, quote)
        timelines = audit.get("bookmakers")
        if duplicated or not isinstance(timelines, list) or not timelines:
            out["markets"][market] = {"status": "BLOCKED", "matched": False,
                                      "reason": "ambiguous_main_market_line"}
            continue
        by_timeline = {b.get("bookmaker_id"): b.get("latest_observed")
                       for b in timelines if isinstance(b, dict)}
        if (len(by_timeline) != len(timelines) or
                set(by_bookmaker) != set(by_timeline)):
            out["markets"][market] = {"status": "BLOCKED", "matched": False,
                                      "reason": "bookmaker_set_mismatch"}
            continue
        if not all(_same_snapshot(line, quote, by_timeline[book], market)
                   for book, (line, quote) in by_bookmaker.items()):
            out["markets"][market] = {"status": "BLOCKED", "matched": False,
                                      "reason": "latest_snapshot_disagrees_with_raw_bytes"}
            continue
        out["markets"][market] = {
            "status": "OBSERVED_SNAPSHOTS_BYTE_MATCHED_UNAUTHENTICATED",
            "matched": True, "bookmaker_count": len(by_bookmaker),
        }
    out["status"] = ("BLOCKED" if any(x["status"] == "BLOCKED" for x in out["markets"].values())
                     else "OBSERVED_BYTE_CROSSCHECK_ONLY")
    return out
