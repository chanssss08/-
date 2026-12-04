# Conversation review consistency audit (2026-11-04)

Scope: a **post-match audit component**, not an M100 forecasting-weight update or
production release. It consumes the November 3/4 conversation-reconstructed
001–011 selections in
`data/matches/reviews/2026-11-03_001-011_conversation_review.json`.
Historical predictions were reconstructed from conversation text and lack
independent immutable pre-kickoff provenance. The audit must never be called
untouched out-of-sample validation, trading ROI, or a trained improvement.

## What was implemented

- Recompute full-time home/draw/away outcome and first-choice accuracy from
  integer scorelines, keeping fallback coverage separate from top-choice hits.
- Recompute over/under and Asian handicap outcomes with quarter-line half-win,
  half-loss, full-win, full-loss and push logic. The line for an Asian handicap
  pick is **on the selected side**; the stored file is not assumed to use a
  canonical home-line convention.
- Recompute scoreline top-choice and any-suggestion hits.
- Reject duplicate fixture IDs within a batch, invalid outcomes/lines/scores,
  stale per-row grading and contradictory aggregate counts.
- Report hard logical conflicts where both a selected 1X2 outcome and the
  selected handicap *cannot* win on the same score. This is different from a
  legitimate opposite-side handicap position: home win + away +1.5 is possible
  if home wins by one, whereas away win + home +0.5 is impossible.
- Separately flag when no suggested score supports a primary outcome or total,
  and when handicap and total selections cannot jointly win.
- Leave model coefficients, source timestamps and production gates untouched.

## Run

```bash
python -m unittest discover -s tests -p 'test_conversation_review_audit.py' -v
python scripts/audit_conversation_reviews.py \
  --input data/matches/reviews/2026-11-03_001-011_conversation_review.json \
  --output review_audit.json
```

The CLI intentionally uses exclusive file creation and does not silently
overwrite old audit outputs. The GitHub Actions workflow
`.github/workflows/conversation-review-audit.yml` runs the regression suite
and confirms the recorded 11-fixture summary using the original selections.
A green workflow validates **the auditing software** and the stored 11-match
reconstruction, **not** future match predictive performance.

## Next gates before reweighting

1. Freeze timestamped, source-bound pre-kickoff 1X2/totals/handicap/score
   predictions from the *actual* research engine, not later reconstructed picks.
2. Ingest authenticated match outcomes and bookmaker quote timestamps. Record
   opening versus later odds only when real snapshots exist.
3. Collect a predeclared chronological holdout across leagues. Compare M100
   to naive frequency, independent Poisson and common-fixture market baselines
   using 1X2 log loss/Brier, top-choice accuracy and totals/handicap settlement.
4. Segment by competition, price range, favorite strength and game congestion,
   report sample sizes and uncertainty, then change *only empirically justified*
   weights or thresholds with a new untouched evaluation period.

**Status:** this patch adds observability and consistency checks; no accuracy
gain, training completion, or M100 production readiness is claimed.

## M100 research score-matrix diagnostic (next phase)

`m100_draft_support.py` now computes descriptive probability mass for caller-selected
1X2, Asian handicap, totals and exact-score drafts using the very same M100
research score matrix, including quarter-line half-win and half-loss mass.
It reports the intersection where all selected markets can win simultaneously.
This highlights unsupported selections without producing or adjusting picks.
The `NO_CALL` and production gates remain unchanged; no new odds, xG or
verified live accuracy is inferred.
