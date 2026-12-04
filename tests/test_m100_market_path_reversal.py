"""Original-byte bookmaker quote paths and comparable opening/latest time windows."""
import base64
import copy
import hashlib
import json
import unittest
from test_m100_opening_latest_audit import make_quotes, review


def capture(rows, bodies, book, when, **changes):
    old = next(x for x in rows if x["capture_id"] == book + "-0")
    source = {k: v for k, v in old.items()
              if k not in ("capture_id", "source_body_sha256")}
    source.update(observed_at_utc=when, retrieved_at_utc=when, **changes)
    raw = json.dumps(source, sort_keys=True).encode("utf-8")
    ident = book + "-middle"
    rows.append({**source, "capture_id": ident,
                 "source_body_sha256": hashlib.sha256(raw).hexdigest()})
    bodies[ident] = base64.b64encode(raw).decode("ascii")


def amend(rows, bodies, ident, *, at=None, **changes):
    row = next(r for r in rows if r["capture_id"] == ident)
    source = json.loads(base64.b64decode(bodies[ident]))
    if at is not None:
        source["observed_at_utc"] = at
        source["retrieved_at_utc"] = at
    source.update(changes)
    raw = json.dumps(source, sort_keys=True).encode("utf-8")
    row.update(source)
    row["source_body_sha256"] = hashlib.sha256(raw).hexdigest()
    bodies[ident] = base64.b64encode(raw).decode("ascii")


