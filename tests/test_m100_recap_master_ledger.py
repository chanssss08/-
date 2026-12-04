import json,sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.m100_recap_master_ledger import build_ledger,fixture_identity,settle_total
class TestM100RecapMasterLedger(unittest.TestCase):
 def test_alias_duplicate_collapses_and_prediction_survives(self):
  a={"rows":[{"jc_date":"2026-10-25","jc_number":"周日025","home":"阿尔克马尔","away":"特温特","final_90min_score":"0-2","previous_primary_direction":"主不败","previous_score_suggestions":["2-1","1-1"],"previous_total_direction":"大2.5"}]}
  b={"rows":[{"date_batch":"10-25/26","number":"370","fixture":"阿尔克马尔—特温特","actual_score":"0-2","pre_match_primary_direction":"主不败","pre_match_score_suggestions":["2-1","1-1"],"total_direction":"大2.5"}]}
  with tempfile.TemporaryDirectory() as td:
   p1,p2=Path(td)/"a.json",Path(td)/"b.json";p1.write_text(json.dumps(a,ensure_ascii=False),encoding="utf-8");p2.write_text(json.dumps(b,ensure_ascii=False),encoding="utf-8");r=build_ledger([p1,p2])
  self.assertEqual((r["source_rows_total"],r["unique_fixture_count"],r["duplicate_rows_collapsed"]),(2,1,1));self.assertEqual(r["fixtures"][0]["actual_score"],"0-2");self.assertFalse(r["fixtures"][0]["direction_hit_research_only"]);self.assertFalse(r["official_accuracy_authorized"])
 def test_conflicting_scores_fail_closed(self):
  with tempfile.TemporaryDirectory() as td:
   p1,p2=Path(td)/"a.json",Path(td)/"b.json";p1.write_text(json.dumps({"rows":[{"jc_date":"2026-10-25","home":"A","away":"B","final_score":"1-0"}]}),encoding="utf-8");p2.write_text(json.dumps({"rows":[{"date_batch":"10-25","home":"A","away":"B","actual_score":"0-1"}]}),encoding="utf-8");r=build_ledger([p1,p2])
  self.assertEqual(r["conflicting_result_fixtures"],1);self.assertEqual(r["fixtures"][0]["evaluation_status"],"BLOCKED_CONFLICTING_RESULTS");self.assertIsNone(r["fixtures"][0]["actual_score"])
 def test_missing_prediction_is_not_inferred(self):
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/"r.json";p.write_text(json.dumps({"rows":[{"jc_date":"2026-10-25","home":"A","away":"B","final_score":"2-0"}]}),encoding="utf-8");r=build_ledger([p])
  self.assertEqual(r["fixtures_without_recovered_prediction"],1);self.assertIsNone(r["fixtures"][0]["direction_hit_research_only"]);self.assertEqual(r["fixtures"][0]["prediction_status"],"NOT_EVALUABLE_MISSING_RECOVERED_PREDICTION")
 def test_quarter_line_settlement(self):
  self.assertEqual(settle_total(3,("OVER",2.75)),"HALF_WIN");self.assertEqual(settle_total(3,("UNDER",2.75)),"HALF_LOSS");self.assertEqual(settle_total(2,("UNDER",2.25)),"HALF_WIN");self.assertEqual(settle_total(2,("OVER",2.0)),"PUSH")
 def test_worksheet_and_jczq_alias_same_identity(self):
  self.assertEqual(fixture_identity({"jc_date":"2026-10-25","home":"洛杉矶FC","away":"洛杉矶银河"}),fixture_identity({"date_batch":"10-25/26","fixture":"LAFC—洛杉矶银河"}))
if __name__=="__main__":unittest.main()
