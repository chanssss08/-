"""Observed season exposure and attacking production, not injury effects."""
import gzip
import hashlib
import io
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from scripts.bind_player_availability import read_capture
from scripts.extract_espn_outcome import instant, unique_object
from scripts.extract_understat_history import extract_capture

LEAGUES={'EPL':('eng.1','england_premier_league'), 'La_liga':('esp.1','spain_la_liga'),
         'Bundesliga':('ger.1','germany_bundesliga'), 'Serie_A':('ita.1','italy_serie_a'),
         'Ligue_1':('fra.1','france_ligue_1')}


def number(value, *, integer=False):
    if isinstance(value,bool) or not isinstance(value,(str,int,float)):
        raise ValueError('explicit numeric observation required')
    n=float(value)
    if not math.isfinite(n) or n<0 or integer and n!=int(n):
        raise ValueError('invalid observed player statistic')
    return int(n) if integer else n


def extract(understat_capture, roster_capture, *, league_code, season, team_id, player_id, analysis_at_utc):
    try:
        return _extract(Path(understat_capture),roster_capture,league_code,season,team_id,player_id,analysis_at_utc)
    except (KeyError,TypeError,AttributeError,IndexError,OverflowError) as exc:
        raise ValueError('malformed player baseline evidence') from exc


def _extract(root,roster_capture,league_code,season,team_id,player_id,analysis_at_utc):
    league,competition=LEAGUES[league_code]
    cutoff=instant(analysis_at_utc)
    if cutoff>datetime.now(timezone.utc):raise ValueError('future analysis cutoff forbidden')
    history=extract_capture(root,league_code=league_code,season=season,competition=competition)
    receipt=json.loads((root/'receipt.json').read_bytes(),object_pairs_hook=unique_object)
    received=instant(receipt['retrieved_at_utc'])
    if not instant(receipt['request_started_at_utc'])<=received<=cutoff:
        raise ValueError('season aggregate unavailable at cutoff')
    roster,roster_body,roster_time=read_capture(roster_capture)
    if roster_time>cutoff:raise ValueError('roster unavailable at cutoff')
    expected=f'https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/teams/{team_id}/roster'
    if any(roster[k]!=expected for k in ('request_url','response_url')):
        raise ValueError('roster URL mismatch')
    identity=json.loads(roster_body,object_pairs_hook=unique_object)
    if (identity.get('status')!='success' or identity['team']['id']!=team_id
            or identity['season']['year']!=season):raise ValueError('roster season or team mismatch')
    team=identity['team']['displayName']
    athletes=identity['athletes'];ids=[a['id'] for a in athletes]
    if len(ids)!=len(set(ids)):raise ValueError('duplicate roster IDs')
    selected=[(i,a) for i,a in enumerate(athletes) if 'espn:'+a['id']==player_id]
    if len(selected)!=1:raise ValueError('unique roster player required')
    roster_index,athlete=selected[0];name=athlete['displayName']
    raw=(root/'response.bin').read_bytes()
    if (hashlib.sha256(raw).hexdigest()!=receipt['body_sha256']
            or receipt['body_sha256']!=history['source_body_sha256'] or len(raw)!=receipt['body_bytes']):
        raise ValueError('measured capture changed during extraction')
    if receipt.get('response_headers',{}).get('Content-Encoding')=='gzip':
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:raw=stream.read(16_000_001)
    if len(raw)>16_000_000:raise ValueError('decoded source too large')
    data=json.loads(raw,object_pairs_hook=unique_object)
    ids=[p['id'] for p in data['players']]
    if any(not isinstance(i,str) or not i.isdigit() for i in ids) or len(ids)!=len(set(ids)):
        raise ValueError('invalid or duplicate measured player IDs')
    players=[(i,p) for i,p in enumerate(data['players']) if p.get('player_name')==name and p.get('team_title')==team]
    if len(players)!=1:raise ValueError('unique exact player/team cross-source match required')
    player_index,player=players[0]
    matches=[r for r in history['rows'] if team in (r['home_team'],r['away_team'])]
    if not matches or any(r['date']>=cutoff.date().isoformat() for r in matches):
        raise ValueError('strictly prior team match coverage required')
    games=number(player['games'],integer=True);minutes=number(player['time'],integer=True)
    goals=number(player['goals'],integer=True);shots=number(player['shots'],integer=True)
    xg=number(player['xG']);npxg=number(player['npxG']);xa=number(player['xA'])
    team_xg=sum(r['home_xg'] if r['home_team']==team else r['away_xg'] for r in matches)
    if (games>len(matches) or minutes>90*games or npxg>xg+1e-6 or xg>team_xg+1e-5
            or goals>shots or minutes==0 and (xg>0 or xa>0 or shots>0)):
        raise ValueError('inconsistent player/team season observations')
    selected_stats=[s for c in athlete.get('statistics',{}).get('splits',{}).get('categories',[])
                    for s in c.get('stats',[]) if s.get('name') in {'appearances','totalGoals','totalShots'}]
    if len({s['name'] for s in selected_stats})!=len(selected_stats):raise ValueError('ambiguous aggregate statistic')
    stats={s['name']:s['value'] for s in selected_stats}
    checks={}
    for key,value in [('appearances',games),('totalGoals',goals),('totalShots',shots)]:
        if key in stats:
            checks[key]=number(stats[key],integer=True)==value
            if not checks[key]:raise ValueError('cross-source aggregate conflict: '+key)
    return dict(status='OBSERVED_PLAYER_BASELINE',player_id=player_id,measured_player_id='understat:'+player['id'],player_name=name,
                team_id=team_id,team_name=team,competition_id=league,season=season,
                analysis_at_utc=analysis_at_utc,available_at_utc=max(received,roster_time).isoformat(),
                games=games,minutes=minutes,team_completed_matches=len(matches),
                latest_team_match_date=max(r['date'] for r in matches),
                xg=xg,npxg=npxg,xa=xa,goals=goals,shots=shots,
                minute_fraction=minutes/(90*len(matches)),
                xg_per_90=xg*90/minutes if minutes else None,
                npxg_per_90=npxg*90/minutes if minutes else None,
                xa_per_90=xa*90/minutes if minutes else None,
                player_share_of_team_xg=xg/team_xg if team_xg else None,
                source_aggregate_checks=checks,
                measured_source=dict(url=receipt['response_url'],body_sha256=receipt['body_sha256'],
                    pointer=f'/players/{player_index}',retrieved_at_utc=receipt['retrieved_at_utc']),
                identity_source=dict(url=roster['response_url'],body_sha256=roster['body_sha256'],
                    pointer=f'/athletes/{roster_index}',retrieved_at_utc=roster['retrieved_at_utc']),
                input_capture_receipt_sha256={str(root):hashlib.sha256((root/'receipt.json').read_bytes()).hexdigest(),
                    str(roster_capture):hashlib.sha256((Path(roster_capture)/'receipt.json').read_bytes()).hexdigest()},
                exact_name_team_match=True,source_independence_authenticated=False,
                historical_availability_authenticated=False,
                availability_inferred=False,player_effect_fitted=False,probability_adjustment_applied=False,
                production_ready=False,
                limitation='Season-to-capture aggregate only; not a historical pre-match feature or an injury effect. No replacement-player or defensive contribution estimate.')
