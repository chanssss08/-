"""New calculated 1X2 vectors must conserve probability mass at freeze time.

Existing frozen historical predictions are NEVER rewritten, renormalized or
excluded just because six-decimal rounding differs by one micro-unit.
"""
import copy
from decimal import Decimal
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from model import analyze as analyze_m99, _round_1x2_unit_mass
from scripts import m100_prediction_archive as archive
from scripts.m100_unique_forward_cohort import _valid_frozen_probability_mass
from test_m100_engine import envelope


def exact_mass(probs):
    return sum((Decimal(str(probs[k])) for k in ("H", "D", "A")), Decimal(0))


class NewFrozenProbabilityMassTests(unittest.TestCase):
    def test_market_only_structural_only_and_blended_m99_diagnostics_conserve_mass(self):
        samples = (
            {"odds_1x2": {"H": 2.0, "D": 3.4, "A": 4.0}},
            {"xg_home": 1.7, "xg_away": 0.9},
            {"xg_home": 1.7, "xg_away": 0.9,
             "odds_1x2": {"H": 1.9, "D": 3.5, "A": 4.5}},
            {"xg_home": 0.0, "xg_away": 0.0},
            {"xg_home": 7.5, "xg_away": 7.5,
             "odds_1x2": {"H": 3.1, "D": 3.3, "A": 2.21}},
        )
        for item in samples:
            with self.subTest(item=item):
                output = analyze_m99(item)
                self.assertEqual(output["status"], "ANALYZED")
                self.assertEqual(exact_mass(output["probabilities"]), Decimal(1))
                self.assertEqual(set(output["probabilities"]), {"H", "D", "A"})
                self.assertTrue(_valid_frozen_probability_mass(output["probabilities"]))
                self.assertFalse(output["production_ready"])

    def test_direction_and_market_blend_weights_are_not_retrained(self):
        match = {"xg_home": 1.7, "xg_away": 0.9,
                 "odds_1x2": {"H": 1.9, "D": 3.5, "A": 4.5}}
        from model import devig, MAX_MARKET_BLEND
        result = analyze_m99(match)
        structural = result["structural"]["probabilities"]
        market = devig(match["odds_1x2"])
        raw = {key: (1 - MAX_MARKET_BLEND) * structural[key] +
               MAX_MARKET_BLEND * market[key] for key in ("H", "D", "A")}
        normalizer = sum(raw.values())
        original = {key: raw[key]/normalizer for key in raw}
        self.assertEqual(result["probabilities"], _round_1x2_unit_mass(original))
        self.assertEqual(result["data_quality"]["market_blend_cap"], .25)
        self.assertEqual(result["direction_code"], max(original, key=original.get))
        self.assertTrue(all(abs(result["probabilities"][key]-original[key]) <= 0.000001
                            for key in original))

    def test_many_valid_xg_inputs_remain_exactly_normalized(self):
        for home in (0, .1, .8, 1.2, 1.7, 3, 8):
            for away in (0, .2, 1.4, 2.8, 8):
                with self.subTest(home=home, away=away):
                    result = analyze_m99({"xg_home":home,"xg_away":away})
                    self.assertEqual(exact_mass(result["probabilities"]), Decimal(1))

    def test_new_original_freeze_never_accepts_legacy_shortfall(self):
        p = {"H": 0.563496, "D": 0.214276, "A": 0.222227}
        self.assertTrue(_valid_frozen_probability_mass(p))
        candidate = {"production_ready":False,"research_forecast":{
            "status":"RESEARCH_FORECAST","probabilities":p,
            "structural":{"probabilities":copy.deepcopy(p)}}}
        with self.assertRaisesRegex(ValueError, "exact_unit_mass"):
            archive._validate_new_frozen_research_probabilities(candidate)

    def test_new_original_freeze_rejects_malformed_and_changed_probabilities(self):
        base = {"production_ready":False,"research_forecast":{
            "status":"RESEARCH_FORECAST",
            "probabilities":{"H":.5,"D":.3,"A":.2},
            "structural":{"probabilities":{"H":.5,"D":.3,"A":.2}}}}
        archive._validate_new_frozen_research_probabilities(base)
        variations = []
        wrong = copy.deepcopy(base)
        wrong["research_forecast"]["probabilities"]["H"] = .500001
        variations.append(wrong)
        for p in (
            {"H":1.2,"D":-.3,"A":.1},
            {"H":True,"D":.8,"A":.2},
            {"H":float("nan"),"D":.5,"A":.5},
            {"H":.6,"D":.4},
            {"H":.4,"D":.3,"A":.2999},
        ):
            sample=copy.deepcopy(base)
            sample["research_forecast"]["probabilities"]=p
            sample["research_forecast"]["structural"]["probabilities"]=copy.deepcopy(p)
            variations.append(sample)
        for candidate in variations:
            with self.subTest(candidate=candidate), self.assertRaises(ValueError):
                archive._validate_new_frozen_research_probabilities(candidate)

    def test_reject_invalid_original_forecast_before_writing_any_freeze_bytes(self):
        sample = envelope()
        sample.pop("analysis_at_utc")
        original = archive.analyze
        def corrupt(data):
            out = original(data)
            out["research_forecast"]["probabilities"] = dict(out["research_forecast"]["probabilities"])
            out["research_forecast"]["probabilities"]["H"] -= .0001
            return out
        with tempfile.TemporaryDirectory() as root:
            output_root = Path(root)/"proposed"
            with patch.object(archive,"analyze",side_effect=corrupt):
                with patch.object(archive,"now",return_value="2026-10-21T10:00:00Z"):
                    with self.assertRaisesRegex(ValueError, "new_frozen_1x2_disagrees_with_original_structure"):
                        archive.freeze(sample,output_root,model_commit_sha="a"*40)
            self.assertFalse(output_root.exists())


if __name__=="__main__":
    unittest.main()
