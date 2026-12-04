from __future__ import annotations

import importlib.util
import unittest
import math
import tempfile
from unittest.mock import patch
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/build_rolling_xg_features.py"
SPEC = importlib.util.spec_from_file_location("build_rolling_xg_features", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


def row(date, home, away, hxg, axg, mid):
    return {
        "date": date, "league": "test_league", "home_team": home, "away_team": away,
        "home_xg": hxg, "away_xg": axg, "match_id": mid,
        "source": "Understat", "source_match_id": f"xg-{mid}",
        "source_url": f"https://understat.com/match/{mid}",
    }


class RollingXGFeatureTests(unittest.TestCase):
    def test_target_and_same_day_matches_are_excluded(self):
        rows = [
            row("2025-01-01", "A", "B", 2.0, 1.0, "1"),
            row("2025-01-02", "A", "C", 4.0, 0.0, "2"),
            row("2025-01-03", "A", "D", 3.0, 1.0, "3"),
            row("2025-01-04", "A", "E", 100.0, 0.0, "4"),
            row("2025-01-04", "B", "A", 50.0, 50.0, "5"),
        ]
        out = MODULE.build_features(rows, window=5, min_history=3)
        # On Jan 4, A has only three prior dated matches; Jan 4 games do not
        # leak into each other's features and the target's 100 xG is not used.
        self.assertEqual(out[3]["home_xg_for_prev"], 3.0)
        self.assertEqual(out[4]["away_xg_for_prev"], 3.0)
        self.assertEqual(out[3]["history_cutoff_exclusive"], "2025-01-04")
        self.assertEqual(out[3]["feature_policy"], "strictly_earlier_calendar_dates_only")

    def test_insufficient_history_is_null_not_fabricated(self):
        out = MODULE.build_features([row("2025-01-01", "A", "B", 1.0, 0.5, "1"),
                                     row("2025-01-02", "A", "C", 1.2, 0.4, "2")], min_history=2)
        self.assertIsNone(out[0]["home_xg_for_prev"])
        self.assertIsNone(out[1]["home_xg_for_prev"])

    def test_history_is_league_scoped(self):
        rows = [row("2025-01-01", "A", "B", 2.0, 1.0, "1"),
                row("2025-01-02", "A", "C", 4.0, 1.0, "2"),
                row("2025-01-03", "A", "D", 3.0, 1.0, "3")]
        rows.append({**row("2025-01-04", "A", "E", 8.0, 1.0, "4"), "league": "other"})
        out = MODULE.build_features(rows, window=3, min_history=2)
        self.assertIsNone(out[3]["home_xg_for_prev"])

    def test_invalid_xg_and_duplicate_fixture_rejected(self):
        with self.assertRaises(ValueError):
            MODULE.build_features([row("2025-01-01", "A", "B", float("nan"), 1.0, "1")])
        duplicate = row("2025-01-01", "A", "B", 1.0, 1.0, "1")
        with self.assertRaises(ValueError):
            MODULE.build_features([duplicate, {**duplicate, "match_id": "2"}])


class RollingInputContractTests(unittest.TestCase):
    def test_invalid_calendar_dates_and_silent_timestamp_truncation_rejected(self):
        for day in (None, True, 20250101, "2025-02-30", "2025-13-01", "20250101",
                    "2025-1-01", "2025-01-01T10:00:00Z", "2025-01-01garbage"):
            with self.subTest(day=day), self.assertRaises(ValueError):
                MODULE.build_features([row(day, "A", "B", 1.0, .5, "1")])

    def test_invalid_league_and_team_types_rejected(self):
        for field in ("league", "home_team", "away_team"):
            for value in (None, True, 42, [], {}, " "):
                item = row("2025-01-01", "A", "B", 1.0, .5, "1")
                item[field] = value
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    MODULE.build_features([item])

    def test_same_team_cannot_supply_both_histories(self):
        with self.assertRaises(ValueError):
            MODULE.build_features([row("2025-01-01", " A ", "a", 1.0, .5, "1")])

    def test_nonobject_rows_and_invalid_container_are_validation_errors(self):
        for records in (None, {}, "bad", [None], [True], [[]]):
            with self.subTest(records=records), self.assertRaises(ValueError):
                MODULE.build_features(records)

    def test_window_and_minimum_are_strict_integers(self):
        for window, minimum in ((True, 1), (5, False), (5.0, 3), (5, "3"), (0, 1), (2, 3)):
            with self.subTest(window=window, minimum=minimum), self.assertRaises(ValueError):
                MODULE.build_features([], window, minimum)

    def test_oversized_xg_is_a_validation_error_not_overflow(self):
        with self.assertRaises(ValueError):
            MODULE.build_features([row("2025-01-01", "A", "B", 10 ** 1000, .5, "1")])

    def test_large_finite_history_does_not_overflow_mean(self):
        values = [row("2025-01-01", "A", "B", 1e308, 1e308, "1"),
                  row("2025-01-02", "A", "C", 1e308, 1e308, "2"),
                  row("2025-01-03", "A", "D", 1.0, .5, "3")]
        result = MODULE.build_features(values, window=2, min_history=2)
        self.assertTrue(math.isfinite(result[-1]["home_xg_for_prev"]))
        self.assertEqual(result[-1]["home_xg_for_prev"], 1e308)

    def test_league_identity_is_trimmed_and_casefolded(self):
        first = row("2025-01-01", "A", "B", 2.0, 1.0, "1")
        first["league"] = " TEST_LEAGUE "
        result = MODULE.build_features([first, row("2025-01-02", "A", "C", 1.0, .5, "2")], min_history=1)
        self.assertEqual(result[1]["home_xg_for_prev"], 2.0)

    def test_canonical_league_duplicate_fixture_rejected(self):
        first = row("2025-01-01", "A", "B", 2.0, 1.0, "1")
        second = {**first, "league": " TEST_LEAGUE ", "match_id": "2"}
        with self.assertRaises(ValueError):
            MODULE.build_features([first, second])

    def test_input_order_preserved_without_using_future_dates(self):
        values = [row("2025-01-03", "A", "D", 100.0, .5, "3"),
                  row("2025-01-01", "A", "B", 2.0, 1.0, "1"),
                  row("2025-01-02", "A", "C", 4.0, 1.0, "2")]
        result = MODULE.build_features(values, min_history=1)
        self.assertEqual([r["match_id"] for r in result], ["3", "1", "2"])
        self.assertEqual(result[0]["home_xg_for_prev"], 3.0)
        self.assertIsNone(result[1]["home_xg_for_prev"])

    def test_provenance_and_match_identifiers_cannot_be_fabricated(self):
        for changes in ({"source": None}, {"source": "other"}, {"source_match_id": []},
                        {"source_url": "https://"}, {"match_id": True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                MODULE.build_features([{**row("2025-01-01", "A", "B", 1.0, .5, "1"), **changes}])

    def test_duplicate_source_id_across_dates_is_rejected(self):
        first = row("2025-01-01", "A", "B", 1.0, .5, "1")
        second = row("2025-01-02", "C", "D", 1.0, .5, "2")
        second["source_match_id"] = first["source_match_id"]
        with self.assertRaises(ValueError):
            MODULE.build_features([first, second])

    def test_empty_cli_input_preserves_existing_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, output = Path(tmp) / "empty.jsonl", Path(tmp) / "features.jsonl"
            source.write_text("")
            output.write_text("previous features\n")
            with patch("sys.argv", ["builder", "--input", str(source), "--output", str(output)]):
                with self.assertRaises(SystemExit):
                    MODULE.main()
            self.assertEqual(output.read_text(), "previous features\n")


if __name__ == "__main__":
    unittest.main()
