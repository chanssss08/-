import copy
import json
import tempfile
import unittest
from pathlib import Path
from tests import test_espn_extraction as snapshot_tests
from scripts.extract_espn_outcome import extract


class OutcomeTests(unittest.TestCase):
    def setUp(self):
        self.data = snapshot_tests.fixture()
        event = self.data['events'][0]
        comp = event['competitions'][0]
        for obj in (event, comp):
            obj['date'] = '2026-10-19T14:00Z'
            obj['status'] = {'period': 2, 'type': {'name': 'STATUS_FULL_TIME', 'state': 'post', 'completed': True}}
        comp['competitors'][0]['score'] = '3'
        comp['competitors'][1]['score'] = '1'
        self.target = dict(match_id='espn:eng.1:10', competition='england_premier_league',
                           home_team='Home', away_team='Away', kickoff_utc=event['date'])

    def run_extract(self, data=None, target=None, tamper=False):
        with tempfile.TemporaryDirectory() as root:
            snapshot_tests.ExtractionTests().save(root, data or self.data)
            if tamper:
                with (Path(root) / 'response.bin').open('ab') as stream:
                    stream.write(b' ')
            return extract(root, target or self.target)

    def test_shuffled_sides(self):
        self.data['events'][0]['competitions'][0]['competitors'].reverse()
        result = self.run_extract()
        self.assertEqual((result['home_goals'], result['away_goals']), (3, 1))
        self.assertFalse(result['source_authenticated'])

    def test_reject_identity_changes(self):
        for key, value in [('home_team', 'Other'), ('competition', 'spain_la_liga'),
                           ('kickoff_utc', '2026-10-18T14:00Z'), ('home_id', '99')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.run_extract(target={**self.target, key: value})

    def test_tamper_and_duplicate(self):
        with self.assertRaises(ValueError):
            self.run_extract(tamper=True)
        self.data['events'].append(copy.deepcopy(self.data['events'][0]))
        with self.assertRaises(ValueError):
            self.run_extract()

    def test_live_waits_extra_time_rejected(self):
        event = self.data['events'][0]
        for obj in (event, event['competitions'][0]):
            obj['status']['type'] = dict(name='STATUS_IN_PROGRESS', state='in', completed=False)
        self.assertEqual(self.run_extract()['status'], 'WAITING_FOR_FULL_TIME')
        for obj in (event, event['competitions'][0]):
            obj['status']['type'] = dict(name='STATUS_FULL_TIME', state='post', completed=True)
            obj['status']['period'] = 4
        with self.assertRaises(ValueError):
            self.run_extract()

    def test_bad_scores(self):
        for value in [True, 3, '-1', '1.0', '51', '03']:
            self.data['events'][0]['competitions'][0]['competitors'][0]['score'] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.run_extract()

    def test_result_before_kickoff(self):
        for obj in (self.data['events'][0], self.data['events'][0]['competitions'][0]):
            obj['date'] = '2099-10-19T14:00Z'
        self.target['kickoff_utc'] = '2099-10-19T14:00Z'
        with self.assertRaises(ValueError):
            self.run_extract()

    def test_conflicting_status_rejected(self):
        self.data['events'][0]['status']['type']['name'] = 'STATUS_FINAL_PEN'
        with self.assertRaisesRegex(ValueError, 'conflicting'):
            self.run_extract()

    def test_shootout_cannot_masquerade_as_full_time(self):
        self.data['events'][0]['competitions'][0]['competitors'][0]['shootoutScore'] = '5'
        with self.assertRaisesRegex(ValueError, 'shootout'):
            self.run_extract()

    def test_malformed_source_rejected_consistently(self):
        for malformed in [None, [], 'bad']:
            self.data['events'] = [malformed]
            with self.subTest(value=malformed), self.assertRaises(ValueError):
                self.run_extract()

    def test_unknown_league_cannot_match_null_competition(self):
        with self.assertRaisesRegex(ValueError, 'unsupported'):
            self.run_extract(target={**self.target, 'match_id': 'espn:unknown:10', 'competition': None})

    def test_future_receipt_and_duplicate_json_keys(self):
        with tempfile.TemporaryDirectory() as root:
            snapshot_tests.ExtractionTests().save(root, self.data)
            path = Path(root) / 'receipt.json'
            receipt = json.loads(path.read_bytes())
            receipt['retrieved_at_utc'] = '2099-01-01T00:00:00Z'
            path.write_text(json.dumps(receipt))
            with self.assertRaisesRegex(ValueError, 'capture time'):
                extract(root, self.target)
            path.write_text('{"schema_version":1,"schema_version":1}')
            with self.assertRaisesRegex(ValueError, 'duplicate JSON'):
                extract(root, self.target)
