# Shared-team goal candidate

`research_crosscompetition.forecast(rows, target, league_strength=False, use_domestic_xg=False, use_european_xg=False)` estimates a fixed shrinkage Poisson research model sharing ESPN team identities across domestic and European competitions. It uses competition-specific home/away rates and shared attack/concession factors. Default inputs are regulation goals. Optional flags independently select observed domestic or UEFA xG. It is not called by the live M100 entry.

Only records strictly before the target calendar date are used. Target outcomes are forbidden, duplicate matches and invalid goals rejected, at least 50 prior matches and three per target team are required, and the target competition needs ten prior records. Shrinkage exposure 8 and 50 damped updates are fixed before this experiment. Unknown competitions or teams return blocked results. Explicit input hashes permit reproducing each forecast's historical record selection.

## Actual exploratory ablation

Current local captures supply 929 unique domestic regulation results from 30 of 36 teams' historical schedules. Six teams remain unresolved; some supported schedules are partial (for example Swiss schedules returned only seven records). League-wide coverage is not established. Historical requested-season and event-season fields are checked independently of the API's current top-level season. All acquisition timestamps remain current.

On 76 common European fixtures dated from 2026-01-01, calendar forecasts using only European results produced Brier 0.574168 and log loss 0.966475. Adding the available domestic results produced Brier 0.581036 and log loss 0.974937. The added domestic data did not improve this experiment; no promotion follows.

## Optional penalized league strength

With `league_strength=True`, membership is inferred only from strictly prior domestic fixture records (competition IDs of the form `eng.1`). Conflicting historical memberships block the candidate; missing target-team membership also blocks it. No current profile default league is substituted for a historical fixture. The rate multiplier is `exp(strength(team_league)-strength(opponent_league))`. Same-league games cancel this factor. Cross-league goal residuals fit log strengths with quadratic penalty 10, damped diagonal Newton steps of 0.25, 50 iterations, and a fixed [-1,1] bound. Other records still inform team factors; observations without both league identities do not fit league strengths.

On 57 common available fixtures, euro-only Brier was 0.589844, combined domestic/euro 0.601277, and league-strength 0.589944. Log losses were 0.988786, 1.003504 and 0.987995. Nineteen fixtures were excluded for insufficient historical league membership. The league variant improved the naive combined candidate but did not clearly improve euro-only forecasts. These are exploratory comparisons on inspected data; no candidate is promoted and the difference is not a significance result.

This comparison lacks complete domestic coverage, measured European xG, player effects, authenticated historical prematch feature times, market comparison or untouched holdout. The experiment is not equivalent to a validated cross-league xG model. Pending work includes stronger league/team identity evidence, complete competition coverage and fresh temporal evaluation.

## Reproduce from pinned inputs

Run `python scripts/evaluate_crosscompetition.py --manifest /path/to/manifest.json --output /path/to/new-report.json`. The output must not exist. The manifest requires schema_version 1, canonical evaluation_from, and domestic/european bindings with relative path, rows_key and sha256. Input paths must stay inside the manifest directory. Files are verified before evaluation; duplicate match IDs across both inputs fail. Each candidate is evaluated on the same common cases and all excluded fixture statuses remain in the report. Zero common coverage produces null metrics rather than a misleading score or division by zero.

Example binding shape: `{"path":"domestic.json","rows_key":"rows","sha256":"<64-hex-file-sha256>"}`. The European capture uses rows_key `regulation_rows`. Reports record the manifest hash, both bindings and hashes of the candidate, score-matrix model and evaluator source. Current source receipt times are never changed by this calendar diagnostic. The local pinned-input replay reproduced all 57 cases, 19 exclusions and all summary metrics exactly.

## Measured domestic xG experiment

`use_domestic_xg=True` requires explicit home/away xG for every selected domestic record, plus a measured_source containing matching values/date and the original receipt time/body hash. Missing or inconsistent xG fails; regulation goals are never silently substituted for missing measured xG. Prior-date filtering happens before feature selection. European records still supply goals, so this is a mixed measurement research candidate, not measured European xG coverage.

