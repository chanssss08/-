"""Unified M100 research entry; independent forecasts and audited market context."""
from __future__ import annotations

from historical_model import forecast_history
from historical_xg_archive_audit import audit_historical_xg_archives
from market_validation.common import _instant
from market_validation.market_audit import audit_1x2_quotes
from market_validation.line_market_audit import audit_line_quotes
from model import score_matrix, VERSION
from scripts.backtest_asian_handicap import handicap_components, settle_leg
from source_reconciliation import reconcile_claims, FIXTURE_FIELDS



def settlement_projection(matrix, market, line, prices):
    """Five-way quarter-line settlement and theoretical model return, not ROI."""
    components = handicap_components(line)
    sides = ("home", "away") if market == "asian_handicap" else ("over", "under")
    if market not in ("asian_handicap", "totals") or components is None:
        raise ValueError("supported quarter line required")
    out = {s: {"win": 0.0, "half_win": 0.0, "push": 0.0, "half_loss": 0.0, "loss": 0.0,
               "theoretical_net_per_unit": 0.0} for s in sides}
    for h, row in enumerate(matrix):
        for a, p in enumerate(row):
            for i, side in enumerate(sides):
                margin = h - a if market == "asian_handicap" else h + a
                legs = [settle_leg(margin if i == 0 else -margin,
                                  c * (1 if i == 0 else -1) if market == "asian_handicap" else c * (-1 if i == 0 else 1),
                                  prices[side]) for c in components]
                labels = [x[0] for x in legs]
                label = "win" if all(x == "win" for x in labels) else "half_win" if "win" in labels else "push" if all(x == "push" for x in labels) else "half_loss" if "push" in labels else "loss"
                out[side][label] += p
                out[side]["theoretical_net_per_unit"] += p * sum(x[1] for x in legs) / len(legs)
    return out


