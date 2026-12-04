"""Fail-closed fixture identity audit for screenshot-derived match cards.

Only match code, competition and team names may come from the screenshot.
Kickoff, provider identity and collection time must be corroborated externally.
A matched single-provider fixture is NEVER authenticated independent consensus.
"""
from __future__ import annotations

from datetime import datetime, timezone
import re

ALLOWED_CARD_FIELDS = frozenset({'match_code', 'competition', 'home_team', 'away_team'})
SHA = re.compile(r'^[0-9a-f]{64}$')


def _instant(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _label(value):
    return value.strip().casefold() if isinstance(value, str) else ''


def audit_match_cards(cards, fixture_index, *, analysis_at_utc, aliases=None,
                      raw_capture_bundles=None, require_raw_fixture_bytes=False):
    """Compare picture-only identities with earlier, raw-receipt-linked fixtures.

    Aliases are supplied and reviewed by the caller; no fuzzy-matching or
    independent authentication is implied. Quotes/ranks/totals are forbidden.
    """
    cutoff = _instant(analysis_at_utc)
    if cutoff is None:
        raise ValueError('timezone_aware_analysis_time_required')
    if not isinstance(cards, list) or not cards:
        raise ValueError('nonempty_match_cards_required')
    if type(require_raw_fixture_bytes) is not bool:
        raise ValueError('invalid_require_raw_fixture_bytes_flag')
    if raw_capture_bundles is not None and (not isinstance(raw_capture_bundles, dict)
                                             or any(not isinstance(k, str) or not k for k in raw_capture_bundles)):
        raise ValueError('invalid_raw_capture_bundle_mapping')
    if aliases is None:
        aliases = {}
    if (not isinstance(aliases, dict)
            or any(not isinstance(k, str) or not k.strip()
                   or not isinstance(v, str) or not v.strip()
                   for k, v in aliases.items())):
        raise ValueError('invalid_declared_alias_mapping')
    if not isinstance(fixture_index, dict):
        raise ValueError('fixture_source_index_required')
    captures = fixture_index.get('fixtures')
    collected = _instant(fixture_index.get('collection_started_utc'))
    if not isinstance(captures, list) or collected is None or fixture_index.get('schema_version') != 1:
        raise ValueError('invalid_fixture_source_index')
    index_available = collected <= cutoff
    seen_codes, outcomes = set(), []
    for card in cards:
        if not isinstance(card, dict) or (set(card) - ALLOWED_CARD_FIELDS):
            raise ValueError('screenshot_card_contains_nonidentity_fields')
        if any(not isinstance(card.get(k), str) or not card[k].strip()
               for k in ALLOWED_CARD_FIELDS):
            raise ValueError('incomplete_screenshot_match_card')
        code = card['match_code'].strip()
        if code in seen_codes:
            raise ValueError('duplicate_screenshot_match_code')
        seen_codes.add(code)
        home = _label(aliases.get(card['home_team'], card['home_team']))
        away = _label(aliases.get(card['away_team'], card['away_team']))
        comp = _label(aliases.get(card['competition'], card['competition']))
        entry = {'match_code': code, 'screenshot_teams': [card['home_team'], card['away_team']],
                 'competition': card['competition'], 'status': 'UNVERIFIED',
                 'fixture_id': None, 'kickoff_utc': None, 'issues': [],
                 'production_ready': False, 'independent_source_consensus': False,
                 'fixture_raw_bytes_verified': False}
        if home == away:
            entry['issues'].append('home_away_identity_collision')
            outcomes.append(entry)
            continue
        if not index_available:
            entry['issues'].append('fixture_index_captured_after_analysis_cutoff')
            outcomes.append(entry)
            continue
        matches = [f for f in captures if isinstance(f, dict) and
                   _label(f.get('competition')) == comp and
                   _label(f.get('home_team', {}).get('name') if isinstance(f.get('home_team'), dict) else None) == home and
                   _label(f.get('away_team', {}).get('name') if isinstance(f.get('away_team'), dict) else None) == away]
        if len(matches) != 1:
            entry['issues'].append('ambiguous_fixture_identity' if len(matches) > 1 else 'not_found_in_current_provider_coverage')
            outcomes.append(entry)
            continue
        fixture = matches[0]
        kickoff = _instant(fixture.get('kickoff_utc'))
        observations = fixture.get('observations')
        admissible = []
        if isinstance(observations, list):
            for obs in observations:
                if not isinstance(obs, dict):
                    continue
                observed = _instant(obs.get('retrieved_at_utc'))
                if (observed is not None and collected <= observed <= cutoff and
                        kickoff is not None and observed < kickoff and
                        isinstance(obs.get('raw_body_sha256'), str) and SHA.fullmatch(obs['raw_body_sha256']) and
                        isinstance(obs.get('receipt_sha256'), str) and SHA.fullmatch(obs['receipt_sha256'])):
                    admissible.append(obs)
        if kickoff is None or kickoff <= cutoff:
            entry['issues'].append('fixture_not_confirmed_future_at_analysis')
        if not admissible:
            entry['issues'].append('no_pre_cutoff_source_receipt_bound_observation')
        mid = fixture.get('match_id')
        if not isinstance(mid, str) or not mid.strip():
            entry['issues'].append('missing_provider_fixture_id')
        # Only the original bytes can support byte-level proof. The index's
        # hash-shaped strings and declared provider are insufficient alone.
        if not entry['issues'] and (require_raw_fixture_bytes or raw_capture_bundles is not None):
            observations_ids = {
                x.get('raw_capture_dir') for x in observations
                if isinstance(x, dict) and isinstance(x.get('raw_capture_dir'), str)}
            selected = {k: v for k, v in (raw_capture_bundles or {}).items()
                        if k in observations_ids}
            if selected:
                from fixture_source_bytes import verify_fixture_source_bytes
                raw = verify_fixture_source_bytes(fixture, selected,
                                                  analysis_at_utc=analysis_at_utc)
                entry['fixture_raw_bytes_verified'] = raw['eligible']
                if not raw['eligible']:
                    entry['issues'].extend(raw['issues'] or ['raw_fixture_capture_rejected'])
            elif require_raw_fixture_bytes:
                entry['issues'].append('required_original_fixture_capture_missing')
        if entry['issues']:
            outcomes.append(entry)
            continue
        entry.update(status='SOURCE_MATCHED_UNAUTHENTICATED', fixture_id=mid,
                     kickoff_utc=kickoff.isoformat(),
                     latest_source_retrieved_at_utc=max(_instant(x['retrieved_at_utc']) for x in admissible).isoformat(),
                     alias_mapping_used=any(k in aliases for k in (card['home_team'], card['away_team'], card['competition'])))
        outcomes.append(entry)
    matched = sum(o['status'] == 'SOURCE_MATCHED_UNAUTHENTICATED' for o in outcomes)
    return {'status': 'ALL_MATCHED_UNAUTHENTICATED' if matched == len(outcomes) else 'PARTIAL_OR_UNVERIFIED',
            'analysis_at_utc': cutoff.isoformat(), 'cards_total': len(outcomes),
            'cards_source_matched': matched, 'cards_unverified': len(outcomes) - matched,
            'source_index_asof_utc': collected.isoformat(),
            'screenshot_market_data_used': False,
            'fixture_raw_bytes_verified_count': sum(x['fixture_raw_bytes_verified'] for x in outcomes),
            'raw_bytes_required': require_raw_fixture_bytes,
            'alias_mapping_independently_authenticated': False,
            'source_publisher_authenticated': False,
            'production_ready': False, 'safe_to_claim_verified_fixture_consensus': False,
            'matches': outcomes}
