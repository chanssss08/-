# M100.0.0 research entry

```text
python analyze_m100.py --input envelope.json --output new-result.json
```

The output file must not already exist. Exit 0 means research calculation
succeeded, 1 means historical forecasting was blocked, and 2 means input/output
error. None of these codes authorizes a betting recommendation.

The envelope contains `target`, `history`, `analysis_at_utc`, optional
`history_config`, `source_claims`, `source_max_age_seconds`, `market_quotes` and
`market_policy`. See the synthetic envelope in `tests/test_m100_engine.py` for
the exact schema; example providers and hashes are not real evidence.

The research target uses canonical `match_id`, `competition`, `home_team`,
`away_team`, and timezone-aware `kickoff_utc`. Source reconciliation additionally
uses `competition_id`, `home_team_id` and `away_team_id`. Caller-defined IDs need
an explicit mapping across providers; the tool does not fuzzy-merge team names.

## Source claims

Claims bind one field value to provider/upstream declarations, a source URL,
raw-body hash, source pointer, observed/retrieved times and `value_sha256` (use
`source_reconciliation.claim_sha256`). Supported fields are fixture IDs/kickoff
and `availability:TEAM_ID:PLAYER_ID`. Availability values are explicit statuses
OUT, DOUBTFUL, AVAILABLE, SUSPENDED or UNREGISTERED, not an absent-player default.

The latest snapshot per provider is selected. Conflicting same-time claims,
contradictory sources and a provider claiming multiple upstream groups remain
visible. Two sites with one declared upstream group count once. Even consistent
declarations from two groups are not authenticated independent evidence.

## Historical forecast and market comparison

`research_forecast` calculates solely from eligible prior measured xG, using
venue attack/defence rates and fixed shrinkage. It exposes data age and sample
counts. Score matrices use 0–30 goals per side to reduce high-mean truncation.

`market_quotes` uses the existing full-time decimal 1X2/AH/totals schema and
strict time audits. At least two allowed bookmakers are required; unknown quote
times or periods do not inherit local acquisition time. Missing market data
blocks comparison but does not manufacture or alter the historical forecast.

### Optional raw-byte market timeline cross-check

If the input includes `market_timeline` for 1X2, Asian handicap, or totals,
M100 checks each bookmaker's latest observed, raw-byte-bound price against the
same bookmaker in the ordinary `market_quotes` audit. Identity, declared main
line, decimal prices, retrieval time, observation time and source URL must
agree. An invalid timeline, unmatched company, duplicated main line, or
conflicting price suppresses **only that market's research comparison** (the
historical xG forecast remains unchanged). When an entirely invalid timeline
envelope is provided, all market comparisons are suppressed.

No `market_timeline` means legacy unauthenticated research comparisons remain
available but are **not** certified or production-ready. This cross-check is an
additional offline consistency guard; even a matching archived JSON snapshot
cannot authenticate its publisher, timestamp, or an actual opening/closing price.

For valid prices the report separately shows model-minus-market 1X2 differences
and five-way quarter-line settlement distributions (win, half-win, push,
half-loss, loss). Theoretical per-unit model returns are not realized ROI and
are not independently validated value signals. There is no automatic probability
blend or recommendation from a positive theoretical return.

The historical forecast also reports a 14-day **venue-only fixture-congestion diagnostic** for each team. It counts eligible same-competition home/away venue samples only; cross-competition matches, travel and injury interactions are unavailable. This diagnostic does not reweight xG, probabilities or recommendations.\n\nThe top-level recommendation remains NO_CALL and production readiness false
until separate source, calibration and untouched evaluation requirements are
met. Model probability rankings remain visible inside `research_forecast`.
Injury and lineup effects are reported as not estimated, rather than assigning
handwritten coefficients.

## Current-history capture

```text
python scripts/capture_understat_history.py --league-code EPL --season 2026 --competition england_premier_league --output-dir captures --history-output new-history.json
```

