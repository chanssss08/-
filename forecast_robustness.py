"""Per-fixture parameter and sample diagnostics, not fitted feature importance."""
from collections import Counter
from datetime import date
from urllib.parse import urlsplit

from historical_model import forecast_history
from market_validation.common import _instant

WINDOWS = (5, 10, 20)
SHRINKAGES = (4.0, 8.0, 16.0)
REVIEW_SPAN = 0.15


def audit_forecast_robustness(target, history, *, analysis_at_utc, config=None):
    """Re-run the fixed grid on the exact same cutoff and source rows.

    Ranges are sensitivity ranges, not confidence intervals. No variant is
    selected or averaged into the forecast. The 15 percentage point flag is
    an explicit review heuristic, not an empirically calibrated confidence.
    """
    output = {
        'status': 'FORECAST_UNAVAILABLE', 'production_ready': False,
        'recommendation_authorized': False, 'probability_adjustment_applied': False,
        'ranges_are_confidence_intervals': False,
        'feature_importance_estimated': False,
        'factors_affecting_probabilities': ['venue_historical_xg', 'league_xg_prior'],
        'factors_not_applied': ['market_prices', 'injuries', 'player_contribution',
                                'schedule_load', 'opponent_adjustment', 'time_decay'],
    }
    base = forecast_history(target, history, analysis_at_utc=analysis_at_utc, config=config)
    if base['status'] != 'RESEARCH_FORECAST':
        output['issues'] = base.get('issues', ['research_forecast_unavailable'])
        return output
    # A sensitivity grid must compare parameter changes within the selected
    # research model. Switching silently to baseline corrupts reported ranges.
    selected_variant = base.get('research_variant', 'baseline')
    output['research_variant'] = selected_variant
    output['candidate_variant_preserved_in_grid'] = True
    output['factors_not_applied'] = [x for x in output['factors_not_applied']
                                     if not (x == 'time_decay' and selected_variant in (
                                         'time_decay_pooled', 'time_decay_pooled_dc',
                                         'time_decay_pooled_goals_94', 'time_decay_opponent_pooled'))
                                     and not (x == 'opponent_adjustment'
                                              and selected_variant == 'time_decay_opponent_pooled')]
    output['time_decay_applied'] = selected_variant in ('time_decay_pooled', 'time_decay_pooled_dc', 'time_decay_pooled_goals_94', 'time_decay_opponent_pooled')
    output['opponent_adjustment_applied'] = selected_variant == 'time_decay_opponent_pooled'
    if output['opponent_adjustment_applied']:
        output['factors_affecting_probabilities'].append('opponent_adjusted_pooled_measured_xg')
    output['goal_mean_calibration_applied'] = selected_variant in ('goals_96', 'time_decay_pooled_goals_94')
    output['applied_goal_mean_factor'] = (0.94 if selected_variant == 'time_decay_pooled_goals_94'
                                         else 0.96 if selected_variant == 'goals_96' else 1.0)
    output['low_score_dependency_applied'] = selected_variant == 'time_decay_pooled_dc'
    # For pooled variants, window only gates venue-history sufficiency in the
    # shared baseline precheck. The pooled attack/defence solver uses ALL eligible
    # earlier-date league rows (optionally time-decayed). A nominal 3x3 window/
    # shrinkage grid therefore tests only 3 distinct shrinkage settings.
    pooled = selected_variant in (
        'pooled', 'time_decay_pooled', 'time_decay_pooled_dc',
        'time_decay_pooled_goals_94', 'time_decay_opponent_pooled')
    output['pooled_window_is_history_eligibility_only'] = pooled
    output['effective_probability_parameter_axes'] = (
        ['shrinkage'] if pooled else ['window', 'shrinkage'])
    output['window_sweep_valid_as_rate_sensitivity'] = not pooled
    output['candidate_uses_all_eligible_prior_competition_rows'] = pooled
    cutoff = _instant(analysis_at_utc).date()
    eligible_ids = set(base['eligible_history_ids'])
    eligible = {r['match_id']: r for r in history if r['match_id'] in eligible_ids}
    source_hosts = Counter(urlsplit(r['source_url']).hostname for r in eligible.values())
    samples = {}
    for side in ('home', 'away'):
        rows = [eligible[mid] for mid in base['used_team_history_ids'][side]]
        ages = [(cutoff - date.fromisoformat(r['date'])).days for r in rows]
        count = len(rows)
        prior = base['config']['shrinkage']
        venue_fraction_applicable = selected_variant in ('baseline', 'goals_96')
        samples[side] = {
            'count': count, 'youngest_age_days': min(ages), 'oldest_age_days': max(ages),
            'within_30_days': sum(a <= 30 for a in ages),
            'older_than_90_days': sum(a > 90 for a in ages),
            'older_than_180_days': sum(a > 180 for a in ages),
            'sample_fraction_in_rate_formula': count / (count + prior) if venue_fraction_applicable else None,
            'league_prior_fraction_in_rate_formula': prior / (count + prior) if venue_fraction_applicable else None,
            'venue_shrinkage_fraction_applicable': venue_fraction_applicable,
            'fractions_are_final_probability_importance': False,
            'time_decay_applied': selected_variant in (
                'time_decay_pooled', 'time_decay_pooled_dc',
                'time_decay_pooled_goals_94', 'time_decay_opponent_pooled'),
        }
    variants = []
    for window in WINDOWS:
        for prior in SHRINKAGES:
            cfg = {**base['config'], 'research_variant': selected_variant,
                   'window': window, 'shrinkage': prior}
            if cfg['min_team_history'] > window:
                variants.append({'window': window, 'shrinkage': prior,
                                 'research_variant': selected_variant,
                                 'status': 'CONFIG_INCOMPATIBLE_WITH_MINIMUM_HISTORY',
                                 'probabilities': None})
                continue
            result = forecast_history(target, history, analysis_at_utc=analysis_at_utc, config=cfg)
            variants.append({'window': window, 'shrinkage': prior,
                             'research_variant': selected_variant,
                             'status': result['status'],
                             'probabilities': result.get('probabilities'),
                             'issues': result.get('issues', [])})
    # Count effective parameterizations, not repeated window labels. This
    # prevents inflated claims of robustness for pooled and time-decayed models.
    observed = [r for r in variants if r['probabilities'] is not None]
    effective_keys = {
        (r['shrinkage'],) if pooled else (r['window'], r['shrinkage'])
        for r in observed
    }
    valid = [r['probabilities'] for r in observed]
    unique_vectors = {tuple(r['probabilities'][k] for k in 'HDA') for r in observed}
    unexpected_window_effect = (
        pooled and any(
            len({tuple(r['probabilities'][k] for k in 'HDA')
                 for r in observed if r['shrinkage'] == prior}) > 1
            for prior in SHRINKAGES)
    )
    # Include the supplied baseline even when its config is outside the grid.
    valid.append(base['probabilities'])
    ranges = {k: {'min': min(p[k] for p in valid), 'max': max(p[k] for p in valid)} for k in 'HDA'}
    spans = {k: r['max'] - r['min'] for k, r in ranges.items()}
    top = lambda p: max('HDA', key=lambda k: p[k])
    choices = sorted(set(top(p) for p in valid))
    warnings = []
    if max(spans.values()) >= REVIEW_SPAN:
        warnings.append('large_parameter_sensitivity_requires_review')
    if len(choices) > 1:
        warnings.append('top_outcome_changes_across_parameters')
    if any(r['older_than_90_days'] > r['count'] / 2 for r in samples.values()):
        warnings.append('majority_selected_venue_history_older_than_90_days')
    if len(source_hosts) == 1:
        warnings.append('single_observed_source_host_not_independent_validation')
    if pooled:
        warnings.append('pooled_window_only_gates_minimum_history_not_rate_estimation')
    if unexpected_window_effect:
        warnings.append('unexpected_pooled_window_probability_difference')
    if len(unique_vectors) != len(observed):
        warnings.append('some_grid_settings_produce_identical_probability_vectors')
    if len(unique_vectors) < 2:
        warnings.append('sensitivity_grid_cannot_identify_a_probability_effect')
    if len(valid) - 1 != len(variants):
        warnings.append('incomplete_parameter_grid')
    output.update(
        status='RESEARCH_PARAMETER_SENSITIVITY',
        nominal_grid_cells=len(variants),
        evaluated_nominal_grid_cells=len(observed),
        effective_independent_parameter_cells=len(effective_keys),
        duplicate_nominal_window_cells=len(observed) - len(effective_keys),
        actual_distinct_probability_vectors=len(unique_vectors),
        repeated_probability_vector_cells=len(observed) - len(unique_vectors),
        parameter_axes_vs_actual_effect_distinguished=True,
        unexpected_window_effect_detected=bool(unexpected_window_effect),
        research_window_controls_pooled_history=False if pooled else None, baseline_probabilities=base['probabilities'],
        parameter_stability=('UNSTABLE_REQUIRES_REVIEW' if max(spans.values()) >= REVIEW_SPAN or len(choices) > 1
                             else 'INCOMPLETE_GRID' if len(valid)-1 != len(variants)
                             else 'NON_IDENTIFIABLE_GRID' if len(unique_vectors) < 2
                             else 'NO_LARGE_VARIATION_IN_TESTED_GRID'),
        strong_direction_authorized=False,
        baseline_config=base['config'], research_variant=selected_variant, samples=samples,
        observed_source_hosts=dict(source_hosts), source_independence_authenticated=False,
        variants=variants, evaluated_variants=len(valid)-1, planned_variants=len(variants),
        probability_ranges=ranges, probability_spans=spans,
        top_outcomes_across_parameters=choices,
        review_threshold_probability_span=REVIEW_SPAN,
        threshold_is_validation_derived=False, review_required=bool(warnings), warnings=warnings,
        interpretation='Descriptive parameter/sample sensitivity only; no tuned weights, blend or calibrated confidence.',
    )
    return output
