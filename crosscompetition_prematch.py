"""Declared-time prematch guard for experimental cross-competition forecasts."""
import re
from datetime import date, datetime, timezone
from market_validation.common import _instant, _http_url
from research_crosscompetition import forecast


def analyze(envelope):
    base=dict(scope='CROSS_COMPETITION_PREMATCH_RESEARCH',direction='NO_CALL',production_ready=False,
        external_source_authenticated=False,external_timestamp_verified=False)
    if not isinstance(envelope,dict):return dict(base,status='BLOCKED_INPUT',issues=['envelope required'])
    target=envelope.get('target');rows=envelope.get('history')
    cutoff=_instant(envelope.get('analysis_at_utc'))
    if not isinstance(target,dict) or not isinstance(rows,list):
        return dict(base,status='BLOCKED_INPUT',issues=['target and history required'])
    kickoff=_instant(target.get('kickoff_utc'))
    if cutoff is None or kickoff is None or cutoff>=kickoff or cutoff>datetime.now(timezone.utc):
        return dict(base,status='BLOCKED_TIME',issues=['analysis must precede kickoff'])
    required=('match_id','competition_id','home_team_id','away_team_id')
    if any(not isinstance(target.get(k),str) or not target[k].strip() for k in required):
        return dict(base,status='BLOCKED_INPUT',issues=['explicit fixture and team IDs required'])
    if target['home_team_id']==target['away_team_id']:
        return dict(base,status='BLOCKED_INPUT',issues=['distinct target team IDs required'])
    if any(k in target for k in ('home_goals','away_goals','home_xg','away_xg','score','result','actual')):
        return dict(base,status='BLOCKED_INPUT',issues=['target outcome or target-match xG forbidden'])
    xg=envelope.get('use_domestic_xg',False);league=envelope.get('league_strength',False)
    european_xg=envelope.get('use_european_xg',False)
    if any(type(option) is not bool for option in (xg,league,european_xg)):
        return dict(base,status='BLOCKED_INPUT',issues=['boolean candidate options required'])
    eligible=[];excluded=[];issues=[];seen=set()
    for index,row in enumerate(rows):
        try:
            if not isinstance(row,dict) or not isinstance(row.get('match_id'),str) or not row['match_id']:
                raise ValueError('historical identity required')
            if row['match_id']==target['match_id'] or row['match_id'] in seen:
                raise ValueError('duplicate or target match in history')
            seen.add(row['match_id'])
            day=date.fromisoformat(row['date'])
            available=_instant(row.get('available_at_utc'))
            if (available is None or available.date()<day or day.isoformat()!=row['date']
                    or not _http_url(row.get('source_url'))
                    or not re.fullmatch('[0-9a-f]{64}',str(row.get('source_body_sha256','')))):
                raise ValueError('explicit historical source and availability required')
            if available>cutoff or day>=cutoff.date():
                excluded.append(dict(index=index,reason='not_available_or_not_prior_analysis_date'));continue
            competition=str(row.get('competition_id',''))
            needs_measured=(xg and re.fullmatch(r'[a-z]+\.[0-9]+',competition)
                            or european_xg and competition.startswith('uefa.'))
            if needs_measured:
                measured=row.get('measured_source')
                observed=_instant(measured.get('available_at_utc')) if isinstance(measured,dict) else None
                if observed is None or observed.date()<day:
                    raise ValueError('explicit measured source availability required')
                if observed>cutoff:
                    excluded.append(dict(index=index,reason='measured_xg_not_available'));continue
                if not _http_url(measured.get('source_url')):
                    raise ValueError('measured source URL required')
            eligible.append(row)
        except (ValueError,TypeError,KeyError) as exc:issues.append(dict(index=index,reason=str(exc)))
    if issues:return dict(base,status='BLOCKED_INPUT',issues=issues,excluded=excluded)
    try:
        prediction=forecast(eligible,dict(target,date=kickoff.date().isoformat()),
            league_strength=league,use_domestic_xg=xg,use_european_xg=european_xg)
    except (ValueError,TypeError,KeyError) as exc:
        return dict(base,status='BLOCKED_MODEL_INPUT',issues=[str(exc)],excluded=excluded)
    latest={side:max((r['date'] for r in eligible
                     if target[side+'_team_id'] in (r.get('home_team_id'),r.get('away_team_id'))),default=None)
            for side in ('home','away')}
    recency=dict(latest_prior_match_date=max((r['date'] for r in eligible),default=None),
                 target_team_latest_match_dates=latest,
                 target_team_history_age_days={side:(cutoff.date()-date.fromisoformat(day)).days
                                               if day is not None else None for side,day in latest.items()})
    return dict(base,status='RESEARCH_ANALYZED' if prediction['status']=='RESEARCH_FORECAST' else 'BLOCKED_HISTORY',
        prediction=prediction,excluded=excluded,eligible_history_count=len(eligible),
        history_recency=recency,
        declared_time_validation_passed=True,
        limitations=['Availability timestamps and source identity are declarations, not independent attestations.',
                     'Candidate remains uncalibrated and lacks untouched temporal validation.'])


def main():
    import argparse
    import hashlib
    import json
    from pathlib import Path
    import sys
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    try:
        raw=args.input.read_bytes();data=json.loads(raw)
        if not isinstance(data,dict) or 'analysis_at_utc' in data:
            raise ValueError('input envelope must omit analysis_at_utc; CLI uses actual execution time')
        root=Path(__file__).resolve().parent
        files=['crosscompetition_prematch.py','research_crosscompetition.py','model.py','market_validation/common.py']
        def hashes():return {name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in files}
        before=hashes();started=datetime.now(timezone.utc)
        data['analysis_at_utc']=started.isoformat()
        result=analyze(data);finished=datetime.now(timezone.utc)
        target=data.get('target')
        kickoff=_instant(target.get('kickoff_utc')) if isinstance(target,dict) else None
        if hashes()!=before or finished<started or kickoff is None or finished>=kickoff:
            raise ValueError('stable source calculation before kickoff required')
        report=dict(result,analysis_at_utc=started.isoformat(),finished_at_utc=finished.isoformat(),
                    input_sha256=hashlib.sha256(raw).hexdigest(),source_sha256=before,
                    frozen_prediction_archive=False)
        with args.output.open('x',encoding='utf-8') as stream:
            json.dump(report,stream,ensure_ascii=False,indent=2,allow_nan=False)
    except (OSError,ValueError,TypeError,KeyError) as exc:
        print(str(exc),file=sys.stderr);return 2
    print(json.dumps({'status':report['status'],'direction':report['direction']}))
    return 0 if report['status']=='RESEARCH_ANALYZED' else 1


if __name__=='__main__':raise SystemExit(main())
