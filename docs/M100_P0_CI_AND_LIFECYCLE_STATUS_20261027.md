# M100 P0 update: lifecycle freshness and Actions pre-run failures (2026-10-27)

## Source inspection, not a production declaration

On the default branch the published `data/matches/m100_forward_pending_lifecycle.json`
was evaluated at `2026-10-25T07:38:25.879177+00:00`. Its originally declared
34 unique fixtures comprise 15 internally scored **not externally authenticated**
and 19 `NOT_KICKED_OFF` **as of that old report clock**. Reclassifying only
scheduling windows at `2026-10-26T16:26:00Z` (2026-10-27 00:26 in China)
shows **17 previously not-started fixtures already past kickoff+2h** and
**2 not yet kicked off**. Those 17 are due to retrieve and verify original
90-minute outcome evidence. They are NOT asserted to have valid final scores.

### Implemented now

- `scripts/m100_forward_lifecycle_freshness.py` refuses duplicate fixture IDs,
  inconsistent cohort totals, incorrect kickoff+2h guards, time paradoxes and
  any source report claiming production release.
- A read-only audit records original snapshot age, all due IDs and remaining
  not-yet-started fixtures. It never fabricates a score or rewrites a forecast.
- `--strict-overdue` can return exit code 2 if raw score rechecks remain due.
  The normal scheduled postmatch workflow generates a **non-strict** report so
  that normal pending results do not masquerade as regression failures.
- `.github/workflows/m100-forward-postmatch.yml` now runs the audit after
  the first-freeze lifecycle builder, stores an artifact, and commits a current
  `data/matches/m100_forward_lifecycle_freshness.json` when the entire
  publish gate succeeds.
- `tests/fixtures/m100_forward_lifecycle_snapshot_20261025.json` freezes the
  originally observed 34-fixture report for reproducible regression tests.
  Tests never depend on the mutable latest report as a fixture.

### Actual GitHub Actions blocker

Latest inspected GitHub Actions run
`40360523246` (2026-10-26 16:35 UTC) has a failed
`offline-source-and-scoring-regression` job (ID `121704393368`)
with **runner_id=0, runner_name='', and steps=[]**; its dependent
postmatch job is skipped. Another recent `regression-and-gate` job
(`40360414045`) also failed. An earlier job's log endpoint returned a
missing/blob-not-found error. These observations mean the workflows have not
actually run any Python steps. They do NOT identify a confirmed root cause:
runner provisioning, billing, permissions and platform issues remain distinct
possible explanations. It is incorrect to report either a code-level test
failure or successful CI from this record. The runner/account-level blocker
must be resolved before the automatic report can refresh.

### Verification and release status

- Local isolated prototype and existing lifecycle regression suites:
  8 + 17 = 25 targeted tests passed; workflow YAML structure validated locally.
  These checks cannot substitute for a successful GitHub Actions run of the
  exact remote tree.
- Full local suite was attempted but exceeded the command timeout; no full-suite
  pass is asserted for this update.
- Nothing here independently authenticates raw ESPN publisher receipt clocks,
  bookmaker opening/latest quotes, frozen forecast provenance, or final 90min
  outcomes. The official accuracy field stays absent/unauthorized,
  `NO_CALL` and `production_ready=false` stay in force.

## Acceptance next steps

1. Confirm a GitHub-hosted job has nonempty steps and a real runner, then
   re-run the forward postmatch workflow against the latest default branch.
2. Ensure the 17 due fixture IDs are all processed via original source receipts
   without substituting later forecasts; every unavailable receipt remains
   individually unresolved.
3. Recompute the complete earliest-freeze scorecard and verify original
   frozen data/raw score bytes; do not report partial-cohort accuracy.
4. Continue the independent future sample and authenticated market/xG
   capture before considering production approval.
