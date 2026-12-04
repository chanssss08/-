# Captured ESPN regulation outcome adapter

Run from the repository root:

```sh
python scripts/extract_espn_outcome.py --capture /path/to/capture --input /path/to/archive/input.json --output /path/to/outcome.json
```

The output path must not exist. Supported league mappings are England Premier League, Spain La Liga and Germany Bundesliga. Match namespace, event ID, both kickoff fields, home/away names and supplied team IDs must match exactly. No fuzzy aliases or competition substitution are performed.

The adapter checks receipt URL, retrieval order, current time, raw response length and SHA-256. Both event and competition must explicitly agree on regulation full time with integer period 2. Extra-time, shootout and conflicting status data are rejected; scheduled and live fixtures return `WAITING_FOR_FULL_TIME`, which is not a completed outcome. Duplicate JSON keys and malformed structures are rejected. Source authentication and external timestamps remain unverified.

Score only with the exact preserved runtime that created the archive:

```sh
python scripts/m100_prediction_archive.py score --archive /path/to/archive --outcome /path/to/outcome.json --output /path/to/score.json
```

The scorer audits and recomputes the original forecast before scoring. New adapter code changes the runtime source hash, so running the scorer from an upgraded checkout against an older archive intentionally fails the runtime audit. Do not edit archive source hashes to bypass this check. Use separate output files; never overwrite frozen input, prediction or manifest.

## First prospective cycle

The Levante–Athletic Club archive committed by hash in PR39 was frozen before the scheduled 2026-10-21 18:00 UTC kickoff using source commit `2e59746383c1661c0a47cd9f9454a16d2d9a9d71`. A later ESPN capture at 23:48:04 UTC reported regulation 3–1. Its body SHA-256 is `6faad0fe86c10cdb304a78a598cc8b176787ac8b07955981954b7dd155a9d9dd`.

Local scoring with the preserved runtime passed the archive audit: original home probability 0.602126, log loss 0.5072885532484104, three-class Brier sum 0.23746101165299996. This is one research observation, not proof of calibration, profitability, independent source authentication or untouched validation. Full raw capture and frozen artifacts remain in the user's workspace; this document alone cannot reproduce or independently attest the observation. The Arsenal–Everton archive remains pending its October 24 fixture.
