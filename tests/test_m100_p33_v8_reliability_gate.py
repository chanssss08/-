import copy
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.m100_p33_v8_reliability_gate import (
    CANDIDATES, EVENTS, LEAGUES, PERIODS, SOURCE_BLOB, verify_p33, git_blob_sha1,
)

N_PERIOD=[1673,1693,291]
N_LEAGUE=[798,793,625,792,649]


def _cohort(n):
    models={}
    for name in CANDIDATES:
        events={}
        for e in EVENTS:
            actual=round(n*.3)
            observed=round(actual/n,8)
            prediction=.32
            events[e]={'observed_count':actual,'observed_frequency':observed,'mean_forecast':prediction,'brier':.234}
        models[name]={'n':n,'accuracy':.51,'logloss':1.03,'brier':.60,'tail_events':events}
    return {'n':n,'by_model':models}


def dataset():
    pooled=_cohort(3657)
    per={k:_cohort(n) for k,n in zip(PERIODS,N_PERIOD)}
    league={k:_cohort(n) for k,n in zip(LEAGUES,N_LEAGUE)}
    p23={
        'status':'P23_ACTUAL_GITHUB_RAW_BLOB_V8_RELIABILITY_AND_TAIL_RESEARCH_ONLY',
        'original_rows':14635,'scored':3657,'source_blob_sha':SOURCE_BLOB,
        'production_ready':False,'not_verified':{'original_python_p23_runner':True},
        'descriptive_pooled':pooled,'descriptive_by_period':per,'descriptive_by_league':league,
    }
    p22={
        'status':'REAL_14635_ROW_V8_ARITHMETIC_REPLAY_NOT_PRIVATE_PYTHON_ACCEPTANCE',
        'archive_rows':14635,'same_fixture_scored':3657,'source_git_blob_sha':SOURCE_BLOB,
        'production_ready':False,'by_league_1x2':{k:{'n':n} for k,n in zip(LEAGUES,N_LEAGUE)},
    }
    raw23=json.dumps(p23,sort_keys=True).encode()
    raw22=json.dumps(p22,sort_keys=True).encode()
    def convert(x):
        out={'n':x['n'],'by_model':{}}
        for k,model in x['by_model'].items():
            events={}
            for key,item in model['tail_events'].items():
                observed=item['observed_frequency']
                events[key]={
                    'n':x['n'],'actual_positives':item['observed_count'],
                    'actual_rate':observed,'mean_prediction':item['mean_forecast'],
                    'prediction_minus_actual_pp':round((item['mean_forecast']-observed)*100,4),
                    'brier':item['brier'],
                    'rare_fewer_than_50_positives':item['observed_count']<50,
                }
            out['by_model'][k]={'accuracy':model['accuracy'],'one_x_two_logloss':model['logloss'],
                                 'one_x_two_brier':model['brier'],'events':events}
        return out
    p33={
        'status':'P33_EXISTING_P23_V8_3657_CASE_TAIL_BIAS_RECONCILED_NOT_PYTHON_REPLAY',
        'original_understat_jsonl_rows':14635,'matched_past_fixtures':3657,
        'sources':{'understat_jsonl_github_blob_sha':SOURCE_BLOB,'p23_github_blob_sha':git_blob_sha1(raw23),
                   'p22_github_blob_sha':git_blob_sha1(raw22)},
        'production_ready':False,'selection_recommendation':'NO_CALL',
        'original_45_gzip_bodies_revalidated_by_this_stage':False,
        'facts_from_previous_executed_v8_replay_not_new_python_run':True,
        'no_automatic_correction_factor_or_betting_conclusions':True,
        'postmatch_eight_nations_league_matches_not_used_for_this_cohort':True,
        'original_3657_case_python_run_executed_by_this_stage':False,
        'historical_xg_available_before_original_kickoff_proven':False,
        'total_over_btts_joint_intersection_not_identifiable_from_p23_aggregate':True,
        'candidate_models':list(CANDIDATES),'analyzed_events':list(EVENTS),
        'pooled':convert(pooled),'by_period':{k:convert(v) for k,v in per.items()},
        'by_league':{k:convert(v) for k,v in league.items()},
    }
    return raw23,raw22,p33


class ExistingV8ReportGuardTests(unittest.TestCase):
    def setUp(self):
        self.p23,self.p22,self.p33=dataset()

    def run_validation(self, report=None, raw23=None, raw22=None):
        return verify_p33(raw23 or self.p23,raw22 or self.p22,
                          json.dumps(report if report is not None else self.p33).encode())

    def test_every_aggregate_cell_reconciled(self):
        r=self.run_validation()
        self.assertEqual(r['independently_crosschecked_v8_event_cells'],162)
        self.assertEqual(r['historical_paired_fixtures'],3657)
        self.assertFalse(r['production_ready'])

    def test_forged_one_event_brier_rejected(self):
        a=copy.deepcopy(self.p33)
        a['by_period']['2025_26']['by_model']['baseline']['events']['btts_yes']['brier']=.01
        with self.assertRaisesRegex(ValueError,'p33_model_event_rate_or_brier_drift'):
            self.run_validation(a)

    def test_source_sha_changed_rejected(self):
        a=copy.deepcopy(self.p33)
        a['sources']['p23_github_blob_sha']='0'*40
        with self.assertRaisesRegex(ValueError,'p33_invalid_or_promoted_historical_v8_source'):
            self.run_validation(a)

    def test_claim_full_python_replay_rejected(self):
        a=copy.deepcopy(self.p33)
        a['original_3657_case_python_run_executed_by_this_stage']=True
        with self.assertRaisesRegex(ValueError,'p33_invalid_or_promoted_historical_v8_source'):
            self.run_validation(a)

    def test_failure_to_match_league_total_rejected(self):
        a=copy.deepcopy(self.p33)
        a['by_league'][LEAGUES[0]]['n']+=1
        with self.assertRaisesRegex(ValueError,'p33_cohort_denominator_drift'):
            self.run_validation(a)

    def test_p22_tamper_rejected(self):
        a=json.loads(self.p22)
        a['by_league_1x2'][LEAGUES[0]]['n']=0
        raw=json.dumps(a).encode()
        a33=copy.deepcopy(self.p33)
        a33['sources']['p22_github_blob_sha']=git_blob_sha1(raw)
        with self.assertRaisesRegex(ValueError,'p33_3657_case_census_not_reconciled'):
            self.run_validation(a33,raw22=raw)


if __name__=='__main__':unittest.main()
