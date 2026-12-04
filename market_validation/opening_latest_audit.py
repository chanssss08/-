"""Byte-bound bookmaker opening/latest observed timeline, research only.

The earliest *observed* snapshot is NOT a bookmaker's certified opening line.
The latest pre-cutoff snapshot is NOT an exchange's official closing line.
Distinct declared upstream groups are NOT proof of independent source identity,
and observed/retrieved timestamps are NOT remotely attested.
This audit cannot create value/profitability recommendations or affect M100 xG.
"""
from __future__ import annotations

from collections import defaultdict
import base64
import binascii
import hashlib
import json
import math
import re

from market_validation.common import _instant, _http_url, _text

MARKET_PRICES = {
    "1x2": ("home", "draw", "away"),
    "asian_handicap": ("home_odds", "away_odds"),
    "totals": ("over_odds", "under_odds"),
}
MAX_RAW_BYTES = 1_000_000
MAX_QUOTES = 200


def _unique_object(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate_json_key")
        out[k] = v
    return out


def _nonfinite(value):
    raise ValueError("nonfinite_json")


def _float_price(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value <= 1 or value > 10000:
        raise ValueError("invalid_decimal_price")
    return float(value)


def _body(value):
    """JSON-friendly envelope contains exact standard base64, not a data URL."""
    if not isinstance(value, str) or len(value) > 4 * MAX_RAW_BYTES // 3 + 16:
        raise ValueError("missing_raw_body_base64")
    try:
        decoded = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("invalid_raw_body_base64") from exc
    if not 0 < len(decoded) <= MAX_RAW_BYTES:
        raise ValueError("raw_body_size_out_of_bounds")
    if base64.b64encode(decoded).decode("ascii") != value:
        raise ValueError("noncanonical_raw_body_base64")
    return decoded


def _verify_quote(quote, raw_bodies, match_id, market, cutoff, kickoff, oldest):
    if not isinstance(quote, dict):
        raise ValueError("invalid_quote_object")
    capture_id = quote.get("capture_id")
    if not _text(capture_id) or not isinstance(raw_bodies, dict):
        raise ValueError("invalid_capture_id_or_raw_archive")
    raw = _body(raw_bodies.get(capture_id))
    claimed_digest = quote.get("source_body_sha256")
    sha = hashlib.sha256(raw).hexdigest()
    if not isinstance(claimed_digest, str) or claimed_digest != sha:
        raise ValueError("raw_quote_hash_mismatch")
    try:
        source = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object,
                            parse_constant=_nonfinite)
    except (UnicodeDecodeError, ValueError, RecursionError, TypeError) as exc:
        raise ValueError("invalid_raw_quote_json") from exc
    if not isinstance(source, dict):
        raise ValueError("raw_quote_not_object")
    keys = ("match_id", "bookmaker_id", "upstream_group", "source_url", "market",
            "period", "odds_format", "observed_at_utc", "retrieved_at_utc")
    for k in keys:
        if source.get(k) != quote.get(k):
            raise ValueError("raw_quote_mismatch:" + k)
    if (quote["match_id"] != match_id or quote["market"] != market
            or quote["period"] != "full_time" or quote["odds_format"] != "decimal"
            or not _text(quote["bookmaker_id"]) or not _text(quote["upstream_group"])
            or not _http_url(quote["source_url"])
            or not quote["source_url"].startswith("https://")):
        raise ValueError("invalid_quote_fixture_market_or_source")
    observed = _instant(quote["observed_at_utc"])
    retrieved = _instant(quote["retrieved_at_utc"])
    if (observed is None or retrieved is None
            or not oldest <= observed <= retrieved <= cutoff < kickoff):
        raise ValueError("invalid_or_stale_snapshot_time")
    prices = {}
    for k in MARKET_PRICES[market]:
        if k not in source or k not in quote:
            raise ValueError("incomplete_same_company_market_prices")
        price = _float_price(quote[k])
        # Compare numeric value but reject booleans or strings in either record.
        if type(source[k]) not in (int, float) or source[k] != price:
            raise ValueError("raw_quote_price_mismatch:" + k)
        prices[k] = price
    line = None
    if market == "1x2":
        if "line" in quote or "line" in source:
            raise ValueError("line_not_applicable_to_1x2")
    else:
        line = quote.get("line")
        if (type(line) not in (int, float) or not math.isfinite(line)
                or not -20 <= line <= 20 or not float(line * 4).is_integer()
                or source.get("line") != line
                or (market == "totals" and line <= 0)):
            raise ValueError("invalid_or_mismatched_quarter_line")
        if market == "asian_handicap":
            if source.get("line_basis") != "home" or quote.get("line_basis") != "home":
                raise ValueError("asian_handicap_requires_home_line_basis")
        elif "line_basis" in quote or "line_basis" in source:
            raise ValueError("totals_line_must_not_have_handicap_basis")
        # The recorded main-line declaration is needed before comparing line
        # moves: alternate lines must never be silently substituted.
        if source.get("line_role") != "main" or quote.get("line_role") != "main":
            raise ValueError("main_line_not_declared")
    return {
        "capture_id": capture_id,
        "bookmaker_id": quote["bookmaker_id"].strip().casefold(),
        "upstream_group": quote["upstream_group"].strip().casefold(),
        "source_url": quote["source_url"],
        "source_body_sha256": sha,
        "observed_at_utc": observed.isoformat(),
        "retrieved_at_utc": retrieved.isoformat(),
        "observed": observed, "line": line, "prices": prices,
    }



def _relative_1x2_profile(prices):
    """De-vig all THREE full-time prices from one bookmaker snapshot.

    This is a descriptive relative quote distribution, not a model forecast,
    independent bookmaker source verification, or fair-market probability.
    """
    weights = {side: 1.0 / prices[side] for side in MARKET_PRICES["1x2"]}
    total = math.fsum(weights.values())
    return {side: weights[side] / total for side in MARKET_PRICES["1x2"]}


def _relative_1x2_movement(rows):
    """Track all H/D/A relative prices, not just the home decimal odd."""
    earliest, latest = (_relative_1x2_profile(rows[0]["prices"]),
                        _relative_1x2_profile(rows[-1]["prices"]))
    sides = MARKET_PRICES["1x2"]
    delta = {side: latest[side] - earliest[side] for side in sides}
    epsilon = 1e-8
    tokens = [
        side.upper() + "_" + (
            "UP" if delta[side] > epsilon
            else "DOWN" if delta[side] < -epsilon else "UNCHANGED")
        for side in sides]
    signature = ("RELATIVE_1X2_UNCHANGED" if all(abs(x) <= epsilon for x in delta.values())
                 else "RELATIVE_1X2_" + "_".join(tokens))
    relative_path_reversal = any(
        _sign_reversal([_relative_1x2_profile(r["prices"])[side] for r in rows],
                       tolerance=epsilon)
        for side in sides)
    return {
        "earliest_normalized_implied": earliest,
        "latest_normalized_implied": latest,
        "latest_minus_earliest": {side: round(delta[side], 8) for side in sides},
        "movement_signature": signature,
        "relative_path_reversal_in_observed_snapshots": relative_path_reversal,
        "all_three_class_prices_considered": True,
        "prices_are_bookmaker_quotes_not_model_probabilities": True,
        "bookmaker_independence_authenticated": False,
        "production_ready": False,
    }


def _sign_reversal(values, *, tolerance=1e-10):
    """Bidirectional movement, not merely a lower/higher endpoint."""
    steps = [right - left for left, right in zip(values, values[1:])]
    return any(d > tolerance for d in steps) and any(d < -tolerance for d in steps)


def _path_diagnostics(rows, market):
    """Keep price movements within the *same* 1X2 or quarter-line contract.

    This is a descriptive audit of sampled raw quote bytes, not proof that
    unseen intraday movements did not occur.
    """
    grouped = defaultdict(list)
    for r in rows:
        grouped[r["line"] if market != "1x2" else "1x2"].append(r)
    contracts = []
    rebound = False
    intermediate_movement_masked = False
    for line, items in sorted(grouped.items(), key=lambda pair: str(pair[0])):
        sides = {}
        for side in MARKET_PRICES[market]:
            values = [r["prices"][side] for r in items]
            turned = _sign_reversal(values)
            hidden = (len(values) > 2 and math.isclose(values[0], values[-1],
                        abs_tol=1e-10, rel_tol=0)
                      and any(not math.isclose(v, values[0], abs_tol=1e-10,
                                               rel_tol=0) for v in values[1:-1]))
            rebound = rebound or turned
            intermediate_movement_masked = intermediate_movement_masked or hidden
            sides[side] = {
                "min": min(values), "max": max(values),
                "earliest": values[0], "latest": values[-1],
                "reversed_direction_in_observed_path": turned,
                "endpoint_unchanged_but_interior_moved": hidden,
            }
        contracts.append({"line": line if market != "1x2" else None,
                          "observations": len(items), "sides": sides})
    line_path = [r["line"] for r in rows] if market != "1x2" else []
    line_reversal = _sign_reversal(line_path) if line_path else False
    relative_1x2 = (_relative_1x2_movement(rows) if market == "1x2" else None)
    return {
        "observed_snapshots": len(rows), "contracts": contracts,
        "observed_main_line_path": line_path,
        "observed_main_line_reversal": line_reversal,
        "observed_same_contract_price_reversal": rebound,
        "observed_1x2_relative_path_reversal": (
            relative_1x2["relative_path_reversal_in_observed_snapshots"]
            if relative_1x2 is not None else None),
        "endpoint_unchanged_masks_interior_change": intermediate_movement_masked,
        "sampled_path_nonmonotonic": (
            line_reversal or rebound or
            (relative_1x2 is not None and
             relative_1x2["relative_path_reversal_in_observed_snapshots"])),
        "not_a_complete_intraday_market_history": True,
    }

def audit_market_timeline(quotes, *, raw_bodies, match_id, market, kickoff_utc,
                          analysis_at_utc, allowed_bookmakers, min_bookmakers=2,
                          max_latest_age_seconds=86400, max_history_days=30):
    """All-or-nothing descriptive movement audit of price pairs per bookmaker.

    Opening/closing is not inferred: records are earliest/latest *seen* quotes.
    Each company must have at least two distinct observed timestamps. Every
    capture must be bound to original raw bytes and a single bookmaker identity.
    The same observed time for a bookmaker cannot contain conflicting records.
    """
    result = {
        "status": "REJECT", "eligible": False, "production_ready": False,
        "market": market, "match_id": match_id, "issues": [],
        "bookmakers": [], "counted_declared_upstream_groups": 0,
        "source_identity_authenticated": False,
        "upstream_independence_authenticated": False,
        "historical_prematch_publication_authenticated": False,
        "interpretation": "Observed-only price/line movement, not certified opening/closing odds, model probabilities, or value.",
    }
    kickoff, cutoff = _instant(kickoff_utc), _instant(analysis_at_utc)
    if not isinstance(market, str) or market not in MARKET_PRICES or not _text(match_id) or kickoff is None or cutoff is None or cutoff >= kickoff:
        result["issues"].append("invalid_market_fixture_or_cutoff")
    if type(min_bookmakers) is not int or min_bookmakers < 2:
        result["issues"].append("invalid_min_bookmakers")
    if type(max_latest_age_seconds) is not int or not 0 < max_latest_age_seconds <= 86400 * 30:
        result["issues"].append("invalid_max_latest_age_seconds")
    if type(max_history_days) is not int or not 1 <= max_history_days <= 180:
        result["issues"].append("invalid_max_history_days")
    if not isinstance(allowed_bookmakers, list) or not allowed_bookmakers or not all(_text(x) for x in allowed_bookmakers):
        result["issues"].append("missing_allowed_bookmaker_ids")
        allowed = set()
    else:
        allowed = {x.strip().casefold() for x in allowed_bookmakers}
        if len(allowed) != len(allowed_bookmakers):
            result["issues"].append("duplicate_allowed_bookmaker_id")
    if not isinstance(quotes, list) or not 1 <= len(quotes) <= MAX_QUOTES or not isinstance(raw_bodies, dict):
        result["issues"].append("missing_or_oversized_timeline_evidence")
    if result["issues"]:
        return result
    from datetime import timedelta
    oldest = cutoff - timedelta(days=max_history_days)
    sources = defaultdict(list)
    seen = set()
    for i, q in enumerate(quotes):
        try:
            capture_id = q.get("capture_id") if isinstance(q, dict) else None
            if not _text(capture_id) or capture_id in seen:
                raise ValueError("duplicate_or_missing_capture_id")
            seen.add(capture_id)
            valid = _verify_quote(q, raw_bodies, match_id, market, cutoff, kickoff, oldest)
            if valid["bookmaker_id"] not in allowed:
                raise ValueError("bookmaker_not_allowed")
            sources[valid["bookmaker_id"]].append(valid)
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            result["issues"].append({"index": i, "reason": str(exc)})
    if isinstance(raw_bodies, dict) and set(raw_bodies) != seen:
        result["issues"].append("extra_or_missing_source_capture_bodies")
    if result["issues"]:
        return result
    for bookmaker, rows in sorted(sources.items()):
        rows.sort(key=lambda x: x["observed"])
        if len(rows) < 2:
            result["issues"].append({"bookmaker_id": bookmaker, "reason": "no_pair_of_observed_prices"})
            continue
        if len(set(x["observed"] for x in rows)) != len(rows):
            result["issues"].append({"bookmaker_id": bookmaker, "reason": "conflicting_or_repeated_snapshot_time"})
            continue
        if len({x["upstream_group"] for x in rows}) != 1:
            result["issues"].append({"bookmaker_id": bookmaker, "reason": "bookmaker_upstream_changed"})
            continue
        earliest, latest = rows[0], rows[-1]
        if (cutoff - latest["observed"]).total_seconds() > max_latest_age_seconds:
            result["issues"].append({"bookmaker_id": bookmaker, "reason": "latest_quote_stale"})
            continue
        selected = {
            "bookmaker_id": bookmaker, "declared_upstream_group": latest["upstream_group"],
            "earliest_observed": {k: v for k, v in earliest.items() if k not in ("observed", "upstream_group", "bookmaker_id")},
            "latest_observed": {k: v for k, v in latest.items() if k not in ("observed", "upstream_group", "bookmaker_id")},
            # Prices on different handicap/total lines are NOT like-for-like.
            # Preserve original paired quotes while withholding misleading deltas.
            "price_change_latest_minus_earliest": (
                {k: round(latest["prices"][k] - earliest["prices"][k], 8)
                 for k in MARKET_PRICES[market]}
                if market == "1x2" or earliest["line"] == latest["line"] else None),
            "prices_directly_comparable": market == "1x2" or earliest["line"] == latest["line"],
            "price_change_limit": (
                None if market == "1x2" or earliest["line"] == latest["line"]
                else "changed_main_line_not_same_contract"),
            "line_change_latest_minus_earliest": (
                latest["line"] - earliest["line"] if market != "1x2" else None),
            # A numerically negative home handicap change means a stricter
            # condition for the home team to cover, NOT weaker home favoritism.
            "line_move_semantics": (
                None if market == "1x2" else
                "UNCHANGED" if latest["line"] == earliest["line"] else
                "HOME_COVER_CONDITION_STRICTER" if market == "asian_handicap" and latest["line"] < earliest["line"] else
                "HOME_COVER_CONDITION_EASIER" if market == "asian_handicap" else
                "TOTAL_GOALS_THRESHOLD_HIGHER" if latest["line"] > earliest["line"] else
                "TOTAL_GOALS_THRESHOLD_LOWER"),
            "observed_path_diagnostics": _path_diagnostics(rows, market),
            "relative_1x2_market_profile": (
                _relative_1x2_movement(rows) if market == "1x2" else None),
        }
        result["bookmakers"].append(selected)
    upstream = [x["declared_upstream_group"] for x in result["bookmakers"]]
    result["counted_declared_upstream_groups"] = len(set(upstream))
    if len(result["bookmakers"]) < min_bookmakers:
        result["issues"].append("insufficient_valid_bookmakers")
    if len(set(upstream)) < min_bookmakers:
        result["issues"].append("insufficient_distinct_declared_upstreams")
    if result["issues"]:
        result["bookmakers"] = []
        return result
    # Descriptive directional consensus: lines and same-contract prices are
    # distinct signals. Declared upstream diversity is not authenticated.
    direction_rows = []
    for item in result["bookmakers"]:
        line_delta = item["line_change_latest_minus_earliest"]
        if market == "1x2":
            # All 3 relative prices matter. A bookmaker-wide margin change
            # may move raw decimal odds without moving ANY de-vigged class.
            # Comparing only the first/home odd can mask draw/away shifts.
            signal = item["relative_1x2_market_profile"]["movement_signature"]
            basis = "same_company_de_vigged_three_class_price_profile"
        elif line_delta != 0:
            signal = "LINE_UP" if line_delta > 0 else "LINE_DOWN"
            basis = "main_line_change"
        elif item["prices_directly_comparable"]:
            price_deltas = item["price_change_latest_minus_earliest"]
            first_key = MARKET_PRICES[market][0]
            change = price_deltas[first_key]
            signal = "FIRST_SIDE_PRICE_UP" if change > 0 else "FIRST_SIDE_PRICE_DOWN" if change < 0 else "UNCHANGED"
            basis = "same_contract_first_side_decimal_price"
        else:
            signal, basis = "NO_COMPARABLE_SIGNAL", "different_contract"
        direction_rows.append({"bookmaker_id": item["bookmaker_id"],
                               "declared_upstream_group": item["declared_upstream_group"],
                               "signal": signal, "basis": basis})
    signals = {x["signal"] for x in direction_rows}
    bases = {x["basis"] for x in direction_rows}
    if len(signals) == 1 and len(bases) == 1:
        agreement = "UNANIMOUS_OBSERVED"
    elif len(bases) != 1:
        agreement = "MIXED_SIGNAL_BASES_NOT_COMPARABLE"
    else:
        agreement = "DIVERGENT_OBSERVED"
    # Cross-bookmaker "consensus" needs approximately contemporaneous latest
    # observations; otherwise apparent agreement can be from different markets.
    latest_times = [_instant(item["latest_observed"]["observed_at_utc"])
                    for item in result["bookmakers"]]
    earliest_times = [_instant(item["earliest_observed"]["observed_at_utc"])
                      for item in result["bookmakers"]]
    latest_span_seconds = (max(latest_times) - min(latest_times)).total_seconds()
    earliest_span_seconds = (max(earliest_times) - min(earliest_times)).total_seconds()
    max_consensus_skew_seconds = 3600
    if latest_span_seconds > max_consensus_skew_seconds:
        agreement = "WITHHELD_NONCONTEMPORANEOUS_QUOTES"
    elif earliest_span_seconds > max_consensus_skew_seconds:
        agreement = "WITHHELD_NONCONTEMPORANEOUS_BASELINES"
    # Shared move direction does not mean the same current contract: two
    # companies can both raise their main line while quoting different lines.
    latest_main_lines = (
        sorted({item["latest_observed"]["line"] for item in result["bookmakers"]})
        if market != "1x2" else [])
    earliest_main_lines = (
        sorted({item["earliest_observed"]["line"] for item in result["bookmakers"]})
        if market != "1x2" else [])
    latest_lines_comparable = market == "1x2" or len(latest_main_lines) == 1
    earliest_lines_comparable = market == "1x2" or len(earliest_main_lines) == 1
    if (not latest_lines_comparable and
            latest_span_seconds <= max_consensus_skew_seconds and
            earliest_span_seconds <= max_consensus_skew_seconds):
        agreement = "WITHHELD_DIFFERENT_MAIN_LINES"
    elif (not earliest_lines_comparable and
          latest_span_seconds <= max_consensus_skew_seconds and
          earliest_span_seconds <= max_consensus_skew_seconds):
        agreement = "WITHHELD_DIFFERENT_EARLIEST_MAIN_LINES"
    if (agreement in ("UNANIMOUS_OBSERVED", "DIVERGENT_OBSERVED") and
            any(item["observed_path_diagnostics"]["sampled_path_nonmonotonic"]
                for item in result["bookmakers"])):
        agreement = "WITHHELD_NONMONOTONIC_OBSERVED_PATH"
    result["direction_consensus"] = {
        "latest_main_lines": latest_main_lines,
        "latest_main_lines_comparable": latest_lines_comparable,
        "earliest_main_lines": earliest_main_lines,
        "earliest_main_lines_comparable": earliest_lines_comparable,
        "status": agreement,
        "latest_observation_span_seconds": latest_span_seconds,
        "earliest_observation_span_seconds": earliest_span_seconds,
        "earliest_observations_contemporaneous": earliest_span_seconds <= max_consensus_skew_seconds,
        "some_bookmaker_path_nonmonotonic": any(
            item["observed_path_diagnostics"]["sampled_path_nonmonotonic"]
            for item in result["bookmakers"]),
        "endpoint_masked_intra_period_movement": any(
            item["observed_path_diagnostics"]["endpoint_unchanged_masks_interior_change"]
            for item in result["bookmakers"]),
        "maximum_comparable_span_seconds": max_consensus_skew_seconds,
        "latest_observations_contemporaneous": latest_span_seconds <= max_consensus_skew_seconds,
        "per_bookmaker": direction_rows,
        "bookmaker_count": len(direction_rows),
        "authenticated_independence": False,
        "institutional_intent_inferred": False,
        "betting_recommendation": "NO_CALL",
        "interpretation": "Observed descriptive alignment only; line moves and price moves cannot be merged into institutional sentiment."
    }
    result["eligible"] = True
    result["status"] = "DESCRIPTIVE_RAW_BYTES_BOUND_NOT_AUTHENTICATED"
    return result
