# ORDER-FLOW DATA AUDIT

**Date:** 2026-10-05 · **Status:** DATA AUDIT ONLY — no strategy, no signal, no backtest.
**Purpose:** Establish exactly what order-flow information exists (a) in the recorded tapes,
(b) forward from today, (c) never — *before* designing any order-flow mechanism. This gates
the "5m shock → 1m confirmation → flow confirmation → 5–30min hold" research track.

**Standing honesty rules enforced by this audit:**

1. `bq`/`sq` are **NOT executed buy/sell volume** and NOT best-bid/ask size. They are the
   exchange's **whole-book pending (unexecuted) quantity totals** — proven empirically below.
2. The replay `delta` is a **proxy** (tick-rule + book-counter inference), **not** true
   aggressor-side volume. Its basis mix is reported, never hidden.
3. No historical best-bid/best-ask **prices** exist anywhere in the corpus.

---

## 1. Inventory — what is on disk

`data/orderflow/` (all files single-session, verified by first/last timestamps):

| file | rows | span (IST) | distinct symbols | status |
|---|---|---|---|---|
| ticks-2026-09-28.jsonl | 3,623,040 | 09:15:31 → 15:30:08 | 938 | complete |
| ticks-2026-09-29.jsonl | 4,466,164 | 09:15:39 → 15:30:39 | 967 | complete |
| ticks-2026-09-30.jsonl | 5,522,980 | 09:15:30 → 15:46:37 | 1,404 | complete (incl. NSETEST entries) |
| ticks-2026-10-01.jsonl | 2,522,534 | **09:22:52** → 15:01:21 | 1,145 | starts 7.8 min late; no 15:01–15:30 tail |
| ticks-2026-10-05.jsonl | 76,913 | 09:24:00 → **09:33:51** | 242 | **INCOMPLETE — 10 minutes only** |
| replay-2026-09-28.jsonl | 194,308 bar-lines | 09:15 → 15:30 | ~877 sampled | complete, legacy harness |
| replay-2026-09-29.jsonl | 225,605 | 09:15 → 15:30 | ~932 sampled | complete, legacy harness |
| replay-2026-09-30.jsonl | 314,184 | 09:15 → 15:45 | ~1,333 sampled | complete, legacy harness |
| replay-2026-10-01.jsonl | 98,526 | 09:22 → 15:00 | ~692 sampled | starts late, legacy harness |

**4 near-complete historical sessions + 10 minutes of 2026-10-05. That is the entire
order-flow history.** 2026-10-02 is a NSE holiday (Gandhi Jayanti); no tape exists for
09-28..10-01 outside these files.

## 2. Field semantics (verified against the writers)

### ticks-* — written by `strategies/orderflow/tickCapture.js` (armed by Server.js when `GB_TICK_CAPTURE=1`, already set in `.env`)

Schema: `{t, s, p, q, v, bq, sq}`

| field | meaning | evidence |
|---|---|---|
| `t` | exchange timestamp (epoch ms) | `tickCapture.js record()` — wall-clock only as counted fallback |
| `s` | symbol | token→symbol registered before first tick |
| `p` | last traded price | `lastTradedPrice` |
| `q` | trade quantity of that print | `lastTradedQuantity` (QUOTE mode required, else 0) |
| `v` | **cumulative** volume traded today | `volumeTradedToday` |
| `bq` | **whole-book total pending BUY quantity** | `totalBuyQuantity` |
| `sq` | **whole-book total pending SELL quantity** | `totalSellQuantity` |

**`bq`/`sq` are pending depth totals, proven empirically (2026-09-29, first 1.5M rows):**
if they were cumulative traded counters they could never fall — they **decrease in 24.6% of
per-symbol transitions** (HDFCBANK 2,868 decreases / 9,626 transitions; SBIN 2,689 / 9,369).
Magnitudes are book-sized: median `bq` 57,805, median `sq` 63,174 (p95 `bq` 763,182).
So: **not best-level size, not traded volume, no prices.** They are a whole-book
supply/demand pressure reading — the same quantity class NSE itself disseminates.

Coverage: nonzero rates ≈91% for `bq`, `sq`, `q`, `v` (200k-row sample, earlier audit).

### replay-* — written by the ARCHIVED gb_scoring harness (`.freebuff/backup/gb_scoring_v2-2203/orderflow/replayLogger.js`)

One line per **sealed 1m bar per symbol**: `{at, ts, symbol, price, bar{o,h,l,c,vol,delta,trades,basis},
momentum, volume, footprint{cumDelta, poc/vah/val, absorption}, location{VWAP,POC,…},
gate{verdict, checks}, layerFlags}`.

**This writer is DEAD.** It was part of the deleted gb_scoring_v2 stack; no replay file was
written after 2026-10-01 even though a tape exists for 10-05. Replay output is a frozen
legacy artifact — useful as reference, **not regenerable and not part of any future mechanism**.

## 3. The `delta` question — validated, with its exact basis mix

The classifier (`.freebuff/backup/…/orderflow/footprint.js classify()`) picks, in order:

1. `bidask` — p ≥ ask → buy, p ≤ bid → sell. **Never fires on historical data** (no bid/ask prices).
2. `exchange-qty` — if Δbq vs Δsq moved on exactly one side between consecutive ticks of the
   same symbol, that side is attributed. **Caveat recorded here:** since `bq`/`sq` are pending
   totals, an increase can be passive arrival *or* the posted remainder of a partial aggressive
   order — it is a book-pressure inference, **not executed aggressive volume**. (The legacy
   harness header calling it "aggressive volume by side" is an overclaim; this audit does not
   inherit it.)
3. `tickrule` — uptick → buy, downtick → sell, unchanged → carry last side (Lee-Ready fallback).

