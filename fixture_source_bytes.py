"""Verify original ESPN fixture response and receipt bytes against a forward index.

This is local byte-integrity and parsed-field verification, NOT authentication
of ESPN's publisher identity, its timestamp service, or upstream independence.
Only explicitly supplied captures may be inspected; no synthetic fixtures.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import tempfile
from pathlib import Path

from scripts.extract_espn_snapshot import extract, instant

_SHA = re.compile(r"^[0-9a-f]{64}$")
_CAPTURE = re.compile(r"^captures/espn-[a-z0-9.]+-[0-9a-f]{32}$")
_MAX_BODY = 2_000_000
_MAX_RECEIPT = 50_000


def _decode(value, bound):
    if not isinstance(value, str) or not value or len(value) > ((bound + 2)//3)*4 + 4:
        raise ValueError("raw_capture_base64_size_or_type_invalid")
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, base64.binascii.Error) as exc:
        raise ValueError("malformed_raw_capture_base64") from exc
    if not raw or len(raw) > bound or base64.b64encode(raw).decode("ascii") != value:
        raise ValueError("noncanonical_or_oversize_capture")
    return raw


def _digest(raw):
    return hashlib.sha256(raw).hexdigest()


def verify_fixture_source_bytes(fixture, raw_capture_bundles, *, analysis_at_utc):
    """Check original receipt/body bytes and extracted fixture identity.

    Bundles indexed by original relative raw_capture_dir, each containing
    receipt_base64 and response_base64. A fully reproduced capture must match
    an index observation's exact hashes and timestamp before as-of and kickoff.
    Do not extrapolate proof from a hash-shaped string.
    """
    result = {"status": "REJECT", "eligible": False, "source_byte_binding_verified": False,
              "publisher_authenticated": False, "time_attested_independently": False,
              "production_ready": False, "verified_captures": 0, "issues": []}
    try:
        if not isinstance(fixture, dict) or not isinstance(raw_capture_bundles, dict) or not raw_capture_bundles:
            raise ValueError("source_fixture_and_nonempty_raw_bundles_required")
        cutoff = instant(analysis_at_utc)
        kickoff = instant(fixture["kickoff_utc"])
        if not cutoff < kickoff:
            raise ValueError("not_a_prekickoff_fixture")
        match_id = fixture.get("match_id")
        if not isinstance(match_id, str) or not re.fullmatch(r"espn:[a-z]+\.[0-9]+:[0-9]+", match_id):
            raise ValueError("only_exact_espn_fixture_ids_supported")
        league = match_id.split(":")[1]
        observations = fixture.get("observations")
        if not isinstance(observations, list) or not observations:
            raise ValueError("missing_source_observations")
        reference = {}
        for obs in observations:
            if not isinstance(obs, dict) or not isinstance(obs.get("raw_capture_dir"), str):
                raise ValueError("malformed_source_observation")
            directory = obs["raw_capture_dir"]
            if not _CAPTURE.fullmatch(directory) or directory in reference:
                raise ValueError("invalid_or_duplicate_archive_reference")
            reference[directory] = obs
        if set(raw_capture_bundles) - set(reference):
            raise ValueError("unreferenced_raw_capture_bundles")
        for directory, bundle in raw_capture_bundles.items():
            if not isinstance(bundle, dict) or set(bundle) != {"receipt_base64", "response_base64"}:
                raise ValueError("malformed_raw_capture_bundle")
            obs = reference[directory]
            receipt = _decode(bundle["receipt_base64"], _MAX_RECEIPT)
            response = _decode(bundle["response_base64"], _MAX_BODY)
            if (_digest(receipt) != obs.get("receipt_sha256") or
                    _digest(response) != obs.get("raw_body_sha256")):
                raise ValueError("original_bytes_disagree_with_index_hashes")
            receipt_fields = json.loads(receipt)
            if not isinstance(receipt_fields, dict):
                raise ValueError("invalid_original_receipt_payload")
            when = instant(receipt_fields["retrieved_at_utc"])
            if when != instant(obs["retrieved_at_utc"]) or not when <= cutoff or not when < kickoff:
                raise ValueError("receipt_time_conflict_or_future_data")
            # The existing extractor validates raw receipt HTTP 200, URL origin,
            # kickoff, scheduled state, source-side team IDs and original bytes.
            with tempfile.TemporaryDirectory(prefix="m100-raw-fixture-") as tmp:
                folder = Path(tmp)
                (folder / "receipt.json").write_bytes(receipt)
                (folder / "response.bin").write_bytes(response)
                parsed = extract(folder, league)
            if (parsed.get("source_body_sha256") != _digest(response)
                    or parsed.get("source_receipt_sha256") != _digest(receipt)
                    or instant(parsed.get("retrieved_at_utc")) != when):
                raise ValueError("extracted_fixture_not_bound_to_capture")
            rows = [x for x in parsed.get("records", []) if x.get("match_id") == match_id]
            if len(rows) != 1:
                raise ValueError("missing_or_ambiguous_fixture_in_original_bytes")
            row = rows[0]
            if (row.get("competition") != fixture.get("competition") or
                    instant(row["kickoff_utc"]) != kickoff):
                raise ValueError("extracted_fixture_time_or_competition_mismatch")
            for side in ("home", "away"):
                expected = fixture.get(side + "_team")
                actual = row.get("teams", {}).get(side)
                if (not isinstance(expected, dict) or not isinstance(actual, dict)
                        or expected.get("id") != actual.get("id")
                        or expected.get("name") != actual.get("name")):
                    raise ValueError("raw_fixture_home_away_identity_mismatch")
            result["verified_captures"] += 1
        if result["verified_captures"] < 1:
            raise ValueError("no_source_capture_verified")
        result.update(status="BYTE_BOUND_UNAUTHENTICATED", eligible=True,
                      source_byte_binding_verified=True)
    except (ValueError, TypeError, KeyError, OSError, OverflowError) as exc:
        result["issues"].append(str(exc)[:180])
        result["verified_captures"] = 0
    return result
