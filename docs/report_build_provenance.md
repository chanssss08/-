# Rebuild the full diagnostic report set with byte-level provenance

The odds importer ran while audit code was updated, then rebased its generated
reports onto newer code. Although its 40/40-source recovery succeeded, committed
quality/feature reports still used the older schema. The integrated rebuild also
omitted over/under, handicap, timestamp and prediction-provenance audits.

The main-only rebuild now uses full checkout history, fast-forward synchronization,
all tests, and all sixteen report generators, then commits the report set with
`report_build_manifest.json`. It runs for relevant code changes and after successful
main-branch odds/xG import workflows. Developer branches cannot write reports.

The manifest records the build's Git revision and SHA-256 maps for Python source,
raw inputs/configuration/correction manifests, and all generated report JSON objects.
Its verifier checks bytes and the file sets, and fails for missing or invalid report
objects. It runs before publication and after rebasing; changes to inputs or code
therefore stop publication instead of silently combining stale reports with new code.
Documentation-only changes can rebase without invalidating identical code/input bytes.

These hashes prove consistency with recorded bytes, not historical availability,
external timestamp authenticity, model validity or production approval. A rebuilt
release report is expected to remain PRODUCTION_GATE_CLOSED while required real
pre-match evidence and untouched full-engine validation are missing.
