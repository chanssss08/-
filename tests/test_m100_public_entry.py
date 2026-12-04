import unittest
from unittest.mock import patch
import engine
from model import VERSION


class PublicEntryTests(unittest.TestCase):
    def test_research_dispatch_preserves_envelope(self):
        envelope = {"target": {}, "history": []}
        with patch("engine.analyze_m100", return_value={"research": True}) as entry:
            self.assertEqual(engine.MODEL.predict(envelope), {"research": True})
            entry.assert_called_once_with(envelope)

    def test_legacy_dispatch_and_mixed_schema(self):
        with patch("engine.analyze", return_value={"legacy": True}) as entry:
            self.assertEqual(engine.MODEL.predict({"match": {}}), {"legacy": True})
            entry.assert_called_once()
        result = engine.MODEL.predict({"match": {}, "target": {}, "history": []})
        self.assertEqual(result["status"], "BLOCKED_AMBIGUOUS_SCHEMA")
        self.assertEqual(result["direction"], "NO_CALL")
        self.assertFalse(result["production_ready"])

    def test_release_identity_and_research_market_weight(self):
        from m100_engine import VERSION as research_version
        self.assertEqual(VERSION, "M100.0.0")
        self.assertEqual(research_version, engine.health()["version"])
        self.assertFalse(engine.health()["production_ready"])
        self.assertEqual(engine.audits()["historical_research_market_weight"], 0)
