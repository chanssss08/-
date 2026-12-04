"""M100 screenshot card gating must preserve historical research independence."""
import copy
import unittest

from m100_engine import analyze
from test_m100_engine import envelope


def sample():
    data = envelope()
    target = data['target']
    data['screenshot_match_card'] = {
        'match_code': '周六006', 'competition': 'League',
        'home_team': 'Home', 'away_team': 'Away'}
    data['fixture_evidence_index'] = {
        'schema_version': 1, 'collection_started_utc': '2026-10-21T09:00:00Z',
        'fixtures': [{
            'match_id': target['match_id'], 'competition': target['competition'],
            'kickoff_utc': target['kickoff_utc'],
            'home_team': {'name': target['home_team']},
            'away_team': {'name': target['away_team']},
            'observations': [{
                'retrieved_at_utc': '2026-10-21T09:30:00Z',
                'raw_body_sha256': 'a'*64, 'receipt_sha256': 'b'*64
            }]
        }]}
    return data


class ScreenshotFixtureEngineTests(unittest.TestCase):
    def test_matching_card_can_preserve_research_without_ever_authorizing_a_call(self):
        data = sample()
        before = copy.deepcopy(data)
        out = analyze(data)
        self.assertEqual(out['status'], 'RESEARCH_ANALYZED')
        self.assertEqual(out['research_forecast']['status'], 'RESEARCH_FORECAST')
        self.assertEqual(out['screenshot_fixture_audit']['cards_source_matched'], 1)
        self.assertFalse(out['production_ready'])
        self.assertEqual(out['direction'], 'NO_CALL')
        self.assertEqual(data, before)

    def test_card_exceeding_identity_fields_blocks_model_link(self):
        data = sample()
        data['screenshot_match_card']['odds_1x2'] = {'home':1.01}
        out = analyze(data)
        self.assertEqual(out['status'], 'BLOCKED_SCREENSHOT_FIXTURE_IDENTITY')
        self.assertIsNone(out['research_forecast']['probabilities'])
        self.assertIsNone(out['market_comparison']['1x2'])

    def test_model_target_mismatch_blocks_rather_than_reattaches(self):
        data = sample()
        data['target']['match_id'] = 'wrong-model-target'
        out = analyze(data)
        self.assertEqual(out['status'], 'BLOCKED_SCREENSHOT_FIXTURE_IDENTITY')
        self.assertIn('external_fixture_disagrees_with_model_target',
                      out['screenshot_fixture_audit']['matches'][0]['issues'])

    def test_capture_after_original_cutoff_cannot_verify(self):
        data = sample()
        data['fixture_evidence_index']['collection_started_utc'] = '2026-10-21T10:05:00Z'
        out = analyze(data)
        self.assertEqual(out['status'], 'BLOCKED_SCREENSHOT_FIXTURE_IDENTITY')

    def test_missing_external_index_blocks_identity_but_old_entry_still_works(self):
        data = sample()
        del data['fixture_evidence_index']
        self.assertEqual(analyze(data)['status'], 'BLOCKED_SCREENSHOT_FIXTURE_IDENTITY')
        data.pop('screenshot_match_card')
        self.assertEqual(analyze(data)['status'], 'RESEARCH_ANALYZED')

    def test_source_home_away_order_change_not_allowed(self):
        data = sample()
        data['fixture_evidence_index']['fixtures'][0]['home_team']['name'] = 'Away'
        self.assertEqual(analyze(data)['status'], 'BLOCKED_SCREENSHOT_FIXTURE_IDENTITY')


if __name__ == '__main__':
    unittest.main()
