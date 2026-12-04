import copy
import unittest
from datetime import date,timedelta
from scripts.calibrate_m100 import calibrate, transform


def cases():
    return [{"match_id": str(i), "competition": "league", "date": (date(2025,1,1)+timedelta(days=i)).isoformat(),
             "actual": "HDA"[i%3], "model": {"H": .8, "D": .1, "A": .1}} for i in range(90)]


def run(rows):
    return calibrate(rows,calibration_start="2025-01-01",evaluation_start="2025-02-15",evaluation_end="2025-04-01")


class CalibrationTests(unittest.TestCase):
    def test_evaluation_labels_cannot_change_fit(self):
        rows=cases(); first=run(rows)
        for r in rows:
            if r["date"] >= "2025-02-15": r["actual"]="H"
        second=run(rows)
        self.assertEqual(first["temperature"],second["temperature"])
        self.assertEqual(first["fit_input_sha256"],second["fit_input_sha256"])
        self.assertEqual(first["temperature_trials"],second["temperature_trials"])
        self.assertNotEqual(first["calibrated_evaluation"],second["calibrated_evaluation"])

    def test_reproducible_and_nonmutating(self):
        rows=cases(); original=copy.deepcopy(rows)
        self.assertEqual(run(rows),run(list(reversed(rows))))
        self.assertEqual(rows,original)
        self.assertFalse(run(rows)["untouched_holdout_verified"])
        self.assertAlmostEqual(sum(transform({"H":1,"D":0,"A":0},.75).values()),1)

    def test_duplicate_mixed_league_bad_probability_and_small_sample_rejected(self):
        for mode in ("duplicate","league","probability","small"):
            rows=cases()
            if mode=="duplicate":rows.append(rows[0])
            elif mode=="league":rows[0]["competition"]="other"
            elif mode=="probability":rows[0]["model"]["H"]=float("nan")
            else:rows=rows[:50]
            with self.subTest(mode=mode),self.assertRaises(ValueError):run(rows)

    def test_six_decimal_rounding_is_normalized_but_wrong_mass_rejected(self):
        rows=cases()
        rows[0]["model"]={"H":.417459,"D":.270922,"A":.311620}
        self.assertTrue(run(rows)["accepted_probabilities_renormalized"])
        rows[0]["model"]["H"]+=.001
        with self.assertRaises(ValueError):run(rows)
