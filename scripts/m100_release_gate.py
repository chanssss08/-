"""Audit raw M100 archive/outcome evidence rather than accept legacy reports."""
from __future__ import annotations
import json
from pathlib import Path

from scripts.m100_prediction_archive import SCOPE, audit, score, digest, encoded
from scripts.m100_reliability_and_goal_tails import evaluate_completed_cohort
from model import VERSION


def local_path(root, relative):
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise ValueError("relative evidence path required")
    target = (root / relative).resolve()
    if not target.is_relative_to(root.resolve()) or target == root.resolve():
        raise ValueError("evidence path escapes root")
    return target


def build(root):
    """Score ONLY a full, unique, raw-byte-bound predeclared M100 cohort.

    A single missing, pending, duplicate, or unverifiable fixture voids the
    cohort's aggregate metrics. Audit counts remain visible for diagnostics.
    Source authenticity and original plan commitment remain unverified.
    """
    root = Path(root)
    blockers, candidate_records, pending = [], [], []
    index_path = root / "m100_evidence_index.json"
    try:
        raw = index_path.read_bytes()
        index = json.loads(raw)
        if (not isinstance(index, dict) or index.get("schema_version") != 1
                or index.get("model_scope") != SCOPE):
            raise ValueError("M100 schema and model scope required")
        entries, planned = index.get("entries"), index.get("planned_match_ids")
        if (not isinstance(planned, list) or not planned
                or any(not isinstance(x, str) or not x.strip() for x in planned)
                or len(set(planned)) != len(planned)):
            raise ValueError("unique nonempty planned_match_ids required")
        if not isinstance(entries, list) or not entries:
            raise ValueError("nonempty evidence entries required")
    except (OSError, ValueError, TypeError) as exc:
        index, raw, planned, entries = {}, b"", [], []
        blockers.append("missing_or_invalid_m100_evidence_index: " + str(exc))

    seen_ids, used_archives, used_outcomes, used_raw = set(), set(), set(), set()
    verified_archives = 0
    for number, entry in enumerate(entries):
        try:
            if not isinstance(entry, dict):
                raise ValueError("evidence entry must be an object")
            # Explicit IDs prevent silently relabelling or replacing one
            # archive with a different fixture in a predeclared cohort.
            identifier = entry.get("match_id")
            if not isinstance(identifier, str) or identifier not in planned:
                raise ValueError("missing_or_unplanned_entry_match_id")
            if identifier in seen_ids:
                raise ValueError("duplicate_match_id")
            seen_ids.add(identifier)
            folder = local_path(root, entry.get("archive"))
            if str(folder) in used_archives:
                raise ValueError("duplicate_archive_path")
            used_archives.add(str(folder))
            verification = audit(folder)
            if verification["issues"]:
                raise ValueError("archive audit: " + "; ".join(verification["issues"]))
            manifest = json.loads((folder / "manifest.json").read_bytes())
            if manifest.get("match_id") != identifier:
                raise ValueError("indexed_match_id_does_not_match_freeze")
            verified_archives += 1
            if entry.get("outcome") is None:
                if entry.get("outcome_raw") is not None:
                    raise ValueError("raw_outcome_without_declared_outcome")
                pending.append(identifier)
                continue
            outcome_path = local_path(root, entry["outcome"])
            raw_path = local_path(root, entry.get("outcome_raw"))
            if str(outcome_path) in used_outcomes or str(raw_path) in used_raw:
                raise ValueError("outcome_or_raw_source_path_reused")
            used_outcomes.add(str(outcome_path))
            used_raw.add(str(raw_path))
            outcome = json.loads(outcome_path.read_bytes())
            source_body = raw_path.read_bytes()
            record = score(folder, outcome, raw_source=source_body,
                           require_raw_evidence=True)
            if record.get("outcome_bytes_bound") is not True:
                raise ValueError("unbound_outcome_source_bytes")
            candidate_records.append(record)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
            blockers.append(f"entry_{number}: {exc}")

    missing = sorted(set(planned) - seen_ids)
    if missing:
        blockers.append("planned_predictions_missing")
    if len(entries) != len(planned):
        blockers.append("entry_count_does_not_equal_predeclared_cohort")
    if pending:
        blockers.append("outcomes_pending")
    if not candidate_records:
        blockers.append("no_valid_scored_m100_predictions")

    all_planned_scored = (not blockers and len(candidate_records) == len(planned)
                          and len(seen_ids) == len(planned))
    if not all_planned_scored and candidate_records:
        blockers.append("partial_or_unverified_cohort_metrics_suppressed")

    calibration = None
    if all_planned_scored:
        try:
            calibration = evaluate_completed_cohort(candidate_records)
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            all_planned_scored = False
            blockers.append("invalid_frozen_reliability_or_goal_tails: " + str(exc))
    if not all_planned_scored and candidate_records and (
            "partial_or_unverified_cohort_metrics_suppressed" not in blockers):
        blockers.append("partial_or_unverified_cohort_metrics_suppressed")

    # The raw-byte binder confirms internal consistency, NOT independent
    # source identity, remote publisher clocks, or untouched OOS provenance.
    blockers.extend([
        "external_freeze_timestamp_verification_not_implemented",
        "source_identity_and_upstream_authentication_unverified",
        "predeclared_untouched_protocol_not_independently_verified",
        "independent_calibration_and_same_fixture_market_validation_missing",
        "injury_effects_or_validated_ablation_missing",
    ])

    metrics = None
    if all_planned_scored:
        n = len(candidate_records)
        metrics = {"matches": n,
                   "log_loss": sum(r["log_loss"] for r in candidate_records) / n,
                   "brier_sum_three_classes":
                       sum(r["brier_sum_three_classes"] for r in candidate_records) / n,
                   "accuracy": sum(r["top_choice_correct"] for r in candidate_records) / n}
    admitted = candidate_records if all_planned_scored else []
    archived_capsules = sum(r.get("source_snapshot_bytes_verified") is True for r in admitted)
    recomputed = sum(r.get("frozen_prediction_recomputed_with_current_code") is True
                     for r in admitted)
    if admitted and recomputed < len(admitted):
        blockers.append("frozen_prediction_original_version_replay_not_verified")
    return {
        "module_line": VERSION,
        "model_scope": SCOPE,
        "status": "PRODUCTION_GATE_CLOSED",
        "production_gate_open": False,
        "research_cohort_admission": (
            "COMPLETE_BYTE_BOUND_UNAUTHENTICATED_RESEARCH"
            if all_planned_scored else "BLOCKED_INCOMPLETE_OR_UNVERIFIED_COHORT"),
        "evidence_index_sha256": digest(raw) if raw else None,
        "planned_matches": len(planned),
        "audited_archives": verified_archives,
        "candidate_scored_matches_suppressed_if_incomplete":
            0 if all_planned_scored else len(candidate_records),
        "scored_matches": len(admitted),
        "pending_match_ids": pending,
        "missing_match_ids": missing,
        "metrics": metrics,
        "reliability_and_goal_tail_diagnostics": calibration if all_planned_scored else None,
        "scored_manifest_hashes": {
            r["match_id"]: r["archive_manifest_sha256"] for r in admitted},
        "score_records_sha256": digest(encoded(admitted)) if admitted else None,
        "outcome_raw_bytes_required": True,
        "outcome_raw_bytes_bound": bool(admitted),
        "frozen_code_capsule_bound_matches": archived_capsules,
        "frozen_code_recomputed_current_version_matches": recomputed,
        "frozen_code_replay_pending_matches": len(admitted) - recomputed,
        "frozen_source_bundle_independently_authenticated": False,
        "blockers": blockers,
        "untouched_holdout_verified": False,
        "legacy_reports_used_as_m100_validation": False,
        "interpretation":
            "Only complete, byte-bound research cohorts can show unverified metrics; "
            "the original cohort plan, capture times and source identity are not "
            "independently authenticated. Exact historical source bytes are retained "
            "by schema-2 freezes but are never executed and cross-version replay "
            "must be independently reproduced. No production validation.",
    }
