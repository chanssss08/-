"""Real-byte fixture admission tests: index hash shape alone is not proof."""
import base64
import copy
import hashlib
import json
import unittest

from fixture_source_bytes import verify_fixture_source_bytes
from match_card_audit import audit_match_cards
from m100_engine import analyze
from test_espn_extraction import fixture as scheduled_fixture
from test_m100_engine import envelope


ARCHIVE = 'captures/espn-eng.1-0123456789abcdef0123456789abcdef'
ANALYSIS_AT = '2026-10-21T10:00:00Z'
CAPTURE_AT = '2026-10-20T11:00:01Z'


def evidence():
    body = json.dumps(scheduled_fixture(), separators=(',', ':')).encode()
    url = 'https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard?dates=20261024'
    receipt = {'schema_version': 1, 'status': 'RAW_CAPTURE_ONLY',
               'request_url': url, 'response_url': url, 'http_status': 200,
               'request_started_at_utc': '2026-10-20T11:00:00Z',
               'retrieved_at_utc': CAPTURE_AT, 'body_file': 'response.bin',
               'body_bytes': len(body), 'body_sha256': hashlib.sha256(body).hexdigest()}
    receipt_bytes = json.dumps(receipt, separators=(',', ':')).encode()
    index = {'schema_version': 1,
             'collection_started_utc': '2026-10-20T11:00:00Z',
             'fixtures': [{'match_id': 'espn:eng.1:10',
                           'competition': 'English Premier League',
                           'kickoff_utc': '2026-10-24T14:00:00Z',
                           'home_team': {'name': 'Home', 'id': '1'},
                           'away_team': {'name': 'Away', 'id': '2'},
                           'observations': [{
                               'raw_capture_dir': ARCHIVE,
                               'retrieved_at_utc': CAPTURE_AT,
                               'receipt_sha256': hashlib.sha256(receipt_bytes).hexdigest(),
                               'raw_body_sha256': hashlib.sha256(body).hexdigest(),
                           }]}]}
    bundles = {ARCHIVE: {'receipt_base64': base64.b64encode(receipt_bytes).decode(),
                         'response_base64': base64.b64encode(body).decode()}}
    return index, bundles


def card():
    return {'match_code': '周六006', 'competition': 'English Premier League',
            'home_team': 'Home', 'away_team': 'Away'}


