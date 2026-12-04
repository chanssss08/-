import hashlib
import unittest
from player_availability import audit_availability
from test_m100_engine import envelope
from m100_engine import analyze


class AvailabilityTests(unittest.TestCase):
    def setUp(self):
        self.data = envelope()
        self.row = dict(match_id=self.data['target']['match_id'], side='home',
            team_name=self.data['target']['home_team'], player_id='synthetic:1', player_name='Synthetic Player',
            availability='training_absent', observed_at_utc='2026-10-21T09:50:00Z',
            retrieved_at_utc='2026-10-21T09:51:00Z', source_url='https://example.com/report',
            source_body_sha256='a'*64, source_excerpt='Did not train',
            excerpt_sha256=hashlib.sha256(b'Did not train').hexdigest())

    def audit(self, rows):
        return audit_availability(rows, self.data['target'], self.data['analysis_at_utc'])

    def test_empty_never_means_healthy(self):
        for rows in (None, []):
            report=self.audit(rows)
            self.assertEqual(report['status'], 'MISSING')
            self.assertFalse(report['complete_roster_verified'])

    def test_training_absence_preserved_and_no_probability_adjustment(self):
        before=analyze(self.data)
        self.data['player_availability']=[self.row]
        after=analyze(self.data)
        self.assertEqual(before['research_forecast'], after['research_forecast'])
        audit=after['player_availability_audit']
        self.assertEqual(audit['accepted'][0]['availability'], 'training_absent')
        self.assertIsNone(audit['absence_count_for_model'])
        self.assertFalse(audit['probability_adjustment_applied'])

    def test_conflict_not_silently_overwritten(self):
        report=self.audit([{**self.row,'availability':'out'}, {**self.row,'availability':'available'}])
        self.assertEqual(report['status'], 'CONFLICT')
        self.assertEqual(report['conflicts'], ['synthetic:1'])

    def test_invalid_binding_time_identity_and_duplicate(self):
        for change in ({'excerpt_sha256':'b'*64}, {'team_name':'Other'},
                       {'observed_at_utc':'2099-01-01T00:00:00Z'},
                       {'observed_at_utc':'2020-01-01T00:00:00Z'}, {'availability':'injured_maybe'}):
            with self.subTest(change=change):
                self.assertFalse(self.audit([{**self.row,**change}])['accepted'])
        self.assertEqual(len(self.audit([self.row,self.row])['rejected']),1)
