#!/usr/bin/env python3
"""Build an honest post-match audit ledger by joining archived pre-match predictions to verified results.

No prediction is reconstructed from a final score. Rows without an archived prediction are explicitly
marked NOT_EVALUABLE, so this report cannot inflate historical accuracy.
"""
from __future__ import annotations
import json
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
MATCHES = ROOT / "data" / "matches"
RESULTS = MATCHES / "openfootball_2018_2025.jsonl"
PREDICTION_CANDIDATES = (
    MATCHES / "prematch_predictions.jsonl",
    MATCHES / "frozen_predictions.jsonl",
    MATCHES / "prediction_archive.jsonl",
)
OUT = MATCHES / "postmatch_audit_ledger.json"
LEDGER = MATCHES / "postmatch_audit_ledger.jsonl"

def load_jsonl(path: Path):
    rows = []
    with path.open(encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path.name}:{n}: invalid JSON: {exc}") from exc
            if not isinstance(row, dict):
                raise ValueError(f"{path.name}:{n}: expected object")
            rows.append(row)
    return rows

def fixture_key(row):
    """Return the preferred key (ID when present, otherwise exact fixture identity)."""
    match_id = row.get("match_id")
    if match_id is not None and str(match_id).strip():
        return ("id", str(match_id).strip())
    return fixture_only_key(row)

def fixture_only_key(row):
    """Exact fixture key independent of provider-specific match IDs."""
    fields = [row.get(k) for k in ("date", "league", "home_team", "away_team")]
    if all(isinstance(v, str) and v.strip() for v in fields):
        return ("fixture", fields[0][:10], fields[1].strip().lower(),
                fields[2].strip().lower(), fields[3].strip().lower())
    return None

def main():
    if not RESULTS.exists():
        raise SystemExit(f"Missing verified result archive: {RESULTS}")
    results = load_jsonl(RESULTS)
    prediction_path = next((p for p in PREDICTION_CANDIDATES if p.exists()), None)
    predictions = load_jsonl(prediction_path) if prediction_path else []
    pred_by_id = {}
    pred_by_fixture = {}
    duplicate_keys = 0
    for row in predictions:
        keys = (("id", str(row.get("match_id")).strip())
                if row.get("match_id") is not None and str(row.get("match_id")).strip()
                else None, fixture_only_key(row))
        for key, index in ((keys[0], pred_by_id), (keys[1], pred_by_fixture)):
            if key is None:
                continue
            if key in index:
                duplicate_keys += 1
            else:
                index[key] = row

    ledger = []
    with_prediction = 0
    evaluable_1x2 = 0
    evaluable_goals = 0
    missing_keys = 0
    for result in results:
        key = fixture_key(result)
        if key is None:
            missing_keys += 1
            continue
        # Prefer provider match ID, but fall back to exact fixture identity when IDs differ.
        pred = pred_by_id.get(key[1]) if key and key[0] == "id" else None
        if pred is None:
            fixture_key_result = fixture_only_key(result)
            pred = pred_by_fixture.get(fixture_key_result) if fixture_key_result else None
        actual_h, actual_a = result.get("home_goals"), result.get("away_goals")
        valid_score = (isinstance(actual_h, int) and not isinstance(actual_h, bool) and actual_h >= 0
                       and isinstance(actual_a, int) and not isinstance(actual_a, bool) and actual_a >= 0)
        actual = ("H" if actual_h > actual_a else "A" if actual_h < actual_a else "D") if valid_score else None
        predicted = pred.get("predicted_1x2") if pred else None
        if pred:
            with_prediction += 1
        if predicted in {"H", "D", "A"} and actual in {"H", "D", "A"}:
            evaluable_1x2 += 1
        if pred and valid_score and all(isinstance(pred.get(k), int) and not isinstance(pred.get(k), bool)
                                        and pred[k] >= 0 for k in ("predicted_home_goals", "predicted_away_goals")):
            evaluable_goals += 1
        ledger.append({
            "match_id": result.get("match_id"), "date": result.get("date"),
            "league": result.get("league"), "home_team": result.get("home_team"),
            "away_team": result.get("away_team"),
            "actual_home_goals": actual_h if valid_score else None,
            "actual_away_goals": actual_a if valid_score else None,
            "actual_1x2": actual,
            "prediction_archive_found": pred is not None,
            "prediction_timestamp": pred.get("prediction_timestamp") if pred else None,
            "predicted_1x2": predicted if predicted in {"H", "D", "A"} else None,
            "predicted_home_goals": pred.get("predicted_home_goals") if pred else None,
            "predicted_away_goals": pred.get("predicted_away_goals") if pred else None,
            "predicted_total_band": pred.get("predicted_total_band") if pred else None,
            "asian_handicap_prediction": pred.get("asian_handicap_prediction") if pred else None,
            "over_under_prediction": pred.get("over_under_prediction") if pred else None,
            "status": "EVALUABLE" if pred and valid_score else "NOT_EVALUABLE_MISSING_ARCHIVED_PREDICTION_OR_SCORE",
            "prediction_source": pred.get("source") if pred else None,
        })
    with LEDGER.open("w", encoding="utf-8", newline="\n") as f:
        for row in ledger:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "AUDIT_LEDGER_BUILT_NOT_MODEL_VALIDATION",
        "results_archive": RESULTS.name,
        "prediction_archive": prediction_path.name if prediction_path else None,
        "result_rows": len(results),
        "prediction_rows": len(predictions),
        "rows_with_archived_prediction": with_prediction,
        "rows_without_archived_prediction": len(results) - with_prediction,
        "direction_evaluable_rows": evaluable_1x2,
        "goal_prediction_evaluable_rows": evaluable_goals,
        "duplicate_prediction_keys": duplicate_keys,
        "result_rows_missing_join_key": missing_keys,
        "ledger_jsonl": LEDGER.name,
        "limitations": [
            "No archived prediction means NOT_EVALUABLE; predictions are never reconstructed from results.",
            "Fixture joins use match_id first, then exact date/league/team names; ambiguous fuzzy matches are prohibited.",
            "A result-only archive is not evidence of historical prediction accuracy.",
            "Odds movement, Asian handicap and totals are evaluable only when archived prediction fields exist."
        ]
    }
    OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()
