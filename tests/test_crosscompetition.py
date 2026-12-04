import unittest
from research_crosscompetition import forecast


class CrossCompetitionTests(unittest.TestCase):
    def history(self):
        return [dict(match_id=str(i),date='2025-08-'+str(1+i%20).zfill(2),competition_id='cup' if i%2 else 'league',
            home_team_id='h' if i%3 else 'x',away_team_id='a',home_goals=1+i%3,away_goals=i%2) for i in range(60)]

    def target(self):
        return dict(date='2025-09-01',competition_id='cup',home_team_id='h',away_team_id='a')

    def test_future_outcomes_do_not_change_forecast(self):
        rows=self.history();before=forecast(rows,self.target())
        future={**rows[0],'match_id':'future','date':'2025-09-01','home_goals':50}
        self.assertEqual(before,forecast(rows+[future],self.target()))
        self.assertEqual(before['status'],'RESEARCH_FORECAST')
        self.assertAlmostEqual(sum(before['probabilities'].values()),1,places=5)
        self.assertFalse(before['measured_xg_used'])

    def test_duplicates_and_target_outcome_rejected(self):
        rows=self.history()
        with self.assertRaises(ValueError):forecast(rows+[rows[0]],self.target())
        with self.assertRaises(ValueError):forecast(rows,{**self.target(),'home_goals':1})

    def test_missing_team_and_competition_block(self):
        self.assertEqual(forecast(self.history(),{**self.target(),'home_team_id':'new'})['status'],'BLOCKED_INSUFFICIENT_HISTORY')
        self.assertEqual(forecast(self.history(),{**self.target(),'competition_id':'new'})['status'],'BLOCKED_COMPETITION_HISTORY')

    def league_history(self):
        rows=[]
        for i in range(30):
            for league,h,a in [('aaa.1','a1','a2'),('bbb.1','b1','b2')]:
                rows.append(dict(match_id=league+str(i),date='2025-08-01',competition_id=league,
                    home_team_id=h,away_team_id=a,home_goals=1,away_goals=1))
            rows.append(dict(match_id='cup'+str(i),date='2025-08-02',competition_id='cup',
                home_team_id='a1',away_team_id='b1',home_goals=3,away_goals=0))
        return rows

    def test_league_coefficients_learn_only_prior_cross_league_results(self):
        target={**self.target(),'home_team_id':'a1','away_team_id':'b1'}
        rows=self.league_history();result=forecast(rows,target,league_strength=True)
        self.assertEqual(result['status'],'RESEARCH_FORECAST')
        self.assertGreater(result['league_log_strengths']['aaa.1'],result['league_log_strengths']['bbb.1'])
        poisoned={**rows[0],'match_id':'future','date':target['date'],'competition_id':'wrong.1','home_goals':50}
        self.assertEqual(result,forecast(rows+[poisoned],target,league_strength=True))

    def test_missing_or_conflicting_historical_membership_blocks(self):
        self.assertEqual(forecast(self.history(),self.target(),league_strength=True)['status'],'BLOCKED_LEAGUE_MEMBERSHIP')
        rows=self.league_history();rows.append({**rows[0],'match_id':'conflict','competition_id':'ccc.1'})
        target={**self.target(),'home_team_id':'a1','away_team_id':'b1'}
        self.assertEqual(forecast(rows,target,league_strength=True)['status'],'BLOCKED_CONFLICTING_LEAGUE_MEMBERSHIP')

    def test_measured_xg_is_explicit_and_never_falls_back_to_goals(self):
        rows=self.league_history();target={**self.target(),'home_team_id':'a1','away_team_id':'b1'}
        with self.assertRaisesRegex(ValueError,'measured'):
            forecast(rows,target,use_domestic_xg=True)
        for row in rows:
            if row['competition_id']=='cup':continue
            row.update(home_xg=1.7,away_xg=.7,measured_source=dict(date=row['date'],home_xg=1.7,away_xg=.7,
                source_body_sha256='a'*64,available_at_utc='2026-10-23T00:00:00Z'))
        result=forecast(rows,target,use_domestic_xg=True)
        self.assertTrue(result['measured_xg_used'])
        self.assertEqual(result['measured_domestic_rows'],60)
        changed=[{**r,'home_goals':40,'away_goals':30} if r['competition_id']!='cup' else r for r in rows]
        self.assertEqual(result['goal_means'],forecast(changed,target,use_domestic_xg=True)['goal_means'])

    def test_future_xg_measurement_cannot_change_prior_forecast(self):
        rows=self.league_history();target={**self.target(),'home_team_id':'a1','away_team_id':'b1'}
        before=forecast(rows,target)
        future={**rows[0],'match_id':'futurexg','date':target['date'],'home_xg':float('nan')}
        self.assertEqual(before,forecast(rows+[future],target))

    def european_xg_history(self):
        rows=self.league_history()
        for row in rows:
            if row['competition_id']=='cup':row['competition_id']='uefa.europa'
            row.update(home_xg=1.8,away_xg=.6,measured_source=dict(date=row['date'],home_xg=1.8,away_xg=.6,
                source_body_sha256='b'*64,available_at_utc='2026-10-23T00:00:00Z'))
        return rows

    def test_both_xg_modes_use_only_the_selected_observed_values(self):
        rows=self.european_xg_history()
        target=dict(date='2025-09-01',competition_id='uefa.europa',home_team_id='a1',away_team_id='b1')
        out=forecast(rows,target,use_domestic_xg=True,use_european_xg=True)
        self.assertEqual((out['measured_domestic_rows'],out['measured_european_rows']),(60,30))
        self.assertEqual(out['european_measurement'],'observed_xg')
        changed=[{**r,'home_goals':40,'away_goals':30} for r in rows]
        self.assertEqual(out['goal_means'],forecast(changed,target,use_domestic_xg=True,use_european_xg=True)['goal_means'])
        future={**rows[0],'match_id':'future','date':target['date'],'home_xg':float('nan')}
        self.assertEqual(out,forecast(rows+[future],target,use_domestic_xg=True,use_european_xg=True))

    def test_european_xg_missing_measurement_blocks_without_goals_substitution(self):
        rows=self.european_xg_history()
        target=dict(date='2025-09-01',competition_id='uefa.europa',home_team_id='a1',away_team_id='b1')
        european=next(r for r in rows if r['competition_id']=='uefa.europa')
        european.pop('home_xg')
        with self.assertRaisesRegex(ValueError,'no goals fallback'):forecast(rows,target,use_european_xg=True)
        self.assertEqual(forecast(rows,target)['status'],'RESEARCH_FORECAST')
