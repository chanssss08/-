# M100 P0.1 draw calibration challenger — 2026-11-09

Research-only follow-up to `M100_2026_11_09_P0_AUDIT.md`. Code exists and
is opt-in. The default M100 probabilities, historical-xG estimator, market
analysis, live selection NO_CALL and production gate are unchanged.

## Actual changes

- `m100_draw_challenger.py` implements a bounded draw log-odds offset for
  research H/D/A probabilities. It also implements the **same offset on
  the diagonal cells of the full 31x31 score probability matrix**, so
  the derived 1X2, score, O/U and Asian-handicap distributions cannot
  disagree solely because different matrices were used.
- `scripts/m100_draw_calibration_challenger.py` fits one offset from a
  predeclared grid `[-0.8, -0.4, 0, 0.4, 0.8]` on earlier dated fixtures.
  It selects on earlier-sample 1X2 log loss, subject to an improvement floor,
  before calculating a separate later-dated evaluation. It reports
  multiclass log loss/Brier, draw one-vs-rest Brier, observed vs average
  predicted draw share, top-direction accuracy and draw recall/precision.
  It never reads the later sample to tune the offset.
- `tests/test_m100_draw_calibration_challenger.py` checks input rejection,
  normalized probability mass, original H/A relative odds, score-matrix
  coherence, chronological label isolation, determinism and non-promotion.

## CLI

    python scripts/m100_draw_calibration_challenger.py \
      --input path/to/unmodified_cases.json \
      --output path/to/new_report.json \
      --calibration-start 2025-01-01 \
      --evaluation-start 2025-07-01 \
      --evaluation-end 2026-05-31

The input must be JSON with top-level `cases` array. Every case contains
exactly `match_id`, `competition`, `date`, `actual` (H/D/A), and
`model` with normalized finite H/D/A probabilities, e.g.:

    {
      "cases": [
        {
          "match_id": "source:league:fixture",
          "competition": "league",
          "date": "2025-02-01",
          "actual": "D",
          "model": {"H": 0.40, "D": 0.28, "A": 0.32}
        }
      ]
    }

One illustrative row is **not** enough for calibration. The experiment
rejects cohorts with fewer than 60 fitted or 60 evaluated matches, fewer
than eight fitted draws or eight fitted non-draws, mixed competitions,
duplicate fixture IDs, extra fields or out-of-window dates. Output files
are created exclusively; the CLI refuses to overwrite previous reports.

## Test and result boundary

Targeted isolated Python unittest: **10 tests passed**, compileall passed.
These tests used synthetic data and a local validation contract matching
the existing `m100_score_dependence.validate_matrix`; they are **not**
the complete repository regression suite. No original 2026-11-08 001–030
review rows were promoted into training; their conversational predictions
are not authenticated, frozen M100 probabilistic exports.

The synthetic example can improve draw Brier/log loss while leaving
top-choice accuracy unchanged or predicting too many draws. For that
reason no coefficient has been promoted to the default model.

## Release blockers remain

Historical source-time authenticity, a frozen multi-league and
multi-season real pre-kickoff comparison, stronger out-of-time testing,
and same-matrix totals/Asian-handicap proper-score checks are missing.
An O/U or handicap distribution **can change** when a draw offset is
applied to a score matrix, so positive 1X2 backtest alone never
authorizes use in forecasts or betting. Existing lineup exclusion
remains in force. Market weights are unchanged; no ROI claim is made.
