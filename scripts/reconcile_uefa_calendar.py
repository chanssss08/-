"""Parse official article fixtures and reconcile explicit provider team aliases."""
import hashlib
import re
from datetime import date
from html.parser import HTMLParser
from urllib.parse import urlsplit

MONTHS={name:i for i,name in enumerate(('January','February','March','April','May','June',
        'July','August','September','October','November','December'),1)}


class CalendarParser(HTMLParser):
    def __init__(self, season):
        super().__init__(convert_charrefs=True)
        self.season=season;self.day=None;self.href=None;self.parts=[];self.rows=[]

    def handle_starttag(self,tag,attrs):
        if tag=='a':self.href=dict(attrs).get('href');self.parts=[]

    def handle_data(self,value):
        text=' '.join(value.split())
        day=re.fullmatch(r'(?:(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday) |(?:First legs|Second legs): )(\d{1,2}) ([A-Za-z]+)(?: (\d{4}))?',text)
        if day and day[2] in MONTHS:
            month=MONTHS[day[2]];year=int(day[3]) if day[3] else self.season+(month<7)
            self.day=date(year,month,int(day[1])).isoformat()
        if self.href is not None:self.parts.append(value)

    def handle_endtag(self,tag):
        if tag!='a' or self.href is None:return
        raw=' '.join(' '.join(self.parts).split())
        match=re.fullmatch(r'(.+?) (\d+)-(\d+) (.+?)(?: \((.+)\))?',raw)
        url=urlsplit(self.href)
        identifier=(re.match(r'/uefaeuropaleague/match/(\d+)--',url.path)
                    if url.scheme=='https' and url.netloc=='www.uefa.com' else None)
        if match and identifier:
            if self.day is None:raise ValueError('fixture without explicit calendar day')
            self.rows.append(dict(official_match_id=identifier[1],date=self.day,
                home_team=match[1].replace('\ufeff',''),away_team=match[4].replace('\ufeff',''),
                home_goals=int(match[2]),away_goals=int(match[3]),
                result_note=match[5],url=self.href,source_excerpt=raw,
                excerpt_sha256=hashlib.sha256(raw.encode()).hexdigest()))
        self.href=None


def parse_calendar(body,season):
    if type(season) is not int:raise ValueError('integer season required')
    parser=CalendarParser(season);parser.feed(body.decode('utf-8'))
    ids=[r['official_match_id'] for r in parser.rows]
    if len(ids)!=len(set(ids)):raise ValueError('duplicate official match ID')
    return parser.rows


def reconcile(events,official,aliases):
    """No fuzzy names, score-assisted joins or last-record-wins resolution."""
    results=[];used=set();seen=set()
    for event in events:
        key=event['match_id']
        if key in seen:raise ValueError('duplicate provider event')
        seen.add(key)
        home=aliases.get(event['home_team']);away=aliases.get(event['away_team'])
        candidates=[r for r in official if r['date']==event['date']
            and home is not None and away is not None and r['home_team']==home and r['away_team']==away]
        if len(candidates)!=1:
            results.append(dict(match_id=key,status='UNRESOLVED_IDENTITY',candidate_count=len(candidates)))
            continue
        match=candidates[0]
        if match['official_match_id'] in used:raise ValueError('official fixture reused')
        used.add(match['official_match_id'])
        score_match=all(event[k]==match[k] for k in ('home_goals','away_goals'))
        # Official AET results validate total scores only, not regulation scores.
        regulation=event.get('regulation_score_verified') is True
        note=(match['result_note'] or '').lower()
        official_regulation=not any(term in note for term in ('aet','pens','penalt','extra time'))
        results.append(dict(match_id=key,official=match,identity_match=True,
            status='MATCHED' if score_match else 'SCORE_CONFLICT',score_match=score_match,
            regulation_score_crossvalidated=score_match and regulation and official_regulation))
    return dict(matches=results,unmatched_official_ids=sorted(set(r['official_match_id'] for r in official)-used),
                source_independence_authenticated=False,production_ready=False)
