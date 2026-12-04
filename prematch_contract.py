"""Record-level evidence gate for the public engine; never production approval."""
from __future__ import annotations

import hashlib
import json
import math
from datetime import date

from market_validation.common import _finite_number, _http_url, _instant, _text
from market_validation.market_audit import audit_1x2_quotes
from market_validation.line_market_audit import audit_line_quotes

OFFICIAL_TYPES = {"official", "club_official", "league_official", "competition_official"}
FIELDS = ("fixture", "odds_1x2", "xg", "asian_handicap", "totals", "lineups",
          "injuries", "historical_matches", "market_quotes")


def evidence_sha256(value):
    """SHA-256 of exact canonical JSON values; upstream must hash actual inputs."""
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _number(value, low=0, high=None):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and _finite_number(value) is not None and value >= low
            and (high is None or value <= high))


def _prices(values):
    return all(_number(value, low=1) and value > 1 for value in values)


def _players(value, count=None):
    return (isinstance(value, list) and (count is None or len(value) == count)
            and all(_text(player) for player in value)
            and len({p.strip().casefold() for p in value}) == len(value))


def _quarter(value, totals=False):
    return (_number(value, low=0 if totals else -20, high=20)
            and (not totals or value > 0) and (float(value) * 4).is_integer())


def _values(match):
    return {
        "fixture": {key: match.get(key) for key in ("match_id", "competition", "home_team", "away_team", "kickoff_utc")},
        "xg": {"home": match.get("xg_home"), "away": match.get("xg_away")},
        **{key: match.get(key) for key in FIELDS if key not in {"fixture", "xg"} and (key != "lineups" or "lineups" in match)},
    }