Per-bar `delta` = Σ(+q) for buy-classified prints − Σ(q) for sell-classified (q>0, else count 1).

**Measured basis mix, full day 2026-09-29 (4,392,182 classified ticks):**

| basis | share |
|---|---|
| tickrule | 53.54% |
| exchange-qty | 46.28% |
| unclassified | 0.18% |

**Reconstruction test (RELIANCE, 2026-09-29):** replaying `classify()` over the *ticks tape
alone* (Python port of the frozen JS logic) vs the replay file's stored bars:
**237/240 bar deltas match exactly (98.75%)**, OHLC 238/240 (99.17%). The 3 drift bars are
stream differences between the two stacks (dedup/subscription timing), not algorithmic drift.

**Conclusion:** delta/cumDelta for **any session that has a tape** is reconstructable from the
ticks tape alone, with the basis recorded per bar. It must be labelled **"proxy delta
(tick-rule + book-counter)"** everywhere it appears — never "buy volume vs sell volume".

For reference, the legacy gate on 09-29 fired: 14 SIGNAL / 15,875 WATCH / 209,716 NO-TRADE
(old harness, different rules — recorded only so nobody mistakes it for a result).

## 4. Who records what, forward

| capture | status | scope | fields |
|---|---|---|---|
| Tick tape (`strategies/orderflow/tickCapture.js` via Server.js) | **ARMED** (`GB_TICK_CAPTURE=1` in `.env`) | `data/terminal/board.json` unblocked rows: **254 symbols** (10-05 saw 242) — narrower than the old stack's ~1,100 | `t,s,p,q,v,bq,sq` |
| SNAP_QUOTE depth in `angelone/marketFeed.js` | **parser exists, not wired into capture** (`_parseBest5` → `bestBids`/`bestAsks` only parsed when `subscriptionMode === 3`) | would follow whatever tokens are subscribed | **best-5 bid/ask PRICES + sizes** |
| REST `GET /api/instruments/quote` | live while server runs | per-symbol poll | best-5 depth (prices + sizes) |
| `research/shadow/or1_quote_logger.py` | **never ran** (`or1_quotes.jsonl` absent) — needs the app server running | PIT-eligible universe, 30s poll | best bid/ask prices + sizes |
| replay logger | **dead** (archived harness) | — | — |
| Angel `getCandleData` (historical REST) | available any time | per symbol | `[ts,o,h,l,c,volume]` only |

**Key gap:** the tick tape currently subscribes QUOTE mode → `bq`/`sq` arrive but **no prices**.
Switching the capture subscription to SNAP_QUOTE (parser already written) would record real
best-5 bid/ask per tick going forward — and would activate the classifier's `bidask` basis
(strict aggressor rule), which has **never** had data to run on.

## 5. The three buckets

### POSSESSED — historical, on disk now

- Tick tape `{t, s, p, q, v, bq, sq}` for **4 near-complete sessions** (09-28, 09-29, 09-30
  complete; 10-01 missing first 7.8 min and the 15:01+ tail) + 10 minutes of 10-05.
- From it, reconstructable per session: 1m/5m OHLCV bars, traded-value, **proxy delta /
  cumDelta** (validated 98.75%, basis mix 54/46/0.2), **book-pressure level** `bq/(bq+sq)`,
  book-pressure **changes** Δbq−Δsq, volume shocks, VWAP.
- 4 sessions of frozen legacy `replay-*.jsonl` layer snapshots (footprint/levels/gate) —
  reference only, dead writer.
- Everything else in the corpus is plain OHLCV (Yahoo/Angel candles).

### FORWARD-ONLY — recordable from tomorrow, no history exists

- **Best-5 bid/ask prices + sizes per tick** (SNAP_QUOTE websocket — parser exists, must be
  wired into capture) and via REST quote polling (`or1_quote_logger.py` ready to run).
- With real bid/ask prices recorded, the classifier's strict **`bidask` basis activates** —
  near-true aggressor classification (p ≥ ask = buyer aggressor) *for forward sessions only*.
- Tick tape continues for the board's 254-symbol universe (scope is configurable — the old
  stack recorded ~1,100).
- Any completeness backfill for 10-05 onward, provided the server runs through the session.

### UNOBTAINABLE — do not design anything that needs these

- **Historical best-bid/best-ask prices** (any date before capture runs; Angel historical API
  returns candles only).
- **Historical L2 depth** (per-level book) — never recorded, not served by any available API.
- **Historical true aggressor flags** — NSE does not disseminate historical buy/sell aggressor
  side through Angel; only our proxies exist.
- Any tick data before 2026-09-28 — there is none.
- 2026-10-02 (holiday) and any session where the tape is absent/incomplete.

## 6. Consequences for the one mechanism to be designed

1. It may use **only** possessed fields: `t,p,q,v,bq,sq` → bars, proxy delta, book pressure,
   volume/value. No spread, no depth price, no aggressor flag on historical data.
2. Historical evaluation, if any, is limited to the **4 recorded sessions** and can only ever
   be *development* material (already-read data under the standing discipline).
3. The real test is **forward shadow** on fresh complete sessions — same protocol as OR1/FAM5.
4. Execution cost stays the estimated model (last price + Corwin–Schultz) until the quote
   logger actually accumulates rows; results are labelled accordingly.
5. Going forward, two cheap capture upgrades materially raise data quality:
   **(a)** wire SNAP_QUOTE into `tickCapture` (real bid/ask per tick), **(b)** run
   `or1_quote_logger.py` alongside the server. Both are forward-only; neither changes history.

*Frozen production hashes and `git diff --cached` were unchanged by this audit (verification
in the phase report).*
