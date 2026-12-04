"""Reproduce competition-specific calendar diagnostics from hash-pinned inputs."""
from __future__ import annotations
import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))
from scripts.evaluate_m100_calendar import evaluate


def run(manifest_path):
    path = Path(manifest_path)
    raw = path.read_bytes()
    manifest = json.loads(raw)
    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        raise ValueError("supported manifest required")
    groups = manifest.get("competitions")
    if not isinstance(groups, list) or not groups:
        raise ValueError("nonempty competition list required")
    seen, reports = set(), {}
    def load_file(binding):
        if not isinstance(binding, dict) or not isinstance(binding.get("path"), str):
            raise ValueError("file binding required")
        target = (path.parent / binding["path"]).resolve()
        if Path(binding["path"]).is_absolute() or not target.is_relative_to(path.parent.resolve()):
            raise ValueError("input must remain under manifest directory")
        payload = target.read_bytes()
        if hashlib.sha256(payload).hexdigest() != binding.get("sha256"):
            raise ValueError("input hash mismatch: " + binding["path"])
        return json.loads(payload)
    for group in groups:
        if not isinstance(group, dict):
            raise ValueError("competition entry must be object")
        competition = group.get("competition")
        if not isinstance(competition, str) or not competition.strip() or competition in seen:
            raise ValueError("unique competition identity required")
        seen.add(competition)
        bindings = group.get("history")
        if not isinstance(bindings, list) or not bindings:
            raise ValueError("history bindings required")
        history, outcomes = [], []
        for binding in bindings:
            data = load_file(binding)
            history.extend(data["rows"])
            outcomes.extend(data["outcomes"])
        if any(not isinstance(r, dict) or r.get("competition") != competition for r in history + outcomes):
            raise ValueError("cross-competition input rejected")
        market = load_file(group["market"]) if group.get("market") is not None else None
        reports[competition] = evaluate(history, outcomes, market)
    return {"schema_version": 1, "status": "MULTILEAGUE_CALENDAR_DIAGNOSTIC",
            "manifest_sha256": hashlib.sha256(raw).hexdigest(),
            "competitions": reports, "production_ready": False,
            "historical_availability_verified": False, "untouched_holdout": False,
            "interpretation": "Per-competition calendar diagnostics, not verified historical prematch validation. No pooled metric hides competition coverage."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = run(args.manifest)
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps({k: v["evaluated_matches"] for k, v in result["competitions"].items()}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
