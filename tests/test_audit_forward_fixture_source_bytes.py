"""End-to-end local forward-index evidence audit: no archive, no publication."""
import base64
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest

from scripts.audit_forward_fixture_source_bytes import audit, main
from test_fixture_source_bytes import evidence, ARCHIVE, ANALYSIS_AT


ASOF = datetime(2026, 10, 21, 10, 0, tzinfo=timezone.utc)


def assembled(root):
    root = Path(root)
    idx, bundles = evidence()
    raw = bundles[ARCHIVE]
    folder = root / ARCHIVE
    folder.mkdir(parents=True)
    (folder / 'receipt.json').write_bytes(base64.b64decode(raw['receipt_base64']))
    (folder / 'response.bin').write_bytes(base64.b64decode(raw['response_base64']))
    obs = idx['fixtures'][0]['observations'][0]
    idx.update(
        source_captures=[{**obs, 'league': 'eng.1'}],
        raw_captures_saved=1,
        scheduled_fixtures_observed=1,
        production_ready=False,
    )
    (root / 'forward_index.json').write_text(json.dumps(idx))
    return idx, folder


class ForwardRawCaptureAuditTests(unittest.TestCase):
    def test_complete_original_fixture_and_capture_bytes_pass_locally_only(self):
        with tempfile.TemporaryDirectory() as d:
            assembled(d)
            out = audit(d, now_utc=ASOF)
            self.assertEqual(out['status'], 'LOCAL_RAW_BYTES_VERIFIED_SOURCE_UNAUTHENTICATED')
            self.assertEqual(out['byte_bound_source_captures'], 1)
            self.assertEqual(out['byte_bound_fixtures'], 1)
            self.assertFalse(out['provider_authenticated'])
            self.assertFalse(out['production_ready'])

    def test_raw_body_changed_without_hash_update_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            _, folder = assembled(d)
            (folder / 'response.bin').write_bytes(b'{"events": []}')
            out = audit(d, now_utc=ASOF)
            self.assertEqual(out['status'], 'BLOCKED_ORIGINAL_SOURCE_BYTES')
            self.assertIn('original_capture_hash_conflict', str(out['issues']))

    def test_receipt_changed_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            _, folder = assembled(d)
            (folder / 'receipt.json').write_bytes(b'{}')
            self.assertEqual(audit(d, now_utc=ASOF)['byte_bound_fixtures'], 0)

    def test_missing_original_archive_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            _, folder = assembled(d)
            (folder / 'response.bin').unlink()
            self.assertNotEqual(audit(d, now_utc=ASOF)['status'],
                                'LOCAL_RAW_BYTES_VERIFIED_SOURCE_UNAUTHENTICATED')

    def test_no_valid_fixture_after_kickoff(self):
        with tempfile.TemporaryDirectory() as d:
            assembled(d)
            after = datetime(2026, 10, 24, 14, 1, tzinfo=timezone.utc)
            self.assertEqual(audit(d, now_utc=after)['byte_bound_fixtures'], 0)

    def test_wrong_fixture_identity_even_with_valid_snapshot_hashes(self):
        with tempfile.TemporaryDirectory() as d:
            idx, _ = assembled(d)
            idx['fixtures'][0]['away_team']['id'] = 'WRONG'
            (Path(d)/'forward_index.json').write_text(json.dumps(idx))
            self.assertEqual(audit(d, now_utc=ASOF)['byte_bound_fixtures'], 0)

    def test_wrong_capture_counts_fail_before_publish(self):
        with tempfile.TemporaryDirectory() as d:
            idx, _ = assembled(d)
            idx['raw_captures_saved'] = 2
            (Path(d)/'forward_index.json').write_text(json.dumps(idx))
            self.assertIn('forward_index_counts_disagree',
                          audit(d, now_utc=ASOF)['issues'])

    def test_capture_path_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            idx, _ = assembled(d)
            idx['source_captures'][0]['raw_capture_dir'] = '../../elsewhere'
            (Path(d)/'forward_index.json').write_text(json.dumps(idx))
            self.assertIn('invalid_raw_archive_reference',
                          audit(d, now_utc=ASOF)['issues'])

    def test_duplicate_capture_reference_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            idx, _ = assembled(d)
            idx['source_captures'].append(dict(idx['source_captures'][0]))
            idx['raw_captures_saved'] = 2
            (Path(d)/'forward_index.json').write_text(json.dumps(idx))
            self.assertIn('duplicate_source_capture_directory',
                          audit(d, now_utc=ASOF)['issues'])

    def test_unverified_future_index_not_released(self):
        with tempfile.TemporaryDirectory() as d:
            idx, _ = assembled(d)
            idx['fixtures'][0]['observations'][0]['raw_capture_dir'] = 'captures/espn-eng.1-' + 'f'*32
            (Path(d)/'forward_index.json').write_text(json.dumps(idx))
            self.assertIn('fixture_has_missing_original_capture', audit(d, now_utc=ASOF)['issues'])

    def test_cli_failure_writes_explicit_blocker(self):
        with tempfile.TemporaryDirectory() as d:
            destination = Path(d)/'source_audit.json'
            self.assertEqual(main(['--root', d, '--output', str(destination)]), 2)
            self.assertEqual(json.loads(destination.read_text())['status'],
                             'BLOCKED_ORIGINAL_SOURCE_BYTES')

    def test_cli_does_not_overwrite_prior_audit(self):
        with tempfile.TemporaryDirectory() as d:
            destination = Path(d)/'source_audit.json'
            destination.write_text('old')
            self.assertEqual(main(['--root', d, '--output', str(destination)]), 2)
            self.assertEqual(destination.read_text(), 'old')


class ForwardPublicationContractTests(unittest.TestCase):
    def test_workflow_never_publishes_without_raw_source_byte_audit(self):
        workflow = (Path(__file__).resolve().parents[1] / '.github/workflows/m100-forward-fixtures.yml').read_text()
        self.assertIn('id: raw_audit', workflow)
        self.assertIn('python scripts/audit_forward_fixture_source_bytes.py', workflow)
        self.assertIn("if: steps.acquire.outcome == 'success' && steps.raw_audit.outcome == 'success' && steps.market_ledger.outcome == 'success' && steps.market_movement.outcome == 'success' && github.ref == 'refs/heads/main'", workflow)
        self.assertIn('git add data/matches/m100_forward_fixture_index.json data/matches/m100_forward_fixture_raw_audit.json', workflow)
        self.assertIn('if: always()', workflow)


if __name__ == '__main__':
    unittest.main()