The actual calendar identity bridge matched 381 domestic fixtures across five leagues by explicit aliases, competition, date and sides, then checked separate source goals. Three eligible-league fixtures remained unmatched; 545 fixtures belonged to unsupported leagues. Both source records and their original receipt times are retained. Calendar and score agreement do not authenticate kickoff timezone or provider independence.

On 15 fixtures common to four variants, euro-only / matched-domestic-goals / matched-domestic-xG / matched-xG-plus-league-strength Brier values were 0.599356 / 0.595561 / 0.638724 / 0.560133; log losses were 1.004422 / 0.997667 / 1.058356 / 0.947331. Sixty-one fixtures were excluded because of unavailable historical membership or coverage. This small, selected, inspected subset does not justify promotion, and it cannot be directly compared to the earlier 57-case scores. Future untouched validation and broader source coverage remain required.

The pinned-input evaluator supports this exact four-way experiment with manifest `experiment: "domestic_xg"` and `domestic_format: "joined_xg"`. The domestic binding points to the bridge's rows array; its result_source and measured_source are retained. `flat_rows` remains supported. Unknown experiment/input formats fail rather than selecting a candidate implicitly. The actual CLI replay reproduced all 15 prediction cases and metrics; it adds dates to the same 61 excluded fixture statuses.

The three unmatched French fixtures are Metz–Lille, Nantes–Lyon and Nice–Lens. Their source calendar dates disagree by one or two days. Club reports for Metz–Lille (LOSC, February 6) and Nice–Lens (Lens, May 2) support the ESPN dates; the measured source dates are February 8 and May 3 respectively. These rows remain excluded. A generic nearest-date join would hide that disagreement and is not implemented. Historical calendar diagnostics using the uncorrected full French source must retain this date-quality limitation.

## Observed domestic and UEFA xG factorial comparison

`use_european_xg=True` requires a UEFA competition ID and explicit observed xG
with a matching source value, date, receipt time and raw hash for every selected
European row. Missing observations fail; goals are never a fallback. Future or
same-date rows are excluded before measurement selection. Counts of measured
domestic and European rows are reported separately. Fractional xG observations
are exploratory rate-estimation inputs, not integer goal outcomes or independently
authenticated truth. Regulation results remain the forecast scoring labels.

Manifest `experiment: "two_source_xg"` selects a fixed four-way comparison:
all goals, domestic xG only, European xG only, both xG. All four use exactly the
same domestic and European records and common target cases; the league-strength
membership restriction is not added to this primary factorial comparison.
Use `european_format: "joined_xg"` for the reconciled bridge's `rows` array.
The loader requires explicit fixture/score reconciliation, consistent result IDs,
dates and separate goals before flattening observed xG into the candidate input.
It does not turn those declarations into source-independence authentication.

The actual pinned corpus contains 381 domestic xG matches and 101 reviewed UEFA
regulation fixtures with observed xG. From 2026-01-01 there are 34 common scored
cases and ten excluded for insufficient prior history. Results:

| Measurement | Brier | Log loss | Top-choice accuracy |
|---|---:|---:|---:|
| All goals | 0.587193 | 0.985983 | 50.00% |
| Domestic xG only | 0.613927 | 1.023483 | 47.06% |
| European xG only | 0.589922 | 0.990240 | 55.88% |
| Both xG | 0.617306 | 1.029555 | 58.82% |

Lower Brier and log loss are better. Observed xG did not improve either probability
score here; the higher top-choice accuracy does not establish better calibrated
probabilities. No candidate is promoted. This is an inspected, selected subset,
not an untouched or historically available prematch sample, and has no market
comparison. These 34-case metrics cannot be compared directly to earlier 15- or
57-case experiments with different coverage. The live engine and frozen runtime
are unchanged; the guarded cross-competition entry still defaults to goal-based
European observations.