class RawFixtureEvidenceTests(unittest.TestCase):
    def test_original_raw_bytes_and_extracted_fields_are_bound(self):
        idx, raw = evidence()
        report = verify_fixture_source_bytes(idx['fixtures'][0], raw, analysis_at_utc=ANALYSIS_AT)
        self.assertTrue(report['source_byte_binding_verified'])
        self.assertEqual(report['status'], 'BYTE_BOUND_UNAUTHENTICATED')
        self.assertEqual(report['verified_captures'], 1)
        self.assertFalse(report['publisher_authenticated'])
        out = audit_match_cards([card()], idx, analysis_at_utc=ANALYSIS_AT,
                                raw_capture_bundles=raw, require_raw_fixture_bytes=True)
        self.assertEqual(out['cards_source_matched'], 1)
        self.assertEqual(out['fixture_raw_bytes_verified_count'], 1)
        self.assertFalse(out['production_ready'])

    def test_raw_evidence_absence_blocks_if_required(self):
        idx, _ = evidence()
        out = audit_match_cards([card()], idx, analysis_at_utc=ANALYSIS_AT,
                                require_raw_fixture_bytes=True)
        self.assertEqual(out['cards_source_matched'], 0)
        self.assertIn('required_original_fixture_capture_missing', out['matches'][0]['issues'])

    def test_index_only_mode_is_explicitly_not_byte_verified(self):
        idx, _ = evidence()
        out = audit_match_cards([card()], idx, analysis_at_utc=ANALYSIS_AT)
        self.assertEqual(out['cards_source_matched'], 1)
        self.assertEqual(out['fixture_raw_bytes_verified_count'], 0)

    def test_response_tampering_does_not_pass_hash(self):
        idx, raw = evidence()
        raw[ARCHIVE]['response_base64'] = base64.b64encode(b'{"events":[]}').decode()
        out = verify_fixture_source_bytes(idx['fixtures'][0], raw, analysis_at_utc=ANALYSIS_AT)
        self.assertFalse(out['eligible'])
        self.assertIn('original_bytes_disagree_with_index_hashes', out['issues'])

    def test_receipt_tampering_does_not_pass(self):
        idx, raw = evidence()
        raw[ARCHIVE]['receipt_base64'] = base64.b64encode(b'{}').decode()
        self.assertFalse(verify_fixture_source_bytes(idx['fixtures'][0], raw,
                         analysis_at_utc=ANALYSIS_AT)['eligible'])

    def test_invalid_base64_is_not_accepted(self):
        idx, raw = evidence()
        raw[ARCHIVE]['response_base64'] = 'not+valid===='
        self.assertFalse(verify_fixture_source_bytes(idx['fixtures'][0], raw,
                         analysis_at_utc=ANALYSIS_AT)['eligible'])

    def test_wrong_home_away_binding_rejected(self):
        idx, raw = evidence()
        idx['fixtures'][0]['home_team']['name'] = 'Away'
        self.assertIn('raw_fixture_home_away_identity_mismatch',
                      verify_fixture_source_bytes(idx['fixtures'][0], raw,
                                                    analysis_at_utc=ANALYSIS_AT)['issues'])

    def test_provider_fixture_id_swap_rejected(self):
        idx, raw = evidence()
        idx['fixtures'][0]['match_id'] = 'espn:eng.1:20'
        self.assertFalse(verify_fixture_source_bytes(idx['fixtures'][0], raw,
                         analysis_at_utc=ANALYSIS_AT)['eligible'])

    def test_synthetic_book_odds_never_enter_raw_fixture_verification(self):
        idx, raw = evidence()
        out = verify_fixture_source_bytes(idx['fixtures'][0], raw, analysis_at_utc=ANALYSIS_AT)
        self.assertNotIn('odds', json.dumps(out))
        self.assertNotIn('market', json.dumps(out))

    def test_postcutoff_or_at_kickoff_cannot_be_verified(self):
        idx, raw = evidence()
        self.assertFalse(verify_fixture_source_bytes(idx['fixtures'][0], raw,
                         analysis_at_utc='2026-10-20T10:00:00Z')['eligible'])
        self.assertFalse(verify_fixture_source_bytes(idx['fixtures'][0], raw,
                         analysis_at_utc='2026-10-24T14:00:00Z')['eligible'])

    def test_unreferenced_raw_capture_rejected(self):
        idx, raw = evidence()
        raw['captures/espn-eng.1-'+'f'*32] = raw[ARCHIVE]
        self.assertFalse(verify_fixture_source_bytes(idx['fixtures'][0], raw,
                         analysis_at_utc=ANALYSIS_AT)['eligible'])

    def test_index_record_without_team_ids_cannot_be_byte_verified(self):
        idx, raw = evidence()
        idx['fixtures'][0]['home_team'].pop('id')
        self.assertFalse(verify_fixture_source_bytes(idx['fixtures'][0], raw,
                         analysis_at_utc=ANALYSIS_AT)['eligible'])

    def test_raw_evidence_rejects_different_league_origin(self):
        idx, raw = evidence()
        idx['fixtures'][0]['match_id'] = 'espn:esp.1:10'
        self.assertFalse(verify_fixture_source_bytes(idx['fixtures'][0], raw,
                         analysis_at_utc=ANALYSIS_AT)['eligible'])

    def test_raw_evidence_optional_when_no_screenshot(self):
        data = envelope()
        data['fixture_raw_bundles'] = evidence()[1]
        self.assertEqual(analyze(data)['status'], 'RESEARCH_ANALYZED')

    def test_engine_strict_admission_requires_raw_bytes(self):
        data = envelope()
        idx, raw = evidence()
        data['target'].update(match_id='espn:eng.1:10',
                              competition='English Premier League',
                              home_team='Home', away_team='Away',
                              kickoff_utc='2026-10-24T14:00:00Z')
        for row in data['history']:
            row['competition'] = 'English Premier League'
        data.update(screenshot_match_card=card(), fixture_evidence_index=idx,
                    fixture_raw_bundles=raw, require_fixture_raw_bytes=True)
        before = copy.deepcopy(data)
        out = analyze(data)
        self.assertEqual(out['screenshot_fixture_audit']['fixture_raw_bytes_verified_count'], 1)
        self.assertEqual(out['status'], 'RESEARCH_ANALYZED')
        self.assertEqual(out['direction'], 'NO_CALL')
        self.assertEqual(data, before)
        del data['fixture_raw_bundles']
        blocked = analyze(data)
        self.assertEqual(blocked['status'], 'BLOCKED_SCREENSHOT_FIXTURE_IDENTITY')
        self.assertIsNone(blocked['research_forecast']['probabilities'])
        self.assertFalse(blocked['production_ready'])

    def test_unsupported_injected_extra_market_field_blocks_screenshot(self):
        idx, raw = evidence()
        card_ = card()
        card_['snapshot_handicap'] = -1.5
        with self.assertRaisesRegex(ValueError, 'nonidentity_fields'):
            audit_match_cards([card_], idx, analysis_at_utc=ANALYSIS_AT,
                              raw_capture_bundles=raw, require_raw_fixture_bytes=True)


if __name__ == '__main__':
    unittest.main()
