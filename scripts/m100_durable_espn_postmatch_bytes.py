"""Persist exact native ESPN postmatch response + receipt bytes beyond Actions retention.

Research only. Reads original earliest-forecast freeze artifact and the first
capturing workflow's exact raw ESPN response/receipt, matches SHA-256 against
the append-only original-score ledger, and re-extracts official *provider-form*
90-minute evidence using the original frozen fixture/team/kickoff identity.

Deterministic gzip + base64 text files are committed to git, keyed by source
SHA-256. No source publication timestamp, independence or production claim.
Missing first-run raw bytes stay MISSING, never substitute later snapshots.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
import zlib

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.extract_espn_outcome import extract, LEAGUES
from scripts.m100_first_confirmed_outcome_ledger import validate as validate_ledger
from scripts.m100_prediction_archive import audit as audit_frozen
from scripts.m100_unique_forward_cohort import _registry_runs

SCHEMA = 1
STATUS = "M100_ORIGINAL_ESPN_POSTMATCH_BYTES_RETAINED_RESEARCH_ONLY"
HEX = re.compile(r"[a-f0-9]{64}\Z")
RUN = re.compile(r"[0-9]{5,20}\Z")
ARCHIVE = re.compile(r"m100-[a-f0-9]{32}\Z")
BODY_MAX = 2_000_000
RECEIPT_MAX = 20_000
MAX_CASES = 5000
MAX_CAPTURE_CANDIDATES = 1000


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def initialized():
    return {
        "schema_version": SCHEMA,
        "status": STATUS,
        "cases": [],
        "production_ready": False,
        "native_source_bytes_saved_in_git": True,
        "publisher_identity_authenticated": False,
        "publisher_clock_attested": False,
        "source_independence_verified": False,
        "official_m100_accuracy_authorized": False,
        "interpretation": (
            "Exact local-captured ESPN scoreboard response and receipt bytes "
            "are content-addressed, gzip-encoded for git and verifiable. "
            "This does NOT authenticate the upstream publisher or its clock, "
            "authorize model scoring, or prove an independent holdout."
        ),
    }


def body_path(root, sha):
    if not isinstance(sha, str) or HEX.fullmatch(sha) is None:
        raise ValueError("invalid_source_content_sha256")
    return Path(root) / "response" / (sha + ".gz.b64")


def receipt_path(root, sha):
    if not isinstance(sha, str) or HEX.fullmatch(sha) is None:
        raise ValueError("invalid_receipt_content_sha256")
    return Path(root) / "receipt" / (sha + ".gz.b64")


def encoded_blob(raw):
    return base64.b64encode(gzip.compress(raw, mtime=0)) + b"\n"


def decode_blob(p, *, limit, expected):
    path = Path(p)
    if not path.is_file() or path.is_symlink():
        raise ValueError("missing_or_symlinked_archived_raw_source_bytes")
    encoded = path.read_bytes()
    if not 1 <= len(encoded) <= 3_000_000 or not encoded.endswith(b"\n"):
        raise ValueError("invalid_archived_source_encoding_size")
    data = base64.b64decode(encoded[:-1], validate=True)
    if base64.b64encode(data) + b"\n" != encoded:
        raise ValueError("noncanonical_archived_source_base64")
    unzip = zlib.decompressobj(wbits=31)
    result = unzip.decompress(data, limit + 1)
    if len(result) > limit or not unzip.eof or unzip.unused_data or unzip.unconsumed_tail:
        raise ValueError("invalid_or_oversized_archived_original_bytes")
    if unzip.flush():
        raise ValueError("extra_archived_raw_payload")
    if not result or digest(result) != expected:
        raise ValueError("content_addressed_original_bytes_sha_mismatch")
    return result


def _first_record_by_id(ledger):
    return {x["match_id"]: x for x in ledger["cases"]}


def _verify_first_original(case, frozen_root, runs):
    rid = case["earliest_frozen_run"]
    root = Path(frozen_root) / rid
    index_path = root / "frozen_research_index.json"
    if index_path.is_symlink() or not index_path.is_file():
        raise ValueError("missing_original_immutable_forecast_index")
    original_index = index_path.read_bytes()
    if digest(original_index) != runs[rid]["sha"]:
        raise ValueError("original_frozen_run_index_sha_disagrees")
    idx = json.loads(original_index)
    if (str(idx.get("github_run_id")) != rid
            or idx.get("production_ready") is not False
            or not isinstance(idx.get("fixtures"), list)):
        raise ValueError("invalid_original_frozen_index_identity")
    matches = [x for x in idx["fixtures"]
               if isinstance(x, dict) and x.get("match_id") == case["match_id"]
               and x.get("status") == "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY"]
    if len(matches) != 1:
        raise ValueError("original_frozen_match_identity_not_unique")
    item = matches[0]
    label = item.get("research_archive")
    if not isinstance(label, str) or ARCHIVE.fullmatch(label) is None:
        raise ValueError("invalid_frozen_archive_identifier")
    archive = root / "freezes" / label
    manifest = archive / "manifest.json"
    if (not manifest.is_file() or manifest.is_symlink()
            or digest(manifest.read_bytes()) != case["original_frozen_manifest_sha256"]
            or item.get("manifest_sha256") != case["original_frozen_manifest_sha256"]):
        raise ValueError("original_frozen_manifest_sha_disagrees")
    frozen_report = audit_frozen(archive)
    if frozen_report.get("issues"):
        raise ValueError("original_frozen_research_archive_fails_verification")
    data = json.loads((archive / "input.json").read_bytes())
    target = data.get("target", {})
    notes = data.get("research_source_notes", {})
    mid = case["match_id"]
    pieces = mid.split(":")
    if (len(pieces) != 3 or pieces[0] != "espn"
            or pieces[1] not in LEAGUES
            or target.get("match_id") != mid
            or notes.get("fixture_id") != mid
            or target.get("competition") != LEAGUES[pieces[1]]
            or target.get("kickoff_utc") != item.get("espn_kickoff_utc")
            or notes.get("production_ready") is not False):
        raise ValueError("frozen_fixture_source_identity_changed")
    extraction_target = {
        "match_id": mid, "competition": target["competition"],
        "kickoff_utc": target["kickoff_utc"],
        "home_team": notes["espn_home_team_name"],
        "away_team": notes["espn_away_team_name"],
        "home_id": notes["espn_home_team_id"],
        "away_id": notes["espn_away_team_id"],
    }
    return extraction_target


def _capture_roots(first_case, current, prior):
    rid = first_case["earliest_frozen_run"]
    original_workflow = first_case["first_postmatch_workflow_run"]
    if not isinstance(original_workflow, str) or RUN.fullmatch(original_workflow) is None:
        raise ValueError("invalid_original_postmatch_workflow_run")
    return [
        Path(prior) / original_workflow / rid / "captures",
        Path(current) / rid / "captures",
    ]


def _find_original_capture(case, roots, target):
    wanted_body = case["first_captured_original_espn_response_sha256"]
    wanted_receipt = case["first_captured_receipt_sha256"]
    for base in roots:
        if not base.is_dir() or base.is_symlink():
            continue
        candidates = sorted(base.iterdir())
        if len(candidates) > MAX_CAPTURE_CANDIDATES:
            raise ValueError("unreasonably_many_native_capture_candidates")
        for folder in candidates:
            if not folder.is_dir() or folder.is_symlink():
                continue
            body, receipt = folder / "response.bin", folder / "receipt.json"
            if (not body.is_file() or not receipt.is_file()
                    or body.is_symlink() or receipt.is_symlink()
                    or body.stat().st_size > BODY_MAX
                    or receipt.stat().st_size > RECEIPT_MAX):
                continue
            body_bytes, receipt_bytes = body.read_bytes(), receipt.read_bytes()
            if digest(body_bytes) != wanted_body or digest(receipt_bytes) != wanted_receipt:
                continue
            # Full provider-native ESPN fixture/score/kickoff/team identity.
            source = extract(folder, target)
            if (source.get("completed") is not True
                    or source.get("home_goals") != case["actual_goals"]["home"]
                    or source.get("away_goals") != case["actual_goals"]["away"]
                    or source.get("source_body_sha256") != wanted_body
                    or source.get("source_authenticated") is not False
                    or source.get("production_ready") is not False):
                raise ValueError("captured_espn_result_disagrees_with_first_score")
            return body_bytes, receipt_bytes
    return None


def _check_index(index, ledger, root):
    if (not isinstance(index, dict) or index.get("schema_version") != SCHEMA
            or index.get("status") != STATUS or
            any(index.get(k) is not v for k, v in (
                ("production_ready", False),
                ("native_source_bytes_saved_in_git", True),
                ("publisher_identity_authenticated", False),
                ("publisher_clock_attested", False),
                ("source_independence_verified", False),
                ("official_m100_accuracy_authorized", False)))
            or not isinstance(index.get("cases"), list)
            or len(index["cases"]) > MAX_CASES):
        raise ValueError("invalid_durable_source_archive_policy")
    ledger_by_id = _first_record_by_id(ledger)
    seen = set()
    for row in index["cases"]:
        if not isinstance(row, dict):
            raise ValueError("invalid_archived_source_case")
        mid = row.get("match_id")
        if mid in seen or mid not in ledger_by_id or row.get("production_ready") is not False:
            raise ValueError("unknown_or_duplicate_durable_source_match")
        seen.add(mid)
        reference = ledger_by_id[mid]
        if (row.get("first_reference_sha256") != reference["record_sha256"]
                or row.get("body_sha256") != reference["first_captured_original_espn_response_sha256"]
                or row.get("receipt_sha256") != reference["first_captured_receipt_sha256"]
                or row.get("original_research_run") != reference["earliest_frozen_run"]
                or row.get("publisher_authentication_verified") is not False):
            raise ValueError("archived_raw_source_not_bound_to_first_research_score")
        raw = decode_blob(body_path(root, row["body_sha256"]),
                          limit=BODY_MAX, expected=row["body_sha256"])
        receipt = decode_blob(receipt_path(root, row["receipt_sha256"]),
                              limit=RECEIPT_MAX, expected=row["receipt_sha256"])
        rec = json.loads(receipt)
        checks = {
            "schema": rec.get("schema_version") == 1,
            "capture_status": rec.get("status") == "RAW_CAPTURE_ONLY",
            "response_sha": rec.get("body_sha256") == digest(raw),
            "body_length": rec.get("body_bytes") == len(raw),
            "provider_id": rec.get("provider_id") == "espn-" + mid.split(":")[1],
            "production": rec.get("production_ready") is False,
        }
        missing = [name for name, valid in checks.items() if not valid]
        if missing:
            raise ValueError("raw_espn_receipt_source_provenance_not_consistent:"+
                             ",".join(missing))
    if [row["match_id"] for row in index["cases"]] != sorted(seen):
        raise ValueError("raw_archive_fixture_list_not_sorted")
    return {
        "status": "EXACT_LOCAL_PROVIDER_RESPONSE_AND_RECEIPT_BYTES_PERSISTED",
        "retained_first_score_raw_cases": len(seen),
        "first_score_references": len(ledger_by_id),
        "first_score_cases_without_durable_original_bytes": len(ledger_by_id) - len(seen),
        "complete_for_all_first_references": len(ledger_by_id) == len(seen),
        "upstream_publisher_time_authenticated": False,
        "first_run_original_model_input_bytes_persisted_here": False,
        "production_ready": False,
    }


def ingest(registry, ledger, previous, *, frozen_root, current_root, prior_root, archive_root):
    validate_ledger(registry, ledger)
    initial = _check_index(previous, ledger, archive_root)
    records = {x["match_id"]: x for x in previous["cases"]}
    _, runs = None, _registry_runs(registry)
    new_files = {}
    new_count = 0
    unavailable = []
    for case in ledger["cases"]:
        mid = case["match_id"]
        if mid in records:
            continue
        target = None
        try:
            target = _verify_first_original(case, frozen_root, runs)
        except (FileNotFoundError, OSError):
            unavailable.append(mid)
            continue
        captures = _find_original_capture(
            case, _capture_roots(case, current_root, prior_root), target)
        if captures is None:
            unavailable.append(mid)
            continue
        body, receipt = captures
        for path, data in (
            (body_path(archive_root, digest(body)), body),
            (receipt_path(archive_root, digest(receipt)), receipt),
        ):
            if path.is_file():
                if decode_blob(path, limit=BODY_MAX if path.parent.name=="response" else RECEIPT_MAX,
                               expected=digest(data)) != data:
                    raise ValueError("preexisting_original_bytes_conflict")
            else:
                new_files[path] = encoded_blob(data)
        records[mid] = {
            "match_id": mid,
            "original_research_run": case["earliest_frozen_run"],
            "first_reference_sha256": case["record_sha256"],
            "body_sha256": digest(body),
            "receipt_sha256": digest(receipt),
            "publisher_authentication_verified": False,
            "production_ready": False,
        }
        new_count += 1
    # Fail the full audit before publishing any new binary evidence.
    after = {**previous, "cases": [records[mid] for mid in sorted(records)]}
    for path, data in sorted(new_files.items(), key=lambda kv: str(kv[0])):
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as fp:
            fp.write(data)
    checked = _check_index(after, ledger, archive_root)
    return after, {
        **checked,
        "new_durable_original_scoreboard_cases": new_count,
        "new_content_addressed_raw_files": len(new_files),
        "original_capture_unavailable_fixture_ids": sorted(unavailable),
        "prior_evidence_was_checked": initial["retained_first_score_raw_cases"],
        "publisher_authenticated": False,
        "accuracy_authorized": False,
        "production_ready": False,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--registry", type=Path, required=True)
    p.add_argument("--ledger", type=Path, required=True)
    p.add_argument("--existing", type=Path, required=True)
    p.add_argument("--archive-root", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--audit-output", type=Path, required=True)
    p.add_argument("--verify-only", action="store_true")
    p.add_argument("--frozen-root", type=Path)
    p.add_argument("--current-root", type=Path)
    p.add_argument("--prior-root", type=Path)
    args = p.parse_args(argv)
    if args.output.exists() and not args.verify_only or args.audit_output.exists():
        print("refusing_to_overwrite_durable_source_evidence_report", file=sys.stderr)
        return 2
    try:
        registry = json.loads(args.registry.read_bytes())
        ledger = json.loads(args.ledger.read_bytes())
        existing = (json.loads(args.existing.read_bytes())
                    if args.existing.is_file() else initialized())
        if args.verify_only:
            validate_ledger(registry, ledger)
            result = _check_index(existing, ledger, args.archive_root)
            if args.output != args.existing:
                raise ValueError("verify_only_must_not_write_new_archive")
        else:
            if not all(x is not None for x in (args.frozen_root, args.current_root, args.prior_root)):
                raise ValueError("missing_provenance_source_directories")
            saved, result = ingest(
                registry, ledger, existing, frozen_root=args.frozen_root,
                current_root=args.current_root, prior_root=args.prior_root,
                archive_root=args.archive_root)
            args.output.write_text(json.dumps(saved, indent=2, ensure_ascii=False,
                                              allow_nan=False)+"\n", encoding="utf-8")
        result["reference_archive_sha256"] = digest(args.ledger.read_bytes())
        args.audit_output.write_text(json.dumps(result, indent=2, ensure_ascii=False,
                                               allow_nan=False)+"\n", encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError, AssertionError) as err:
        print("DURABLE_ESPN_BYTES_ARCHIVE_BLOCKED: "+str(err)[:250], file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