This uses the public league page's AJAX request profile. It preserves compressed
raw response bytes, verifies their hash, performs bounded gzip decoding and
extracts completed matches only. Current receipt time becomes current history
availability. It does not create historical pre-kickoff availability attestations.

## Public API migration

`engine.analyze_m100(envelope)` and `engine.MODEL.predict(envelope)` accept the
new target/history schema. `engine.analyze(match, ...)` retains the strict legacy
pre-match record contract. MODEL.predict rejects mixed match/target envelopes.
Both paths share M100.0.0 and retain a closed production gate. Historical model
market weight is zero; the legacy diagnostic blend remains unchanged.

## Calendar diagnostic

`python scripts/evaluate_m100_calendar.py --history history1.json history2.json --market market.json --output new-evaluation.json`

Inputs separate measured xG from actual-score outcomes. Each date is forecast
before its records enter subsequent history. This does not certify historical
availability or frozen predictions. See M100_CALENDAR_EVALUATION.md.


## Optional draft-selection consistency guard (2026-11-04)

M100 still does not produce an authorized betting selection. Callers may pass
an *unverified draft* alongside the research envelope for transparent logical
checks; the draft is never used as an xG feature, bookmaker quote, or
probability weight.

\`\`\`json
{
  "draft_selections": {
    "primary_1x2": "A",
    "asian_handicap": {"side": "home", "line": 0.5},
    "totals": {"side": "over", "line": 2.5},
    "score_picks": ["1-2", "0-2"]
  }
}
\`\`\`

This example reports \`PRIMARY_1X2_AH_HARD_CONFLICT\`: an away win and
home +0.5 cannot both settle as wins. Other combinations, including a
home win and away +1.5, can coexist and are not labeled hard conflicts.

The output key \`draft_selection_audit\` has \`status\`, \`flags\`,
\`model_generated: false\`, \`recommendation_authorized: false\` and
\`weights_modified: false\`. A \`CHECKED\` result means only that the listed
logical conflicts were not detected, *not* that the bets are good or that
model calibration has passed. Invalid proposed selections yield \`REJECT\`.
This guard does not alter \`research_forecast\` or open the production gate.
See [review audit details](REVIEW_CONSISTENCY.md).


### Descriptive score-matrix support (no betting authority)

When `draft_selections` is supplied and independent research history passes
all existing gates, `draft_selection_audit.research_model_support` now
projects the **same** validated 0–30 goal score matrix used by M100 onto:

- the selected 1X2 outcome mass;
- selected Asian handicap and totals five-way settlement masses
  (`WIN`, `HALF_WIN`, `PUSH`, `HALF_LOSS`, `LOSS`);
- the joint probability mass where 1X2, handicap and totals could all
  settle positively on the **same scoreline**;
- the combined probability of distinct proposed exact score scenarios.

Missing markets remain missing; no market odds are invented. Score scenarios
are deduplicated by strict validation, not counted repeatedly. Contradictory
selections expose zero joint positive mass without changing predicted xG.
The module does not convert these uncalibrated diagnostics into confidence,
staking recommendations, or a production release. A blocked historical
forecast yields no score-matrix support.


### Optional cross-competition schedule congestion (2026-11-04)

The legacy historical-xG core only sees league and venue samples. The optional
`schedule_history` input now permits a **separate, descriptive** cross-competition
rest audit when a target includes stable `home_team_id`, `away_team_id`, a
`match_id` and timezone-aware `kickoff_utc`.

Every provided prior completed fixture requires:

```json
{
  "match_id": "past-match-id",
  "competition_id": "cup",
  "home_team_id": "id-home",
  "away_team_id": "id-away",
  "kickoff_utc": "2026-11-01T18:00:00Z",
  "finished_at_utc": "2026-11-01T19:55:00Z",
  "available_at_utc": "2026-11-01T20:10:00Z",
  "completed": true,
  "source_url": "https://source.example/past-match",
  "source_body_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
}
```

The example source URL and hash are placeholders, **not evidence**. Real inputs
must be bound to retrieved source bodies and the actual receipt time. The audit
rejects duplicate fixture IDs, the target match itself, future/unavailable
matches, invalid clocks and unverifiable source-binding declarations. Source
hashes do not authenticate the publisher or verify complete schedule coverage.

`schedule_congestion_audit` exposes observed match counts over 7/14/21 days,
hours since the last known full-time whistle, and observed consecutive away
matches for both teams. It intentionally does not label missing matches as a
rested team or infer travel distance from away streaks. A 72-hour rest flag
is descriptive and uncalibrated. There is **no fatigue/fixture weight**, no
starting-lineup dependency, and no effect on probabilities, score matrix,
market comparisons, or the top-level NO_CALL/release gates.

If the independent xG research forecast is blocked, the schedule output is
`FORECAST_UNAVAILABLE`; if supplied schedule evidence is invalid, the
audit is `REJECT` and a blocker is added. Neither path invents schedule data.


### Genuine raw scoreboard acquisition for cross-competition schedule (next stage)

The schedule module now has a real-source collection route, not just manual
match rows:

```powershell
python scripts/capture_espn_schedule_history.py --target-file fixture.json --league eng.1 --league uefa.champions --window-days 14 --capture-root captures/espn-schedule --output schedule-observed-20261104.json
```

This works on Windows (PowerShell) and GitHub Actions with network permission.
The operator supplies the actual league-code list for each competition. The
target JSON requires **ESPN-namespace** stable IDs, for example:

```json
{
  "match_id": "espn:eng.1:REAL_EVENT_ID",
  "team_id_namespace": "espn",
  "home_team_id": "ESPN_NUMERIC_ID",
  "away_team_id": "ESPN_NUMERIC_ID",
  "kickoff_utc": "2026-11-08T16:30:00Z"
}
```

The example values marked `REAL_EVENT_ID` and `ESPN_NUMERIC_ID` are placeholders,
not evidence. Use actual event/team identifiers sourced from the independently
checked fixture index. Do **not** map Understat team IDs to ESPN IDs by merely
assuming numeric IDs mean the same club.

The collector reuses `scripts/capture_source_snapshot.py`, preserving
`response.bin` and `receipt.json` for each requested league-date. It
validates the ESPN endpoint, provider identity, receipt clock, body hash,
duplicate JSON keys, competition and home/away team IDs, and explicitly
completed regulation time. It rejects post-cutoff sources and refuses to
write an output to an existing filename.

The result file contains a `schedule_history` array that may be supplied to
`m100_engine.analyze` **only with an identically ESPN-ID-namespaced target**
and valid previously eligible measured xG. No lineup input is needed.

Because ESPN's full-time snapshot typically lacks the exact final whistle,
the adapter writes `completed_observed_at_utc`, **not**
`finished_at_utc`. Rest output is therefore a *lower bound* if the last
match has only a scoreboard receipt. `rest_hours_since_last_known_full_time`
remains null and a short-rest flag is *not* inferred. A near-24-hour lower
bound does not prove that actual rest was short. Multi-league gaps are
reported individually; neither all successful requests nor empty observed
matches certify schedule completeness.

This is source-acquisition *capability*, not a claim that a new live dataset
has been fetched or that score predictions were improved. Publisher identity
and actual original publication times are not independently attested; the
production gate and NO_CALL remain unchanged.


### Prospective schedule-batch capture and Windows offline acceptance

Run this against a **currently future** ESPN fixture index. All league/date
source HTTP responses are shared among selected target fixtures; the collector
never repeats the entire source acquisition per match:

~~~powershell
python scripts/m100_batch_schedule_capture.py --fixture-index data/matches/m100_forward_fixture_index.json --league eng.1 --league ger.1 --league esp.1 --league ita.1 --league fra.1 --league uefa.champions --league uefa.europa --window-days 7 --max-fixtures 12 --capture-root captures/schedule --output reports/m100_schedule_batch.json
~~~

Source acquisition is only possible for a fixture observed before kickoff and
at least two hours away when selected. The output is descriptive and research
only; no prediction or fatigue weight is updated. An old fixture index returns
`NO_UPCOMING_FIXTURES_WITH_ELIGIBLE_PREMATCH_LEAD` with zero new capture,
rather than filling gaps with historical scores or fictional rest.
The schedule workflow also runs as a separate, non-blocking GitHub job when
the forward research freeze workflow is dispatched on a current index. Original
source bytes and receipts are stored as short-retention Actions artifacts
rather than silently treated as authenticated database records.

When GitHub Actions runners are unavailable, run the software acceptance
locally with **no network/API quotas**, on Windows PowerShell:

~~~powershell
python scripts/m100_schedule_offline_acceptance.py --report reports/m100_schedule_offline_20261104.json
~~~

This compiles all M100 schedule/review entry files and runs the core historical
model, engine, caller-draft, cross-competition, capture, batch and original-byte
extraction tests. A green result means software checks passed **only**: it
does not authenticate upstream publisher timestamps, establish match-outcome
coverage, open the production gate or validate forecast accuracy.

**As-of 2026-11-04 06:00 UTC**, the last committed fixture index was captured
on 2026-11-01 and its 31 kickoff instants ranged from 2026-11-01 to
2026-11-02; it contains **zero remaining future targets** at that cutoff.
No new prospective schedule set can be legitimately reported until a fresh
fixture-source index is captured. GitHub Actions runs at this time have been
seen ending within seconds with failed jobs but no runner step logs, so
software regression success has **not** been verified by those CI runs.
The local offline test script is available for independent execution.


### Windows standalone source-to-xG fallback (2026-11-04)

When hosted GitHub Actions cannot execute, the independent local acquisition
path is documented in [`docs/M100_WINDOWS_DUAL_TRACK_CAPTURE.md`](M100_WINDOWS_DUAL_TRACK_CAPTURE.md).
Use `scripts/windows/run_m100_capture.ps1` in an authenticated Windows clone.
It creates fresh UTC-named local evidence directories with real ESPN raw
captures, immutable receipts, observed market candidates, optional injury/
schedule evidence and measured-xG research freezes. It does **not** imply a
run has happened, does not auto-push user data to GitHub, does not use
starting lineups, and does not authorize any model recommendation or new
production release gate. Offline acceptance now includes its synthetic
end-to-end outage/no-leakage tests.


### Experimental opponent-strength adjustment (2026-11-04)

M100 now supports an **opt-in** historical measured-xG opponent-strength
candidate, without changing the default model:
`history_config.research_variant = "time_decay_opponent_pooled"`.

The candidate uses only validated prior competition xG. It estimates
opponent-adjusted team attack and concessions with a regularized, damped
iterative pooled solver, using the existing 180-day decay. It requires
minimum prior home/away sample coverage and rejects a solver that has not
converged (final parameter change greater than 0.001). It does not use
bookmaker quotes, lineups, unavailable future xG or fabricated league rates.
The output names the actual adjustment and keeps the coefficient/solver
convergence evidence available for audit. **Baseline remains the default.**

For a fair *calendar-prior historical* comparison against the unchanged
baseline, using the same real Understat fixture IDs:

~~~powershell
python scripts/m100_archive_challenger_benchmark.py --input data/matches/understat_xg_2018_2026.jsonl --league england_premier_league --history-start 2022-08-01 --evaluation-start 2025-08-01 --evaluation-end 2026-07-31 --max-evaluated 2000 --challenger time_decay_opponent_pooled --output reports/m100_opponent_vs_baseline.json
~~~

The benchmark computes paired log loss, multiclass Brier, one-choice
accuracy and score/totals diagnostics. The comparison uses all eligible
fixtures up to the declared capacity, not a preselected small list. Bad
measured xG, duplicate identities and non-convergent estimates cannot enter
both candidates as a falsely successful scored case. Calendar replay is
retrospective; these historical observations were not all independently
attested as available before those earlier kickoffs. Therefore a better
historical challenger result, if obtained, does **not** authorize automatically
changing M100's live weights or reporting a verified success rate.

The per-match `forecast_robustness_audit` now preserves this specific
candidate in its sensitivity grid, correctly identifies opponent adjustment
and time decay, and does not mislabel repeated pooled window settings as
independent parameter evidence. No starting-lineup dependency is restored.


### Full-period model-direction and goal-tail bias audit (2026-11-04)

To check the recurring concerns about excessive home-win calls, repeated
2–3-goal picks, suppressed draws or high-goal outcomes, use the **full
available chronological xG archive cohort**, not a manually selected list of
12, 19 or any fixed group of remembered matches:

~~~powershell
python scripts/m100_model_bias_audit.py --input data/matches/understat_xg_2018_2026.jsonl --history-start 2022-08-01 --evaluation-start 2025-08-01 --evaluation-end 2026-07-31 --max-evaluated-per-league 2000 --challenger time_decay_opponent_pooled --output reports/m100_whole_archive_bias.json
~~~

The command defaults to all five currently imported real measured-xG
competitions (English, French, German, Italian, and Spanish top flights).
It runs unchanged baseline and the opt-in opponent-adjusted candidate on
**exactly the same eligible fixtures** in each competition. Its source is the
actual Understat archive and retained full-time scores, not third-party
betting recommendations or screenshot odds.

Outputs include:

- H/D/A actual incidence, top-choice incidence, mean model class probabilities,
  class confusion and recall; candidate direction switches that became right
  or wrong rather than just an overall top-choice hit rate.
- Exact 0–1, 2–3 and 4+ goal mass compared with actual frequency and modal
  bucket concentration. Also O2.5, O3.5 and both-teams-score event probabilities
  compared with actual 90-minute outcomes, plus event Brier scores.
- Reliability bins and explicit small-bin warnings. All diagnostic biases
  are reported for the whole selected cohort, **each league separately and
  each calendar year separately**; original same-fixture identity SHA-256 and
  source archive SHA-256 are recorded.
- A paired challenger-versus-baseline log loss/Brier/selection-change summary,
  without prematurely concluding that any increased home/draw/away or high-goal
  frequency is mathematically necessary.

The report file must not already exist and is never silently overwritten.
The research runner does **not** change the model's default candidate, player
lineup rules, bookmaker weights or production status. If the audit shows
prediction overconcentration, investigate measured xG quality, opponent
strength and classwise calibration with an independent forward cohort;
never mechanically force outcomes just to balance the count.

**Execution status:** this is committed, executable offline Python code
with unit regression scenarios. This document does not claim its full
real-data replay was already run or that historical data retrieval dates
meet verified original pre-kickoff availability.


### 2026-11-05 — Goal-tail model-specification stress (no refit to chat outcomes)

The M100 research engine now always includes a separate
`goal_tail_stress_audit` when its measured-xG research forecast is
source-eligible. If the fixture/xG/screenshot evidence is blocked, this
diagnostic is blocked as well and no scoreline suggestion is emitted.

**Why**: the earlier 0–1/2–3/4+ score buckets can conceal the very high
5+, 6+ and 8+ tails, while a surprising 0–0 or 5–5 is not grounds for
changing every future goal forecast. A model with a fixed score-total
variance may fail simultaneously at the zero and extreme-right tails.

**What changed in the code**: `m100_goal_tail_stress.py` calculates the
exact non-truncated total-goal Poisson baseline and *two predeclared
hypothetical shared-tempo* Gamma-Poisson sensitivities (dispersion 0.10 and
0.20). All three scenarios preserve the **same xG total mean**. For
dispersion d, the analytic total-goals variance is
`mean + d * mean**2`. A common random match pace can put more mass on
both scoreless and unusually high-total outcomes, but **not every
threshold must increase**. At total expected goals 3.0, for example,
raising dispersion slightly DECREASES the probability of at least four
goals, even while increasing the probability of at least eight. Never
force high-score picks merely to diversify outcomes.

The output includes 0–7 exact total goals, 4+/5+/6+/7+/8+ mass,
0–1 and 2–3 total-goal groups, and 0.5 through 6.5 paired half-goal
under/over probabilities under all three *explicitly hypothetical*
scenarios. The baseline and two stress sensitivities are not mixed:
original M100 1X2, top scorelines, Asian handicap settlement, market
independence, model coefficients, and release gate all remain unchanged.

**Reference guard:** the scenario key is `independent_poisson_reference`.
If the selected experimental goal model uses Dixon–Coles low-score dependence,
this is NOT identical to the selected correlated score matrix. The engine
now reports `poisson_reference_matches_selected_score_matrix=false` for
that variant and retains the separately sourced correlated
`goal_distribution_audit` as the selected-model tail distribution.
Original independent-xG forecasts receive `true` for this flag.

**QA**: a stand-alone implementation was executed with seven deterministic
local mathematical checks, including total mass, zero means, nested tail
monotonicity, Poisson limit, and the fact that 4+ does not necessarily
increase with assumed variance. Repository integration adds nine
separate engine-and-input regressions to the Windows offline acceptance
suite; those full-repository regressions still need to be executed in a
complete checkout. No hosted Actions execution is necessary.

**Research boundary**: dispersion 0.10/0.20 is an unfitted stress
assumption, not a calibration or measured team volatility coefficient.
Retrospective chat-match scores were **not** used to fit it. A future
parameter adjustment would require a same-fixture large-cohort baseline
comparison on held-out data, including 1X2, low scores, 4+/6+, BTTS,
total/handicap settlements, and source provenance.


### 2026-11-05 — Full historical tail stress replay (next module stage)

New `scripts/m100_total_tail_paired_replay.py` runs a **calendar-prior,
same-fixture matched comparison across all eligible Understat rows** in
each requested competition and period, with no fixed 12-, 19- or 30-match
selection. The available archive contains five imported leagues; all five
are selected by default.

~~~powershell
python scripts/m100_total_tail_paired_replay.py --input data/matches/understat_xg_2018_2026.jsonl --history-start 2018-08-01 --evaluation-start 2023-08-01 --evaluation-end 2026-07-31 --output reports/m100_total_tail_comparison.json
~~~

Or on Windows (runs the same script, writes a new timestamped local report):

~~~powershell
powershell.exe -NoProfile -File .\scripts\windows\run_m100_total_tail_replay.ps1
~~~

The three **predeclared** total-only models are the original independent
Poisson (dispersion zero) and shared-tempo variances 0.10 and 0.20.
The replay scores every eligible fixture against its actual 90-minute
total using proper categorical log loss and multiclass Brier on
**0/1/2/3/4/5/6/7/8+** outcomes, plus separate binary Brier and
frequency gaps for zero, 0–1, 2–3, 4+, 6+, 8+ and O2.5/O3.5/O5.5.
It reports paired day-block confidence intervals, source-eligible
exclusions, competition/year slices and the full selected fixture-ID SHA.

Only previous-calendar-date measured league xG is used as a predictor.
Same-day target xG/results, screenshot numbers, lineups and bookmakers
cannot enter the goal means. A truncated or unsupported goal mean is
explicitly excluded rather than fabricated.

This is a TOTAL-GOAL-only variance comparison. It does not generate joint
scoreline probabilities and cannot be counted as evidence for improved
1X2, Asian handicap or BTTS. All existing model weights are preserved.
The historical archive was gathered after many earlier fixtures; the
evaluation does not independently certify original pre-kickoff xG clocks,
profitability or future predictive validity.


### 2026-11-05 — Five-league paired xG-vs-shared-tempo *empirical* replay

The next stage after mathematical tail sensitivity is committed as executable
research code, with **zero** dependency on any specific 12- or 19-match batch.

1. `m100_goal_tail_stress.shared_tempo_score_matrix` constructs a proper
   31×31 *joint* score probability matrix, conditional on the same measured
   `home_xg`/`away_xg` rates as the unchanged Poisson baseline. It
   integrates a shared Gamma pace variable. The exact analytic total
   distribution is negative binomial; the match-level 1X2, scoreline, BTTS,
   over/under and draw probabilities change together coherently. Any material
   missing grid mass is REJECTED, not invisibly renormalized.
2. `m100_handicap_proper_scores` uses the same exact score matrix to
   calculate *five-class* proper Brier scores for home Asian lines
   `-1`, `-0.25`, `+0.25`, `+1`: full-win, half-win, push, half-loss,
   full-loss. These lines are **model-only standard research lines**, not
   evidence that a bookmaker offered them, and profits are not estimated.
3. `scripts/m100_archive_challenger_benchmark.py` now exposes two
   explicitly declared, **unfitted** challenger names
   `shared_tempo_d10` (dispersion 0.10) and `shared_tempo_d20`
   (dispersion 0.20). Both use *exactly the same baseline historical xG
   estimates*; only the 90-minute score distribution is changed.
   The unchanged benchmark default remains unchanged. Quarter-handicap
   scoring is also strictly optional.
4. `scripts/m100_score_tail_full_archive_compare.py` compares
   `baseline`, `shared_tempo_d10`, `shared_tempo_d20` in all five
   currently available measured-xG leagues. It requires the same original
   fixture IDs and denominator across **all** candidates, retains
   exclusions, uses only historical dates strictly before the target
   date, and fails if a per-league sample cap was reached.
   Reported metrics cover 1X2 log loss, multiclass Brier and correct choice;
   exact-score log loss; O2.5/O3.5/BTTS Brier; draw probability;
   and **four Asian handicap settlement-category Brier measures**.

Run locally in the Windows-cloned repository:

~~~powershell
powershell.exe -NoProfile -File .\scripts\windows\run_m100_tail_replay.ps1
~~~

Or run the native Python runner:

~~~powershell
python scripts\m100_score_tail_full_archive_compare.py --input data\matches\understat_xg_2018_2026.jsonl --output reports\m100_score_tail_five_league_comparison.json
~~~

Both runners require the actual archived measured-xG file. The comparison
covers all eligible match fixtures from the declared five-league 2024–2026
period, **not** a manually selected group. The 2,000-per-league limit is
an **error condition if reached**, never a falsely claimed complete sample.

**Actual executed local math audit in this development session:** 11
controlled cases successfully validated joint probability mass, original
home/away means, exact 4+/5+/6+/7+/8+ total tails, proper quarter-line
settlement and overflow rejection. This is a mathematical check, NOT the
full real-archive benchmark or the full-repository acceptance test.
The complete real historical evaluation has not yet run on the user's
Windows machine or the entire private source archive in this session.
Thus no matched sample count, xG uplift, real handicap improvement,
live profit or model calibration gain is asserted.

**Frozen gate remains unchanged:** retrospective archive xG publication
times were not verified against historical kickoffs, the inspected
2024–2026 data are not an untouched independent prospective test, and
neither shared-tempo value was estimated or approved for active bets.
Both remain scenarios unless separately verified in a defensible
training/validation protocol. No starting-lineup requirement is added.

**Anti-single-metric guard:** if an archived challenger reports Asian
five-class Brier scores, the multi-market improvement flag now requires
**all four** Asian handicap results in addition to exact score, over/under
and BTTS proper scores. A model that improves 1X2 or increases high-goal
tails but worsens handicap reliability cannot be labelled a broad gain.
All these are mathematical model probabilities at standard lines, not
observed multi-bookmaker opening/current prices.
