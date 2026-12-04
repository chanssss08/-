import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from scripts.extract_player_baseline import extract


class PlayerBaselineTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.measured=self.root/'measured';self.roster=self.root/'roster'
        self.measured.mkdir();self.roster.mkdir()
        self.data=dict(dates=[dict(id='123',isResult=True,datetime='2026-10-18 12:00:00',
            h=dict(title='Arsenal'),a=dict(title='Everton'),xG=dict(h='2',a='1'),goals=dict(h='2',a='1'))],
            players=[dict(id='7322',player_name='Bukayo Saka',team_title='Arsenal',games='1',time='60',
                          goals='1',shots='3',xG='1.2',npxG='1',xA='.5')])
        self.identity=dict(status='success',team=dict(id='359',displayName='Arsenal'),season=dict(year=2026),
                           athletes=[dict(id='280555',displayName='Bukayo Saka')])
        self.save()

    def tearDown(self):self.temp.cleanup()

    def capture(self,path,data,url,stamp):
        raw=json.dumps(data).encode();(path/'response.bin').write_bytes(raw)
        (path/'receipt.json').write_text(json.dumps(dict(schema_version=1,status='RAW_CAPTURE_ONLY',
            http_status=200,body_file='response.bin',body_bytes=len(raw),body_sha256=hashlib.sha256(raw).hexdigest(),
            request_url=url,response_url=url,request_started_at_utc=stamp,retrieved_at_utc=stamp)))

    def save(self):
        self.capture(self.measured,self.data,'https://understat.com/getLeagueData/EPL/2026','2026-10-21T09:00:00Z')
        self.capture(self.roster,self.identity,'https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/teams/359/roster','2026-10-21T10:00:00Z')

    def result(self,cutoff='2026-10-21T12:00:00Z'):
        return extract(self.measured,self.roster,league_code='EPL',season=2026,team_id='359',
                       player_id='espn:280555',analysis_at_utc=cutoff)

    def test_observed_rates_preserve_sources_without_estimating_absence_effect(self):
        r=self.result()
        self.assertAlmostEqual(r['xg_per_90'],1.8)
        self.assertAlmostEqual(r['minute_fraction'],2/3)
        self.assertAlmostEqual(r['player_share_of_team_xg'],.6)
        self.assertEqual(r['measured_player_id'],'understat:7322')
        self.assertFalse(r['player_effect_fitted']);self.assertFalse(r['availability_inferred'])
        self.assertEqual(r['available_at_utc'],'2026-10-21T10:00:00+00:00')

    def test_late_season_snapshot_and_roster_cannot_be_used_retroactively(self):
        for cutoff in ('2026-10-21T08:30:00Z','2026-10-21T09:30:00Z','2099-10-21T12:00:00Z'):
            with self.subTest(cutoff=cutoff),self.assertRaises(ValueError):self.result(cutoff)

    def test_corruption_and_same_day_completed_match_rejected(self):
        with (self.measured/'response.bin').open('ab') as f:f.write(b' ')
        with self.assertRaises(ValueError):self.result()
        self.data['dates'][0]['datetime']='2026-10-21 11:00:00';self.save()
        with self.assertRaises(ValueError):self.result()

    def test_ambiguous_identity_and_transferred_player_aggregate_rejected(self):
        self.data['players'].append(copy.deepcopy(self.data['players'][0]));self.save()
        with self.assertRaises(ValueError):self.result()
        self.data['players'].pop();self.data['players'][0]['team_title']='Chelsea,Arsenal';self.save()
        with self.assertRaises(ValueError):self.result()

    def test_conflicting_aggregates_and_impossible_exposure_rejected(self):
        self.identity['athletes'][0]['statistics']=dict(splits=dict(categories=[dict(stats=[dict(name='totalGoals',value=2)])]))
        self.save()
        with self.assertRaisesRegex(ValueError,'conflict'):self.result()
        self.identity['athletes'][0].pop('statistics');self.data['players'][0]['time']='91';self.save()
        with self.assertRaises(ValueError):self.result()


if __name__=='__main__':unittest.main()
