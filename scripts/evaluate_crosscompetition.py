"""Reproduce cross-competition calendar ablations from hash-pinned files."""
import argparse
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
if __package__ in (None,''):sys.path.insert(0,str(ROOT))
from research_crosscompetition import forecast

CANDIDATES=('euro_only','domestic_plus_euro','with_league_strength')


def evaluate(domestic,euro,start,*,experiment='goals'):
    if experiment not in ('goals','domestic_xg','two_source_xg'):raise ValueError('supported experiment required')
    day=date.fromisoformat(start)
    if day.isoformat()!=start:raise ValueError('canonical start date required')
    if not isinstance(domestic,list) or not isinstance(euro,list) or not euro:
        raise ValueError('domestic and nonempty European lists required')
    seen=set()
    for row in domestic+euro:
        if not isinstance(row,dict) or not isinstance(row.get('match_id'),str) or not row['match_id']:
            raise ValueError('historical match identity required')
        if row['match_id'] in seen:raise ValueError('duplicate input match ID')
        seen.add(row['match_id'])
        parsed=date.fromisoformat(row['date'])
        if parsed.isoformat()!=row['date']:raise ValueError('canonical match date required')
        if any(type(row.get(k)) is not int or not 0<=row[k]<=50 for k in ('home_goals','away_goals')):
            raise ValueError('integer regulation goals required')
        if any(not isinstance(row.get(k),str) or not row[k].strip() for k in ('competition_id','home_team_id','away_team_id')):
            raise ValueError('competition and team IDs required')
    cases=[];excluded=[]
    if experiment=='goals':
        variants=(('euro_only',euro,False,False,False),('domestic_plus_euro',domestic+euro,False,False,False),
                  ('with_league_strength',domestic+euro,True,False,False))
    elif experiment=='domestic_xg':
        variants=(('euro_only',euro,False,False,False),('matched_domestic_goals',domestic+euro,False,False,False),
                  ('matched_domestic_xg',domestic+euro,False,True,False),('matched_xg_league_strength',domestic+euro,True,True,False))
    else:
        # Fixed coverage and factorial measurement comparison, without a league
        # membership gate changing which cases enter this primary comparison.
        variants=tuple((name,domestic+euro,False,dx,ex) for name,dx,ex in (
            ('matched_goals',False,False),('matched_domestic_xg',True,False),
            ('matched_european_xg',False,True),('matched_both_xg',True,True)))
    for row in sorted(euro,key=lambda r:(r['date'],r['match_id'])):
        if row['date']<start:continue
        target={k:row[k] for k in ('date','competition_id','home_team_id','away_team_id')}
        predictions={name:forecast(history,target,league_strength=league,use_domestic_xg=dx,use_european_xg=ex)
                     for name,history,league,dx,ex in variants}
        if any(p['status']!='RESEARCH_FORECAST' for p in predictions.values()):
            excluded.append(dict(match_id=row['match_id'],date=row['date'],
                statuses={name:p['status'] for name,p in predictions.items()}))
            continue
        actual='H' if row['home_goals']>row['away_goals'] else 'A' if row['home_goals']<row['away_goals'] else 'D'
        cases.append(dict(match_id=row['match_id'],date=row['date'],actual=actual,candidates=predictions))
    summary={}
    for name,_,_,_,_ in variants:
        losses=[];briers=[];correct=0
        for case in cases:
            raw=case['candidates'][name]['probabilities'];total=sum(raw.values());p={k:v/total for k,v in raw.items()}
            losses.append(-math.log(max(p[case['actual']],1e-15)))
            briers.append(sum((p[k]-(k==case['actual']))**2 for k in 'HDA'))
            correct+=max(p,key=p.get)==case['actual']
        n=len(cases)
        summary[name]=dict(matches=n,log_loss=sum(losses)/n if n else None,
            brier=sum(briers)/n if n else None,top_choice_accuracy=correct/n if n else None)
    scopes={'goals':'EXPLORATORY_CROSS_COMPETITION_GOALS_CALENDAR_ABLATION',
            'domestic_xg':'EXPLORATORY_MATCHED_COVERAGE_DOMESTIC_XG_ABLATION',
            'two_source_xg':'EXPLORATORY_MATCHED_COVERAGE_TWO_SOURCE_XG_ABLATION'}
    return dict(scope=scopes[experiment],experiment=experiment,
        evaluation_from=start,summary=summary,cases=cases,excluded=excluded,
        probability_rounding_normalization=True,measured_xg_used=experiment!='goals',
        european_measured_xg_available=experiment=='two_source_xg',untouched_holdout=False,
        historical_availability_verified=False,market_comparison_available=False,production_ready=False)


def run(manifest_path):
    path=Path(manifest_path);raw=path.read_bytes();manifest=json.loads(raw)
    if manifest.get('schema_version')!=1:raise ValueError('supported manifest required')
    def load(binding):
        relative=Path(binding['path']);target=(path.parent/relative).resolve()
        if relative.is_absolute() or not target.is_relative_to(path.parent.resolve()):
            raise ValueError('input path escapes manifest directory')
        payload=target.read_bytes()
        if hashlib.sha256(payload).hexdigest()!=binding['sha256']:raise ValueError('input hash mismatch')
        data=json.loads(payload)
        return data[binding['rows_key']]
    domestic=load(manifest['domestic']);euro=load(manifest['european'])
    form=manifest.get('domestic_format','flat_rows')
    if form=='joined_xg':
        domestic=[dict(r['result_source'],home_xg=r['home_xg'],away_xg=r['away_xg'],
            measured_source=r['measured_source']) for r in domestic]
    elif form!='flat_rows':raise ValueError('unsupported domestic input format')
    euro_form=manifest.get('european_format','flat_rows')
    if euro_form=='joined_xg':
        flattened=[]
        for row in euro:
            result,measured=row['result_source'],row['measured_source']
            if (row.get('fixture_and_score_crossvalidated') is not True
                    or row['match_id']!=result['match_id'] or result['date']!=measured['date']
                    or any(result[s+'_goals']!=measured[s+'_goals'] for s in ('home','away'))):
                raise ValueError('European fixture and score binding required')
            flattened.append(dict(result,home_xg=measured['home_xg'],away_xg=measured['away_xg'],measured_source=measured))
        euro=flattened
    elif euro_form!='flat_rows':raise ValueError('unsupported European input format')
    report=evaluate(domestic,euro,manifest['evaluation_from'],experiment=manifest.get('experiment','goals'))
    report['manifest_sha256']=hashlib.sha256(raw).hexdigest()
    report['input_bindings']={k:manifest[k] for k in ('domestic','european')}
    report['source_code_sha256']={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest()
        for p in ('research_crosscompetition.py','model.py','scripts/evaluate_crosscompetition.py')}
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    try:
        report=run(args.manifest)
        with args.output.open('x',encoding='utf-8') as stream:
            json.dump(report,stream,ensure_ascii=False,indent=2,allow_nan=False)
    except (OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
        print(str(exc),file=sys.stderr);return 2
    print(json.dumps(report['summary']));return 0


if __name__=='__main__':raise SystemExit(main())
