"""Chronologically separated temperature calibration; no untouched-data claim."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import sys
from datetime import date
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.evaluate_m100_calendar import metrics

TEMPERATURES = (0.75, 1.0, 1.25, 1.5, 2.0)
CLASSES = ("H", "D", "A")


def transform(probabilities, temperature):
    values = [math.log(max(probabilities[k], 1e-15))/temperature for k in CLASSES]
    largest = max(values)
    weights = [math.exp(v-largest) for v in values]
    return dict(zip(CLASSES, (w/sum(weights) for w in weights)))


def calibrate(cases, *, calibration_start, evaluation_start, evaluation_end):
    start, split, end = [date.fromisoformat(x) for x in (calibration_start, evaluation_start, evaluation_end)]
    if [start.isoformat(), split.isoformat(), end.isoformat()] != [calibration_start, evaluation_start, evaluation_end]:
        raise ValueError("canonical ISO calendar dates required")
    if not start < split <= end:
        raise ValueError("ordered disjoint calibration/evaluation dates required")
    if not isinstance(cases, list) or not cases:
        raise ValueError("nonempty cases required")
    clean, seen, competitions = [], set(), set()
    for row in cases:
        if not isinstance(row, dict):
            raise ValueError("case object required")
        identifier = row.get("match_id")
        competition = row.get("competition")
        if not isinstance(identifier, str) or not identifier.strip() or identifier in seen:
            raise ValueError("unique match identity required")
        if not isinstance(competition, str) or not competition.strip():
            raise ValueError("competition required")
        seen.add(identifier); competitions.add(competition)
        day = date.fromisoformat(row["date"])
        if day.isoformat() != row["date"] or row.get("actual") not in CLASSES:
            raise ValueError("invalid date or outcome")
        p = row.get("model")
        if (not isinstance(p, dict) or set(p) != set(CLASSES)
                or any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1 for v in p.values())
                or abs(sum(p.values())-1) > 2e-6):
            raise ValueError("finite normalized probabilities required")
        clean.append({"match_id": identifier, "date": row["date"], "competition": competition,
                      "actual": row["actual"], "model": {k:p[k]/sum(p.values()) for k in CLASSES}})
    if len(competitions) != 1:
        raise ValueError("fit each competition separately")
    clean.sort(key=lambda r: (r["date"], r["match_id"]))
    fitting = [r for r in clean if calibration_start <= r["date"] < evaluation_start]
    testing = [r for r in clean if evaluation_start <= r["date"] <= evaluation_end]
    if len(fitting) < 30 or len(testing) < 30:
        raise ValueError("at least 30 cases required in each interval")
    trials = []
    for t in TEMPERATURES:
        transformed = [{**r, "calibrated": transform(r["model"], t)} for r in fitting]
        trials.append({"temperature": t, "log_loss": metrics(transformed, "calibrated")["log_loss"]})
    selected = min(trials, key=lambda x: (x["log_loss"], abs(x["temperature"]-1), x["temperature"]))["temperature"]
    evaluated = [{**r, "calibrated": transform(r["model"], selected)} for r in testing]
    fit_bytes = json.dumps(fitting, sort_keys=True, separators=(",", ":")).encode()
    return {"status": "CHRONOLOGICAL_CALIBRATION_DIAGNOSTIC", "temperature": selected,
            "probability_rounding_tolerance": 2e-6, "accepted_probabilities_renormalized": True,
            "competition": next(iter(competitions)), "calibration_start": calibration_start,
            "evaluation_start": evaluation_start, "evaluation_end": evaluation_end,
            "calibration_cases": len(fitting), "evaluation_cases": len(testing),
            "fit_input_sha256": hashlib.sha256(fit_bytes).hexdigest(), "temperature_trials": trials,
            "raw_evaluation": metrics(evaluated, "model"), "calibrated_evaluation": metrics(evaluated, "calibrated"),
            "evaluated_cases": evaluated, "untouched_holdout_verified": False, "production_ready": False,
            "interpretation": "Temperature selected only on earlier interval; caller data may already be inspected. Score/goal distributions are not calibrated by this 1X2 transform."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("input", "output", "calibration-start", "evaluation-start", "evaluation-end"):
        parser.add_argument("--"+name, required=True)
    args = parser.parse_args()
    try:
        raw = Path(args.input).read_bytes()
        report = calibrate(json.loads(raw)["cases"], calibration_start=args.calibration_start,
                           evaluation_start=args.evaluation_start, evaluation_end=args.evaluation_end)
        report["input_sha256"] = hashlib.sha256(raw).hexdigest()
        with Path(args.output).open("x", encoding="utf-8") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
        print(json.dumps({k:report[k] for k in ("temperature", "calibration_cases", "evaluation_cases")}))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
