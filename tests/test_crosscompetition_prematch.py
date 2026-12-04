import unittest
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
from crosscompetition_prematch import analyze,main
from tests import test_crosscompetition as samples


class PrematchTests(unittest.TestCase):
    def envelope(self):
        rows=samples.CrossCompetitionTests().history()
        for row in rows:row.update(available_at_utc='2025-08-25T00:00:00Z',
            source_url='https://example.com/history',source_body_sha256='a'*64)
        return dict(target=dict(match_id='future',competition_id='cup',home_team_id='h',away_team_id='a',
            kickoff_utc='2025-09-02T12:00:00Z'),history=rows,analysis_at_utc='2025-09-01T12:00:00Z')

    def test_real_cutoff_excludes_later_acquired_history(self):
        data=self.envelope();before=analyze(data)
        self.assertEqual(before['status'],'RESEARCH_ANALYZED')
        data['history'].append({**data['history'][0],'match_id':'late','home_goals':40,
            'available_at_utc':'2025-09-02T00:00:00Z'})
        after=analyze(data)
        self.assertEqual(before['prediction'],after['prediction'])
        self.assertEqual(len(after['excluded']),1)

    def test_cutoff_target_labels_and_source_binding_block(self):
        data=self.envelope();data['target']['home_goals']=1
        self.assertEqual(analyze(data)['status'],'BLOCKED_INPUT')
        data=self.envelope();data['analysis_at_utc']=data['target']['kickoff_utc']
        self.assertEqual(analyze(data)['status'],'BLOCKED_TIME')
        data=self.envelope();data['history'][0].pop('source_body_sha256')
        self.assertEqual(analyze(data)['status'],'BLOCKED_INPUT')

    def test_same_day_history_and_future_analysis_are_rejected(self):
        data=self.envelope();before=analyze(data)
        data['history'].append({**data['history'][0],'match_id':'same-day','date':'2025-09-01',
            'available_at_utc':'2025-09-01T09:00:00Z','home_goals':40})
        after=analyze(data)
        self.assertEqual(before['prediction'],after['prediction'])
        self.assertEqual(len(after['excluded']),1)
        data['analysis_at_utc']='2099-09-01T12:00:00Z'
        data['target']['kickoff_utc']='2099-09-02T12:00:00Z'
        self.assertEqual(analyze(data)['status'],'BLOCKED_TIME')

    def test_late_measured_xg_excluded_without_goal_fallback(self):
        data=self.envelope();before=analyze(data)
        data['use_domestic_xg']=True
        row={**data['history'][0],'match_id':'late-xg','competition_id':'eng.1',
            'home_xg':10,'away_xg':1,'measured_source':dict(available_at_utc='2025-09-02T00:00:00Z')}
        data['history'].append(row)
        result=analyze(data)
        self.assertEqual(before['prediction']['goal_means'],result['prediction']['goal_means'])
        self.assertEqual(result['excluded'][0]['reason'],'measured_xg_not_available')

    def test_cli_prevents_backdating_and_overwriting(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);source=root/'input.json';output=root/'result.json'
            data=self.envelope();data['target']['kickoff_utc']='2099-09-02T12:00:00Z'
            source.write_text(json.dumps(data))
            args=['prematch','--input',str(source),'--output',str(output)]
            with patch('sys.argv',args),patch('builtins.print'):
                self.assertEqual(main(),2)
            self.assertFalse(output.exists())
            data.pop('analysis_at_utc');source.write_text(json.dumps(data))
            with patch('sys.argv',args),patch('builtins.print'):
                self.assertEqual(main(),0)
            original=output.read_bytes();result=json.loads(original)
            self.assertEqual(result['direction'],'NO_CALL')
            self.assertIn('source_sha256',result)
            with patch('sys.argv',args),patch('builtins.print'):
                self.assertEqual(main(),2)
            self.assertEqual(original,output.read_bytes())

    def european_envelope(self):
        data=self.envelope();data['use_european_xg']=True
        data['target']['competition_id']='uefa.europa'
        for row in data['history']:
            row['competition_id']='uefa.europa'
            row.update(home_xg=1.6,away_xg=.8,measured_source=dict(date=row['date'],home_xg=1.6,away_xg=.8,
                source_body_sha256='b'*64,source_url='https://example.com/xg',available_at_utc='2025-08-26T00:00:00Z'))
        return data

    def test_european_measurements_have_separate_cutoff_and_no_fallback(self):
        data=self.european_envelope();before=analyze(data)
        self.assertEqual(before['prediction']['measured_european_rows'],60)
        late={**data['history'][0],'match_id':'late-euro','home_goals':40,
              'measured_source':{**data['history'][0]['measured_source'],'available_at_utc':'2025-09-02T00:00:00Z'}}
        data['history'].append(late);after=analyze(data)
        self.assertEqual(before['prediction'],after['prediction'])
        self.assertEqual(after['excluded'][0]['reason'],'measured_xg_not_available')
        self.assertEqual(before['history_recency'],after['history_recency'])
        data=self.european_envelope();data['history'][0]['measured_source'].pop('source_url')
        self.assertEqual(analyze(data)['status'],'BLOCKED_INPUT')
        data=self.european_envelope();data['history'][0].pop('home_xg')
        self.assertEqual(analyze(data)['status'],'BLOCKED_MODEL_INPUT')
        data=self.european_envelope();data['use_european_xg']='true'
        self.assertEqual(analyze(data)['status'],'BLOCKED_INPUT')

    def test_recency_uses_match_dates_not_recent_receipt_times(self):
        data=self.european_envelope()
        out=analyze(data)
        self.assertEqual(out['history_recency']['latest_prior_match_date'],'2025-08-20')
        self.assertEqual(out['history_recency']['target_team_history_age_days'],{'home':12,'away':12})
        for row in data['history']:
            row['available_at_utc']='2025-09-01T10:00:00Z'
            row['measured_source']['available_at_utc']='2025-09-01T11:00:00Z'
        self.assertEqual(out['history_recency'],analyze(data)['history_recency'])
