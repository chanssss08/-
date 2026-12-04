import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from scripts.evaluate_crosscompetition import evaluate,run


class EvaluationTests(unittest.TestCase):
    def row(self):
        return dict(match_id='e1',date='2025-10-01',competition_id='cup',home_team_id='h',away_team_id='a',home_goals=2,away_goals=1)

    def test_insufficient_common_coverage_retains_exclusions(self):
        report=evaluate([], [self.row()], '2025-10-01')
        self.assertEqual(len(report['excluded']),1)
        self.assertEqual(report['summary']['euro_only']['matches'],0)
        self.assertIsNone(report['summary']['euro_only']['brier'])

    def test_duplicate_cross_source_ids_block(self):
        with self.assertRaises(ValueError):evaluate([self.row()],[self.row()],'2025-10-01')

    def test_xg_ablation_uses_four_explicit_candidates(self):
        report=evaluate([],[self.row()],'2025-10-01',experiment='domestic_xg')
        self.assertEqual(set(report['summary']),{'euro_only','matched_domestic_goals','matched_domestic_xg','matched_xg_league_strength'})
        self.assertFalse(report['european_measured_xg_available'])
        with self.assertRaises(ValueError):evaluate([],[self.row()],'2025-10-01',experiment='unknown')

    def test_two_source_ablation_preserves_one_primary_common_sample(self):
        row={**self.row(),'competition_id':'uefa.europa'}
        report=evaluate([],[row],'2025-10-01',experiment='two_source_xg')
        self.assertEqual(set(report['summary']),{'matched_goals','matched_domestic_xg','matched_european_xg','matched_both_xg'})
        self.assertTrue(report['european_measured_xg_available'])
        self.assertFalse(report['untouched_holdout'])
        self.assertEqual(len(report['excluded'][0]['statuses']),4)

    def test_joined_european_input_requires_explicit_matching_fixture_and_score(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);result={**self.row(),'competition_id':'uefa.europa'}
            measured=dict(date=result['date'],home_goals=2,away_goals=1,home_xg=1.5,away_xg=.5,
                          source_body_sha256='a'*64,available_at_utc='2026-10-23T00:00:00Z')
            row=dict(match_id=result['match_id'],result_source=result,measured_source=measured,
                     fixture_and_score_crossvalidated=True)
            source=root/'input.json';path=root/'manifest.json'
            for bad in ('none','flag','score'):
                row['fixture_and_score_crossvalidated']=bad!='flag'
                measured['home_goals']=3 if bad=='score' else 2
                source.write_text(json.dumps(dict(domestic=[],euro=[row])))
                digest=hashlib.sha256(source.read_bytes()).hexdigest()
                manifest=dict(schema_version=1,evaluation_from=result['date'],experiment='two_source_xg',
                    european_format='joined_xg',domestic=dict(path='input.json',rows_key='domestic',sha256=digest),
                    european=dict(path='input.json',rows_key='euro',sha256=digest))
                path.write_text(json.dumps(manifest))
                if bad=='none':self.assertEqual(len(run(path)['excluded']),1)
                else:
                    with self.assertRaisesRegex(ValueError,'binding'):run(path)

    def test_hash_and_directory_bindings_required(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);payload={'domestic':[],'euro':[self.row()]}
            source=root/'input.json';source.write_text(json.dumps(payload))
            digest=hashlib.sha256(source.read_bytes()).hexdigest()
            manifest=dict(schema_version=1,evaluation_from='2025-10-01',
                domestic=dict(path='input.json',rows_key='domestic',sha256=digest),
                european=dict(path='input.json',rows_key='euro',sha256=digest))
            path=root/'manifest.json';path.write_text(json.dumps(manifest))
            self.assertEqual(len(run(path)['excluded']),1)
            source.write_text('{}')
            with self.assertRaisesRegex(ValueError,'hash'):run(path)
            manifest['domestic']['path']='../outside.json';path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError,'escapes'):run(path)
