"""Source-bound research-only descriptive proper scores on an observed subset."""
import copy
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import extract_espn_outcome
from scripts.m100_forward_observed_subset_diagnostic import generate, _summary, main
from test_m100_cold_revalidate_outcomes import synthetic_case, ROOT
from test_m100_forward_postmatch_review import FutureClock


class ObservedSubsetResearchDiagnosticTests(unittest.TestCase):
    def test_archived_15_of_34_subset_is_descriptive_current_cohort_blocked(self):
        root=ROOT/"data/matches"
        docs=[json.loads((root/f).read_bytes()) for f in (
            "m100_forward_freeze_registry.json",
            "m100_forward_first_confirmed_scores.json",
            "m100_durable_espn_source_index.json",
            "m100_durable_frozen_forecasts_index.json")]
        with self.assertRaisesRegex(ValueError, "complete_original_score_and_forecast_archives_required"):
            generate(*docs, raw_root=root/"m100_espn_original_postmatch",
                     frozen_root=root/"m100_durable_frozen_forecasts")
        archived_runs = {row["run_id"] for row in docs[3]["runs"]}
        docs[0] = {**docs[0], "runs": [row for row in docs[0]["runs"] if row["run_id"] in archived_runs]}
        result=generate(*docs,raw_root=root/"m100_espn_original_postmatch",
                        frozen_root=root/"m100_durable_frozen_forecasts")
        self.assertEqual(result["full_cohort_distinct_fixtures"],34)
        self.assertEqual(result["original_native_result_cases_reverified"],15)
        self.assertEqual(result["missing_or_unfinished_earliest_fixtures"],19)
        self.assertFalse(result["whole_cohort_completed"])
        sub=result["observed_subset_exploratory_only"]
        self.assertEqual(sub["top_choice_correct"],7)
        self.assertAlmostEqual(sub["top_choice_rate"],7/15)
        self.assertAlmostEqual(sub["log_loss"],1.0535941463945018,places=12)
        self.assertAlmostEqual(sub["brier_sum"],0.635170641783,places=12)
        self.assertEqual(sum(v["observed"] for v in result["by_league_exploratory_only"].values()),15)
        self.assertIsNone(result["official_M100_accuracy"])
        self.assertIsNone(result["official_M100_calibration"])
        self.assertFalse(result["confidence_intervals_authorized"])
        self.assertFalse(result["model_weight_optimization_authorized"])
        self.assertFalse(result["production_ready"])
        # A committed research-only diagnostic cannot silently drift from
        # the original ESPN and earliest-frozen prediction bytes.
        stored=json.loads((root/"m100_forward_observed_subset_research.json").read_bytes())
        self.assertEqual(stored["status"],result["status"])
        self.assertEqual(stored["full_cohort_distinct_fixtures"],34)
        self.assertEqual(stored["original_native_result_cases_reverified"],15)
        self.assertIsNone(stored["official_M100_accuracy"])
        self.assertFalse(stored["production_ready"])
        for key in ("top_choice_rate","log_loss","brier_sum",
                    "model_minus_uniform_log_loss","model_minus_uniform_brier_sum"):
            self.assertAlmostEqual(
                stored["observed_subset_exploratory_only"][key],
                result["observed_subset_exploratory_only"][key],places=12)
        self.assertEqual(
            {k:v["top_choice_correct"] for k,v in stored["by_league_exploratory_only"].items()},
            {k:v["top_choice_correct"] for k,v in result["by_league_exploratory_only"].items()})

    def test_synthetic_fully_observed_fixture_still_not_official_accuracy(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry,ledger,sources,frozen,source_root,forecast_root=synthetic_case(tmp)
            with patch.object(extract_espn_outcome,"datetime",FutureClock):
                result=generate(registry,ledger,sources,frozen,
                                raw_root=source_root,frozen_root=forecast_root)
            self.assertEqual(result["full_cohort_distinct_fixtures"],1)
            self.assertEqual(result["observed_subset_exploratory_only"]["observed"],1)
            self.assertTrue(result["whole_cohort_completed"])
            self.assertIsNone(result["official_M100_accuracy"])
            self.assertFalse(result["production_ready"])

    def test_altered_first_score_even_with_forged_digest_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry,ledger,sources,frozen,source_root,forecast_root=synthetic_case(tmp)
            modified=copy.deepcopy(ledger)
            modified["cases"][0]["first_recomputed_top_choice_correct"]=not modified["cases"][0]["first_recomputed_top_choice_correct"]
            with patch.object(extract_espn_outcome,"datetime",FutureClock):
                with self.assertRaises(ValueError):
                    generate(registry,modified,sources,frozen,
                             raw_root=source_root,frozen_root=forecast_root)

    def test_missing_original_score_archive_is_never_backfilled(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry,ledger,sources,frozen,source_root,forecast_root=synthetic_case(tmp)
            changed=copy.deepcopy(sources)
            changed["cases"]=[]
            with patch.object(extract_espn_outcome,"datetime",FutureClock):
                with self.assertRaises(ValueError):
                    generate(registry,ledger,changed,frozen,
                             raw_root=source_root,frozen_root=forecast_root)

    def test_uniform_reference_is_bounded_and_exactly_named(self):
        empty=_summary([])
        self.assertIsNone(empty["top_choice_rate"])
        self.assertIsNone(empty["uniform_three_class_brier_sum"])
        row={"top_correct":1,"log_loss":math.log(2),"brier_sum":0.375}
        score=_summary([row])
        self.assertEqual(score["top_choice_rate"],1)
        self.assertAlmostEqual(score["uniform_three_class_log_loss"],math.log(3))
        self.assertAlmostEqual(score["uniform_three_class_brier_sum"],2/3)
        self.assertAlmostEqual(score["model_minus_uniform_log_loss"],math.log(2/3))
        self.assertAlmostEqual(score["model_minus_uniform_brier_sum"],.375-2/3)

    def test_cli_cannot_overwrite_existing_diagnostic_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            output=root/"already.json"
            output.write_text("historical")
            self.assertEqual(main([
                "--registry",str(root/"registry.json"),
                "--ledger",str(root/"ledger.json"),
                "--source-index",str(root/"source.json"),
                "--frozen-index",str(root/"frozen.json"),
                "--source-root",str(root),
                "--frozen-root",str(root),
                "--output",str(output)]),2)
            self.assertEqual(output.read_text(),"historical")

    def test_research_and_release_workflow_contains_observed_subset_gate(self):
        release=(ROOT/".github/workflows/m99_release_gate.yml").read_text()
        postmatch=(ROOT/".github/workflows/m100-forward-postmatch.yml").read_text()
        self.assertIn("scripts/m100_forward_observed_subset_diagnostic.py",release)
        self.assertIn("m100_forward_observed_subset_ci.json",release)
        self.assertIn("scripts/m100_forward_observed_subset_diagnostic.py",postmatch)
        self.assertIn("steps.partial_diagnostic.outcome == 'success'",postmatch)


if __name__=="__main__":
    unittest.main()