def validate_prematch(match, *, analysis_at_utc=None, market_policy=None):
    issues = []
    row = match if isinstance(match, dict) else {}
    if not isinstance(match, dict):
        issues.append("match_must_be_object")
    kickoff, cutoff = _instant(row.get("kickoff_utc")), _instant(analysis_at_utc)
    if kickoff is None:
        issues.append("invalid_kickoff_utc")
    if cutoff is None:
        issues.append("explicit_analysis_at_utc_required")
    if kickoff and cutoff and cutoff >= kickoff:
        issues.append("analysis_must_precede_kickoff")
    for key in ("match_id", "competition", "home_team", "away_team"):
        if not _text(row.get(key)):
            issues.append("invalid_identity:" + key)
    if (_text(row.get("home_team")) and _text(row.get("away_team"))
            and row["home_team"].strip().casefold() == row["away_team"].strip().casefold()):
        issues.append("home_and_away_must_differ")
    if row.get("kickoff") is not None and _instant(row["kickoff"]) != kickoff:
        issues.append("conflicting_kickoff_alias")
    if row.get("fixture_date") is not None and (kickoff is None or row["fixture_date"] != kickoff.date().isoformat()):
        issues.append("fixture_date_must_match_utc_kickoff_date")
    if any(key in row for key in ("actual", "result", "home_goals", "away_goals", "score")):
        issues.append("target_outcome_fields_forbidden")
    if row.get("odds_format") != "decimal" or row.get("market_period") != "full_time":
        issues.append("explicit_full_time_decimal_markets_required")
    odds = row.get("odds_1x2")
    if not isinstance(odds, dict) or not _prices([odds.get(k) for k in ("H", "D", "A")]):
        issues.append("complete_valid_1x2_required")
    if not all(_number(row.get(k), high=8) for k in ("xg_home", "xg_away")):
        issues.append("both_forecast_xg_values_must_be_in_0_8")
    ah = row.get("asian_handicap")
    if (not isinstance(ah, dict) or ah.get("line_basis") != "home" or not _quarter(ah.get("line"))
            or not _prices([ah.get("home"), ah.get("away")])):
        issues.append("complete_home_basis_handicap_required")
    totals = row.get("totals")
    total_lines = []
    valid_total_quotes = {}
    if not isinstance(totals, dict) or not totals:
        issues.append("complete_totals_required")
    else:
        for raw_line, quote in totals.items():
            line = _finite_number(raw_line) if isinstance(raw_line, str) else None
            if (not _quarter(line, totals=True) or not isinstance(quote, dict)
                    or not _prices([quote.get("over"), quote.get("under")])):
                issues.append("invalid_totals_line_or_prices")
            elif line in total_lines:
                issues.append("duplicate_canonical_totals_line")
            else:
                total_lines.append(line)
                valid_total_quotes[line] = quote
    lineup = row.get("lineups")
    if "lineups" in row and (not isinstance(lineup, dict) or lineup.get("status") != "CONFIRMED"
            or not _players(lineup.get("home_xi"), 11) or not _players(lineup.get("away_xi"), 11)):
        issues.append("confirmed_distinct_full_xis_required")
    elif "lineups" in row and {p.strip().casefold() for p in lineup["home_xi"]} & {p.strip().casefold() for p in lineup["away_xi"]}:
        issues.append("player_cannot_be_in_both_xis")
    injuries = row.get("injuries")
    if (not isinstance(injuries, dict) or injuries.get("status") != "REPORTED"
            or not _players(injuries.get("home")) or not _players(injuries.get("away"))):
        issues.append("explicit_injury_reports_required")
    history = row.get("historical_matches")
    if not isinstance(history, list):
        issues.append("historical_matches_list_required")
    else:
        seen_history = set()
        for index, item in enumerate(history):
            try:
                if not isinstance(item, dict):
                    raise ValueError()
                day = date.fromisoformat(item["date"])
                if item["date"] != day.isoformat() or not kickoff or day >= kickoff.date():
                    raise ValueError()
                if any(not _text(item.get(k)) for k in ("league", "home_team", "away_team")):
                    raise ValueError()
                if item["league"].strip().casefold() != row.get("competition", "").strip().casefold():
                    raise ValueError()
                key = (day, item["home_team"].strip().casefold(), item["away_team"].strip().casefold())
                if key[1] == key[2] or key in seen_history:
                    raise ValueError()
                seen_history.add(key)
                if any(type(item.get(k)) is not int or not 0 <= item[k] <= 2 ** 53 - 1 for k in ("home_goals", "away_goals")):
                    raise ValueError()
            except (ValueError, TypeError, KeyError, AttributeError):
                issues.append(f"invalid_or_nonprior_history:{index}")

    policy = market_policy if isinstance(market_policy, dict) else {}
    feature_age = policy.get("max_feature_age_seconds")
    if type(feature_age) is not int or feature_age <= 0:
        issues.append("explicit_positive_max_feature_age_required")
    sources = {}
    for index, source in enumerate(row.get("sources") if isinstance(row.get("sources"), list) else []):
        if not isinstance(source, dict):
            issues.append(f"invalid_source:{index}")
            continue
        source_id = source.get("source_id")
        stamp = _instant(source.get("retrieved_at_utc"))
        if (not all(_text(source.get(k)) for k in ("source_id", "provider_id", "independence_group"))
                or not _http_url(source.get("url")) or stamp is None or (cutoff and stamp > cutoff)):
            issues.append(f"invalid_or_late_source:{index}")
            continue
        if source_id in sources:
            issues.append("duplicate_source_id")
        sources[source_id] = source

    evidence = row.get("evidence") if isinstance(row.get("evidence"), dict) else {}
    bindings = {}
    providers, groups = set(), set()
    for field, value in _values(row).items():
        item = evidence.get(field)
        if not isinstance(item, dict) or not _text(item.get("source_id")) or item["source_id"] not in sources:
            issues.append("missing_field_evidence:" + field)
            continue
        source = sources[item["source_id"]]
        observed, retrieved = _instant(item.get("observed_at_utc")), _instant(item.get("retrieved_at_utc"))
        source_time = _instant(source["retrieved_at_utc"])
        if observed is None or retrieved is None or observed > retrieved or retrieved > source_time:
            issues.append("invalid_field_evidence_time:" + field)
            continue
        if cutoff and (retrieved > cutoff or observed > cutoff):
            issues.append("field_evidence_after_cutoff:" + field)
            continue
        field_issue_count = len(issues)
        if field in {"xg", "lineups", "injuries"} and cutoff and type(feature_age) is int and feature_age > 0:
            if (cutoff - observed).total_seconds() > feature_age:
                issues.append("stale_field_evidence:" + field)
        try:
            if item.get("value_sha256") != evidence_sha256(value):
                issues.append("field_value_hash_mismatch:" + field)
        except (TypeError, ValueError, OverflowError, RecursionError):
            issues.append("field_value_not_canonical_json:" + field)
        if field == "xg" and item.get("kind") != "prematch_forecast":
            issues.append("xg_requires_prematch_forecast_semantics")
        if field == "lineups" and (not isinstance(source.get("source_type"), str) or source["source_type"] not in OFFICIAL_TYPES):
            issues.append("lineup_requires_declared_official_source")
        if len(issues) != field_issue_count:
            continue
        providers.add(source["provider_id"].strip().casefold())
        groups.add(source["independence_group"].strip().casefold())
        bindings[field] = {"source_id": item["source_id"], "observed": observed, "retrieved": retrieved}
    if len(providers) < 2 or len(groups) < 2:
        issues.append("two_used_declared_independent_providers_required")

    audits = {}
    quote_sets = row.get("market_quotes") if isinstance(row.get("market_quotes"), dict) else {}
    config = dict(match_id=row.get("match_id") if _text(row.get("match_id")) else "",
                  kickoff_utc=row.get("kickoff_utc"), analysis_at_utc=analysis_at_utc,
                  allowed_bookmakers=policy.get("allowed_bookmakers"),
                  max_age_seconds=policy.get("max_quote_age_seconds"), min_bookmakers=policy.get("min_bookmakers", 2))
    reference = policy.get("reference_bookmaker_id")
    if not _text(reference):
        issues.append("explicit_reference_bookmaker_required")
        reference = ""
    reference = reference.strip().casefold()
    for market in ("1x2", "asian_handicap", "totals"):
        quotes = quote_sets.get(market)
        if isinstance(quotes, list) and any(not isinstance(q, dict) or q.get("market") != market or q.get("period") != "full_time" or q.get("odds_format") != "decimal" for q in quotes):
            issues.append("explicit_matching_full_time_decimal_quotes_required:" + market)
        audits[market] = (audit_1x2_quotes(quotes, **config) if market == "1x2"
                          else audit_line_quotes(quotes, market=market, **config))
        if not audits[market]["eligible"]:
            issues.append("market_quote_audit_failed:" + market)

    def reference_quote(market, line=None):
        audit = audits[market]
        selected = audit.get("selected_quotes", [])
        if line is not None:
            group = next((g for g in audit.get("groups", []) if g["line"] == line and g["eligible"]), None)
            selected = group["selected_quotes"] if group else []
        ref = next((q for q in selected if q["bookmaker_id"] == reference), None)
        if ref is None:
            issues.append("reference_quote_missing_for_core_line:" + market)
        return ref

    references = []
    ref = reference_quote("1x2")
    if ref:
        if not isinstance(odds, dict) or any(odds.get(k) != ref["prices"][s] for k, s in (("H", "home"), ("D", "draw"), ("A", "away"))):
            issues.append("core_1x2_must_match_reference_snapshot")
        references.append(("odds_1x2", ref))
    if isinstance(ah, dict) and _quarter(ah.get("line")):
        ref = reference_quote("asian_handicap", ah["line"])
        if ref:
            if ah.get("home") != ref["prices"]["home_odds"] or ah.get("away") != ref["prices"]["away_odds"]:
                issues.append("core_handicap_must_match_reference_snapshot")
            references.append(("asian_handicap", ref))
    for line in total_lines:
        ref = reference_quote("totals", line)
        if ref:
            core = valid_total_quotes[line]
            if core.get("over") != ref["prices"]["over_odds"] or core.get("under") != ref["prices"]["under_odds"]:
                issues.append("core_totals_must_match_reference_snapshot")
            references.append(("totals", ref))
    for field, ref in references:
        binding = bindings.get(field)
        if binding:
            source = sources[binding["source_id"]]
            if (source["url"] != ref["source_url"] or binding["observed"] != _instant(ref["observed_at_utc"])
                    or binding["retrieved"] != _instant(ref["retrieved_at_utc"])):
                issues.append("reference_evidence_binding_mismatch:" + field)
    # The quote-set hash binds all copied quote data; selected quotes additionally
    # need a registered source whose retrieval is no earlier than the quote.
    for market, audit in audits.items():
        selected = audit.get("selected_quotes", []) if market == "1x2" else [q for g in audit.get("groups", []) if g["eligible"] for q in g["selected_quotes"]]
        for quote in selected:
            if not any(s["url"] == quote["source_url"] and _instant(s["retrieved_at_utc"]) >= _instant(quote["retrieved_at_utc"]) for s in sources.values()):
                issues.append("selected_quote_source_unbound:" + market)
            batch = bindings.get("market_quotes")
            if batch and (batch["observed"] < _instant(quote["observed_at_utc"])
                          or batch["retrieved"] < _instant(quote["retrieved_at_utc"])):
                issues.append("quote_set_evidence_precedes_selected_snapshot:" + market)
    return {"contract_version": "M99.7.12-prematch-v1", "model_eligible": not issues,
            "analysis_at_utc": cutoff.isoformat() if cutoff else None,
            "issues": list(dict.fromkeys(issues)), "market_audits": audits,
            "bound_fields": sorted(bindings), "declared_provider_count": len(providers),
            "declared_independence_groups": sorted(groups), "production_ready": False,
            "external_provenance_authenticated": False,
            "note": "Value/time/source declarations are checked structurally, not independently authenticated. No full-model or production validation is established."}
