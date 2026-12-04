# Archive coverage is separate from pre-match feature availability

The previous feature report put all archived Understat target-match xG and
untimestamped market quotes under `pre_match_feature_groups` with AVAILABLE
status. Value presence and fixture join coverage do not establish when a field
became available. Target-match Understat xG is a completed-match measurement.

Report schema 2 retains those raw counts and per-source details under
`archived_feature_groups`. `pre_match_feature_groups` now contains only
conservative availability statements: target xG is POST_MATCH_MEASUREMENT_ONLY,
other present features are NOT_VERIFIED_FOR_PREMATCH, and absent groups remain
NOT_AVAILABLE. Verified pre-match complete_rows and coverage are zero because
this script has no field-level availability attestation. Archived counts remain
visible as archived_complete_rows/archived_coverage; no values are discarded.

Consumers needing descriptive raw coverage must migrate to archived_feature_groups.
Release evaluation still reads pre_match_feature_groups, preventing archive-only
evidence from satisfying its AVAILABLE check. Separate strictly-prior-match rolling
xG diagnostics are useful candidates but do not prove timestamp availability or
complete model validation. Real provider integration or a separately validated
feature-ablation model remains future work; this change adds no fabricated inputs.
