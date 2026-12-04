"""Postmatch scoreboard evidence: score real, previously frozen M100 research.

Original ESPN raw bytes and capture receipts are retained. Original provider
identity and timestamps are NOT independently authenticated. Normalized
adapters are never misrepresented as provider-original JSON or eligible
release-gate outcomes. No cherry-picked incomplete-cohort accuracy.
"""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.capture_source_snapshot import capture
from scripts.extract_espn_outcome import extract, LEAGUES
from scripts.m100_prediction_archive import audit, score
from market_validation.common import _instant

MAX_FROZEN = 100


def load(path):
    return json.loads(Path(path).read_bytes())


def review(frozen_root, *, capture_root, now_utc, capture_fn=capture,
           extract_fn=extract, score_fn=score):
    root = Path(frozen_root)
    raw_index = (root / "frozen_research_index.json").read_bytes()
    index = json.loads(raw_index)
    current = _instant(now_utc.isoformat() if isinstance(now_utc, datetime) else now_utc)
    if (current is None or not isinstance(index, dict)
            or index.get("status") != "REAL_FORWARD_RESEARCH_FREEZES_NOT_PRODUCTION"
            or index.get("production_ready") is not False
            or index.get("m100_release_gate_remains_closed") is not True
            or index.get("predeclared_untouched_cohort") is not False
            or type(index.get("frozen_research_forecasts")) is not int
            or not 0 <= index["frozen_research_forecasts"] <= MAX_FROZEN
            or not isinstance(index.get("fixtures"), list)):
        raise ValueError("invalid_frozen_research_cohort")
    frozen = [row for row in index["fixtures"] if isinstance(row, dict)
              and row.get("status") == "FROZEN_UNAUTHENTICATED_RESEARCH_ONLY"]
    ids = [row.get("match_id") for row in frozen]
    if (len(frozen) != index["frozen_research_forecasts"]
            or any(not isinstance(x, str) or not x for x in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("missing_or_duplicate_frozen_match_id")
    archive_root = (root / "freezes").resolve()
    capture_root = Path(capture_root)
    capture_root.mkdir(parents=True, exist_ok=True)
    captures = {}
    cases = []
    for item in sorted(frozen, key=lambda v: (v.get("espn_kickoff_utc", ""), v["match_id"])):
        mid = item["match_id"]
        entry = {"match_id": mid, "status": "NOT_SCORED", "direction": "NO_CALL",
                 "production_ready": False, "official_release_gate_scored": False}
        try:
            relative = item.get("research_archive")
            if not isinstance(relative, str) or not re.fullmatch("m100-[a-f0-9]{32}", relative):
                raise ValueError("invalid_frozen_archive_location")
            archive_path = (archive_root / relative).resolve()
            if not archive_path.is_relative_to(archive_root) or not archive_path.is_dir():
                raise ValueError("missing_immutable_frozen_archive")
            manifest_bytes = (archive_path / "manifest.json").read_bytes()
            if hashlib.sha256(manifest_bytes).hexdigest() != item.get("manifest_sha256"):
                raise ValueError("frozen_manifest_hash_disagrees_with_index")
            verified = audit(archive_path)
            if verified["issues"]:
                raise ValueError("frozen_archive_failed_audit:" + ";".join(verified["issues"][:3]))
            data = load(archive_path / "input.json")
            target = data["target"]
            source = data.get("research_source_notes")
            if (target.get("match_id") != mid
                    or target.get("kickoff_utc") != item.get("espn_kickoff_utc")
                    or not isinstance(source, dict)
                    or source.get("fixture_id") != mid
                    or source.get("production_ready") is not False):
                raise ValueError("frozen_source_identity_disagrees")
            parts = mid.split(":")
            if len(parts) != 3 or parts[0] != "espn" or parts[1] not in LEAGUES or not parts[2].isdigit():
                raise ValueError("unsupported_frozen_espn_league")
            league = parts[1]
            if LEAGUES[league] != target.get("competition"):
                raise ValueError("frozen_competition_disagrees")
            original_target = {"match_id": mid, "competition": target["competition"],
                "kickoff_utc": target["kickoff_utc"],
                "home_team": source.get("espn_home_team_name"),
                "away_team": source.get("espn_away_team_name"),
                "home_id": source.get("espn_home_team_id"),
                "away_id": source.get("espn_away_team_id")}
            if (any(not isinstance(original_target[field], str) or not original_target[field].strip()
                    for field in ("home_team", "away_team", "home_id", "away_id"))
                    or original_target["home_id"] == original_target["away_id"]):
                raise ValueError("missing_original_espn_team_ids")
            kickoff = _instant(target["kickoff_utc"])
            if current < kickoff + timedelta(hours=2):
                entry["status"] = "AWAITING_POSSIBLE_FULL_TIME"
                cases.append(entry)
                continue
            matches, errors = [], []
            # Kickoffs straddling UTC midnight can be served on adjacent provider dates.
            for offset in (0, -1, 1):
                day = (kickoff + timedelta(days=offset)).strftime("%Y%m%d")
                key = (league, day)
                if key not in captures:
                    url = ("https://site.api.espn.com/apis/site/v2/sports/soccer/"
                           + league + "/scoreboard?dates=" + day)
                    try:
                        path, receipt = capture_fn(
                            url, capture_root, provider_id="espn-"+league,
                            upstream_group="espn", timeout=20, max_bytes=2_000_000)
                        if receipt.get("body_file") != "response.bin":
                            raise ValueError("invalid_original_capture_receipt")
                        captures[key] = Path(path)
                    except (OSError, ValueError, TypeError, KeyError) as exc:
                        captures[key] = "capture_failed:" + str(exc)[:120]
                directory = captures[key]
                if isinstance(directory, str):
                    errors.append(directory)
                    continue
                try:
                    outcome = extract_fn(directory, original_target)
                    if outcome.get("completed") is True:
                        matches.append((directory, outcome))
                    else:
                        errors.append("not_regulation_final")
                except (OSError, ValueError, TypeError, KeyError) as exc:
                    errors.append("no_matching_fulltime:" + str(exc)[:100])
            if not matches:
                entry["status"] = "POSTMATCH_EVIDENCE_PENDING"
                entry["reasons"] = errors[:3]
                cases.append(entry)
                continue
            if len({(m["home_goals"], m["away_goals"]) for _, m in matches}) != 1:
                raise ValueError("raw_postmatch_score_conflict_between_date_views")
            directory, extracted = matches[0]
            original_bytes = (directory / "response.bin").read_bytes()
            receipt_bytes = (directory / "receipt.json").read_bytes()
            if hashlib.sha256(original_bytes).hexdigest() != extracted.get("source_body_sha256"):
                raise ValueError("raw_espn_response_changed_after_extraction")
            normalized = {k: target[k] for k in ("match_id", "competition",
                                                   "home_team", "away_team", "kickoff_utc")}
            normalized.update(
                completed=True, home_goals=extracted["home_goals"],
                away_goals=extracted["away_goals"],
                source_body_sha256=extracted["source_body_sha256"],
                source_url=extracted["source_url"],
                retrieved_at_utc=extracted["retrieved_at_utc"])
            scored = score_fn(archive_path, normalized, raw_source=None,
                              require_raw_evidence=False)
            if (scored.get("status") != "RESEARCH_RESULT_SCORED"
                    or scored.get("match_id") != mid
                    or scored.get("production_ready") is not False
                    or scored.get("outcome_bytes_bound") is not False):
                raise ValueError("score_did_not_respect_direct_json_binder_limit")
            entry.update(
                status="ESPN_ORIGINAL_BYTES_BOUND_RESEARCH_SCORED_ONLY",
                score={"actual_direction": scored["actual"],
                       "actual_goals": scored["actual_goals"],
                       "frozen_probabilities": scored["probabilities"],
                       "log_loss": scored["log_loss"],
                       "multiclass_brier": scored["brier_sum_three_classes"],
                       "top_choice_correct": scored["top_choice_correct"]},
                source_adapter="espn-scoreboard-regulation-full-time-v1",
                raw_espn_body_sha256=hashlib.sha256(original_bytes).hexdigest(),
                raw_capture_receipt_sha256=hashlib.sha256(receipt_bytes).hexdigest(),
                raw_capture_directory=directory.relative_to(capture_root).as_posix(),
                frozen_manifest_sha256=item["manifest_sha256"],
                original_model_replay=verified["replay_verification"],
                original_json_m100_release_gate_binding=False,
                source_identity_authenticated=False,
                source_clock_authenticated=False)
        except (OSError, ValueError, KeyError, AttributeError, TypeError, OverflowError) as exc:
            entry["status"] = "OUTCOME_OR_FROZEN_EVIDENCE_BLOCKED"
            entry["reason"] = str(exc)[:220]
        cases.append(entry)
    successes = [x for x in cases if x["status"] == "ESPN_ORIGINAL_BYTES_BOUND_RESEARCH_SCORED_ONLY"]
    complete = bool(cases) and len(cases) == len(successes)
    metrics = None
    if complete:
        n = len(cases)
        metrics = {"cases": n,
                   "top_choice_accuracy": sum(x["score"]["top_choice_correct"] for x in successes)/n,
                   "log_loss": sum(x["score"]["log_loss"] for x in successes)/n,
                   "multiclass_brier": sum(x["score"]["multiclass_brier"] for x in successes)/n,
                   "independent_untouched_holdout": False}
    return {
        "status": "REAL_ESPN_POSTMATCH_RESEARCH_NOT_PRODUCTION",
        "frozen_index_sha256": hashlib.sha256(raw_index).hexdigest(),
        "forward_run_id": index.get("github_run_id"),
        "evaluated_at_utc": current.isoformat(),
        "total_frozen": len(cases),
        "research_scored": len(successes),
        "unresolved_frozen": len(cases)-len(successes),
        "status_counts": dict(Counter(x["status"] for x in cases)),
        "all_frozen_matches_scored": complete,
        "descriptive_metrics_only_if_complete": metrics,
        "fixtures": cases,
        "publisher_identity_authenticated": False,
        "source_timestamps_independently_attested": False,
        "independent_untouched_holdout_verified": False,
        "official_m100_scored": 0,
        "official_m100_release_gate_changed": False,
        "production_ready": False,
        "interpretation": "ESPN provider-native raw bytes are SHA-bound, but the normalized outcome adapter is NOT the original publisher JSON structure accepted by the strict M100 release gate. Incomplete frozen cohorts show NO aggregate metrics. No source clock/independence or untouched holdout attestation.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-root", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.output_dir.exists():
        raise ValueError("postmatch_output_directory_already_exists")
    args.output_dir.mkdir(parents=True)
    report = review(args.freeze_root, capture_root=args.output_dir / "captures",
                    now_utc=datetime.now(timezone.utc))
    (args.output_dir / "research_postmatch_review.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)+"\n",
        encoding="utf-8")
    print(json.dumps({"status":report["status"],"frozen":report["total_frozen"],
                      "research_scored":report["research_scored"],
                      "unresolved":report["unresolved_frozen"],
                      "production_ready":False},ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
