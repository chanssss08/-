"""Observed Understat player appearances, with acquisition-aware date features."""
import gzip
import hashlib
import io
import json
import math
import re
from datetime import date, datetime, timezone
from pathlib import Path


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def _instant(value):
    dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if dt.tzinfo is None:
        raise ValueError('timezone required')
    return dt.astimezone(timezone.utc)


def _number(value, integer=False):
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError('invalid numeric metric')
    result = float(value)
    if not math.isfinite(result) or result < 0 or (integer and not result.is_integer()):
        raise ValueError('invalid numeric metric')
    return int(result) if integer else result


def extract(directory, *, player_id, analysis_at_utc, season=None):
    """No team-side or injury inference; missing appearances are not absences.

    Only appearances strictly before the UTC analysis date enter features.
    Receipt must already exist at analysis time; this is not a calendar backtest.
    """
    try:
        return _extract(directory, player_id, analysis_at_utc, season)
    except (KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError('malformed player history') from exc


def _extract(directory, player_id, analysis_at_utc, season):
    if not isinstance(player_id, str) or not re.fullmatch(r'[0-9]+', player_id):
        raise ValueError('numeric provider player ID required')
    if season is not None and (type(season) is not int or not 1900 <= season <= 2200):
        raise ValueError('invalid season')
    cutoff = _instant(analysis_at_utc)
    root = Path(directory)
    receipt = json.loads((root / 'receipt.json').read_bytes(), object_pairs_hook=_unique)
    raw = (root / 'response.bin').read_bytes()
    expected = 'https://understat.com/getPlayerData/' + player_id
    if (receipt['schema_version'] != 1 or receipt['status'] != 'RAW_CAPTURE_ONLY'
            or receipt['http_status'] != 200 or receipt['body_file'] != 'response.bin'
            or type(receipt['body_bytes']) is not int or receipt['body_bytes'] != len(raw)
            or not 0 < len(raw) <= 8_000_000
            or hashlib.sha256(raw).hexdigest() != receipt['body_sha256']
            or any(receipt[k] != expected for k in ('request_url', 'response_url'))):
        raise ValueError('capture integrity or player URL mismatch')
    acquired = _instant(receipt['retrieved_at_utc'])
    if not _instant(receipt['request_started_at_utc']) <= acquired <= cutoff <= datetime.now(timezone.utc):
        raise ValueError('capture unavailable at analysis cutoff')
    encoding = receipt['response_headers'].get('Content-Encoding', 'identity')
    if encoding == 'gzip':
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            body = stream.read(16_000_001)
    elif encoding == 'identity':
        body = raw
    else:
        raise ValueError('unsupported content encoding')
    if len(body) > 16_000_000:
        raise ValueError('decoded payload exceeds limit')
    data = json.loads(body, object_pairs_hook=_unique)
    if (data['player']['id'] != player_id or not isinstance(data['player']['name'], str)
            or not data['player']['name'].strip() or not isinstance(data['matches'], list)):
        raise ValueError('player identity or matches mismatch')
    rows, excluded, seen = [], [], set()
    for index, item in enumerate(data['matches']):
        mid = item['id']
        if not isinstance(mid, str) or not mid.isdigit() or mid in seen:
            raise ValueError('invalid or duplicate match ID')
        seen.add(mid)
        played = date.fromisoformat(item['date'])
        year = _number(item['season'], True)
        if not 1900 <= year <= 2200 or played.year not in (year, year + 1):
            raise ValueError('match season mismatch')
        if any(not isinstance(item[k], str) or not item[k].strip() for k in ('h_team', 'a_team', 'position')) or item['h_team'] == item['a_team']:
            raise ValueError('invalid match sides or position')
        row = {'match_id': 'understat:' + mid, 'date': played.isoformat(), 'season': year,
               'home_team': item['h_team'], 'away_team': item['a_team'],
               'position': item['position'], 'source_pointer': '/matches/' + str(index)}
        for src, dest, integer in [('time', 'minutes', True), ('goals', 'goals', True),
                ('shots', 'shots', True), ('xG', 'xg', False), ('npxG', 'npxg', False), ('xA', 'xa', False)]:
            row[dest] = _number(item[src], integer)
        if (row['minutes'] > 90 or row['goals'] > row['shots'] or row['npxg'] > row['xg'] + 1e-8
                or (row['minutes'] == 0 and any(row[k] for k in ('goals', 'shots', 'xg', 'npxg', 'xa')))):
            raise ValueError('inconsistent appearance metrics')
        if played >= cutoff.date() or (season is not None and year != season):
            excluded.append({'match_id': row['match_id'], 'reason': 'NOT_PRIOR_DATE' if played >= cutoff.date() else 'OTHER_SEASON'})
        else:
            rows.append(row)
    rows.sort(key=lambda r: (r['date'], r['match_id']))
    totals = {k: sum(r[k] for r in rows) for k in ('minutes', 'goals', 'shots', 'xg', 'npxg', 'xa')}
    return {'status': 'OBSERVED_PLAYER_PRIOR_APPEARANCES', 'player_id': 'understat:' + player_id,
            'player_name': data['player']['name'], 'analysis_at_utc': analysis_at_utc,
            'available_at_utc': receipt['retrieved_at_utc'], 'source_url': expected,
            'source_body_sha256': receipt['body_sha256'], 'season': season,
            'appearance_count': len(rows), 'totals': totals,
            'per90': {k: totals[k] * 90 / totals['minutes'] if totals['minutes'] else None for k in ('xg', 'npxg', 'xa')},
            'rows': rows, 'excluded': excluded, 'player_team_side_verified': False,
            'historical_prematch_availability_verified': False, 'missing_appearance_implies_injury': False,
            'player_effect_fitted': False, 'production_ready': False}
