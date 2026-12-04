import unittest
from scripts.audit_odds_movement import audit, parse_timestamp


def row(stamp=None, home=2.0, match_date="2026-08-01"):
    value = {
        "season": "2026-27", "league": "test", "date": match_date,
        "home_team": "Home FC", "away_team": "Away FC",
        "source": "synthetic-provider",
        "odds_1x2": {"home": home, "draw": 3.2, "away": 4.0, "source": "synthetic-bookmaker"},
    }
    if stamp is not None:
        value["snapshot_timestamp"] = stamp
    return value


class OddsMovementAuditTests(unittest.TestCase):
    def test_naive_timestamp_is_not_accepted(self):
        self.assertIsNone(parse_timestamp("2026-08-01T10:00:00"))

    def test_no_timestamps_does_not_invent_movement(self):
        report = audit([row(), row(home=1.9)])
        self.assertEqual(report["status"], "NO_VERIFIABLE_MOVEMENT_SERIES")
        self.assertEqual(report["timestamped_rows"], 0)
        self.assertEqual(report["fixtures_with_two_or_more_valid_snapshots"], 0)
        self.assertFalse(report["production_ready"])

    def test_timezone_aware_snapshots_compute_observed_change(self):
        report = audit([
            row("2026-08-01T10:00:00Z", home=2.1),
            row("2026-08-01T12:00:00+00:00", home=1.9),
        ])
        self.assertEqual(report["status"], "TIMESTAMPED_MOVEMENT_AUDIT_AVAILABLE")
        self.assertEqual(report["fixtures_with_two_or_more_valid_snapshots"], 1)
        self.assertEqual(report["movement_samples"][0]["decimal_change"]["home"], -0.2)

    def test_invalid_prices_are_not_used_as_snapshots(self):
        report = audit([
            row("2026-08-01T10:00:00Z", home=2.1),
            row("2026-08-01T12:00:00Z", home=1.0),
        ])
        self.assertEqual(report["timestamped_rows_with_invalid_1x2"], 1)
        self.assertEqual(report["fixtures_with_two_or_more_valid_snapshots"], 0)


class SnapshotIntegrityTests(unittest.TestCase):
    def test_duplicate_timestamp_is_not_movement_evidence(self):
        report = audit([row("2026-08-01T10:00:00Z"), row("2026-08-01T10:00:00Z")])
        self.assertEqual(report["status"], "NO_VERIFIABLE_MOVEMENT_SERIES")
        self.assertEqual(report["duplicate_snapshots_ignored"], 1)

    def test_timezone_equivalent_duplicates_are_collapsed(self):
        report = audit([row("2026-08-01T10:00:00Z"), row("2026-08-01T18:00:00+08:00")])
        self.assertEqual(report["fixtures_with_two_or_more_valid_snapshots"], 0)
        self.assertEqual(report["duplicate_snapshots_ignored"], 1)

    def test_conflicting_snapshot_excludes_entire_fixture(self):
        values = [row("2026-08-01T10:00:00Z", home=2.1),
                  row("2026-08-01T10:00:00Z", home=1.9),
                  row("2026-08-01T12:00:00Z", home=1.8)]
        for rows in (values, list(reversed(values))):
            report = audit(rows)
            self.assertEqual(report["fixtures_with_conflicting_snapshots"], 1)
            self.assertEqual(report["fixtures_with_two_or_more_valid_snapshots"], 0)

    def test_duplicate_does_not_inflate_valid_series(self):
        report = audit([row("2026-08-01T12:00:00Z", home=1.9),
                        row("2026-08-01T10:00:00Z", home=2.1),
                        row("2026-08-01T10:00:00Z", home=2.1)])
        self.assertEqual(report["movement_samples"][0]["snapshot_count"], 2)
        self.assertEqual(report["movement_samples"][0]["decimal_change"]["home"], -0.2)

    def test_conflict_in_one_fixture_does_not_block_another(self):
        report = audit([row("2026-08-01T10:00:00Z", home=2.1),
                        row("2026-08-01T10:00:00Z", home=1.9),
                        row("2026-08-02T10:00:00Z", match_date="2026-08-02"),
                        row("2026-08-02T12:00:00Z", match_date="2026-08-02")])
        self.assertEqual(report["fixtures_with_conflicting_snapshots"], 1)
        self.assertEqual(report["fixtures_with_two_or_more_valid_snapshots"], 1)

    def test_oversized_price_is_rejected_without_crashing(self):
        report = audit([row("2026-08-01T10:00:00Z", home=10 ** 1000)])
        self.assertEqual(report["timestamped_rows_with_invalid_1x2"], 1)


