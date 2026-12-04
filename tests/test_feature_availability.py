from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/audit_feature_availability.py"
SPEC = importlib.util.spec_from_file_location("audit_feature_availability", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class FeatureAvailabilityTests(unittest.TestCase):
    def test_market_features_are_counted_from_odds_archive_not_results_archive(self):
        result_row = {
            "match_id": "r1", "date": "2025-08-15", "season": "2025-26",
            "league": "spain_la_liga", "home_team": "Villarreal",
            "away_team": "Oviedo", "home_goals": 2, "away_goals": 0, "result": "H",
        }
        odds_rows = [
            {
                "odds_id": "o1", "odds_1x2": {"home": 1.8, "draw": 3.5, "away": 4.5},
                "odds_over_under_2_5": {"over_2_5": 1.9, "under_2_5": 1.9},
                "odds_asian_handicap": {"line_home": -0.5, "home": 1.95, "away": 1.9, "source": "AvgAH"},
            },
            {
                "odds_id": "o2", "odds_1x2": {"home": 2.1, "draw": 3.2, "away": 3.6},
                "odds_over_under_2_5": None,
            },
        ]
        xg_row = {
            "source": "Understat", "source_match_id": "xg-1",
            "source_url": "https://understat.com/match/1",
            "home_xg": 1.25, "away_xg": 0.42,
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            results_path = root / "results.jsonl"
            odds_path = root / "odds.jsonl"
            xg_path = root / "xg.jsonl"
            xg_join_path = root / "xg_join_audit.json"
            output_path = root / "audit.json"
            results_path.write_text(json.dumps(result_row) + "\n", encoding="utf-8")
            odds_path.write_text("".join(json.dumps(row) + "\n" for row in odds_rows), encoding="utf-8")
            xg_path.write_text(json.dumps(xg_row) + "\n", encoding="utf-8")
            xg_join_path.write_text(json.dumps({
                "exact_fixture_key_matches": 1, "matched_result_coverage": 1.0,
                "coverage_by_league": {"spain_la_liga": {"coverage": 1.0}},
            }), encoding="utf-8")
            with patch.object(MODULE, "DATA", results_path), patch.object(MODULE, "ODDS_DATA", odds_path), patch.object(MODULE, "XG_DATA", xg_path), patch.object(MODULE, "XG_JOIN_AUDIT", xg_join_path), patch.object(MODULE, "OUT", output_path):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(MODULE.main(), 0)
            report = json.loads(output_path.read_text(encoding="utf-8"))

        groups = report["archived_feature_groups"]
        self.assertEqual(groups["1x2_odds"]["source_dataset"], "odds.jsonl")
        self.assertEqual(groups["1x2_odds"]["records_checked"], 2)
        self.assertEqual(groups["1x2_odds"]["complete_rows"], 2)
        self.assertEqual(groups["1x2_odds"]["status"], "AVAILABLE")
        self.assertEqual(groups["over_under_odds"]["complete_rows"], 1)
        self.assertEqual(groups["over_under_odds"]["status"], "AVAILABLE")
        self.assertEqual(groups["asian_handicap_odds"]["complete_rows"], 1)
        self.assertEqual(groups["asian_handicap_odds"]["status"], "AVAILABLE")
        self.assertEqual(groups["xg"]["status"], "AVAILABLE")
        self.assertEqual(groups["xg"]["complete_rows"], 1)
        self.assertEqual(groups["xg"]["coverage"], 1.0)
        self.assertEqual(groups["xg"]["coverage_denominator"], "xg_archive_rows")
        self.assertFalse(groups["xg"]["matched_result_coverage_is_prematch"])
        self.assertEqual(groups["xg"]["exact_fixture_key_matches"], 1)
        self.assertEqual(groups["xg"]["matched_result_coverage"], 1.0)
        prematch = report["pre_match_feature_groups"]
        self.assertEqual(prematch["xg"]["status"], "POST_MATCH_MEASUREMENT_ONLY")
        self.assertEqual(prematch["xg"]["complete_rows"], 0)
        self.assertEqual(prematch["xg"]["archived_complete_rows"], 1)
        self.assertEqual(prematch["1x2_odds"]["status"], "NOT_VERIFIED_FOR_PREMATCH")
        self.assertEqual(prematch["1x2_odds"]["complete_rows"], 0)
        self.assertEqual(prematch["1x2_odds"]["archived_complete_rows"], 2)
        self.assertEqual(prematch["lineups"]["status"], "NOT_AVAILABLE")
        self.assertFalse(report["historical_pre_kickoff_availability_verified"])
        self.assertEqual(report["feature_availability_schema_version"], 2)


    def test_extra_xg_season_rows_do_not_produce_over_one_hundred_percent_coverage(self):
        row = {"match_id": "m1", "date": "2025-08-15", "season": "2025-26",
               "league": "england_premier_league", "home_team": "Home",
               "away_team": "Away", "home_goals": 1, "away_goals": 0, "result": "H"}
        xg_rows = [
            {"source": "Understat", "source_match_id": str(i),
             "source_url": f"https://understat.com/match/{i}",
             "home_xg": 1.0, "away_xg": 0.8} for i in range(3)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            results, odds, xg, join, output = [root / name for name in
                ("results.jsonl", "odds.jsonl", "xg.jsonl", "join.json", "report.json")]
            results.write_text(json.dumps(row) + "\n")
            xg.write_text("".join(json.dumps(r) + "\n" for r in xg_rows))
            join.write_text(json.dumps({"exact_fixture_key_matches": 1,
                                        "matched_result_coverage": 1.0}))
            with patch.object(MODULE, "DATA", results), patch.object(MODULE, "ODDS_DATA", odds), \
                 patch.object(MODULE, "XG_DATA", xg), patch.object(MODULE, "XG_JOIN_AUDIT", join), \
                 patch.object(MODULE, "OUT", output), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(MODULE.main(), 0)
            report = json.loads(output.read_text())
            audit = report["archived_feature_groups"]["xg"]
            self.assertEqual(audit["coverage"], 1.0)
            self.assertEqual(audit["archive_row_completeness"], 1.0)
            self.assertEqual(audit["archive_to_result_row_ratio_not_coverage"], 3.0)
            self.assertEqual(audit["matched_result_coverage"], 1.0)
            self.assertFalse(report["historical_pre_kickoff_availability_verified"])

class PrematchCoverageSemanticsTests(unittest.TestCase):
    def archive(self, count=1):
        return {"fields": ["one", "two"], "source_dataset": "synthetic.jsonl",
                "records_checked": 10, "complete_rows": count, "coverage": count / 10}

    def test_complete_archived_odds_do_not_claim_prematch_availability(self):
        result = MODULE.prematch_feature_summary({"1x2_odds": self.archive(10)})["1x2_odds"]
        self.assertEqual(result["status"], "NOT_VERIFIED_FOR_PREMATCH")
        self.assertEqual(result["complete_rows"], 0)
        self.assertEqual(result["archived_coverage"], 1.0)

    def test_observed_target_xg_is_explicitly_postmatch(self):
        result = MODULE.prematch_feature_summary({"xg": self.archive()})["xg"]
        self.assertEqual(result["status"], "POST_MATCH_MEASUREMENT_ONLY")

    def test_missing_features_stay_unavailable(self):
        for group in ("xg", "lineups", "injuries", "1x2_odds"):
            result = MODULE.prematch_feature_summary({group: self.archive(0)})[group]
            self.assertEqual(result["status"], "NOT_AVAILABLE")

    def test_summary_does_not_mutate_archive_metadata(self):
        archived = self.archive()
        result = MODULE.prematch_feature_summary({"lineups": archived})["lineups"]
        result["fields"].append("extra")
        self.assertEqual(archived["complete_rows"], 1)
        self.assertEqual(archived["fields"], ["one", "two"])


if __name__ == "__main__":
    unittest.main()

