# M100 prediction archive

The research archive binds an input envelope, prediction and local Python source
hashes. It has a distinct `m100_historical_xg_research` scope. Legacy M99 provenance
does not validate this archive.

```text
python scripts/m100_prediction_archive.py freeze --input upcoming.json --output-root captures/predictions --model-commit-sha COMMIT
python scripts/m100_prediction_archive.py audit --archive captures/predictions/m100-ID
python scripts/m100_prediction_archive.py score --archive captures/predictions/m100-ID --outcome completed.json --output new-score.json
```

Omit `analysis_at_utc` from the input: freeze sets it from the execution clock.
The input must produce a successful M100 research prediction, and calculation
must finish before kickoff. Each execution publishes a new directory only after
all files are written. No existing prediction is replaced. Keep the exact runtime
source snapshot to reproduce an archive; changes to source bytes block replay.
The supplied commit is a declaration, not proof that the files equal that commit.

Audit checks model identity, source and payload hashes, fixture/time bindings and
recomputed prediction. Local clocks and editable manifests cannot establish
external timestamp authenticity. Research output remains NO_CALL and cannot
open the production gate.

Scoring requires a separate outcome with exact match ID, competition, home/away
team names, matching timezone-aware kickoff, `completed: true`, integer final
goals, source URL, raw-body SHA-256 and retrieval time after kickoff. It rejects
future retrieval times and does not edit the archive. The output pins the outcome
and archive manifest and reports log loss, three-class Brier and top-choice
correctness. It does not authenticate the declared result source or prove an
untouched holdout. Outcome retrieval/verification automation and the dedicated
M100 release gate are subsequent integration requirements.

## M100 release gate

For M100 versions, `python scripts/validate_release_gate.py` rebuilds the public
release report directly from `data/matches/m100_evidence_index.json`. It does not
accept legacy full_m99_engine reports as M100 validation. Missing evidence is a
closed gate with explicit blockers, while successful report generation exits 0.

The index has schema_version 1, model_scope `m100_historical_xg_research`, a unique
nonempty planned_match_ids list, and entries containing relative archive paths
and optional relative outcome JSON paths. Paths must remain under data/matches.
Every archive is re-audited with the exact source snapshot; outcomes are scored
from raw records. Missing predictions, duplicate/unplanned IDs and pending
outcomes are reported. Supplied authentication flags are never trusted.

External timestamp verification, independent source authentication, an untouched
predeclared protocol, calibration/market validation and injury/lineup effects or
validated ablation remain unsatisfied. The current gate cannot authenticate those
properties and stays closed even when all structural archive checks pass.
