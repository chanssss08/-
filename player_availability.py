"""Audit optional availability reports without estimating player effects."""
import hashlib
import re
from market_validation.common import _instant, _http_url

STATES = {'out', 'doubtful', 'available', 'training_absent', 'unknown'}


def audit_availability(rows, target, analysis_at_utc, max_age_seconds=172800):
    result = dict(status='MISSING', accepted=[], rejected=[], conflicts=[],
                  complete_roster_verified=False, source_authenticated=False,
                  probability_adjustment_applied=False, production_ready=False,
                  absence_count_for_model=None)
    if rows is None:
        return result
    cutoff = _instant(analysis_at_utc)
    kickoff = _instant(target.get('kickoff_utc')) if isinstance(target,dict) else None
    if (not isinstance(rows, list) or cutoff is None or kickoff is None or cutoff >= kickoff
            or type(max_age_seconds) is not int or max_age_seconds <= 0):
        result.update(status='INVALID_INPUT', rejected=[{'reason': 'invalid reports, cutoff or age policy'}])
        return result
    seen = set()
    states = {}
    for index, row in enumerate(rows):
        try:
            if not isinstance(row, dict):
                raise ValueError('report object required')
            side = row.get('side')
            if side not in {'home', 'away'} or row.get('match_id') != target.get('match_id') or not row.get('match_id'):
                raise ValueError('fixture or side mismatch')
            if (not isinstance(target.get(side + '_team'),str) or not target[side + '_team'].strip()
                    or row.get('team_name') != target.get(side + '_team')):
                raise ValueError('team mismatch')
            player = row.get('player_id')
            if not isinstance(player, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_.-]*:[A-Za-z0-9_.-]+',player):
                raise ValueError('namespaced player ID required')
            if not isinstance(row.get('player_name'), str) or not row['player_name'].strip():
                raise ValueError('player name required')
            state = row.get('availability')
            if state not in STATES:
                raise ValueError('unsupported availability state')
            observed, retrieved = (_instant(row.get(k)) for k in ('observed_at_utc', 'retrieved_at_utc'))
            if observed is None or retrieved is None or not observed <= retrieved <= cutoff < kickoff:
                raise ValueError('prematch evidence time order required')
            if (cutoff - observed).total_seconds() > max_age_seconds:
                raise ValueError('stale report')
            quote = row.get('source_excerpt')
            if not isinstance(quote, str) or not quote.strip():
                raise ValueError('source excerpt required')
            if (not _http_url(row.get('source_url'))
                    or not re.fullmatch('[0-9a-f]{64}', str(row.get('source_body_sha256', '')))
                    or row.get('excerpt_sha256') != hashlib.sha256(quote.encode()).hexdigest()):
                raise ValueError('source evidence binding required')
            if 'identity_evidence' in row:
                evidence=row['identity_evidence']
                identity_time=_instant(evidence.get('retrieved_at_utc')) if isinstance(evidence,dict) else None
                if (identity_time is None or identity_time>cutoff
                        or (cutoff-identity_time).total_seconds()>max_age_seconds
                        or evidence.get('player_id')!=player
                        or not target.get(side+'_team_id')
                        or evidence.get('team_id')!=target[side+'_team_id']
                        or not _http_url(evidence.get('source_url'))
                        or not re.fullmatch('[0-9a-f]{64}',str(evidence.get('source_body_sha256','')))):
                    raise ValueError('timely matching roster identity evidence required')
            key = (player, side, state, row['source_body_sha256'], row['excerpt_sha256'])
            if key in seen:
                raise ValueError('duplicate report')
            seen.add(key)
            states.setdefault(player, set()).add((side, state))
            result['accepted'].append(dict(row))
        except (ValueError, TypeError, AttributeError) as exc:
            result['rejected'].append(dict(index=index, reason=str(exc)))
    for player, values in states.items():
        if len({side for side, _ in values}) > 1 or {'out', 'available'} <= {state for _, state in values}:
            result['conflicts'].append(player)
    result['status'] = ('CONFLICT' if result['conflicts'] else 'PARTIAL_INVALID' if result['rejected']
                        else 'DECLARED_REPORTS_ONLY' if result['accepted'] else 'MISSING')
    # An empty or partial list never establishes zero absences or a healthy squad.
    result['absence_count_for_model'] = None
    return result
