import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.capture_source_snapshot import capture


class Response(io.BytesIO):
    status = 200

    def __init__(self, body=b"fixture data", headers=None):
        super().__init__(body)
        self.headers = headers or {}

    def geturl(self):
        return "https://example.org/final"


class CaptureTests(unittest.TestCase):
    def collect(self, root, response=None, **kwargs):
        return capture("https://example.org/feed", root, provider_id="test-feed",
                       opener=lambda *a, **k: response or Response(), **kwargs)

    def test_raw_bytes_hash_and_acquisition_receipt_roundtrip(self):
        body = b"\x00\xffraw\r\n"
        headers = {"Date": "untrusted date", "Content-Length": str(len(body)), "Set-Cookie": "secret"}
        with tempfile.TemporaryDirectory() as root:
            path, receipt = self.collect(root, Response(body, headers))
            self.assertEqual((path / "response.bin").read_bytes(), body)
            self.assertEqual(receipt["body_sha256"], hashlib.sha256(body).hexdigest())
            self.assertEqual(json.loads((path / "receipt.json").read_text()), receipt)
            self.assertIsNone(receipt["publisher_observed_at_utc"])
            self.assertFalse(receipt["upstream_independence_verified"])
            self.assertFalse(receipt["production_ready"])
            self.assertNotIn("Set-Cookie", receipt["response_headers"])

    def test_repeated_capture_keeps_both_receipts(self):
        with tempfile.TemporaryDirectory() as root:
            first, _ = self.collect(root)
            second, _ = self.collect(root)
            self.assertNotEqual(first, second)
            self.assertTrue((first / "receipt.json").is_file())

    def test_failed_or_partial_response_never_publishes(self):
        bad_status = Response()
        bad_status.status = 206
        for response, options in [(bad_status, {}), (Response(b""), {}),
                                  (Response(b"abcd"), {"max_bytes": 3}),
                                  (Response(headers={"Content-Length": "999"}), {})]:
            with self.subTest(options=options), tempfile.TemporaryDirectory() as root:
                with self.assertRaises(ValueError):
                    self.collect(root, response, **options)
                self.assertEqual(list(Path(root).iterdir()), [])

    def test_receipt_write_failure_leaves_existing_capture_untouched(self):
        with tempfile.TemporaryDirectory() as root:
            previous, receipt = self.collect(root)
            with patch.object(Path, "write_text", side_effect=OSError("disk failed")):
                with self.assertRaises(OSError):
                    self.collect(root)
            self.assertEqual(list(Path(root).iterdir()), [previous])
            self.assertEqual(json.loads((previous / "receipt.json").read_text()), receipt)

    def test_no_invalid_url_request_is_sent(self):
        for url in ("http://example.org", "https://name:secret@example.org", "https://example.org/#fragment"):
            with self.subTest(url=url), tempfile.TemporaryDirectory() as root:
                with self.assertRaises(ValueError):
                    capture(url, root, provider_id="test", opener=lambda *a, **k: self.fail("request sent"))


if __name__ == "__main__":
    unittest.main()
