"""Extract completed regulation results; retain source IDs and explicit gaps."""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from scripts.extract_espn_outcome import instant, unique_object


def extract(directory, league):
    root=Path(directory)
    receipt=json.loads((root/'receipt.json').read_bytes(),object_pairs_hook=unique_object)
    body=(root/'response.bin').read_bytes()
    if (receipt.get('schema_version')!=1 or receipt.get('status')!='RAW_CAPTURE_ONLY'
            or receipt.get('http_status')!=200 or receipt.get('body_file')!='response.bin'
            or type(receipt.get('body_bytes')) is not int or receipt['body_bytes']!=len(body)
            or hashlib.sha256(body).hexdigest()!=receipt.get('body_sha256')):
        raise ValueError('invalid capture integrity')
    observed=instant(receipt['retrieved_at_utc'])
    if not instant(receipt['request_started_at_utc'])<=observed<=datetime.now(timezone.utc):
        raise ValueError('invalid capture time')
    requested_day=None
    from urllib.parse import parse_qs
    for field in ('request_url','response_url'):
        url=urlsplit(receipt[field]);query=parse_qs(url.query)
        if (url.scheme!='https' or url.netloc!='site.api.espn.com'
                or url.path!=f'/apis/site/v2/sports/soccer/{league}/scoreboard'
                or len(query.get('dates',[]))!=1 or not re.fullmatch('[0-9]{8}',query['dates'][0])):
            raise ValueError('matching single-date scoreboard URL required')
        day=datetime.strptime(query['dates'][0],'%Y%m%d').date()
        if requested_day is not None and day!=requested_day:
            raise ValueError('redirect date mismatch')
        requested_day=day
    data=json.loads(body,object_pairs_hook=unique_object)
    if (len(data['leagues'])!=1 or data['leagues'][0]['slug']!=league or not isinstance(data['events'],list)):
        raise ValueError('league or event structure mismatch')
    ids=[e.get('id') for e in data['events'] if isinstance(e,dict)]
    if any(not isinstance(i,str) or not i.isdigit() for i in ids) or len(ids)!=len(set(ids)):
        raise ValueError('invalid or duplicate event ID')
    rows=[];rejected=[]
    for index,event in enumerate(data['events']):
        try:
            kickoff=instant(event['date'])
            if kickoff.date()!=requested_day or kickoff>=observed:
                raise ValueError('event outside requested historical day')
            if len(event['competitions'])!=1:raise ValueError('one competition required')
            comp=event['competitions'][0]
            if comp['id']!=event['id'] or instant(comp['date'])!=kickoff or comp.get('timeValid') is not True:
                raise ValueError('conflicting identity or time')
            for obj in (event,comp):
                status=obj['status'];kind=status['type']
                if (kind.get('completed') is not True or kind.get('state')!='post'
                        or kind.get('name')!='STATUS_FULL_TIME' or type(status.get('period')) is not int
                        or status['period']!=2 or obj.get('shootout') is True):
                    raise ValueError('regulation full time required')
            teams=comp['competitors']
            if len(teams)!=2 or {t['homeAway'] for t in teams}!={'home','away'}:
                raise ValueError('two distinct sides required')
            row=dict(match_id=f'espn:{league}:{event["id"]}',competition_id=league,
                kickoff_utc=event['date'],date=kickoff.date().isoformat(),completed=True,
                source_url=receipt['response_url'],source_body_sha256=receipt['body_sha256'],
                available_at_utc=receipt['retrieved_at_utc'],source_pointer=f'/events/{index}')
            for item in teams:
                side=item['homeAway'];team=item['team'];score=item['score']
                if (item.get('id')!=team['id'] or not isinstance(team['id'],str) or not team['id'].isdigit()
                        or not isinstance(team['displayName'],str) or not team['displayName'].strip()
                        or item.get('shootoutScore') is not None or not isinstance(score,str)
                        or not re.fullmatch('0|[1-9][0-9]?',score) or int(score)>50):
                    raise ValueError('invalid team or regulation score')
                row.update({side+'_team_id':team['id'],side+'_team':team['displayName'],side+'_goals':int(score)})
            if row['home_team_id']==row['away_team_id']:raise ValueError('duplicate team')
            rows.append(row)
        except (ValueError,KeyError,TypeError,AttributeError,IndexError) as exc:
            rejected.append(dict(index=index,reason=str(exc)))
    return dict(rows=rows,rejected=rejected,requested_day=str(requested_day),
        response_event_count=len(data['events']),complete_calendar_verified=False,
        xg_available=False,historical_prematch_availability_verified=False,production_ready=False)
