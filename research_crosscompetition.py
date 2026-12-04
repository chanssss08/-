"""Shared-team Poisson goal candidate across competitions, for calendar research."""
from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
import math
import re
from model import score_matrix, from_score_matrix


def forecast(rows, target, *, league_strength=False, use_domestic_xg=False, use_european_xg=False):
    """Use only earlier dates. Goals are never represented as measured xG."""
    cutoff=date.fromisoformat(target['date'])
    if any(k in target for k in ('home_goals','away_goals','score','result','home_xg','away_xg')):
        raise ValueError('target outcome forbidden')
    eligible=[];seen=set()
    for row in rows:
        day=date.fromisoformat(row['date'])
        if day>=cutoff:continue
        identifier=row['match_id']
        if identifier in seen:raise ValueError('duplicate historical match')
        seen.add(identifier)
        for field in ('home_goals','away_goals'):
            if type(row[field]) is not int or not 0<=row[field]<=50:raise ValueError('invalid goals')
        if row['home_team_id']==row['away_team_id']:raise ValueError('duplicate team')
        eligible.append(row)
    def measurement(row,side):
        domestic=bool(re.fullmatch(r'[a-z]+\.[0-9]+',row['competition_id']))
        if use_european_xg and not domestic and not row['competition_id'].startswith('uefa.'):
            raise ValueError('explicit UEFA competition required for European xG')
        if use_domestic_xg and domestic or use_european_xg and not domestic:
            value=row.get(side+'_xg')
            source=row.get('measured_source')
            if (isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value)
                    or not 0<=value<=20 or not isinstance(source,dict)
                    or source.get(side+'_xg')!=value or source.get('date')!=row['date']
                    or not isinstance(source.get('source_body_sha256'),str)
                    or not re.fullmatch('[0-9a-f]{64}',source['source_body_sha256'])
                    or not isinstance(source.get('available_at_utc'),str)):
                raise ValueError('explicit measured xG source required; no goals fallback')
            return value
        return row[side+'_goals']
    # Validate all selected measurements before estimating any parameters.
    for row in eligible:
        measurement(row,'home');measurement(row,'away')
    measured_count=sum(bool(re.fullmatch(r'[a-z]+\.[0-9]+',r['competition_id'])) for r in eligible) if use_domestic_xg else 0
    european_count=sum(r['competition_id'].startswith('uefa.') for r in eligible) if use_european_xg else 0
    home,away=target['home_team_id'],target['away_team_id']
    counts=Counter(t for r in eligible for t in (r['home_team_id'],r['away_team_id']))
    base=dict(model='CROSS_COMPETITION_GOALS_RESEARCH_V1',production_ready=False,
        measured_xg_used=bool(measured_count or european_count),measured_domestic_rows=measured_count,
        measured_european_rows=european_count,
        european_measurement='observed_xg' if use_european_xg else 'regulation_goals',
        market_inputs_used=False,historical_availability_verified=False,
        input_scope='PARTIAL_DOMESTIC_PLUS_EUROPEAN_REGULATION_RESULTS',
        prior_match_count=len(eligible),team_prior_counts={home:counts[home],away:counts[away]})
    if len(eligible)<50 or min(counts[home],counts[away])<3 or home==away:
        return dict(base,status='BLOCKED_INSUFFICIENT_HISTORY',probabilities=None)
    membership={}
    if league_strength:
        for row in eligible:
            league=row['competition_id']
            if not re.fullmatch(r'[a-z]+\.[0-9]+',league):continue
            for team in (row['home_team_id'],row['away_team_id']):
                if team in membership and membership[team]!=league:
                    return dict(base,status='BLOCKED_CONFLICTING_LEAGUE_MEMBERSHIP',probabilities=None)
                membership[team]=league
        if home not in membership or away not in membership:
            return dict(base,status='BLOCKED_LEAGUE_MEMBERSHIP',probabilities=None)
    groups=defaultdict(list)
    for row in eligible:groups[row['competition_id']].append(row)
    competition=target['competition_id']
    if len(groups[competition])<10:
        return dict(base,status='BLOCKED_COMPETITION_HISTORY',probabilities=None)
    global_home=(sum(measurement(r,'home') for r in eligible)+8*1.5)/(len(eligible)+8)
    global_away=(sum(measurement(r,'away') for r in eligible)+8*1.2)/(len(eligible)+8)
    rates={k:((sum(measurement(r,'home') for r in rs)+8*global_home)/(len(rs)+8),
              (sum(measurement(r,'away') for r in rs)+8*global_away)/(len(rs)+8)) for k,rs in groups.items()}
    observations=[]
    for row in eligible:
        h,a=row['home_team_id'],row['away_team_id'];rh,ra=rates[row['competition_id']]
        observations.extend(((h,a,rh,measurement(row,'home')),(a,h,ra,measurement(row,'away'))))
    attack=dict.fromkeys(counts,1.0);concede=dict.fromkeys(counts,1.0)
    strength=dict.fromkeys(sorted(set(membership.values())),0.0)
    def league_factor(team,opponent):
        if team not in membership or opponent not in membership:return 1.0
        return math.exp(strength[membership[team]]-strength[membership[opponent]])
    # Fixed shrinkage and iteration policy, not selected against test outcomes.
    for _ in range(50):
        an=dict.fromkeys(counts,8.0);ad=dict.fromkeys(counts,8.0)
        dn=dict.fromkeys(counts,8.0);dd=dict.fromkeys(counts,8.0)
        for team,opponent,venue,goals in observations:
            factor=league_factor(team,opponent)
            an[team]+=goals;ad[team]+=venue*concede[opponent]*factor
            dn[opponent]+=goals;dd[opponent]+=venue*attack[team]*factor
        attack={t:0.5*attack[t]+0.5*an[t]/ad[t] for t in counts}
        concede={t:0.5*concede[t]+0.5*dn[t]/dd[t] for t in counts}
        if league_strength:
            gradients={k:-10*v for k,v in strength.items()}
            curvatures=dict.fromkeys(strength,10.0)
            for team,opponent,venue,goals in observations:
                lt,lo=membership.get(team),membership.get(opponent)
                if lt is None or lo is None or lt==lo:continue
                expected=venue*attack[team]*concede[opponent]*league_factor(team,opponent)
                gradients[lt]+=goals-expected;gradients[lo]-=goals-expected
                curvatures[lt]+=expected;curvatures[lo]+=expected
            strength={k:max(-1.0,min(1.0,v+0.25*gradients[k]/curvatures[k])) for k,v in strength.items()}
    rh,ra=rates[competition]
    h=rh*attack[home]*concede[away]*league_factor(home,away)
    a=ra*attack[away]*concede[home]*league_factor(away,home)
    if not all(math.isfinite(x) and 0<x<=8 for x in (h,a)):
        return dict(base,status='BLOCKED_RATE_RANGE',probabilities=None)
    prediction=from_score_matrix(score_matrix(h,a,30))
    digest=hashlib.sha256(json.dumps(sorted(eligible,key=lambda r:r['match_id']),sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return dict(base,status='RESEARCH_FORECAST',probabilities=prediction['probabilities'],
        goal_means={'home':h,'away':a},competition_prior_rates={'home':rh,'away':ra},
        prior_rows_sha256=digest,parameters={'shrinkage_exposure':8,'iterations':50,
            'league_strength':league_strength,'league_penalty':10 if league_strength else None,
            'use_domestic_xg':use_domestic_xg,'use_european_xg':use_european_xg},
        league_log_strengths=strength,prior_domestic_membership=membership,
        limitation='Partial selected coverage; optional observed domestic/UEFA xG and penalized league coefficients are exploratory. No independent xG value/period authentication, player effects, calibration or historical prematch source authentication.')