class M100IntradayPathAuditTests(unittest.TestCase):
    def test_rebound_not_unanimous_downward_price_trend(self):
        rows, bodies = make_quotes()
        original = copy.deepcopy(rows)
        for book in ("a", "b"):
            capture(rows, bodies, book, "2026-10-20T18:00:00Z", home=1.7)
        report = review(rows, bodies)
        self.assertTrue(report["eligible"], report["issues"])
        self.assertEqual(report["direction_consensus"]["status"],
                         "WITHHELD_NONMONOTONIC_OBSERVED_PATH")
        self.assertEqual(rows[:4], original)
        self.assertTrue(report["direction_consensus"]["some_bookmaker_path_nonmonotonic"])
        for book in report["bookmakers"]:
            path = book["observed_path_diagnostics"]
            self.assertEqual(path["observed_snapshots"], 3)
            self.assertEqual(path["contracts"][0]["sides"]["home"]["min"], 1.7)
            self.assertTrue(path["contracts"][0]["sides"]["home"]
                            ["reversed_direction_in_observed_path"])
            self.assertAlmostEqual(book["price_change_latest_minus_earliest"]["home"],
                                   -0.1)
        self.assertFalse(report["source_identity_authenticated"])

    def test_same_endpoints_mask_interior_price_movement(self):
        rows, bodies = make_quotes()
        for book in ("a", "b"):
            amend(rows, bodies, book + "-1", home=2.3)
            capture(rows, bodies, book, "2026-10-20T18:00:00Z", home=1.6)
        out = review(rows, bodies)
        self.assertTrue(out["eligible"])
        self.assertEqual(out["direction_consensus"]["status"],
                         "WITHHELD_NONMONOTONIC_OBSERVED_PATH")
        self.assertTrue(out["direction_consensus"]
                        ["endpoint_masked_intra_period_movement"])
        self.assertEqual(out["bookmakers"][0]
                         ["price_change_latest_minus_earliest"]["home"], 0)

    def test_one_bookmaker_rebound_blocks_unanimity(self):
        rows, bodies = make_quotes()
        capture(rows, bodies, "a", "2026-10-20T18:00:00Z", home=1.7)
        report = review(rows, bodies)
        self.assertTrue(report["eligible"])
        self.assertEqual(report["direction_consensus"]["status"],
                         "WITHHELD_NONMONOTONIC_OBSERVED_PATH")

    def test_main_total_line_round_trip_cannot_be_reported_unchanged(self):
        rows, bodies = make_quotes("totals")
        for book in ("a", "b"):
            amend(rows, bodies, book + "-1", line=2.5)
            capture(rows, bodies, book, "2026-10-20T18:00:00Z", line=3.0)
        out = review(rows, bodies, market="totals")
        self.assertTrue(out["eligible"])
        self.assertEqual(out["direction_consensus"]["status"],
                         "WITHHELD_NONMONOTONIC_OBSERVED_PATH")
        for book in out["bookmakers"]:
            self.assertEqual(book["line_change_latest_minus_earliest"], 0)
            self.assertTrue(book["prices_directly_comparable"])
            self.assertEqual(book["observed_path_diagnostics"]
                             ["observed_main_line_path"], [2.5, 3.0, 2.5])
            self.assertTrue(book["observed_path_diagnostics"]
                            ["observed_main_line_reversal"])

    def test_earliest_clocks_must_also_be_comparable(self):
        rows, bodies = make_quotes()
        amend(rows, bodies, "b-0", at="2026-10-20T18:00:00Z")
        result = review(rows, bodies)
        self.assertTrue(result["eligible"])
        consensus = result["direction_consensus"]
        self.assertEqual(consensus["status"],
                         "WITHHELD_NONCONTEMPORANEOUS_BASELINES")
        self.assertGreater(consensus["earliest_observation_span_seconds"], 3600)
        self.assertEqual(consensus["latest_observation_span_seconds"], 0)
        self.assertFalse(consensus["earliest_observations_contemporaneous"])

    def test_synchronized_monotone_two_point_history_preserved(self):
        rows, bodies = make_quotes()
        out = review(rows, bodies)
        self.assertTrue(out["eligible"])
        self.assertEqual(out["direction_consensus"]["status"], "UNANIMOUS_OBSERVED")
        self.assertEqual(out["direction_consensus"]
                         ["earliest_observation_span_seconds"], 0)
        self.assertFalse(out["direction_consensus"]
                         ["some_bookmaker_path_nonmonotonic"])
        self.assertFalse(out["production_ready"])

    def test_bad_original_byte_intermediate_capture_is_rejected(self):
        rows, bodies = make_quotes()
        capture(rows, bodies, "a", "2026-10-20T18:00:00Z", home=1.7)
        rows[-1]["home"] = 1.8
        out = review(rows, bodies)
        self.assertFalse(out["eligible"])
        self.assertIn("raw_quote_price_mismatch", str(out["issues"]))

    def test_quarter_lines_are_not_mixed_into_same_price_contract(self):
        rows, bodies = make_quotes("asian_handicap")
        for book in ("a", "b"):
            capture(rows, bodies, book, "2026-10-20T18:00:00Z",
                    line=-.25, home_odds=1.6)
        out = review(rows, bodies, market="asian_handicap")
        self.assertTrue(out["eligible"])
        for book in out["bookmakers"]:
            diagnostic = book["observed_path_diagnostics"]
            self.assertFalse(diagnostic["observed_same_contract_price_reversal"])
            self.assertEqual(sorted(k["observations"] for k in
                                    diagnostic["contracts"]), [1, 2])
        self.assertFalse(out["production_ready"])


    def test_signed_home_asian_line_is_not_misread_as_weaker_home(self):
        from test_m100_market_line_price_comparability import build
        stricter = build("asian_handicap", (-.25, -.5))
        easier = build("asian_handicap", (-.75, -.25))
        higher = build("totals", (2.5, 3.0))
        lower = build("totals", (3.0, 2.5))
        self.assertTrue(all(x["line_move_semantics"] ==
                            "HOME_COVER_CONDITION_STRICTER"
                            for x in stricter["bookmakers"]))
        self.assertTrue(all(x["line_move_semantics"] ==
                            "HOME_COVER_CONDITION_EASIER"
                            for x in easier["bookmakers"]))
        self.assertTrue(all(x["line_move_semantics"] ==
                            "TOTAL_GOALS_THRESHOLD_HIGHER"
                            for x in higher["bookmakers"]))
        self.assertTrue(all(x["line_move_semantics"] ==
                            "TOTAL_GOALS_THRESHOLD_LOWER"
                            for x in lower["bookmakers"]))
        self.assertTrue(all(x["line_change_latest_minus_earliest"] < 0
                            for x in stricter["bookmakers"]))


    def test_same_latest_line_but_different_initial_main_lines_withheld(self):
        from test_m100_market_line_price_comparability import build
        result = build("totals", (2.5, 3.0), beta_lines=(2.75, 3.0))
        self.assertTrue(result["eligible"], result["issues"])
        self.assertEqual(result["direction_consensus"]["status"],
                         "WITHHELD_DIFFERENT_EARLIEST_MAIN_LINES")
        self.assertEqual(result["direction_consensus"]["earliest_main_lines"],
                         [2.5, 2.75])
        self.assertTrue(result["direction_consensus"]["latest_main_lines_comparable"])
        self.assertFalse(result["direction_consensus"]["earliest_main_lines_comparable"])


if __name__ == "__main__":
    unittest.main()
