#!/usr/bin/env python3
"""Generate conservative team-name alias candidates for human review; never auto-merge."""
from __future__ import annotations
import json
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/matches/openfootball_2018_2025.jsonl"
OUT = ROOT / "data/matches/team_alias_candidates.json"
SUFFIXES = (
    " football club", " fc", " cf", " f c", " a f c", " s a d", " srl",
    " 1901", " 1909", " 1913", " 1846", " 1903", " 1907", " 1910",
)
PREFIXES = ("fc ", "afc ", "club ")

def normalize(name: str) -> str:
    value = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    value = value.replace("&", " and ")
    value = re.sub(r"[^a-z0-9]+", " ", value).strip()
    changed = True
    while changed:
        changed = False
        for suffix in SUFFIXES:
            if value.endswith(suffix):
                value = value[:-len(suffix)].strip()
                changed = True
        for prefix in PREFIXES:
            if value.startswith(prefix):
                value = value[len(prefix):].strip()
                changed = True
    return value

def main() -> int:
    if not DATA.exists():
        raise SystemExit("Missing imported JSONL dataset")
    names = set()
    with DATA.open(encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            for key in ("home_team", "away_team"):
                name = row.get(key)
                if isinstance(name, str) and name.strip():
                    names.add(name.strip())
    buckets = defaultdict(list)
    for name in sorted(names):
        key = normalize(name)
        if key:
            buckets[key].append(name)
    candidates = []
    for key, variants in sorted(buckets.items()):
        if len(variants) > 1:
            candidates.append({
                "normalized_key": key,
                "variants": variants,
                "review_required": True,
                "note": "Candidate only: verify club identity and time period before mapping; do not auto-merge.",
            })
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "unique_raw_team_names": len(names),
        "normalized_name_groups": len(buckets),
        "candidate_groups": len(candidates),
        "candidate_variant_names": sum(len(x["variants"]) for x in candidates),
        "automatic_merges_performed": 0,
        "candidates": candidates,
        "status": "MANUAL_REVIEW_REQUIRED" if candidates else "NO_CANDIDATES",
        "interpretation": "Name normalization is only a candidate generator. Historical rebrands, reserve teams, and similarly named clubs must not be merged without verified identity.",
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("status", "unique_raw_team_names", "normalized_name_groups", "candidate_groups", "candidate_variant_names", "automatic_merges_performed")}, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
