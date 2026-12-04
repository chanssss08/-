# M100 P2.0 — 2026-11-11 six-cup postmatch correction and cup-phase abstention

## Evidence: actual scores and original ChatGPT recommendations

All six played on 2026-11-11, 90-minute result. These were human-authored
ChatGPT recommendations from earlier conversations, **NOT authenticated frozen
M100 engine predictions**, and the handful of outcomes must not be
used to claim a statistical improvement. The data file is
`data/matches/m100_2026_11_11_six_cup_chat_recap.json`.

| No. | Fixture | 90-minute score | Original 1X2 | Settled 1X2 | Original O/U 2.5 | Settled |
| --- | --- | --- | --- | --- | --- | --- |
| 001 | Yokohama FM–Kashima | 2–3 | away | win | over | win |
| 002 | Vissel Kobe–Machida | 0–1 | draw | loss | under | win |
| 003 | Kawasaki–Kashiwa | 1–2 | away | win | over | win |
| 004 | Urawa–Cerezo | 2–0 | home | win | over | loss |
| 005 | Sheffield Wednesday–Accrington | 0–4 | draw | loss | over | win |
| 006 | Barnsley–Oldham | 5–2 | home | win | over | win |

Exactly **4/6 primary 1X2**, **5/6 signed O/U 2.5**, **1/6 primary exact
scores**, and **1/6 top-two exact scores**. Five explicitly selected
Asian handicap lines all graded as positive settlements (5/5), but the
pre-match bookmaker price evidence and stake/ROI have not been verified;
these are **not** realized gains. The earlier November 10 two-match
chat recap yielded 1/2 primary 1X2, 2/2 O/U 2.5 and 0/2 exact primary
scores. Together the *eight recalled chat selections* yield **5/8 1X2,
7/8 O/U 2.5, and 1/8 exact primary scores**. Do **not** call these
numbers the full research engine's actual predictive performance.

Sources:
- Official J.LEAGUE: [Yokohama 2–3 Kashima](https://www.jleague.jp/en/match/leaguecup/2026/111103/), [Kobe 0–1 Machida](https://www.jleague.jp/en/match/leaguecup/2026/111101/), [Kawasaki 1–2 Kashiwa](https://www.jleague.jp/match/leaguecup/2026/111104/)
- [Urawa official 2–0 Cerezo](https://www.urawa-reds.co.jp/en/game/report/?game=52)
- [Sky Sports Wednesday 0–4 Accrington](https://www.skysports.com/football/sheffield-wednesday-vs-accrington-stanley/577409)
- [Sky Sports Barnsley fixture results 5–2 Oldham](https://www.skysports.com/barnsley) and [KovaScore scoring details](https://www.kovascore.com/football/match/efl-trophy/barnsley-oldham-4814828)

## Error attribution, strictly after-the-fact

1. **005**: low-confidence draw was chosen despite a critical
   **large-rotation / youth-team** risk for already-qualified home
   favorites. Sheffield Wednesday were outshot **7–19** with a reported
   match xG of about **0.65–2.64**. This is *postmatch* evidence, not
   something to leak into future pre-match probability features.
   Earlier text marked **Charlie Caton** as likely absent, yet he
   entered and scored the fourth goal. This falsifies the confidence
   placed in an unverified player-absence source; player reports must
   be rechecked as-of and otherwise **ignored**, not replaced by a
   guessed absence. No lineup analysis feature is being reintroduced.
2. **006**: home 1X2 and Over 2.5 directions were right, but the
   2–1/2–2 score recommendations and 3–4 goal range badly undershot
   the **5–2 / seven-goal** outcome. Barnsley had **21 shots**, **11
   on target**. The model must inspect its goal-tail reliability on a
   large independent cohort before any variance-factor refit.
3. **002**: draw was wrong but Under 2.5 correct (0–1).
   Two-leg first-leg caution is not permission to automatically add
   draw probability or suppress the stronger defending side.
4. **004**: home win correct, Over 2.5 wrong (2–0); avoid treating
   a favored home team as evidence that a 3+ goal outcome follows.
5. **001**: the visitors won 3–2 after a 31st-minute red card to
   Yokohama. A post-kickoff red card is not a legitimate prematch feature.
6. **003**: away 1–2 call correct; one lucky exact-score match is
   not a validated distribution.

## Actual behavioral model change: cup-phase hard abstention

- Added `m100_cup_context_guard.py`: identifies explicitly named
  cup/trophy competitions and demands dated, fixture-bound, source-hash
  claims for **stage, home qualification, away qualification** to
  describe cup-specific stakes. Conflicting, unknown, stale and late
  source claims fail closed; absence of data never implies "must win".
- Integrated with `m100_engine.analyze`: for recognized cup targets,
  the M100 research forecast's previously top-class **direction is
  suppressed to NO_CALL**. Its xG probabilities are left untouched
  for diagnostic replay only, but 1X2/Asian/totals market comparisons,
  confidence recommendations and draft-support suggestions are
  withheld as unvalidated for this competition phase.
- No fabricated fixed draw, fatigue, rotation or goal-mean
  multiplier is fitted to just six matches; **no live model weights
  are changed**. This is a *real eligibility/selection-layer change*,
  not a demonstrated accuracy gain.
- Added source and research recap checks
  (`scripts/m100_cup_chat_recap_validation.py`), which regrade the
  saved six outcomes with existing quarter-line settlement logic and
  refuse contradictory summary statistics.
- Registered both new regression suites in
  `scripts/m100_schedule_offline_acceptance.py`.

## Direct Windows commands, no GitHub Actions

From the real checked-out repository on Windows, with unique new output
paths:

```bat
python -m unittest discover -s tests -p "test_m100_cup_context_guard.py" -v
python -m unittest discover -s tests -p "test_m100_cup_chat_recap_validation.py" -v
python scripts/m100_cup_chat_recap_validation.py --input data/matches/m100_2026_11_11_six_cup_chat_recap.json --output data/matches/m100_p20_cup_chat_regrade.json
python scripts/m100_schedule_offline_acceptance.py --report data/matches/m100_p20_windows_acceptance.json
```

Source changes and committed test **exist**; the full private-repository
test execution, local Windows acceptance, independent bookmaker odds
receipts and unrelated 50-match first-owner cohort repair **have not
been completed** in this chat. Do not mark green without execution.

## Promotion decision

Remain `production_ready=False`, `NO_CALL` for M100 official
recommendations. A future separately predeclared, original-source
validated, genuinely untouched cup cohort must compare league-only
forecast versus the abstention policy and any phase-conditional
candidate by **coverage and proper scores**, including confidence
intervals for each stage, before changing goal probabilities or
accepting a reliable high-confidence cup prediction. No GitHub
Actions, no starting lineup feature.
