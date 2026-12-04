"""Offline Understat HTTP-byte and extracted-match binding for forward captures.

Archived HTTP bytes are linked to every parsed xG value and source match ID.
This cannot independently authenticate publisher identity, true publication
clock, or historical pre-kickoff availability.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import math
import re
from pathlib import Path


def verify_capture_bundle(directory, extracted):
    root = Path(directory)
    receipt = json.loads((root / "receipt.json").read_text(encoding="utf-8"))
    raw = (root / "response.bin").read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if (receipt.get("body_sha256") != digest or
            receipt.get("body_bytes") != len(raw) or
            receipt.get("status") != "RAW_CAPTURE_ONLY" or
            receipt.get("http_status") != 200 or
            not isinstance(extracted, dict) or
            extracted.get("source_body_sha256") != digest or
            extracted.get("historical_availability_verified") is not False or
            extracted.get("production_ready") is not False or
            extracted.get("available_at_utc") != receipt.get("retrieved_at_utc")):
        raise ValueError("raw_receipt_extraction_integrity_failure")
    encoding = receipt.get("response_headers", {}).get("Content-Encoding", "identity").lower()
    if encoding not in ("gzip", "identity"):
        raise ValueError("unsupported_body_encoding")
    if encoding == "gzip" or raw.startswith(bytes((0x1f, 0x8b))):
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            decoded = stream.read(16_000_001)
    else:
        decoded = raw
    if len(decoded) > 16_000_000:
        raise ValueError("decoded_source_too_large")
    source = json.loads(decoded)
    if not isinstance(source, dict) or not isinstance(source.get("dates"), list):
        raise ValueError("missing_historical_source_dates")
    completed = {i for i, item in enumerate(source["dates"])
                 if isinstance(item, dict) and item.get("isResult") is True}
    rows = extracted.get("rows")
    if not isinstance(rows, list) or not rows or len(rows) != len(completed):
        raise ValueError("missing_or_extra_completed_rows")
    linked = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("invalid_extracted_row")
        pointer = row.get("source_pointer")
        if not isinstance(pointer, str) or not re.fullmatch(r"/dates/(0|[1-9][0-9]*)", pointer):
            raise ValueError("invalid_source_pointer")
        index = int(pointer.rsplit("/", 1)[-1])
        if index not in completed or index in linked:
            raise ValueError("duplicate_or_noncompleted_match_pointer")
        linked.add(index)
        item = source["dates"][index]
        mid = item.get("id")
        if (type(mid) is not str or
                row.get("match_id") != "understat:" + mid or
                row.get("date") != str(item.get("datetime", ""))[:10] or
                row.get("home_team") != item.get("h", {}).get("title") or
                row.get("away_team") != item.get("a", {}).get("title") or
                row.get("source_url") != "https://understat.com/match/" + mid or
                row.get("source_body_sha256") != digest or
                row.get("available_at_utc") != receipt["retrieved_at_utc"] or
                row.get("source_calendar_timezone_verified") is not False):
            raise ValueError("extracted_fixture_source_mismatch")
        for field, original in (("home_xg", item.get("xG", {}).get("h")),
                                ("away_xg", item.get("xG", {}).get("a"))):
            try:
                measured = float(original)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError("invalid_original_xg") from exc
            if (not math.isfinite(measured) or
                    type(row.get(field)) is not float or row[field] != measured):
                raise ValueError("extracted_measurement_mismatch")
    if linked != completed:
        raise ValueError("missing_completed_match_pointer")
    return {
        "status": "CURRENT_RAW_CAPTURE_BYTES_BOUND_UNAUTHENTICATED",
        "source_body_sha256": digest,
        "archive_match_count": len(rows),
        "completed_source_match_count": len(completed),
        "source_capture_time": receipt["retrieved_at_utc"],
        "source_authenticated": False,
        "source_publication_time_authenticated": False,
        "historical_prematch_availability_verified": False,
        "artifact_retention_days": 90,
        "production_ready": False,
    }