def analyze(envelope):
    """A research analysis can succeed while all live recommendations stay NO_CALL."""
    data = envelope if isinstance(envelope, dict) else {}
    target = data.get("target") if isinstance(data.get("target"), dict) else {}
    asof = data.get("analysis_at_utc")
    forecast = forecast_history(target, data.get("history"), analysis_at_utc=asof, config=data.get("history_config"))
    # Historical xG bytes are optional for legacy research comparisons, but any
    # supplied archive must be valid; strict callers can require the archive.
    # Even an eligible offline archive does not authenticate the remote publisher
    # or historical publication clock and NEVER makes production ready.
    archive_required = data.get("require_historical_xg_archives", False)
    has_archive = "historical_xg_archives" in data
    historical_evidence = {
        "status": "NOT_PROVIDED", "eligible": False, "production_ready": False,
        "source_authenticated": False, "timestamp_authenticated": False,
        "issues": ["historical_xg_archive_not_supplied"]}
    if type(archive_required) is not bool:
        historical_evidence.update(status="BLOCKED",
                                   issues=["invalid_archive_requirement_flag"])
    elif has_archive and forecast["status"] == "RESEARCH_FORECAST":
        historical_evidence = audit_historical_xg_archives(
            data.get("history"), forecast["eligible_history_ids"],
            data["historical_xg_archives"],
            target_kickoff_utc=target.get("kickoff_utc"), analysis_at_utc=asof,
            max_age_seconds=data.get("historical_xg_archive_max_age_seconds", 86400))
    elif has_archive:
        historical_evidence.update(status="BLOCKED",
                                   issues=["historical_forecast_unavailable_for_archive_audit"])
    if (has_archive or archive_required or type(archive_required) is not bool) and not historical_evidence["eligible"]:
        forecast = {"model": "M100_HISTORICAL_XG_V1",
                    "prediction_scope": "HISTORICAL_XG_RESEARCH",
                    "status": "BLOCKED_HISTORY_FORECAST", "direction": "NO_CALL",
                    "probabilities": None, "goal_forecast": None, "structural": None,
                    "issues": ["historical_xg_archive_gate_failed"],
                    "market_inputs_used": False,
                    "external_provenance_authenticated": False,
                    "production_ready": False}
    sources = reconcile_claims(data.get("source_claims", []), match_id=target.get("match_id"),
                               analysis_at_utc=asof, max_age_seconds=data.get("source_max_age_seconds", 86400))
    matches_target = False
    if sources["declared_fixture_consensus"]:
        matches_target = True
        for key in FIXTURE_FIELDS:
            value = sources["fields"][key]["value"]
            target_value = target.get(key)
            if key == "kickoff_utc":
                parsed = _instant(target_value)
                target_value = parsed.isoformat() if parsed else None
            if value != target_value:
                matches_target = False
        if not matches_target:
            sources["status"] = "SOURCE_TARGET_MISMATCH"
            sources["declared_fixture_consensus"] = False
    sources["matches_target"] = matches_target if sources["fields"] else False
    policy = data.get("market_policy") if isinstance(data.get("market_policy"), dict) else {}
    quotes = data.get("market_quotes") if isinstance(data.get("market_quotes"), dict) else {}
    config = dict(match_id=target.get("match_id"), kickoff_utc=target.get("kickoff_utc"),
                  analysis_at_utc=asof, allowed_bookmakers=policy.get("allowed_bookmakers"),
                  max_age_seconds=policy.get("max_quote_age_seconds"), min_bookmakers=policy.get("min_bookmakers", 2))
    q1 = quotes.get("1x2", [])
    semantic_errors = [i for i, q in enumerate(q1) if not isinstance(q, dict) or q.get("period") != "full_time"
                       or q.get("market") != "1x2" or q.get("odds_format") != "decimal"] if isinstance(q1, list) else []
    audits = {"1x2": audit_1x2_quotes(q1, **config),
              **{m: audit_line_quotes(quotes.get(m, []), market=m, **config) for m in ("asian_handicap", "totals")}}
    if semantic_errors:
        audits["1x2"].update(status="REJECT", eligible=False, summary=None)
        audits["1x2"]["issues"].append("explicit_full_time_decimal_1x2_required")
        audits["1x2"]["invalid_semantic_indexes"] = semantic_errors
    comparisons = {"1x2": None, "asian_handicap": [], "totals": [], "probability_blending_applied": False}
    if forecast["status"] == "RESEARCH_FORECAST":
        if audits["1x2"]["eligible"]:
            market = audits["1x2"]["summary"]["mean_normalized_implied_probabilities"]
            comparisons["1x2"] = {"model_minus_market": {k: forecast["probabilities"][k] - market[s]
                                      for k, s in zip("HDA", ("home", "draw", "away"))},
                                    "market_probabilities": market,
                                    "interpretation": "Uncalibrated research difference; not a verified value signal."}
        means = forecast["goal_forecast"]
        from m100_score_dependence import research_score_matrix
        matrix = research_score_matrix(means["home"], means["away"],
                                       variant=forecast.get("research_variant", "baseline"))
        for market in ("asian_handicap", "totals"):
            for group in audits[market]["groups"]:
                if not group["eligible"]:
                    continue
                for quote in group["selected_quotes"]:
                    raw = quote["prices"]
                    names = ("home", "away") if market == "asian_handicap" else ("over", "under")
                    keys = ("home_odds", "away_odds") if market == "asian_handicap" else ("over_odds", "under_odds")
                    prices = dict(zip(names, (raw[k] for k in keys)))
                    comparisons[market].append({"bookmaker_id": quote["bookmaker_id"], "line": group["line"],
                        "settlement": settlement_projection(matrix, market, group["line"], prices),
                        "interpretation": "Theoretical model settlement, not realized ROI or a recommendation."})
    ready = forecast["status"] == "RESEARCH_FORECAST"
    result = {"version": VERSION, "status": "RESEARCH_ANALYZED" if ready else "BLOCKED_HISTORY_FORECAST",
            "analysis_mode": "INDEPENDENT_HISTORY_RESEARCH", "direction": "NO_CALL",
            "research_forecast": forecast, "historical_xg_evidence_audit": historical_evidence,
            "source_reconciliation": sources, "market_audits": audits,
            "market_comparison": comparisons, "production_ready": False,
            "recommendation_blockers": ["full M100 model lacks untouched temporal validation and calibration",
                                        "external source identities and declared upstream independence are not authenticated",
                                        "injury effects have not been estimated; starting lineups are excluded"],
            "legacy_entry": "engine.analyze retains strict M99 record gate during migration"}
    # Optional RAW-SOURCE-BYTE timeline. Separate from xG estimates and from
    # unverified market price comparisons; no actual opening or closing claims.
    if "market_timeline" in data:
        from market_validation.opening_latest_audit import audit_market_timeline
        history_markets = data.get("market_timeline")
        timeline = {}
        if not isinstance(history_markets, dict) or any(
                m not in ("1x2", "asian_handicap", "totals") for m in history_markets):
            timeline["input"] = {
                "status": "REJECT", "eligible": False, "production_ready": False,
                "issues": ["invalid_market_timeline_payload_or_market"]}
        else:
            for name in ("1x2", "asian_handicap", "totals"):
                timeline_data = history_markets.get(name)
                if timeline_data is None:
                    timeline[name] = {"status": "NOT_PROVIDED", "eligible": False,
                                      "production_ready": False}
                elif not isinstance(timeline_data, dict):
                    timeline[name] = {"status": "REJECT", "eligible": False,
                                      "production_ready": False,
                                      "issues": ["invalid_market_capture_group"]}
                else:
                    timeline[name] = audit_market_timeline(
                        timeline_data.get("quotes"), raw_bodies=timeline_data.get("raw_bodies"),
                        match_id=target.get("match_id"), market=name,
                        kickoff_utc=target.get("kickoff_utc"), analysis_at_utc=asof,
                        allowed_bookmakers=policy.get("allowed_bookmakers"),
                        min_bookmakers=policy.get("min_bookmakers", 2),
                        max_latest_age_seconds=policy.get("max_quote_age_seconds", 86400),
                        max_history_days=timeline_data.get("max_history_days", 30))
        result["market_timeline_audits"] = timeline
        result["market_timeline_does_not_affect_xg"] = True
        # A separately supplied raw-byte timeline must not silently disagree
        # with the unauthenticated market_quotes used for the research comparison.
        # The independent historical xG estimate remains unchanged.
        from market_validation.timeline_consistency import crosscheck_market_timelines
        crosscheck = crosscheck_market_timelines(audits, timeline, history_markets)
        result["market_timeline_crosscheck"] = crosscheck
        for name, evidence in crosscheck["markets"].items():
            if evidence["status"] == "BLOCKED":
                comparisons[name] = None if name == "1x2" else []
                result["recommendation_blockers"].append(
                    name + " market comparison contradicts or lacks submitted raw evidence")
    # Fixture congestion is diagnosed from the full competition schedule,
    # never inferred solely from xG league history, goals, or bookmaker prices.
    # Audit failure is visible but does not cancel the match research forecast.
    # No unvalidated fatigue multiplier or lineup inputs enter probabilities.
    if "schedule_evidence" in data:
        from schedule_load_audit import audit_schedule_load
        schedule = data.get("schedule_evidence")
        if isinstance(schedule, dict):
            result["schedule_load_audit"] = audit_schedule_load(
                target, schedule.get("fixtures"),
                raw_bodies=schedule.get("raw_bodies"), analysis_at_utc=asof,
                max_history_days=schedule.get("max_history_days", 30))
        else:
            result["schedule_load_audit"] = {
                "status": "BLOCKED", "eligible": False, "production_ready": False,
                "feature_weight_applied": 0.0, "lineup_analysis_applied": False,
                "issues": ["invalid_schedule_evidence_envelope"]}
        result["schedule_evidence_changes_forecast"] = False
    if 'player_availability' in data:
        from player_availability import audit_availability
        result['player_availability_audit'] = audit_availability(
            data['player_availability'], target, asof,
            data.get('availability_max_age_seconds', 172800))
    # Opt-in screenshot workflow: only card identities are permitted.
    # A source index captured after the prediction cutoff cannot verify an
    # earlier analysis; a matching but unauthenticated source is not consensus.
    if 'screenshot_match_card' in data or 'fixture_evidence_index' in data:
        from match_card_audit import audit_match_cards, _label
        try:
            card_audit = audit_match_cards(
                [data.get('screenshot_match_card')],
                data.get('fixture_evidence_index'), analysis_at_utc=asof,
                aliases=data.get('screenshot_aliases'),
                raw_capture_bundles=data.get('fixture_raw_bundles'),
                require_raw_fixture_bytes=data.get('require_fixture_raw_bytes', False))
            card_match = card_audit['matches'][0]
            if card_audit['cards_source_matched'] == 1:
                external = [f for f in data['fixture_evidence_index']['fixtures']
                            if isinstance(f, dict) and
                            f.get('match_id') == card_match['fixture_id']]
                target_match = (
                    len(external) == 1 and
                    card_match['fixture_id'] == target.get('match_id') and
                    _instant(card_match['kickoff_utc']) == _instant(target.get('kickoff_utc')) and
                    _label(external[0].get('competition')) == _label(target.get('competition')) and
                    all(isinstance(external[0].get(k + '_team'), dict) and
                        _label(external[0][k + '_team'].get('name')) == _label(target.get(k + '_team'))
                        for k in ('home', 'away')))
                if not target_match:
                    card_match['status'] = 'UNVERIFIED'
                    card_match['issues'].append('external_fixture_disagrees_with_model_target')
                    card_audit.update(status='PARTIAL_OR_UNVERIFIED',
                                      cards_source_matched=0, cards_unverified=1)
        except (ValueError, KeyError, TypeError, OverflowError) as exc:
            card_audit = {
                'status': 'REJECT', 'production_ready': False,
                'cards_source_matched': 0, 'cards_unverified': 1,
                'issues': [str(exc)[:150]]}
        result['screenshot_fixture_audit'] = card_audit
        if card_audit['cards_source_matched'] != 1:
            result['status'] = 'BLOCKED_SCREENSHOT_FIXTURE_IDENTITY'
            result['direction'] = 'NO_CALL'
            result['research_forecast'] = {
                'status': 'BLOCKED_HISTORY_FORECAST', 'direction': 'NO_CALL',
                'probabilities': None,
                'issues': ['screenshot_fixture_identity_not_verified'],
                'production_ready': False}
            result['market_comparison'] = {
                '1x2': None, 'asian_handicap': [], 'totals': [],
                'probability_blending_applied': False}
            result['recommendation_blockers'].append('screenshot fixture source/time/target not verified')
    # New independent-xG goal buckets are research diagnostics only.
    # This does not modify 1X2 probabilities, market settlement or the
    # production gate. Blocked/incorrect screenshot links expose no score call.
    if result['status'] == 'RESEARCH_ANALYZED':
        from m100_goal_distribution import audit_goal_distribution
        means = result['research_forecast']['goal_forecast']
        from m100_score_dependence import research_score_matrix, VARIANT as DEP_VARIANT
        research_variant = result['research_forecast'].get('research_variant')
        override = (research_score_matrix(means['home'], means['away'],
                    variant=research_variant) if research_variant == DEP_VARIANT else None)
        result['goal_distribution_audit'] = audit_goal_distribution(
            means['home'], means['away'], matrix_override=override)
    else:
        result['goal_distribution_audit'] = {
            'status': 'NOT_AVAILABLE_RESEARCH_BLOCKED',
            'selection_recommendation': 'NO_CALL',
            'production_ready': False,
        }
    # Predeclared 0-goal / 4+ / 6+ / 8+ TOTAL-goal variance stress.
    # Gamma-Poisson shared-tempo is a specification sensitivity only, not
    # a fitted parameter or a new projected score/1X2 or market advantage.
    # No outcome from the recently reviewed chat batch is used to tune it.
    if result['status'] == 'RESEARCH_ANALYZED':
        from m100_goal_tail_stress import audit_goal_tail_stress
        means = result['research_forecast']['goal_forecast']
        result['goal_tail_stress_audit'] = audit_goal_tail_stress(
            means['home'], means['away'])
        from m100_score_dependence import VARIANT as DEP_VARIANT
        model_variant = result['research_forecast'].get('research_variant')
        result['goal_tail_stress_audit']['selected_model_variant'] = model_variant
        result['goal_tail_stress_audit']['poisson_reference_matches_selected_score_matrix'] = (
            model_variant != DEP_VARIANT)
        # With Dixon-Coles correction the unmodified Poisson reference is
        # only a stress comparison, never the exact correlated baseline.
    else:
        result['goal_tail_stress_audit'] = {
            'status': 'NOT_AVAILABLE_RESEARCH_BLOCKED',
            'selection_recommendation': 'NO_CALL',
            'production_ready': False,
        }
    # P3.0 postmatch-informed DIAGNOSTIC: separate big-total games with
    # BTTS from one-sided 3-0/0-3/5-0 events. Compute every marginal from
    # the SAME selected research score matrix, not from an independent tipster
    # or a retrospectively tuned over/under multiplier. Do not expose any
    # matrix on a blocked identity/archive/screenshot forecast.
    if result['status'] == 'RESEARCH_ANALYZED':
        from m100_goal_shape_risk import profile_goal_shape
        from m100_score_dependence import research_score_matrix
        means = result['research_forecast']['goal_forecast']
        selected_variant = result['research_forecast'].get(
            'research_variant') or 'baseline'
        selected_matrix = research_score_matrix(
            means['home'], means['away'], variant=selected_variant)
        result['goal_shape_risk_audit'] = profile_goal_shape(selected_matrix)
        result['goal_shape_risk_audit']['selected_research_variant'] = selected_variant
        result['goal_shape_risk_audit']['selection_recommendation'] = 'NO_CALL'
    else:
        result['goal_shape_risk_audit'] = {
            'status': 'NOT_AVAILABLE_RESEARCH_BLOCKED',
            'reason': 'forecast_or_source_identity_not_eligible',
            'probabilities': None, 'additional_weight_applied': False,
            'selection_recommendation': 'NO_CALL',
            'production_ready': False,
        }
    # P2.4 fixed +/-15% research xG-rate sensitivity: separate fragility
    # diagnostics for 1X2/draw/total-goal events from the SAME 31x31
    # selected-model score-matrix family. Not a fitted correction or a pick.
    if result['status'] == 'RESEARCH_ANALYZED':
        from m100_rate_robustness import audit_rate_robustness
        means = result['research_forecast']['goal_forecast']
        result['rate_robustness_audit'] = audit_rate_robustness(
            means['home'], means['away'],
            research_variant=result['research_forecast'].get('research_variant') or 'baseline')
    else:
        result['rate_robustness_audit'] = {
            'status': 'NOT_AVAILABLE_RESEARCH_BLOCKED',
            'selection_recommendation': 'NO_CALL',
            'production_ready': False,
        }
    # Expose research five-way Asian handicap/total settlement probabilities
    # even with no bookmaker quotes. Missing markets never become fake prices.
    # Apply only after history/archive/screenshot evidence gates have passed.
    if result['status'] == 'RESEARCH_ANALYZED':
        from m100_research_line_projection import market_free_line_projection
        means = result['research_forecast']['goal_forecast']
        from m100_score_dependence import research_score_matrix, VARIANT as DEP_VARIANT
        research_variant = result['research_forecast'].get('research_variant')
        override = (research_score_matrix(means['home'], means['away'],
                    variant=research_variant) if research_variant == DEP_VARIANT else None)
        result['odds_free_line_projection'] = market_free_line_projection(
            means['home'], means['away'], matrix_override=override)
    else:
        result['odds_free_line_projection'] = {
            'status': 'NOT_AVAILABLE_RESEARCH_BLOCKED',
            'selection_recommendation': 'NO_CALL', 'production_ready': False,
        }
    # Research top-class forecasts are not validated strong directions.
    # This guard is computed after all source, archive and screenshot gates.
    from m100_performance_guard import audit_forecast_confidence
    result['prediction_confidence_audit'] = audit_forecast_confidence(
        result['research_forecast'])
    # Run only after evidence gates; never revive blocked probabilities.
    if result['status'] == 'RESEARCH_ANALYZED':
        from forecast_robustness import audit_forecast_robustness
        result['forecast_robustness_audit'] = audit_forecast_robustness(
            target, data.get('history'), analysis_at_utc=asof,
            config=data.get('history_config'))
    else:
        result['forecast_robustness_audit'] = {
            'status': 'FORECAST_UNAVAILABLE', 'production_ready': False,
            'recommendation_authorized': False}
    # Optional cross-competition schedule: only measured, completed prior
    # fixtures with stable team IDs. The observation does not change xG
    # or claim a calibrated fatigue coefficient.
    if "schedule_history" in data:
        if result["status"] != "RESEARCH_ANALYZED":
            result["schedule_congestion_audit"] = {
                "status": "FORECAST_UNAVAILABLE", "production_ready": False,
                "probability_adjustment_applied": False,
                "complete_schedule_coverage_verified": False}
        else:
            from m100_schedule_congestion import audit_schedule_congestion
            result["schedule_congestion_audit"] = audit_schedule_congestion(
                target, data["schedule_history"], analysis_at_utc=asof)
            if result["schedule_congestion_audit"]["status"] != "DESCRIPTIVE_SCHEDULE_AUDITED_UNVERIFIED_COVERAGE":
                result["recommendation_blockers"].append(
                    "cross-competition schedule has invalid identity, timestamp or source evidence")
    # Hypothetical sensitivity only: a declared exact prior finish and <72h
    # interval can trigger one-factor 5% / 10% what-if tests. Never turn a
    # partial schedule or unvalidated fatigue multiplier into live xG weights.
    if "schedule_history" in data:
        if result["status"] != "RESEARCH_ANALYZED":
            result["schedule_fatigue_stress_audit"] = {
                "status": "FORECAST_UNAVAILABLE", "scenarios": {},
                "model_weights_modified": False, "probabilities_replaced": False,
                "production_ready": False}
        else:
            from m100_schedule_fatigue_stress import audit_fatigue_stress
            means = result["research_forecast"]["goal_forecast"]
            variant = result["research_forecast"].get("research_variant") or "baseline"
            try:
                result["schedule_fatigue_stress_audit"] = audit_fatigue_stress(
                    result["schedule_congestion_audit"], means["home"], means["away"],
                    variant=variant)
            except (ValueError, TypeError, OverflowError):
                # Missing or unsupported scenario inputs skip ONLY the fatigue
                # sensitivity dimension; never skip the match forecast.
                result["schedule_fatigue_stress_audit"] = {
                    "status": "STRESS_UNAVAILABLE_INVALID_RESEARCH_SCENARIO",
                    "scenarios": {}, "model_weights_modified": False,
                    "probabilities_replaced": False, "production_ready": False}
    # Optional caller-authored draft: test logical coexistence of proposed
    # full-time 1X2, Asian handicap, totals and score scenarios. These are NOT
    # generated or endorsed by M100; they never change independent forecasts.
    if "draft_selections" in data:
        from scripts.audit_conversation_reviews import audit_selection_consistency
        draft = data["draft_selections"]
        try:
            if not isinstance(draft, dict):
                raise ValueError("draft_selections must be an object")
            review = audit_selection_consistency(
                draft.get("primary_1x2"), draft.get("asian_handicap"),
                draft.get("totals"), draft.get("score_picks"))
        except (ValueError, TypeError, OverflowError):
            review = {"status": "REJECT", "flags": ["INVALID_DRAFT_SELECTION_FORMAT"]}
        result["draft_selection_audit"] = {
            **review, "selection_source": "CALLER_UNVERIFIED",
            "model_generated": False, "recommendation_authorized": False,
            "weights_modified": False, "production_ready": False}
        if review["status"] != "CHECKED":
            result["recommendation_blockers"].append(
                "draft selections contain contradictions or invalid syntax")
        # Every market uses the exact same independent score matrix. There
        # is no bookmaker input, implicit odds, or calibrated recommendation.
        if result["status"] == "RESEARCH_ANALYZED" and review["status"] != "REJECT":
            from m100_draft_support import project_draft_support
            from m100_score_dependence import research_score_matrix
            means = result["research_forecast"]["goal_forecast"]
            variant = result["research_forecast"].get("research_variant", "baseline")
            try:
                matrix = research_score_matrix(
                    means["home"], means["away"], variant=variant)
                result["draft_selection_audit"]["research_model_support"] = (
                    project_draft_support(matrix, draft))
            except (ValueError, TypeError, OverflowError):
                result["draft_selection_audit"]["research_model_support"] = {
                    "status": "UNAVAILABLE_INVALID_RESEARCH_MATRIX_OR_DRAFT",
                    "recommendation_authorized": False, "production_ready": False}
        else:
            result["draft_selection_audit"]["research_model_support"] = {
                "status": "NOT_AVAILABLE_FORECAST_BLOCKED_OR_DRAFT_INVALID",
                "recommendation_authorized": False, "production_ready": False}
    # P2.0 decision-policy adjustment after the six-match cup review:
    # a league-like xG distribution cannot automatically be presented as a
    # supported cup group-final or two-leg 90-minute direction. Only a
    # separately validated, predeclared CUP model may lift this hold.
    # Do not tune H/D/A probabilities from six postmatch outcomes.
    from m100_cup_context_guard import audit_cup_context
    cup = audit_cup_context(
        target, data.get("cup_context"), analysis_at_utc=asof)
    if cup["cup_applicability_guard_applied"]:
        result["cup_competition_context_audit"] = cup
        result["cup_directional_recommendation_eligible"] = False
        result["cup_suppression_policy_version"] = "CUP_STAGE_P20_ABSTAIN_V1"
        result["recommendation_blockers"].append(
            "cup stage/group-stakes/rotation effects not prospectively calibrated;"
            " no league-strength-based actionable cup direction")
        if result["status"] == "RESEARCH_ANALYZED":
            result["research_forecast"]["direction"] = "NO_CALL"
            result["research_forecast"]["cup_directional_selection_suppressed"] = True
            result["market_comparison"] = {
                "1x2": None, "asian_handicap": [], "totals": [],
                "probability_blending_applied": False,
                "cup_market_comparison_suppressed_unvalidated_applicability": True}
            result["prediction_confidence_audit"] = {
                "status": "CUP_PHASE_RESEARCH_DIRECTION_SUPPRESSED",
                "strong_direction_authorized": False,
                "recommendation_authorized": False,
                "production_ready": False}
            if "draft_selection_audit" in result:
                result["draft_selection_audit"]["research_model_support"] = {
                    "status": "CUP_UNVALIDATED_DRAFT_SUPPORT_WITHHELD",
                    "recommendation_authorized": False,
                    "production_ready": False}
        result["direction"] = "NO_CALL"
    return result
