# M100 P1.9 — make the 34 retained earliest forecasts recoverable on Windows

## Verified existing-repository mismatch

The GitHub registry currently has **15 run registrations, 50 unique
earliest-frozen fixtures, and FOUR original owner runs**.

The separately retained original forecast archive
\`data/matches/m100_durable_frozen_forecasts_index.json\` still contains
**34 byte-addressed earliest forecast bundles covering THREE original
owner runs** (saved in October). The first-confirmed outcome ledger
contains **15 untrusted research result references**, leaving 35
original-owner fixture results unverified in the current inspection.

| Earliest owner run | Unique first-owned fixtures | Prior internally scored | Missing fresh source score | Original source-bundle archive |
| --- | ---: | ---: | ---: | --- |
| 39982369730 | 23 | 15 | 8 | Indexed in Git |
| 40063849151 | 9 | 0 | 9 | Indexed in Git |
| 40148210865 | 2 | 0 | 2 | Indexed in Git |
| 41260381993 | 16 | 0 | 16 | **Not in saved archive** |
| **Total** | **50** | **15** | **35** | **34 original predictions indexed** |

This is a **metadata inspection**, not a claim that the entire retained
archive was rehashed/decoded in the current chat session. The exact
run index SHA-256s and source Git blob hashes are recorded in
\`data/matches/m100_p19_original_owner_recovery_plan_20261111.json\`.
No 90-minute result bytes were newly acquired in this session.

### Actual regression fixed

The older durable archive validator required
\`set(saved_matches)==set(all_current_registered_matches)\`.
Once 16 new matches entered the registry, the existing original 34-byte
archive became **incorrectly unusable for ALL RESTORES**: an immutable
old prediction could not be restored merely because a later freeze had
been added.

This phase separates **archive validity of already retained original
bytes** from **fullness of the currently expanded registry**:

- \`scripts/m100_durable_frozen_forecast_archive.py\` now permits a
  current-registry **partial but internally complete original-owner run
  archive**. It still SHA-checks each original index, manifest,
  input, prediction and original model source ZIP and cross-binds
  each recorded fixture to its earliest registered owner. It rejects
  a partly archived single owner-run.
- An inventory check returns **34 retained / 50 registered; 16 missing**
  rather than pretending all 50 are stored or throwing away the
  34 old originals.
- The full archive \`--verify-only\` gate **exits nonzero** while 16
  original forecasts are missing. The repaired older archives cannot
  be used as proof of a complete new registry or approved production.
- \`scripts/m100_restore_durable_frozen_run.py\` may now safely
  reconstruct the THREE fully saved earlier owner runs (23, 9 and 2
  earliest-owned forecasts) in a new Windows directory, leaving the
  fourth original owner run explicitly missing.
- \`scripts/m100_windows_postmatch_runner.py --owner-registry\` accepts
  exact SHA-bound owner run directories restored from Git, in addition
  to earlier Windows-native \`m100-*\` source directories. It uses the
  registry's chronological **first owner** rather than directory order
  or later repeated forecasts; it never substitutes newer frozen
  probabilities for unavailable earlier forecasts.
- The Windows runner records the exact number of distinct first-owner
  fixture results whose **original local ESPN body, capture receipt,
  frozen forecast and score arithmetic** have been rechecked.
  Partial per-batch results are not combined into an arbitrary hit
  rate or ROI. Missing owner SHA/index/bundles remain explicit.

## Run in Windows, no Actions

Use **fresh** audit/output paths. From the full updated repository:

\`\`\`bat
python -m unittest discover -s tests -p "test_m100_durable_frozen_forecast_archive.py" -v
python -m unittest discover -s tests -p "test_m100_restore_durable_frozen_run.py" -v
python -m unittest discover -s tests -p "test_m100_windows_postmatch_owner_scope.py" -v
\`\`\`

To inspect the original Git saved byte archive:

\`\`\`bat
python scripts/m100_durable_frozen_forecast_archive.py --registry data/matches/m100_forward_freeze_registry.json --existing data/matches/m100_durable_frozen_forecasts_index.json --archive-root data/matches/m100_durable_frozen_forecasts --output data/matches/m100_durable_frozen_forecasts_index.json --verify-only --audit-output data/matches/m100_p19_verify_inventory_20261111.json
\`\`\`

A **nonzero** return code due to the 16 missing latest original
forecasts is expected and MUST NOT be converted to a pass. The
JSON should clearly distinguish byte validity of the old 34 from
the missing current 16.

Restore each preserved earliest-owner run (THREE separate commands,
vary the \`--run-id\` and unique audit report filename):

\`\`\`bat
python scripts/m100_restore_durable_frozen_run.py --registry data/matches/m100_forward_freeze_registry.json --archive-index data/matches/m100_durable_frozen_forecasts_index.json --archive-root data/matches/m100_durable_frozen_forecasts --run-id 39982369730 --output-root p19-restored --audit-output p19-restore-39982369730.json
python scripts/m100_restore_durable_frozen_run.py --registry data/matches/m100_forward_freeze_registry.json --archive-index data/matches/m100_durable_frozen_forecasts_index.json --archive-root data/matches/m100_durable_frozen_forecasts --run-id 40063849151 --output-root p19-restored --audit-output p19-restore-40063849151.json
python scripts/m100_restore_durable_frozen_run.py --registry data/matches/m100_forward_freeze_registry.json --archive-index data/matches/m100_durable_frozen_forecasts_index.json --archive-root data/matches/m100_durable_frozen_forecasts --run-id 40148210865 --output-root p19-restored --audit-output p19-restore-40148210865.json
\`\`\`

Attempt fresh source-evidence replay ONLY when an original source
capture is appropriate and the local machine can actually reach the
provider:

\`\`\`bat
python scripts/m100_windows_postmatch_runner.py --evidence-root p19-restored --owner-registry data/matches/m100_forward_freeze_registry.json --output-root p19-source-review --max-batches 40
\`\`\`

This last step requires obtaining authentic, retained source-response
bytes; it cannot be emulated by this text chat. The review will still
show missing original run **41260381993**, unless its real earliest
original index and all 16 byte-exact forecast bundles are recovered.
Never use one of the later 2026-11-01 duplicate forecasts to fill it.

## Evidence and safety

The P1.9 source changes and regression tests were committed and
statically checked via GitHub. **The full private checkout Windows
test run, full old 34-byte source re-decode, new ESPN source capture,
and whole 50-case score replay were NOT performed here**.
No new verified win rate, bookmaker edge, live model improvement,
independent publisher timestamp or final 1X2/OU/handicap conclusion
may be inferred from code-only changes.

No GitHub Actions usage, starting-lineup requirement or forecast
weight changes. \`NO_CALL\` and \`production_ready=False\` remain.
