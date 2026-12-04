import unittest
from scripts.reconcile_uefa_calendar import parse_calendar,reconcile

class CalendarTests(unittest.TestCase):
    def fixture(self,note=''):
        return parse_calendar(('<h3>Thursday 25 September</h3><a href="https://www.uefa.com/uefaeuropaleague/match/123--home-vs-away/">Home 1-0 Away'+note+'</a>').encode(),2025)

    def event(self):
        return dict(match_id='espn:1',date='2025-09-25',home_team='Home FC',away_team='Away',home_goals=1,away_goals=0,regulation_score_verified=True)

    def test_alias_date_and_side_required(self):
        official=self.fixture();row=self.event()
        self.assertEqual(reconcile([row],official,{'Home FC':'Home','Away':'Away'})['matches'][0]['status'],'MATCHED')
        self.assertEqual(reconcile([row],official,{'Away':'Away'})['matches'][0]['status'],'UNRESOLVED_IDENTITY')
        row['date']='2025-09-24'
        self.assertFalse(reconcile([row],official,{'Home FC':'Home','Away':'Away'})['matches'][0].get('identity_match',False))

    def test_extra_time_never_validates_regulation(self):
        result=reconcile([self.event()],self.fixture(' (aet, agg: 2-1)'),{'Home FC':'Home','Away':'Away'})
        self.assertTrue(result['matches'][0]['score_match'])
        self.assertFalse(result['matches'][0]['regulation_score_crossvalidated'])

    def test_score_conflict_does_not_prevent_identity_join(self):
        row=self.event();row['home_goals']=3
        self.assertEqual(reconcile([row],self.fixture(),{'Home FC':'Home','Away':'Away'})['matches'][0]['status'],'SCORE_CONFLICT')

    def test_duplicate_identity_blocks(self):
        row=self.event()
        with self.assertRaises(ValueError):reconcile([row,row],self.fixture(),{})

    def test_knockout_leg_date_heading_overrides_previous_round(self):
        body=b'<p>Thursday 12 March</p><h3>Second legs: 26 February</h3><a href="https://www.uefa.com/uefaeuropaleague/match/1--home-vs-away/">Home 1-0 Away</a>'
        self.assertEqual(parse_calendar(body,2025)[0]['date'],'2026-02-26')

    def test_external_links_and_penalty_notes_do_not_authenticate_regulation(self):
        html=b'<p>Thursday 25 September</p><a href="https://other.example/uefaeuropaleague/match/1--home-vs-away/">Home 1-0 Away</a>'
        self.assertEqual(parse_calendar(html,2025),[])
        result=reconcile([self.event()],self.fixture(' (Home win on pens)'),{'Home FC':'Home','Away':'Away'})
        self.assertFalse(result['matches'][0]['regulation_score_crossvalidated'])
