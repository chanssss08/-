"""Windows-native prospective frozen-xG postmatch replay, no paid GitHub CI.

Scans local source-evidence runs, retains new original ESPN full-time bytes
through the existing postmatch script, and reports each frozen run separately.
The same match can occur in many runs: NEVER aggregate an apparent accuracy
across these overlapping cohorts without a separately predeclared owner rule.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path
import subprocess
import sys

# Direct execution (`python scripts/m100_windows_postmatch_runner.py`) starts
# with scripts/ on sys.path, not necessarily the repository parent.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.m100_windows_forward_runner import _exec, _hash, _write_new
from scripts.m100_unique_forward_cohort import _valid_frozen_probability_mass
from scripts.m100_p18_forward_backlog_gate import _owning_freezes

REPO = Path(__file__).resolve().parents[1]


def _stamp(value):
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("timezone-aware clock required")
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _check_scored_case(entry, *, captures_root, frozen_root, frozen_item):
    """Reopen actual local ESPN body/receipt and audit the score arithmetic.

    Original-byte identity is still not a signed third-party timestamp.
    This cross-check stops accidentally treating a plausible-looking summary
    JSON as a completed, source-bound and correctly graded match.
    """
    if not isinstance(entry, dict):
        raise ValueError("invalid_postmatch_case")
    fields = ("raw_espn_body_sha256", "raw_capture_receipt_sha256",
              "frozen_manifest_sha256")
    if any(not isinstance(entry.get(name), str)
           or re.fullmatch(r"[0-9a-f]{64}", entry[name]) is None
           for name in fields):
        raise ValueError("missing_original_body_receipt_or_frozen_manifest_hash")
    # Replay uses the immutable BEFORE-KICKOFF archived probabilities, not
    # values carried inside a newly generated outcome report.
    relative_archive = frozen_item.get("research_archive")
    if (not isinstance(relative_archive, str)
            or re.fullmatch(r"m100-[0-9a-f]{32}", relative_archive) is None):
        raise ValueError("invalid_original_frozen_archive_identity")
    archive_base = (Path(frozen_root) / "freezes").resolve()
    frozen_dir = (archive_base / relative_archive).resolve()
    if not frozen_dir.is_relative_to(archive_base):
        raise ValueError("frozen_archive_path_outside_original_run")
    manifest_file = frozen_dir / "manifest.json"
    prediction_file = frozen_dir / "prediction.json"
    if (not manifest_file.is_file() or not prediction_file.is_file()
            or frozen_item.get("manifest_sha256") != _hash(manifest_file)
            or entry.get("frozen_manifest_sha256") != _hash(manifest_file)):
        raise ValueError("frozen_original_manifest_not_byte_bound")
    original_prediction = json.loads(prediction_file.read_bytes())
    forecast = (original_prediction.get("research_forecast")
                if isinstance(original_prediction, dict) else None)
    original_probabilities = (
        forecast.get("probabilities") if isinstance(forecast, dict) else None)
    rel = entry.get("raw_capture_directory")
    if not isinstance(rel, str) or not rel or len(rel) > 256:
        raise ValueError("missing_original_capture_relative_directory")
    base = Path(captures_root).resolve()
    candidate = (base / rel).resolve()
    if (not candidate.is_relative_to(base) or not candidate.is_dir()
            or candidate == base):
        raise ValueError("original_capture_path_outside_current_review")
    body, receipt_path = candidate / "response.bin", candidate / "receipt.json"
    if (not body.is_file() or not receipt_path.is_file()
            or _hash(body) != entry["raw_espn_body_sha256"]
            or _hash(receipt_path) != entry["raw_capture_receipt_sha256"]):
        raise ValueError("original_scoreboard_raw_evidence_missing_or_altered")
    receipt = json.loads(receipt_path.read_bytes())
    if (not isinstance(receipt, dict)
            or receipt.get("status") != "RAW_CAPTURE_ONLY"
            or receipt.get("body_sha256") != entry["raw_espn_body_sha256"]
            or receipt.get("body_bytes") != body.stat().st_size
            or receipt.get("body_file") != "response.bin"
            or receipt.get("http_status") != 200):
        raise ValueError("original_scoreboard_capture_receipt_disagrees")
    if (entry.get("source_adapter")
            != "espn-scoreboard-regulation-full-time-v1"
            or entry.get("original_json_m100_release_gate_binding") is not False
            or entry.get("source_identity_authenticated") is not False
            or entry.get("source_clock_authenticated") is not False):
        raise ValueError("postmatch_source_adapter_or_authentication_inconsistent")
    score = entry.get("score")
    if not isinstance(score, dict):
        raise ValueError("missing_original_result_score_record")
    goals = score.get("actual_goals")
    if (not isinstance(goals, dict) or set(goals) != {"home", "away"}
            or any(type(goals[k]) is not int or not 0 <= goals[k] <= 50
                   for k in ("home", "away"))):
        raise ValueError("invalid_actual_fulltime_goals")
    h, a = goals["home"], goals["away"]
    actual = "H" if h > a else "A" if h < a else "D"
    if score.get("actual_direction") != actual:
        raise ValueError("actual_direction_and_fulltime_goals_disagree")
    probs = score.get("frozen_probabilities")
    if probs != original_probabilities:
        raise ValueError("postmatch_probabilities_disagree_with_original_frozen_prediction")
    # Frozen research triplets were stored to 6 decimals. The original
    # earliest-owner validator allows the corresponding rounding tolerance.
    if not _valid_frozen_probability_mass(probs):
        raise ValueError("invalid_frozen_three_way_probability_mass")
    top_hit = max("HDA", key=lambda side: probs[side]) == actual
    expected_log = -math.log(max(probs[actual], 1e-15))
    expected_brier = math.fsum((probs[k] - (k == actual)) ** 2 for k in "HDA")
    if (score.get("top_choice_correct") is not top_hit
            or type(score.get("log_loss")) not in (int, float)
            or type(score.get("multiclass_brier")) not in (int, float)
            or not math.isfinite(score["log_loss"])
            or not math.isfinite(score["multiclass_brier"])
            or abs(score["log_loss"] - expected_log) > 1e-8
            or abs(score["multiclass_brier"] - expected_brier) > 1e-8):
        raise ValueError("postmatch_proper_scores_disagree_with_frozen_probabilities")

def _registry_owner_scope(registry):
    """Return exactly the earliest run indices necessary for ALL registry IDs.

    An indexed later freeze, even if already downloaded and scored, can NEVER
    replace a missing original owner. Validate SHA/fixture identity separately.
    """
    owners, _ = _owning_freezes(registry)
    first_run_ids = {item["earliest_frozen_run"] for item in owners.values()}
    expected = {}
    for run in registry["runs"]:
        if run["run_id"] not in first_run_ids:
            continue
        digest = run["index_sha256"]
        if digest in expected:
            raise ValueError("distinct_earliest_owner_runs_share_frozen_index_sha256")
        expected[digest] = {
            "run_id": run["run_id"],
            "index_sha256": digest,
            "frozen_match_ids": frozenset(run["frozen_match_ids"]),
            "when": run["analysis_run_started_at_utc"],
        }
    if len(expected) != len(first_run_ids):
        raise ValueError("original_owner_run_index_incomplete")
    return owners, expected


def collect_reviews(evidence_root, output_root, *, repository=REPO,
                    max_batches=40, now_fn=lambda: datetime.now(timezone.utc),
                    runner=_exec, owner_registry=None):
    """Optional registry mode captures ONLY original owner runs, never substitutes."""
    source_root, destination = Path(evidence_root).resolve(), Path(output_root).resolve()
    owners, expected_owner_runs = (
        _registry_owner_scope(owner_registry) if owner_registry is not None
        else (None, None))
    if (not source_root.is_dir() or destination.exists()
            or type(max_batches) is not int or not 1 <= max_batches <= 200):
        raise ValueError("existing evidence root, new output root and 1..200 batches required")
    current = now_fn()
    now = _stamp(current)
    destination.mkdir(parents=True)
    repo = Path(repository).resolve()
    script = repo / "scripts/m100_forward_postmatch_review.py"
    inputs = sorted(
        (p for p in source_root.iterdir() if p.is_dir() and
         (p.name.startswith("m100-") or
          (expected_owner_runs is not None and p.name.isdecimal()))),
        key=lambda p: p.name)
    targets = []
    rejected = []
    visited = set()
    for root in inputs:
        restored_original = expected_owner_runs is not None and root.name.isdecimal()
        meta_path = root / "local_pipeline_result.json"
        index_path = (root / "frozen_research_index.json" if restored_original
                      else root / "research_freezes/frozen_research_index.json")
        if not index_path.is_file() and not meta_path.is_file() and not restored_original:
            continue
        if not index_path.is_file() or (not restored_original and not meta_path.is_file()):
            rejected.append({"run_directory": root.name, "reason": "missing_frozen_index_or_run_manifest"})
            continue
        try:
            frozen = json.loads(index_path.read_bytes())
            digest = _hash(index_path)
            if restored_original:
                # Byte-identical durable original run from
                # m100_restore_durable_frozen_run.py. No locally fabricated
                # pipeline manifest is permitted to stand in for the registry.
                selected = expected_owner_runs.get(digest)
                if (selected is None or selected["run_id"] != root.name
                        or str(frozen.get("github_run_id")) != root.name):
                    raise ValueError("restored_earliest_original_index_not_registry_bound")
            else:
                manifest = json.loads(meta_path.read_bytes())
                frozen_step = manifest.get("stages", {}).get("research_freeze", {})
                if (frozen_step.get("output_sha256") != digest
                        or manifest.get("production_ready") is not False):
                    raise ValueError("frozen_index_integrity_or_research_state_failed")
            if (frozen.get("status") != "REAL_FORWARD_RESEARCH_FREEZES_NOT_PRODUCTION"
                    or frozen.get("production_ready") is not False
                    or type(frozen.get("frozen_research_forecasts")) is not int
                    or frozen["frozen_research_forecasts"] < 0):
                raise ValueError("frozen_index_integrity_or_research_state_failed")
            if expected_owner_runs is not None and digest not in expected_owner_runs:
                rejected.append({
                    "run_directory": root.name,
                    "reason": "non_original_owner_index_omitted_no_later_substitution",
                })
                continue
            if digest in visited:
                rejected.append({"run_directory": root.name, "reason": "duplicate_exact_frozen_index_sha256"})
                continue
            visited.add(digest)
            if not frozen["frozen_research_forecasts"]:
                rejected.append({"run_directory": root.name, "reason": "no_measured_xg_forecasts_to_review"})
                continue
            frows = frozen.get("fixtures")
            if not isinstance(frows, list):
                raise ValueError("missing_original_frozen_fixture_identity_list")
            expected_ids = [x.get("match_id") for x in frows if isinstance(x, dict)
                            and x.get("status") == "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY"]
            if (len(expected_ids) != frozen["frozen_research_forecasts"]
                    or any(not isinstance(mid, str) or not mid for mid in expected_ids)
                    or len(set(expected_ids)) != len(expected_ids)):
                raise ValueError("frozen_fixture_identity_count_or_duplicates_disagree")
            if expected_owner_runs is not None:
                owner_run = expected_owner_runs[digest]
                if (set(expected_ids) != owner_run["frozen_match_ids"]
                        or (frozen.get("github_run_id") is not None and
                            str(frozen["github_run_id"]) != owner_run["run_id"])):
                    raise ValueError("original_owner_fixture_ids_or_run_id_do_not_match_registry")
            # Never silently convert the frozen file into a forward research
            # prediction by updating its JSON; the outcome is separate.
            targets.append((root, index_path.parent,
                            frozen["frozen_research_forecasts"], digest,
                            {item["match_id"]: item for item in frows
                             if isinstance(item, dict) and item.get("match_id") in expected_ids}))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            rejected.append({"run_directory": root.name,
                             "reason": "invalid_source_frozen_run:" + str(exc)[:110]})
    # In scoped mode, chronological owner order is authoritative; directory
    # spelling must never pick which runs receive a limited capture budget.
    if expected_owner_runs is not None:
        targets.sort(key=lambda item: (
            expected_owner_runs[item[3]]["when"],
            int(expected_owner_runs[item[3]]["run_id"]),
        ))
    missing_owner_indices = (
        [{"run_id": item["run_id"], "frozen_index_sha256": digest,
          "earliest_owner_fixture_count": sum(
              v["earliest_frozen_run"] == item["run_id"] for v in owners.values()),
          "reason": "ORIGINAL_EARLIEST_FREEZE_BYTES_MISSING_NO_REPLACEMENT"}
         for digest, item in sorted(expected_owner_runs.items(),
                                   key=lambda kv: (kv[1]["when"], int(kv[1]["run_id"])))
         if digest not in {row[3] for row in targets}]
        if expected_owner_runs is not None else []
    )
    total = len(targets)
    chosen = targets[:max_batches]
    reports = []
    verified_earliest = set()
    for run_root, freeze_root, count, index_digest, expected_items in chosen:
        expected_ids = set(expected_items)
        output = destination / "batches" / index_digest
        expected = output / "research_postmatch_review.json"
        try:
            reply = runner([
                script, "--freeze-root", freeze_root, "--output-dir", output],
                cwd=repo)
            rc = reply.returncode
            err = str(reply.stderr)[-500:]
        except (OSError, subprocess.TimeoutExpired, TypeError, ValueError) as exc:
            rc, err = 127, str(exc)[:500]
        entry = {
            "source_run": run_root.name,
            "frozen_index_sha256": index_digest,
            "frozen_research_fixture_count": count,
            "original_source_capture_directory": str(output / "captures"),
            "postmatch_report_file": str(expected),
            "postmatch_report_sha256": None,
            "status": "POSTMATCH_SOURCE_REPLAY_FAILED_OR_PENDING",
            "reported_research_scored": None,
            "reported_unresolved": None,
            "subprocess_exit_code": rc,
            "failure_context": err if rc else None,
        }
        if rc == 0 and expected.is_file():
            try:
                summary = json.loads(expected.read_bytes())
                cases = summary.get("fixtures")
                if not isinstance(cases, list) or len(cases) != count:
                    raise ValueError("postmatch_fixture_count_missing_or_incomplete")
                ids = [x.get("match_id") for x in cases if isinstance(x, dict)]
                stats = Counter(x.get("status") for x in cases if isinstance(x, dict))
                scored = stats.get("ESPN_ORIGINAL_BYTES_BOUND_RESEARCH_SCORED_ONLY", 0)
                meta_metrics = summary.get("descriptive_metrics_only_if_complete")
                if (len(ids) != count or set(ids) != expected_ids
                        or len(set(ids)) != count
                        or stats != summary.get("status_counts")
                        or summary.get("frozen_index_sha256") != index_digest
                        or summary.get("total_frozen") != count
                        or summary.get("status") != "REAL_ESPN_POSTMATCH_RESEARCH_NOT_PRODUCTION"
                        or summary.get("production_ready") is not False
                        or summary.get("official_m100_scored") != 0
                        or summary.get("official_m100_release_gate_changed") is not False
                        or summary.get("independent_untouched_holdout_verified") is not False
                        or type(summary.get("research_scored")) is not int
                        or type(summary.get("unresolved_frozen")) is not int
                        or summary["research_scored"] != scored
                        or summary["unresolved_frozen"] != count - scored
                        or summary.get("all_frozen_matches_scored") is not (
                            summary["unresolved_frozen"] == 0)
                        or (meta_metrics is not None and summary["unresolved_frozen"] != 0)
                        or (summary["unresolved_frozen"] == 0
                            and (not isinstance(meta_metrics, dict)
                                 or meta_metrics.get("cases") != count
                                 or meta_metrics.get("independent_untouched_holdout") is not False))):
                    raise ValueError("postmatch_result_not_source_bound_or_official_gate_misreported")
                batch_verified_owner_cases = set()
                for case in cases:
                    if case.get("status") == "ESPN_ORIGINAL_BYTES_BOUND_RESEARCH_SCORED_ONLY":
                        _check_scored_case(
                            case, captures_root=output / "captures",
                            frozen_root=freeze_root,
                            frozen_item=expected_items[case["match_id"]])
                        if (owners is not None and
                                owners[case["match_id"]]["earliest_frozen_run"] ==
                                expected_owner_runs[index_digest]["run_id"]):
                            batch_verified_owner_cases.add(case["match_id"])
                # Commit only after every scored source in this batch passes
                # local body/receipt/frozen-probability verification.
                verified_earliest.update(batch_verified_owner_cases)
                entry.update(
                    status=("SOURCE_BOUND_RESEARCH_REVIEW_COMPLETE_UNCALIBRATED"
                            if summary["unresolved_frozen"] == 0
                            else "SOURCE_BOUND_RESEARCH_REVIEW_INCOMPLETE"),
                    postmatch_report_sha256=_hash(expected),
                    reported_research_scored=summary["research_scored"],
                    reported_unresolved=summary["unresolved_frozen"],
                    failure_context=None)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                entry["failure_context"] = "postmatch_report_invalid:" + str(exc)[:200]
        reports.append(entry)
    all_complete = bool(reports) and all(
        x["status"] == "SOURCE_BOUND_RESEARCH_REVIEW_COMPLETE_UNCALIBRATED"
        for x in reports)
    all_eligible_complete = (all_complete and total == len(reports)
                             and not any(item["reason"].startswith(
                                 ("invalid_source_frozen_run", "missing_frozen_index"))
                                 for item in rejected))
    all_original_owners_verified = (
        owners is not None and not missing_owner_indices
        and total == len(reports) and len(verified_earliest) == len(owners))
    if owners is not None:
        all_eligible_complete = (
            all_eligible_complete and all_original_owners_verified)
    result = {
        "status": ("NO_ELIGIBLE_FROZEN_RESEARCH_SOURCE_BATCHES"
                   if not reports else "PER_BATCH_POSTMATCH_RESEARCH_AUDITED"),
        "generated_at_utc": now,
        "source_root": str(source_root),
        "discovered_local_run_directories": len(inputs),
        "eligible_distinct_frozen_run_indices": total,
        "processed_frozen_run_indices": len(reports),
        "unprocessed_due_to_batch_limit": total-len(reports),
        "rejected_or_duplicate_run_indices": rejected,
        "per_batch_reviews": reports,
        "all_processed_runs_fully_reviewed": all_complete,
        "all_eligible_distinct_runs_fully_reviewed": all_eligible_complete,
        "unique_fixture_earliest_owner_deduplication_performed": False,
        "source_owner_selection_from_full_registry_applied": owners is not None,
        "registered_earliest_owner_unique_fixtures": (
            len(owners) if owners is not None else None),
        "required_original_owner_run_indices": (
            len(expected_owner_runs) if expected_owner_runs is not None else None),
        "missing_original_owner_run_indices": missing_owner_indices,
        "original_owner_source_bytes_and_frozen_predictions_rechecked_fixtures": (
            len(verified_earliest) if owners is not None else None),
        "original_owner_fixtures_without_rechecked_source_evidence": (
            sorted(set(owners) - verified_earliest) if owners is not None else []),
        "all_registered_earliest_owner_source_evidence_locally_rechecked": (
            all_original_owners_verified),
        "restored_original_owner_index_layout_accepted_only_when_registry_bound": (
            owners is not None),
        "aggregate_predictive_accuracy_calculated": False,
        "official_m100_scored": 0,
        "publisher_identity_authenticated": False,
        "source_timestamps_independently_attested": False,
        "model_weights_modified": False,
        "production_ready": False,
        "interpretation": (
            "Each original immutable frozen batch is replayed separately. "
            "A match may exist in multiple batches. Do not sum their cases, "
            "compute pooled hit rate, or claim production accuracy. Missing "
            "original source outcomes stay pending, never graded as losses."),
    }
    _write_new(destination / "windows_postmatch_review_manifest.json", result)
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence-root", type=Path, required=True)
    p.add_argument("--output-root", type=Path, required=True)
    p.add_argument("--max-batches", type=int, default=40)
    p.add_argument("--repository", type=Path, default=REPO)
    p.add_argument("--owner-registry", type=Path,
                   help="Current full immutable run registry, not a selected review subset")
    args = p.parse_args(argv)
    try:
        registry = (json.loads(args.owner_registry.read_bytes())
                    if args.owner_registry is not None else None)
        report = collect_reviews(
            args.evidence_root, args.output_root,
            repository=args.repository, max_batches=args.max_batches,
            owner_registry=registry)
    except (OSError, ValueError, TypeError) as exc:
        print("POSTMATCH_WINDOWS_EVIDENCE_REJECTED:" + str(exc)[:220],
              file=sys.stderr)
        return 2
    print(json.dumps({k: report[k] for k in (
        "status", "eligible_distinct_frozen_run_indices",
        "processed_frozen_run_indices", "unprocessed_due_to_batch_limit",
        "all_processed_runs_fully_reviewed", "production_ready")},
        ensure_ascii=False, indent=2))
    return 0 if (report["all_registered_earliest_owner_source_evidence_locally_rechecked"]
                 if registry is not None else
                 report["all_eligible_distinct_runs_fully_reviewed"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
