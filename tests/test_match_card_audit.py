"""Regression tests for screenshot-only identity and as-of source capture."""
import copy
import unittest

from match_card_audit import audit_match_cards

ASOF = '2026-10-24T09:39:00Z'
ALIASES = {'英超': 'English Premier League', '阿斯顿维拉': 'Aston Villa',
           '曼彻斯特城': 'Manchester City'}


def card():
    return {'match_code': '周六006', 'competition': '英超',
            'home_team': '阿斯顿维拉', 'away_team': '曼彻斯特城'}


def index():
    return {'schema_version': 1, 'collection_started_utc': '2026-10-24T08:41:00Z',
            'fixtures': [{'match_id': 'espn:eng.1:401879256',
                          'competition': 'English Premier League',
                          'kickoff_utc': '2026-10-24T11:30:00Z',
                          'home_team': {'name': 'Aston Villa'},
                          'away_team': {'name': 'Manchester City'},
                          'observations': [{'retrieved_at_utc': '2026-10-24T08:42:00Z',
                                            'raw_body_sha256': 'a'*64,
                                            'receipt_sha256': 'b'*64}]}]}


class MatchCardAuditTests(unittest.TestCase):
    def audit(self, cards=None, idx=None, asof=ASOF, aliases=ALIASES):
        return audit_match_cards([card()] if cards is None else cards,
                                 index() if idx is None else idx,
                                 analysis_at_utc=asof, aliases=aliases)

    def test_valid_match_is_not_authenticated_or_a_recommendation(self):
        out = self.audit()
        self.assertEqual(out['cards_source_matched'], 1)
        self.assertEqual(out['matches'][0]['fixture_id'], 'espn:eng.1:401879256')
        self.assertFalse(out['production_ready'])
        self.assertFalse(out['safe_to_claim_verified_fixture_consensus'])
        self.assertFalse(out['screenshot_market_data_used'])

    def test_future_capture_cannot_retroactively_verify_earlier_analysis(self):
        out = self.audit(asof='2026-10-24T08:10:00Z')
        self.assertIn('fixture_index_captured_after_analysis_cutoff', out['matches'][0]['issues'])

    def test_swapped_home_away_not_matched(self):
        c = card()
        c['home_team'], c['away_team'] = c['away_team'], c['home_team']
        self.assertEqual(self.audit(cards=[c])['cards_unverified'], 1)

    def test_forbidden_screenshot_market_stats_and_kickoff_rejected(self):
        for key in ('handicap', 'price', 'rank', 'kickoff', 'score', 'probability'):
            c = card()
            c[key] = 1
            with self.assertRaisesRegex(ValueError, 'nonidentity_fields'):
                self.audit(cards=[c])

    def test_missing_fixture_no_guess(self):
        i = index()
        i['fixtures'] = []
        self.assertEqual(self.audit(idx=i)['matches'][0]['status'], 'UNVERIFIED')

    def test_source_receipt_after_cutoff_not_admissible(self):
        i = index()
        i['fixtures'][0]['observations'][0]['retrieved_at_utc'] = '2026-10-24T09:40:00Z'
        self.assertEqual(self.audit(idx=i)['cards_unverified'], 1)

    def test_duplicate_external_fixture_is_ambiguous(self):
        i = index()
        i['fixtures'].append(copy.deepcopy(i['fixtures'][0]))
        self.assertIn('ambiguous_fixture_identity', self.audit(idx=i)['matches'][0]['issues'])

    def test_invalid_capture_hash_rejected(self):
        i = index()
        i['fixtures'][0]['observations'][0]['receipt_sha256'] = 'forged'
        self.assertEqual(self.audit(idx=i)['cards_source_matched'], 0)

    def test_aliases_not_automatically_guessed(self):
        self.assertEqual(self.audit(aliases={})['cards_source_matched'], 0)

    def test_home_away_collision_rejected(self):
        c = card()
        c['away_team'] = c['home_team']
        self.assertEqual(self.audit(cards=[c])['cards_unverified'], 1)

    def test_duplicate_match_code_rejected(self):
        with self.assertRaisesRegex(ValueError, 'duplicate_screenshot'):
            self.audit(cards=[card(), card()])

    def test_naive_timestamp_rejected(self):
        with self.assertRaises(ValueError):
            self.audit(asof='2026-10-24T09:39:00')

    def test_kickoff_in_past_blocks_prematch_verification(self):
        self.assertEqual(self.audit(asof='2026-10-24T12:00:00Z')['cards_source_matched'], 0)

    def test_missing_index_schema_is_not_accepted(self):
        i = index()
        del i['schema_version']
        with self.assertRaisesRegex(ValueError, 'invalid_fixture_source_index'):
            self.audit(idx=i)


if __name__ == '__main__':
    unittest.main()
