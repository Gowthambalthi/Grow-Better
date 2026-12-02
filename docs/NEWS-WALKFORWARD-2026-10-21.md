# Cross-verifying the lean board against what it actually predicted

**Date:** 2026-10-21
**Question:** the panel's twelve lean rows keep landing wrong (HSCL −7.5% on ▲ UP, WIPRO +3.9% on
▼ DOWN, …) — cross-verify them, and learn whatever the numbers say.

**Outcome:** the board was replayed session by session with only what was knowable that morning and
scored against realized OHLC. **The board's own output is not tradeable: 40.3% profitable,
−0.081%/trade, PF 0.89 over 19,241 leans in 88 sessions**, with the check window (2026-08-03 →)
the same as the selection window (PF 0.86 vs 0.90). Two features of the panel were measured
*wrong* and were withdrawn: the **ML ⭐** (36.4% profitable — worse than the 40.3% base rate) and
the **green ✅ OPEN tick**. One measured gate was added: **an open already ≥0.3% in the lean's
direction is a CHASE**, and every chase bucket lost money in both halves. And the control that ends
the argument: **fading the same opening gaps on the whole universe with no news at all earned
+0.12…+0.28%/trade (PF 1.19–1.40)** — the news tag does not beat the gap it is being read after.

---

## 1. Why the previous numbers could not answer this

docs/NEWS-ACCURACY-2026-10-20.md measured each *class* of headline on the learning window (≤
2026-05-29): `results_UP` right 59.4% of its news-day sessions, `deals_UP` 60.8%, and so on. Those
numbers are real, but the panel printed them beside per-stock rows the reader acts on the NEXT
morning. A class rate measured on event sessions is not a row's accuracy, and a 59% sat beside a
−7.5% day without anything on the page saying the two were different questions.

## 2. The replay ([docs/measurements/scratch/lean_walkforward.js](measurements/scratch/lean_walkforward.js))

For every session from 2026-06-01 to the last measured one (88 sessions) the script calls the
production `computeSignals` at **09:00 IST on that day** and scores every lean it produces:

| the board is read | with only | entered | stopped | exited | cost |
|---|---|---|---|---|---|
| 09:00 IST of session D | headlines at/after the previous 15:30 close; per-class accuracy from measured pairs **closed** before that morning; ML scored with `asOf` = the previous session | D's open | 1.5% against the lean, intraday, a gap through it fills at the open | D's close | 0.05% round trip |

No lookahead anywhere: `newsMl.scoreLean` gained an `asOf` option so a historical score cannot read
the bar it is predicting, and the moves file handed to `computeSignals` is filtered to pairs whose
session had already closed. Reliability was measured before the window, so every lean is out of
sample.

The window is split at **2026-08-03** — SELECT and CHECK — because a filter chosen and confirmed on
the same trades is not a filter.

The window ENDS at 2026-10-05 for a data reason, not a chosen one: a session counts as a board day
only when at least 300 of the cached symbols actually traded it, and the corpus after 2026-10-05
holds 233 symbols (a partial pull) against 582–663 before it. Those sessions are still unmeasured,
not excluded.

## 3. What the board does

| window | n | profitable | direction right | mean/trade | stopped | PF |
|---|---|---|---|---|---|---|
| every lean | 19,241 | 40.3% | 48.7% | −0.081% | 39% | 0.89 |
| only rows the panel shows | 1,969 | 41.7% | 49.4% | −0.063% | 36% | 0.91 |
| SELECT (06-01 → 08-03) | 11,972 | 40.6% | 49.0% | −0.071% | 40% | 0.90 |
| CHECK (08-03 → 10-05) | 7,269 | 39.8% | 48.3% | −0.098% | 38% | 0.86 |
| hold to the NEXT close | 19,241 | 35.9% | — | −0.054% | — | 0.94 |
| fade every lean (mirror) | 19,241 | 57.1% | — | −0.019% | — | 0.97 |

The lean is not even right about the session 51% of the time (48.7%), and after the spread the book
loses. Fading everything does not work either — it just moves the loss around, which is the honest
way to say the tag carries no signal that survives a round trip.

By class, the ordering survives the out-of-sample window but the levels do not: `results_DOWN` 47%
/ PF 1.03 and `ceo_DOWN` 46% / 0.99 are the only non-losers; `results_UP` 38% / 0.83 and `deals_UP`
35% / 0.85 drag. The panel still shows all five classes — a described tag is information — but the
board is no longer allowed to imply it is a trade.

## 4. What was measured and withdrawn

