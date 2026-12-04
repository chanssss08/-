# M100 P2.3 — 1X2 reliability and 4+/5+/6+/8+ goal tails

## Why this phase matters

The 2026-11-11 Barnsley–Oldham cup game ended **5–2**. One
seven-goal result is not sufficient evidence for a universal "more
big scorelines" model multiplier. Instead we verified how often
the historical models expected 4+, 5+, 6+, 8+ goals against the
realized same-fixture 90-minute outcomes.

## Actual 14,635-source-row historical replay

A second **independent JavaScript/V8 formula mirror** of the
unchanged P2.2 full 31×31 Poisson score-matrix calculations was
executed directly on GitHub raw Understat source blob
`5129d0b5e31e11bf983ac123f1440573b61849a0`,
rather than a small cherry-picked cup match batch.

- Five European leagues.
- Full date window 2024-08-01 through 2026-10-31.
- History strictly earlier calendar dates, starting 2022-08-01.
- **3,854** completed fixtures in window, **3,657** eligible
  matched predictions, **197** excluded for prior-data gaps.
- 2024–25: **1,673** cases; 2025–26: **1,693**;
  2026–27 partial to Oct 31: **291**.

The new replay independently recomputed 1X2 log loss, multiclass
Brier, O/U 2.5 and 3.5 Brier, BTTS Brier and 6+ Brier for
all three candidates. They match the previous P2.2 scorecard
to better than 0.00000005, establishing common cohort identity
for the descriptive figures.

### The central correction: the models overestimated high scores

| 90-min total | Actual frequency / cases | xG forecast mean | Fixed 50:50 forecast mean |
|---|---:|---:|---:|
| 4+ | 31.31% / 1,145 | 36.57% | 33.99% |
| 5+ | 15.45% / 565 | 19.88% | 18.00% |
| 6+ | 6.54% / 239 | 9.52% | 8.40% |
| 8+ | 0.74% / 27 | 1.57% | 1.33% |

Thus **the xG model forecast TOO MANY 6+ goal matches on this
historical cohort**, despite a particular recent 5–2 cup result.
Increasing the goal tail because of that outlier would move the
global bias further in the wrong direction. The fixed hybrid
reduces this overforecast but still overshoots observed rates;
it does not establish independent live superiority.

Six-plus Brier: pure xG **0.06132167**; fixed hybrid
**0.06080666**, a small historical improvement not yet proven
robust. Only **27** eight-plus examples were observed, below
the explicit **50-positive minimum** for a useful rare-event
descriptive check; production tail calibration remains blocked.

The original xG model assigned less probability than observed
to each of 0, 1, 2, 3 goals and more to most higher buckets.
This makes the distribution bias much clearer than an
individual "2–3 total goals" miss.

The full pooled/league/period event rates, 1X2 fixed-bin
reliability and tail Brier diagnostics are recorded in
[data/matches/m100_p23_tail_reliability_v8_replay_20261112.json](../data/matches/m100_p23_tail_reliability_v8_replay_20261112.json).

## Concrete code changes

1. The historical challenger now supports opt-in
   `capture_tail_reliability_rows`. It emits 0–7 / 8+ goals,
   O/U, BTTS and 1X2 directly from the SAME full-time score
   matrix — no incompatible secondary goal distribution.
   Results enter the postmatch audit record only, never
   today's pre-match features.
2. `scripts/m100_p23_reliability_tail_audit.py` performs
   strict mass checks, same-fixture and candidate validation,
   five-league/three-period coverage, event and 1X2 proper
   scoring, ECE-style descriptive bins and deterministic
   calendar-day-block research confidence intervals.
3. `scripts/m100_p23_full_archive_tail_replay.py` requires
   45 fully reverified source bodies plus 14,635 extracted
   rows before the actual Python runner can publish an
   audit. It must reproduce the P2.2 model 1X2, O/U and
   BTTS scores on identical fixtures.
4. `engine.health()` now displays the real overforecast
   rates for 4+, 5+, 6+, 8+ and explicitly denies strong
   tail selections. Inconsistent or unavailable evidence
   fails closed.
5. **16** regression tests added across two new test files.
   Windows offline acceptance now discovers both. There is
   NO starting-lineup feature and NO GitHub Actions workflow.

## Windows reproduction

Run from a checked-out repository using **new** output
paths (existing reports are never overwritten):

```bat
python -m unittest discover -s tests -p "test_m100_p23_reliability_tail_audit.py" -v
python -m unittest discover -s tests -p "test_m100_p23_health_goal_tail.py" -v
python scripts/m100_p23_full_archive_tail_replay.py --data-root data/matches --output data/matches/m100_p23_python_original_source_verified.json
python scripts/m100_schedule_offline_acceptance.py --report data/matches/m100_p23_windows_acceptance.json
```

**Completed in the chat:** GitHub raw source V8 replay of 3,657 cases,
reconciliation against P2.2 metrics, code modifications, committed
data snapshot and regression tests. **Not completed:** executing
the private Python suite, independent 45 compressed-source-body
verification in Python, Windows acceptance, or publisher-time
attestation for originally pre-match source availability.

These already-inspected retrospective data are NOT a new
untouched prospective evaluation. No calibrated model weights,
Poisson rate or goal tail correction has been auto-applied.

**Status remains NO_CALL, production_ready=False.** The next stage
can fit a predeclared mass-conserving calibration on strictly
earlier dates only, independently test later results, and then
require a genuinely new as-of-frozen future cohort before
considering any promotion.
