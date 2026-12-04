#!/usr/bin/env python3
"""Compare frozen pre-match predictions from two M99 revisions on identical fixtures.

Input files are JSONL. Each row must contain match_id, actual (H/D/A), and
probabilities {H, D, A}. The script rejects duplicate/missing fixture IDs,
invalid probabilities, inconsistent outcomes, and incomplete fixture overlap.
It reports log loss, multiclass Brier score, and top-choice accuracy. It does
not claim profitability or permit comparing different fixture sets.
"""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path

LABELS = ("H", "D", "A")


def load_predictions(path: str) -> dict[str, dict]:
    rows: dict[str, dict] = {}
    with Path(path).open(encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{line_no}: invalid JSON: {exc}") from exc
            match_id = row.get("match_id")
            actual = row.get("actual")
            probs = row.get("probabilities")
            if not isinstance(match_id, str) or not match_id.strip():
                raise ValueError(f"{path}:{line_no}: missing match_id")
            if match_id in rows:
                raise ValueError(f"{path}:{line_no}: duplicate match_id {match_id}")
            if actual not in LABELS:
                raise ValueError(f"{path}:{line_no}: actual must be H, D, or A")
            if not isinstance(probs, dict) or set(probs) != set(LABELS):
                raise ValueError(f"{path}:{line_no}: probabilities must contain exactly H, D, A")
            values = [probs[k] for k in LABELS]
            if any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or v < 0 or v > 1 for v in values):
                raise ValueError(f"{path}:{line_no}: probabilities must be finite numbers in [0, 1]")
            if abs(sum(values) - 1.0) > 1e-6:
                raise ValueError(f"{path}:{line_no}: probabilities must sum to 1")
            rows[match_id] = {"actual": actual, "probabilities": {k: float(probs[k]) for k in LABELS}}
    if not rows:
        raise ValueError(f"{path}: no prediction rows")
    return rows


def score(rows: dict[str, dict]) -> dict:
    n = len(rows)
    log_loss = 0.0
    brier = 0.0
    correct = 0
    for row in rows.values():
        probs = row["probabilities"]
        actual = row["actual"]
        log_loss -= math.log(max(probs[actual], 1e-15))
        brier += sum((probs[k] - (1.0 if k == actual else 0.0)) ** 2 for k in LABELS)
        correct += int(max(LABELS, key=lambda k: probs[k]) == actual)
    return {"matches": n, "log_loss": round(log_loss / n, 6),
            "brier_score": round(brier / n, 6), "top_choice_accuracy": round(correct / n, 6)}


def compare(old: dict[str, dict], new: dict[str, dict]) -> dict:
    old_ids, new_ids = set(old), set(new)
    if old_ids != new_ids:
        raise ValueError(f"fixture mismatch: old_only={len(old_ids-new_ids)}, new_only={len(new_ids-old_ids)}")
    for match_id in old:
        if old[match_id]["actual"] != new[match_id]["actual"]:
            raise ValueError(f"actual result mismatch for {match_id}")
    old_score, new_score = score(old), score(new)
    return {
        "status": "SAME_FIXTURE_REGRESSION_COMPARISON",
        "matches": len(old),
        "old": old_score,
        "new": new_score,
        "delta_new_minus_old": {
            "log_loss": round(new_score["log_loss"] - old_score["log_loss"], 6),
            "brier_score": round(new_score["brier_score"] - old_score["brier_score"], 6),
            "top_choice_accuracy": round(new_score["top_choice_accuracy"] - old_score["top_choice_accuracy"], 6),
        },
        "interpretation": "Lower log loss/Brier and higher top-choice accuracy are better. This comparison is only valid if both files were frozen before outcomes and use the same pre-match information cutoff."
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old", required=True, help="Frozen old-version predictions JSONL")
    parser.add_argument("--new", required=True, help="Frozen new-version predictions JSONL")
    args = parser.parse_args()
    report = compare(load_predictions(args.old), load_predictions(args.new))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