* **The ML ⭐.** 3,787 out-of-sample leans scored above the model's threshold came in at **36.4%
  profitable, −0.162%/trade, PF 0.79** versus 40.3% for the unfiltered board, and the check window
  alone is 34.6%. The model was trained on the learning window and is mildly *anti*-predictive
  live. The star is gone from both panels; the score is shown, with the measurement in its tooltip.
* **The green ✅ OPEN tick.** It marked "moving as tagged, still short of expected" — a cohort
  measured at −0.09%/trade. It is now a neutral `· OPEN`, and `⚠️ ALREADY MOVED` became `⚠️ CHASE`.
* **The μ threshold (0.8–1.1%).** The old rule only skipped an entry after the stock had already
  moved the class's whole expected move. The replay shows the damage starts far earlier — see §5.

## 5. The one shape that came out right: the entry gap

Bucketed by how far the open already sat in the lean's own direction (negative = opened against the
lean), monotone and nearly identical on both halves:

| open gap, lean direction | n | profitable (SELECT / CHECK) | mean/trade | PF |
|---|---|---|---|---|
| ≤ −1.0% | 1,399 | 44% / 43% | +0.184% | 1.26 |
| −1.0 … −0.3% | 3,683 | 46% / 46% | +0.052% | 1.08 |
| −0.3 … 0% | 4,159 | 42% / 42% | −0.106% | 0.84 |
| 0 … +0.3% | 3,623 | 40% / 41% | −0.093% | 0.86 |
| **+0.3 … +1.0%** | 4,647 | **37% / 35%** | **−0.183%** | 0.76 |
| **≥ +1.0%** | 1,730 | **34% / 29%** | **−0.221%** | 0.76 |

**The gate shipped from this:** an entry with the open already ≥0.3% in the lean's direction is
marked **CHASE** (`attachLiveState`, `chaseGatePct`, quoted in `liveSummary.rule`). It is a measured
number, not a preference — it comes from `data/news/lean_walkforward.json.entryGap.chaseSkipPct`, so
if the replay is re-run and disagrees, the board changes with it.

## 6. The control — is this news at all?

No. Every liquid symbol-day in the same window was run through the identical rule with **no news
filter**, fading the opening gap (long after a gap down, short after a gap up):

| control, no news | n | profitable | mean/trade | PF |
|---|---|---|---|---|
| gap ≥ +1.0% (short) | 8,287 | 47.7% | **+0.285%** | 1.40 |
| gap ≤ −1.0% (long) | 4,370 | 43.5% | +0.240% | 1.33 |
| +0.3 … +1.0% (short) | 20,065 | 49.4% | +0.122% | 1.19 |

The profitable lean subsets (§5) match — or trail — a pattern that needs no headline. Whatever the
news tag adds, it does not add expectancy on this window.

## 7. What was shipped

* **`common/news/leanVerified.js`** — reads the replay and builds the ONE summary every consumer
  reads; the verdict sentence is assembled from the artifact, never typed by hand.
* **`computeSignals` carries `verified`** — so `/api/news/signals`, the Telegram digest and the
  tests can never quote different accuracies for the same board.
* **`attachLiveState` uses the measured chase gate** (0.3%, or μ, whichever is smaller) and states
  the rule in `liveSummary.rule`.
* **Both panels** (`public/final.html`, `public/board.html`) open the leans table with a
  **VERIFIED ON THIS BOARD'S OWN OUTPUT** box: the replay's numbers, the withdrawn ML star, the
  chase gate and the newsless control. The trade-rule footer now names the replay as the
  out-of-sample check it was waiting for, and reports its PF.
* **`newsMl.scoreLean(lean, { asOf })`** — point-in-time scoring for replays.
* **`test/newsLean.test.js`** — 17 tests pass, including the chase gate, the verified summary's
  numbers, and an `asOf` test that pins "asOf = the last bar scores identically; an earlier asOf
  scores differently; before the feature floor there is no score at all".

## 8. Reproducing

```bash
node docs/measurements/scratch/lean_walkforward.js                       # the replay (~2 min), prints every table above
node docs/measurements/scratch/lean_walkforward.js --json=data/news/lean_walkforward.json \
     --trades=docs/measurements/scratch/out/lean_walkforward_trades.json  # the artifacts the panel reads
node --test test/newsLean.test.js
curl -s "localhost:4000/api/news/signals?days=3" | node -e "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>console.log(JSON.parse(s).verified.verdict))"
```

## 9. The honest limit

Nothing here makes the news lean a trade; it makes the board honest about that. The one entry gate
that survived was chosen on SELECT and confirmed on CHECK, and even it only stops the worst cohort —
the surviving cohort is not better than the newsless control. A lean remains what the footer always
said it was: a described tag with its measured base rate beside it, which trades nothing.
