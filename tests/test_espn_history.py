import copy
import json
import tempfile
import unittest
from pathlib import Path
from tests import test_espn_extraction as samples
from scripts.extract_espn_history import extract


class HistoryTests(unittest.TestCase):
    def run_data(self,change=None):
        data=samples.fixture();event=data['events'][0];comp=event['competitions'][0]
        for obj in (event,comp):
            obj['date']='2025-10-24T14:00Z'
            obj['status']={'period':2,'type':dict(name='STATUS_FULL_TIME',state='post',completed=True)}
        if change:change(data)
        with tempfile.TemporaryDirectory() as root:
            samples.ExtractionTests().save(root,data)
            p=Path(root)/'receipt.json';receipt=json.loads(p.read_bytes())
            receipt['request_started_at_utc']='2025-10-25T11:00:00Z'
            receipt['retrieved_at_utc']='2025-10-25T11:00:01Z'
            for k in ('request_url','response_url'):receipt[k]=receipt[k].replace('20261024','20251024')
            p.write_text(json.dumps(receipt))
            return extract(root,'eng.1')

    def test_identity_and_current_receipt_preserved(self):
        report=self.run_data()
        self.assertEqual(report['rows'][0]['home_team_id'],'1')
        self.assertEqual(report['rows'][0]['available_at_utc'],'2025-10-25T11:00:01Z')
        self.assertFalse(report['complete_calendar_verified'])

    def test_shootout_and_changed_teams_rejected(self):
        for change in (lambda d:d['events'][0]['competitions'][0]['competitors'][0].update(shootoutScore='5'),
                       lambda d:d['events'][0]['competitions'][0]['competitors'][1]['team'].update(id='1')):
            with self.subTest(change=change):
                self.assertFalse(self.run_data(change)['rows'])

    def test_duplicate_ids_block_batch(self):
        with self.assertRaisesRegex(ValueError,'duplicate'):
            self.run_data(lambda d:d['events'].append(copy.deepcopy(d['events'][0])))
