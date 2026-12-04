"""Cold-revalidate each frozen M100 90-minute result from archived native ESPN bytes.

No HTTP requests, no original Actions artifact. Every first-scored result is
re-extracted against the *earliest* archived frozen input/fixture identity.
The source/receipt SHA, original registered index, stored regulation score
and status must all agree. Cannot certify publisher time or official accuracy.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import tempfile

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.extract_espn_outcome import extract, LEAGUES
from scripts.m100_durable_espn_postmatch_bytes import (
    _check_index as check_espn_index, body_path, receipt_path,
    decode_blob, BODY_MAX, RECEIPT_MAX, digest,
)
from scripts.m100_durable_frozen_forecast_archive import (
    check as check_forecast_index, decode_frozen_blob,
)
from scripts.m100_first_confirmed_outcome_ledger import validate as check_ledger


def verify(registry, ledger, source_index, frozen_index, *,
           source_root, frozen_root):
    check_ledger(registry, ledger)
    source_summary = check_espn_index(source_index, ledger, source_root)
    frozen_summary = check_forecast_index(registry, frozen_index, frozen_root)
    if (source_summary.get("complete_for_all_first_references") is not True
            or frozen_summary.get("complete_for_all_first_frozen_forecasts") is not True):
        raise ValueError("complete_original_score_and_forecast_archives_required")
    forecasts = {x["match_id"]: x for x in frozen_index["cases"]}
    archive = {x["match_id"]: x for x in source_index["cases"]}
    matched_ids = []
    distinct_responses = set()
    probability_bound = 0
    for recorded in ledger["cases"]:
        mid = recorded["match_id"]
        source_case = archive[mid]
        frozen = forecasts[mid]
        if (recorded["earliest_frozen_run"] != frozen["earliest_frozen_run"]
                or recorded["registered_index_sha256"] != frozen["registered_index_sha256"]
                or recorded["original_frozen_manifest_sha256"] != frozen["original_frozen_manifest_sha256"]
                or frozen.get("production_ready") is not False):
            raise ValueError("source_result_does_not_match_original_frozen_forecast:" + mid)
        raw_input = decode_frozen_blob(frozen_root, "input",
                                       frozen["original_frozen_input_sha256"])
        envelope = json.loads(raw_input)
        # The outcome ledger is a research record, not an authorization to
        # change the probabilities that were actually saved before kickoff.
        # Rebind every scored 1X2 triple to the original immutable prediction
        # output, including its structural probability view.
        original_prediction_bytes = decode_frozen_blob(
            frozen_root, "prediction",
            frozen["original_frozen_prediction_sha256"])
        original_prediction = json.loads(original_prediction_bytes)
        research_forecast = original_prediction.get("research_forecast")
        if (original_prediction.get("production_ready") is not False
                or not isinstance(research_forecast, dict)
                or research_forecast.get("production_ready") is not False
                or not isinstance(research_forecast.get("probabilities"), dict)
                or not isinstance(research_forecast.get("structural"), dict)):
            raise ValueError("original_frozen_research_probability_source_invalid:" + mid)
        prematch = research_forecast["probabilities"]
        if (set(prematch) != {"H", "D", "A"}
                or prematch != recorded["original_frozen_probabilities"]
                or research_forecast["structural"].get("probabilities") != prematch):
            raise ValueError("first_scored_probabilities_not_original_frozen_forecast:" + mid)
        target = envelope.get("target")
        notes = envelope.get("research_source_notes")
        if not isinstance(target, dict) or not isinstance(notes, dict):
            raise ValueError("invalid_original_research_input:" + mid)
        parts = mid.split(":")
        league = parts[1] if len(parts) == 3 else ""
        if (league not in LEAGUES or target.get("match_id") != mid
                or target.get("competition") != LEAGUES[league]
                or target.get("kickoff_utc") != frozen["kickoff_utc"]
                or notes.get("fixture_id") != mid
                or notes.get("production_ready") is not False):
            raise ValueError("original_frozen_fixture_identity_disagrees:" + mid)
        original = {
            "match_id": mid, "competition": target["competition"],
            "kickoff_utc": target["kickoff_utc"],
            "home_team": notes["espn_home_team_name"],
            "away_team": notes["espn_away_team_name"],
            "home_id": notes["espn_home_team_id"],
            "away_id": notes["espn_away_team_id"],
        }
        raw = decode_blob(
            body_path(source_root, source_case["body_sha256"]),
            limit=BODY_MAX, expected=source_case["body_sha256"])
        receipt = decode_blob(
            receipt_path(source_root, source_case["receipt_sha256"]),
            limit=RECEIPT_MAX, expected=source_case["receipt_sha256"])
        with tempfile.TemporaryDirectory(prefix="m100-native-source-reverify-") as folder:
            path = Path(folder)
            (path / "response.bin").write_bytes(raw)
            (path / "receipt.json").write_bytes(receipt)
            match = extract(path, original)
        if (match.get("completed") is not True
                or match.get("home_goals") != recorded["actual_goals"]["home"]
                or match.get("away_goals") != recorded["actual_goals"]["away"]
                or match.get("source_body_sha256") != source_case["body_sha256"]
                or match.get("source_authenticated") is not False
                or match.get("production_ready") is not False):
            raise ValueError("original_native_regulation_score_disagrees:" + mid)
        direction = ("H" if match["home_goals"] > match["away_goals"]
                     else "A" if match["home_goals"] < match["away_goals"] else "D")
        if direction != recorded["actual_direction"]:
            raise ValueError("original_native_direction_disagrees:" + mid)
        distinct_responses.add(digest(raw))
        probability_bound += 1
        matched_ids.append(mid)
    total = frozen_summary["registered_distinct_fixtures"]
    return {
        "status": "COLD_REVERIFIED_EARLIEST_FROZEN_NATIVE_REGULATION_RESULTS_RESEARCH",
        "registered_distinct_fixtures": total,
        "retained_first_original_score_cases": len(ledger["cases"]),
        "native_response_frozen_identity_and_score_verified": len(matched_ids),
        "distinct_original_response_files": len(distinct_responses),
        "first_score_original_frozen_1x2_probabilities_rechecked": probability_bound,
        "without_first_original_regulation_score": total - len(matched_ids),
        "source_archive_full_for_recorded_results": len(matched_ids) == len(ledger["cases"]),
        "whole_cohort_outcomes_complete": total == len(matched_ids),
        "original_source_bytes_not_network_refetched": True,
        "first_registered_freeze_and_team_ids_rechecked": True,
        "external_provider_identity_authenticated": False,
        "external_source_clock_authenticated": False,
        "independent_untouched_holdout_verified": False,
        "official_accuracy_authorized": False,
        "production_ready": False,
    }


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--registry", required=True, type=Path)
    p.add_argument("--ledger", required=True, type=Path)
    p.add_argument("--source-index", required=True, type=Path)
    p.add_argument("--frozen-index", required=True, type=Path)
    p.add_argument("--source-root", required=True, type=Path)
    p.add_argument("--frozen-root", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args(argv)
    if args.output.exists():
        print("refusing_to_overwrite_original_native_revalidation_report", file=sys.stderr)
        return 2
    try:
        vals = [
            json.loads(x.read_bytes()) for x in
            (args.registry, args.ledger, args.source_index, args.frozen_index)
        ]
        report = verify(*vals, source_root=args.source_root,
                        frozen_root=args.frozen_root)
        args.output.write_text(
            json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
        return 0
    except (OSError, ValueError, TypeError, KeyError, OverflowError,
            AssertionError) as exc:
        print("NATIVE_SCORE_COLD_REVALIDATION_BLOCKED: " + str(exc)[:350],
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
