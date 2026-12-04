# M100 screenshot-only match card identity (research guard)

This branch adds `match_card_audit.audit_match_cards(cards, fixture_index, analysis_at_utc=..., aliases=...)` and an **optional**, fail-closed M100 input pair:

- `screenshot_match_card`: exactly `match_code`, `competition`, `home_team`, `away_team` as text. **No** screenshot rankings, odds, handicap, totals, kickoff timestamps, scores, percentages or live-score values are eligible. Extra fields are rejected.
- `fixture_evidence_index`: independently acquired source fixture index schema 1, with original provider fixture IDs, fixture times, a dated source-index collection, and receipt-linked observations.
- `screenshot_aliases`: explicit, reviewable local-to-provider label translations. They are not independently verified identity mappings and cannot confer independent source consensus.

## As-of / provenance rules

The index collection instant and at least one fixture raw-receipt-linked observation must be on/before `analysis_at_utc` and before provider kickoff; provider kickoff must be after the analysis time. A later capture may **not** be used to claim an earlier prediction was verified. The exact fixture ID, teams, competition, home/away order and kickoff must also match the M100 target. Duplicate matching source rows are not arbitrarily chosen. Uncovered leagues remain `UNVERIFIED`, rather than being declared canceled, absent or wrongly matched.

The audit checks source receipt **hash syntax and time declarations**, not a trusted publisher signature or actual raw bytes; independent capture authentication remains a separate requirement. Two similarly named websites or an alias table do not amount to verified independent source consensus.

If either optional screenshot field is used and matching fails, M100 returns `BLOCKED_SCREENSHOT_FIXTURE_IDENTITY`, no published historical research probabilities for that screenshot-linked output, no market comparison, and `NO_CALL`. A structurally matched card remains research-only and does not open production gates. Analyses without screenshot-card inputs retain their prior behavior. The no-starting-XI policy remains unchanged; injuries may be audited separately where traceable.

## Current 2026-10-24 match-card batch

For Saturday 005–011 screenshot input, six European matchups can be located in the existing ESPN forward fixture index by **declared** bilingual aliases as a separate matching exercise. The Australian 005 fixture is outside the presently captured ESPN leagues and must stay `UNVERIFIED` until a separate eligible fixture source is obtained. The committed index was collected starting **2026-10-24 08:41 UTC** (16:41 Beijing time). It **cannot** validate a prediction claimed to have been verified at the screenshot's earlier 16:10 Beijing time. Source identity and independent confirmation remain unverified for every match. Odds and opening/closing lines remain unverified unless supplied through the separate raw-market evidence audits.

## Scope / operational outcome

This patch adds a fixture safety guard and integration tests, **not** a new calibrated probability model, market-source acquisition, source-authentication certificate, ROI evidence or M100 production approval. No training weights or historical probabilities are silently changed. The existing forward research cohort and its incomplete outcomes remain subject to the M100 release gate.


## Byte-bound fixture source upgrade (24 Oct, follow-up)

Research callers can now provide `fixture_raw_bundles`: a mapping from the
existing `observations[].raw_capture_dir` reference to the **unmodified**
`receipt_base64` and `response_base64` bytes. Set
`require_fixture_raw_bytes: true` in the M100 envelope to reject card
matches for which this evidence is absent, altered or stale. The equivalent
standalone audit arguments are `raw_capture_bundles` and
`require_raw_fixture_bytes=True`. Existing diagnostic callers that do not
opt in retain their prior behavior, but their audit explicitly reports
`fixture_raw_bytes_verified_count: 0` and cannot claim raw verification.

The verification recomputes both hashes against the indexed observation,
enforces strict canonical bounded base64, checks original receipt time against
the analysis cutoff and the provider kickoff, and runs the existing ESPN
scoreboard extractor over the **original response and receipt**. It verifies
the exact match ID, competition, kickoff, source-side team IDs and home/away
names from the parsed original bytes. Missing provider IDs, wrong origin,
mutated data and mismatched fixture details fail closed. Parsed bookmaking
prices are *not* adopted from screenshot or inferred from a feed's
`close` label. Future captures cannot validate earlier analysis.

This closes a specific integrity gap: the former check confirmed only
64-character hash syntax in the index and did not recompute a hash against
actual source bytes. **Byte binding does not authenticate the remote publisher,
its clock, source independence, the historical availability of xG, injury
models or a M100 production recommendation.** The strict gate remains
optional until the raw archive bytes are made available in the analysis
environment; the league and match coverage has not silently increased.


## Automatic source-integrity enforcement in GitHub Actions

The 8-hourly `m100-forward-fixtures.yml` capture pipeline now audits
**all locally retained fixture source captures** before publishing its
observation index or dispatching the downstream research freeze. The
`scripts/audit_forward_fixture_source_bytes.py` CLI reopens each archived
`receipt.json` and `response.bin`, verifies both recorded SHA-256 hashes,
reuses the ESPN scheduled-event extractor, and checks each fixture's
match ID, kickoff, competition and source-side home/away team identifiers
against its original raw bytes. The original-archive audit file
`data/matches/m100_forward_fixture_raw_audit.json` is committed alongside
the forward index, both referencing the same captured run. A missing or
tampered source file produces a **nonzero process exit** and prevents the
index from being published. Original bytes remain a 90-day GitHub
workflow artifact, not an evergreen repository source archive.

This makes the integrity check operational rather than a caller-only option.
It does not magically provide a second independent provider or prove the
remote clock/source identity. The report explicitly keeps
`provider_authenticated: false`, `production_ready: false`.
The existing historical rollout, release-blocker logic and no-starting-XI
policy remain unchanged.
