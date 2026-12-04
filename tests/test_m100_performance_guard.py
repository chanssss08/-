"""Fail closed when recent recommendation accuracy is uncertified."""
import copy
import unittest

from m100_performance_guard import audit_forecast_confidence
from m100_engine import analyze
from test_m100_engine import envelope


class PerformanceGuardTests(unittest.TestCase):
    def test_model_top_class_is_not_user_recommendation(self):
        before = envelope()
        frozen = copy.deepcopy(before)
        out = analyze(before)
        guard = out["prediction_confidence_audit"]
        self.assertEqual(guard["status"], "INSUFFICIENT_VALIDATED_LIVE_PERFORMANCE")
        self.assertIn(guard["model_top_choice_only"], ("H", "D", "A"))
        self.assertIsInstance(guard["model_top_choice_probability"], float)
        self.assertGreaterEqual(guard["model_top_vs_runner_up_margin"], 0)
        self.assertEqual(guard["direction"], "NO_CALL")
        self.assertFalse(guard["success_rate_certified"])
        self.assertIsNone(guard["recorded_forecast_accuracy"])
        self.assertFalse(out["production_ready"])
        self.assertEqual(before, frozen)

    def test_extremely_concentrated_probability_does_not_bypass_gate(self):
        f = {"status":"RESEARCH_FORECAST", "probabilities":
             {"H": 0.999, "D": 0.0005, "A": 0.0005},
             "external_provenance_authenticated":False}
        a = audit_forecast_confidence(f)
        self.assertEqual(a["model_top_choice_only"], "H")
        self.assertGreater(a["model_top_choice_probability"], .99)
        self.assertEqual(a["confidence_level"], "UNVALIDATED")
        self.assertFalse(a["score_or_handicap_recommendation_authorized"])

    def test_bad_source_calibration_assertion_cannot_override(self):
        f = {"status":"RESEARCH_FORECAST", "probabilities":
             {"H":0.5,"D":0.3,"A":0.2},
             "external_provenance_authenticated": True}
        out = audit_forecast_confidence(f, verified_live_calibration={"accuracy":1.0})
        self.assertFalse(out["success_rate_certified"])
        self.assertIn("cannot bypass", " ".join(out["warnings"]))
        self.assertEqual(out["direction"], "NO_CALL")

    def test_source_blocker_suppresses_diagnostic_top_class(self):
        obj = envelope()
        obj["screenshot_match_card"] = {"match_code":"006","competition":"League",
                                      "home_team":"Home","away_team":"Away","odds":1.1}
        out = analyze(obj)
        self.assertEqual(out["status"], "BLOCKED_SCREENSHOT_FIXTURE_IDENTITY")
        self.assertEqual(out["prediction_confidence_audit"]["status"], "RESEARCH_FORECAST_UNAVAILABLE")
        self.assertIsNone(out["prediction_confidence_audit"]["model_top_choice_only"])

    def test_missing_history_returns_no_forecast_pseudoconfidence(self):
        out = analyze({"target": {}, "history":[]})
        self.assertEqual(out["prediction_confidence_audit"]["status"], "RESEARCH_FORECAST_UNAVAILABLE")
        self.assertIsNone(out["prediction_confidence_audit"]["model_top_choice_probability"])

    def test_malformed_nan_boolean_and_probability_mass_do_not_pass(self):
        for x in ({"H":True,"D":0.2,"A":0.8},
                  {"H":float("nan"),"D":0.5,"A":0.5},
                  {"H":0.2,"D":0.2,"A":0.2},
                  {"H":0.9,"D":0.9,"A":-0.8},
                  {"H":0.5,"D":0.5}):
            with self.subTest(x=x):
                out = audit_forecast_confidence({"status":"RESEARCH_FORECAST", "probabilities":x})
                self.assertEqual(out["status"], "MALFORMED_RESEARCH_PROBABILITIES")
                self.assertIsNone(out["model_top_choice_only"])
                self.assertEqual(out["direction"], "NO_CALL")

    def test_source_authenticated_flag_not_enough_for_validation(self):
        f = {"status":"RESEARCH_FORECAST","probabilities": {"H":.5,"D":.3,"A":.2},
             "external_provenance_authenticated":True}
        out = audit_forecast_confidence(f)
        self.assertFalse(out["success_rate_certified"])
        self.assertFalse(out["production_ready"])
        self.assertEqual(out["confidence_level"], "UNVALIDATED")


if __name__ == "__main__":
    unittest.main()
