"""Calendar identity bridge from provider results to measured historical xG."""
import math


def join(domestic,measured,outcomes,competition_map,aliases):
    by_identity={};by_result={};seen=set()
    for row in measured:
        if row['match_id'] in seen:raise ValueError('duplicate measured match ID')
        seen.add(row['match_id'])
        for field in ('home_xg','away_xg'):
            if isinstance(row[field],bool) or not isinstance(row[field],(int,float)) or not math.isfinite(row[field]) or not 0<=row[field]<=20:
                raise ValueError('invalid measured xG')
        key=tuple(row[k] for k in ('competition','date','home_team','away_team'))
        by_identity.setdefault(key,[]).append(row)
    for row in outcomes:
        if row['match_id'] in by_result:raise ValueError('duplicate outcome match ID')
        if any(type(row.get(k)) is not int or not 0<=row[k]<=50 for k in ('home_goals','away_goals')):
            raise ValueError('integer goals required')
        by_result[row['match_id']]=row
    matched=[];unmatched=[];seen=set()
    for row in domestic:
        identifier=row['match_id']
        if identifier in seen:raise ValueError('duplicate domestic ID')
        seen.add(identifier)
        league=row['competition_id'];competition=competition_map.get(league)
        if competition is None:
            unmatched.append(dict(match_id=identifier,reason='unsupported_competition'));continue
        names=aliases.get(league,{})
        home=names.get(row['home_team'],row['home_team'])
        away=names.get(row['away_team'],row['away_team'])
        candidates=by_identity.get((competition,row['date'],home,away),[])
        if len(candidates)!=1:
            unmatched.append(dict(match_id=identifier,reason='missing_or_ambiguous_identity',candidate_count=len(candidates)));continue
        measured_row=candidates[0];result=by_result.get(measured_row['match_id'])
        if result is None or any(row[k]!=result[k] for k in ('home_goals','away_goals')):
            unmatched.append(dict(match_id=identifier,reason='outcome_missing_or_conflicting'));continue
        matched.append(dict(espn_match_id=identifier,measured_match_id=measured_row['match_id'],
            competition_id=league,date=row['date'],home_team_id=row['home_team_id'],away_team_id=row['away_team_id'],
            home_team=row['home_team'],away_team=row['away_team'],home_xg=measured_row['home_xg'],away_xg=measured_row['away_xg'],
            result_source=dict(row),measured_source=dict(measured_row),
            calendar_identity_and_score_match=True,timezone_identity_authenticated=False,
            historical_prematch_availability_verified=False))
    return dict(rows=matched,unmatched=unmatched,production_ready=False,
        limitation='Explicit aliases and matching calendar date/sides/scores are evidence, not authenticated kickoff identity. Original availability timestamps remain in each source record; no historical receipt is backdated.')
