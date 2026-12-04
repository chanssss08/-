import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from scripts.extract_player_match_history import extract


class PlayerHistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.row = dict(id='1', date='2025-10-01', season='2025', h_team='A', a_team='B',
                        position='F', time='60', goals='1', shots='2', xG='0.5', npxG='0.5', xA='0.2')

    def save(self, rows=None, encoding='gzip'):
        body = json.dumps({'player': {'id': '7', 'name': 'Player'}, 'matches': rows if rows is not None else [self.row]}).encode()
        raw = gzip.compress(body) if encoding == 'gzip' else body
        (self.root / 'response.bin').write_bytes(raw)
        receipt = dict(schema_version=1, status='RAW_CAPTURE_ONLY', http_status=200,
                       body_file='response.bin', body_bytes=len(raw), body_sha256=hashlib.sha256(raw).hexdigest(),
                       request_url='https://understat.com/getPlayerData/7', response_url='https://understat.com/getPlayerData/7',
                       request_started_at_utc='2025-10-03T10:00:00Z', retrieved_at_utc='2025-10-03T10:01:00Z',
                       response_headers={'Content-Encoding': encoding})
        (self.root / 'receipt.json').write_text(json.dumps(receipt))

    def run_extract(self, cutoff='2025-10-03T11:00:00Z'):
        return extract(self.root, player_id='7', analysis_at_utc=cutoff, season=2025)

    def test_known_per90_and_no_injury_inference(self):
        self.save()
        result = self.run_extract()
        self.assertEqual(result['per90']['xg'], .75)
        self.assertEqual(result['appearance_count'], 1)
        self.assertFalse(result['missing_appearance_implies_injury'])
        self.assertFalse(result['player_team_side_verified'])

    def test_same_day_and_future_rows_excluded(self):
        self.save([self.row, {**self.row, 'id': '2', 'date': '2025-10-03'}, {**self.row, 'id': '3', 'date': '2025-10-04'}])
        result = self.run_extract()
        self.assertEqual(result['appearance_count'], 1)
        self.assertEqual(len(result['excluded']), 2)

    def test_capture_cannot_be_backdated(self):
        self.save()
        with self.assertRaisesRegex(ValueError, 'unavailable'):
            self.run_extract('2025-10-02T11:00:00Z')

    def test_corrupt_raw_rejected(self):
        self.save()
        with (self.root / 'response.bin').open('ab') as stream:
            stream.write(b'x')
        with self.assertRaisesRegex(ValueError, 'integrity'):
            self.run_extract()

    def test_duplicate_match_and_invalid_metrics_rejected(self):
        for rows in ([self.row, self.row], [{**self.row, 'time': '91'}], [{**self.row, 'xG': 'NaN'}], [{**self.row, 'time': True}]):
            with self.subTest(rows=rows):
                self.save(rows)
                with self.assertRaises(ValueError):
                    self.run_extract()

    def test_empty_coverage_does_not_produce_zero_per90(self):
        self.save([], encoding='identity')
        self.assertIsNone(self.run_extract()['per90']['xg'])

    def test_wrong_provider_identity_rejected(self):
        self.save()
        with self.assertRaisesRegex(ValueError, 'URL'):
            extract(self.root, player_id='8', analysis_at_utc='2025-10-03T11:00:00Z')
