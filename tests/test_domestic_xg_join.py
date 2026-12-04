import unittest
from scripts.join_domestic_xg import join


class JoinTests(unittest.TestCase):
    def inputs(self):
        domestic=dict(match_id='espn:1',competition_id='ita.1',date='2025-10-01',home_team='AS Roma',away_team='Bologna',home_team_id='1',away_team_id='2',home_goals=2,away_goals=1)
        measured=dict(match_id='understat:1',competition='italy',date=domestic['date'],home_team='Roma',away_team='Bologna',home_xg=1.5,away_xg=.8,available_at_utc='2026-10-23T00:00:00Z')
        outcome=dict(match_id='understat:1',home_goals=2,away_goals=1)
        return domestic,measured,outcome

    def run_join(self,d,m,o):
        return join(d,m,o,{'ita.1':'italy'},{'ita.1':{'AS Roma':'Roma'}})

    def test_explicit_alias_and_original_availability(self):
        d,m,o=self.inputs();r=self.run_join([d],[m],[o])
        self.assertEqual(r['rows'][0]['home_xg'],1.5)
        self.assertEqual(r['rows'][0]['measured_source']['available_at_utc'],m['available_at_utc'])

    def test_score_conflict_or_ambiguous_fixture_excluded(self):
        d,m,o=self.inputs()
        self.assertFalse(self.run_join([d],[m],[{**o,'home_goals':1}])['rows'])
        self.assertFalse(self.run_join([d],[m,{**m,'match_id':'other'}],[o])['rows'])

    def test_duplicates_and_nonfinite_xg_block(self):
        d,m,o=self.inputs()
        with self.assertRaises(ValueError):self.run_join([d,d],[m],[o])
        with self.assertRaises(ValueError):self.run_join([d],[{**m,'home_xg':float('nan')}],[o])