class SourceIsolationTests(unittest.TestCase):
    def sourced(self, stamp, home=2.0, provider="synthetic-provider", price_source="B365"):
        value = row(stamp, home=home)
        value["source"] = provider
        value["odds_1x2"]["source"] = price_source
        return value

    def test_different_price_sources_cannot_form_a_series(self):
        report = audit([self.sourced("2026-08-01T10:00:00Z", price_source="Avg"),
                        self.sourced("2026-08-01T12:00:00Z", price_source="B365")])
        self.assertEqual(report["fixtures_with_two_or_more_valid_snapshots"], 0)

    def test_different_providers_cannot_form_a_series(self):
        report = audit([self.sourced("2026-08-01T10:00:00Z", provider="one"),
                        self.sourced("2026-08-01T12:00:00Z", provider="two")])
        self.assertEqual(report["fixtures_with_two_or_more_valid_snapshots"], 0)

    def test_two_sources_remain_two_series_for_one_fixture(self):
        values = [self.sourced(stamp, price_source=source) for source in ("Avg", "B365")
                  for stamp in ("2026-08-01T10:00:00Z", "2026-08-01T12:00:00Z")]
        report = audit(values)
        self.assertEqual(report["fixtures_with_two_or_more_valid_snapshots"], 1)
        self.assertEqual(report["source_series_with_two_or_more_valid_snapshots"], 2)
        self.assertEqual({x["quote_source"]["price_source"] for x in report["movement_samples"]}, {"avg", "b365"})

    def test_source_normalization(self):
        report = audit([self.sourced("2026-08-01T10:00:00Z", provider=" Provider ", price_source=" B365 "),
                        self.sourced("2026-08-01T12:00:00Z", provider="provider", price_source="b365")])
        self.assertEqual(report["fixtures_with_two_or_more_valid_snapshots"], 1)

    def test_missing_or_invalid_sources_are_excluded(self):
        for key in ("provider", "price_source"):
            for value in (None, "", "  ", True, 42, []):
                changes = {key: value}
                report = audit([self.sourced("2026-08-01T10:00:00Z", **changes)])
                self.assertEqual(report["timestamped_rows_missing_quote_source"], 1)
                self.assertEqual(report["movement_samples"], [])

    def test_conflict_in_one_source_does_not_exclude_another(self):
        report = audit([self.sourced("2026-08-01T10:00:00Z", home=2.1, price_source="Avg"),
                        self.sourced("2026-08-01T10:00:00Z", home=1.9, price_source="Avg"),
                        self.sourced("2026-08-01T10:00:00Z", price_source="B365"),
                        self.sourced("2026-08-01T12:00:00Z", price_source="B365")])
        self.assertEqual(report["source_series_with_conflicting_snapshots"], 1)
        self.assertEqual(report["fixtures_with_two_or_more_valid_snapshots"], 1)
        self.assertEqual(report["movement_samples"][0]["quote_source"]["price_source"], "b365")


class TimestampConsistencyTests(unittest.TestCase):
    def test_conflicting_aliases_cannot_form_series(self):
        bad = row("2026-08-01T10:00:00Z")
        bad["captured_at"] = "2026-08-01T11:00:00Z"
        report = audit([bad, row("2026-08-01T12:00:00Z")])
        self.assertEqual(report["rows_with_conflicting_timestamp_fields"], 1)
        self.assertEqual(report["movement_samples"], [])

    def test_malformed_alias_is_not_silently_skipped(self):
        for bad_value in ("not-a-time", "2026-08-01T10:00:00", True, 123, []):
            bad = row(bad_value)
            bad["captured_at"] = "2026-08-01T10:00:00Z"
            report = audit([bad, row("2026-08-01T12:00:00Z")])
            self.assertEqual(report["rows_with_invalid_timestamp_fields"], 1)
            self.assertEqual(report["movement_samples"], [])

    def test_valid_primary_does_not_hide_invalid_secondary(self):
        bad = row("2026-08-01T10:00:00Z")
        bad["timestamp"] = "broken"
        report = audit([bad])
        self.assertEqual(report["rows_with_invalid_timestamp_fields"], 1)
        self.assertEqual(report["timestamped_rows"], 0)

    def test_equivalent_aliases_accepted(self):
        first = row("2026-08-01T10:00:00Z")
        first["captured_at"] = "2026-08-01T18:00:00+08:00"
        report = audit([first, row("2026-08-01T12:00:00Z")])
        self.assertEqual(report["fixtures_with_two_or_more_valid_snapshots"], 1)
        self.assertEqual(report["rows_with_conflicting_timestamp_fields"], 0)

    def test_missing_and_empty_timestamps_counted_separately(self):
        report = audit([row(), row(""), row("  ")])
        self.assertEqual(report["rows_missing_snapshot_timestamp"], 3)
        self.assertEqual(report["rows_with_invalid_timestamp_fields"], 0)

    def test_empty_optional_alias_does_not_block_valid_timestamp(self):
        first = row("2026-08-01T10:00:00Z")
        first.update(captured_at="", timestamp=None)
        report = audit([first, row("2026-08-01T12:00:00Z")])
        self.assertEqual(report["fixtures_with_two_or_more_valid_snapshots"], 1)


if __name__ == "__main__":
    unittest.main()

