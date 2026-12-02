# The news key idea — line-by-line audit

**Sections 1–4 are research; section 5 is the plan and what was built from it.** No news-derived
BUY/SELL call exists or is proposed — §4 states what would have to be true first, and none of it is.
Date: 2026-10-24 · All numbers below were produced by the scripts named at the end, on data already on disk.

---

## 1. The key idea as it stands, restated as testable lines

The proposal threaded through this project is:

> Get NSE filings fast, watch how the market takes them, and call the trade.

That decomposes into twelve claims. Each is below with a verdict: **KEEP**, **FIX**, or **DELETE**.

| # | Line of the key idea | Verdict | The number that decides it |
|---|---|---|---|
| L1 | Filings arrive fast enough to trade on | **FIX** | median 47–88 s after the exchange timestamp in clean market hours; min 0.9 s; poll interval is 20 s |
| L2 | A filing moves the stock in a direction its type implies | **FIX** | only ORDER moves *enough to pay for*: +0.83 % by the first fillable minute (t=5.3). OTHER is also statistically nonzero (+0.06 %, t=2.3) but one-tenth of a round trip. BOARD does **not** replicate across samples (§2.2). ROUTINE +0.02 %; RESULTS 0.00 % |
| L3 | The postclose gap fades the next session, and the fade is the edge | **DELETE** | the fade is real but it is a *gap* effect: plain gap-ups fade 0.25–0.47 %, filing gap-ups 0.11–0.28 % |
| L4 | The fade is news-driven | **DELETE** | gap-matched delta +0.05 % (t=2.2) and +0.001 % (t=0.0) in the tradeable bands |
| L5 | ORDER/BOARD are the news-specific fades worth building calls on | **DELETE** | ORDER delta −0.34 % (t=−2.7) but 58 % of it is five names; BOARD −0.50 % (t=−3.7) — both die in the holdout |
| L6 | The fade survives out of sample | **DELETE** | every bucket decays: ORDER −0.40 %→−0.23 %, BOARD −0.76 %→−0.29 %, RESULTS flat |
| L7 | The ML lean can score a news trade from history | **DELETE** | it is trained on daily bars; the whole reaction is inside the first 60–120 s |
| L8 | Daily bars are enough to measure the reaction | **DELETE** | a daily bar cannot see a 1-minute move; 63 % of the 5-minute move happens in minute one |
| L9 | Angel One supplies the measurement layer | **FIX** | it supplies price/depth/ticks at 1-minute history. It supplies **no** announcement feed |
| L10 | A 5-minute rule is granular enough | **FIX** | fine for *exit*, too coarse for *entry*: 61–68 % of the 5-min move is in the first minute |
| L11 | A gap-down after a filing bounces like any gap-down | **DELETE** (it is the opposite) | filing gap ≤ −3 % recovers +0.77 %, plain gap-down +2.06 % — delta −1.29 % (t=−7.6) |
| L12 | Live BUY/SELL calls can be given on the news | **DELETE** | at our measured latency every bucket is net-negative after costs (ORDER is exactly break-even at +0 m, negative at +1 m); the survivors are *avoidance* rules, not entries |

**Net result: one line of the original idea survives (as an exclusion rule, inverted), four are repairable (L1, L2, L9, L10 — latency, breadth, the measurement layer and the bar size), the rest should go.**

---

## 2. The measurements behind the verdicts

### 2.1 How fast we actually see a filing (L1)

Source: `data/news/flash.jsonl`, 406 rows, 2026-10-21 → 2026-10-23, poll interval 20 s (`Server.js`, `FLASH_OPEN_MS`).

| IST hour | 10 | 11 | 12 | 13 | 14 | 15 | 16–20 |
|---|---|---|---|---|---|---|---|
| median lag | 2149 s | 47 s | 60 s | 88 s | 57 s | 870 s | 137–205 s |

- Best steady hour: **47 s**. The 10 h and 15 h figures are backlog/backfill, not steady state.
- Minimum observed: **0.9 s**. The exchange occasionally publishes with almost no delay.
- The 20-second poll is *not* the bottleneck — the median is ~3× the poll interval, so most of the lag is on NSE's side.

**What that means:** a filing is seen roughly **one minute** after it is stamped, and the first 1-minute bar is therefore usually over. Any design that assumes "we hear it in seconds" is wrong, and any design that assumes "we can buy before the first bar completes" is also wrong.

### 2.2 What the stock does in that first minute (L2, L7, L8, L10)

1-minute bars, 995 filing symbols available, market-hours filings only, one event per symbol per 30 minutes, 200 symbols sampled (`docs/measurements/scratch/news_intraday2.js`, 4,482 events; `docs/measurements/scratch/news_intraday_study.js`, 2,976 events on an independent 250-symbol draw).

Jump = change from the last bar *before* the filing minute to the close of the first bar *at/after* it — i.e. the price you can realistically pay.

**All four columns are gross of cost** (the drift columns of §2.5 and §2.3 are net; do not compare across without adding the 0.10 % back).

| bucket | n | jump (already gone) | +30 m from entry | to close | jump t |
|---|---|---|---|---|---|
| ROUTINE | 1,978 | +0.02 % | −0.01 % | −0.09 % | 0.84 |
| OTHER | 1,204 | +0.06 % | +0.05 % | −0.09 % | 2.31 |
| RESULTS | 244 | 0.00 % | −0.18 % | −0.29 % | 0.00 |
| ORDER | 66 | **+0.83 %** | +0.10 % | −0.35 % | **5.30** |
| BOARD | 95 | +0.39 % | −0.40 % | −0.70 % | 2.55 |
| MANAGEMENT | 89 | −0.01 % | −0.17 % | −0.04 % | 0.06 |

(The 200-symbol draw also produced CAPITAL n=46, jump +0.07 %, t=0.86 — nothing — and RISK n=3, t=5.32. A t-statistic on three observations is not evidence; both are left out of the table for that reason, and the convention used elsewhere in this document is n ≥ 20.)

**BOARD does not replicate.** The independent 250-symbol draw (`intraday_study_rows.json`, n=88) puts BOARD's jump at **+0.03 %, t=0.36** — nothing. Same measurement, same method, opposite conclusion. The +0.39 % above is one sample of 95 events and should be treated as unestablished, which is why the breadth line (L2) rests on ORDER alone. ORDER, by contrast, moves in both draws (+0.83 % t=5.3 and +0.39 % t=5.15).

At entry delayed by our measured ~1 minute, ORDER's jump becomes **+0.95 %** and everything after it is negative.

**So:** the only filing type that moves a stock within a minute *and clears its own cost* is an order win, and by the moment we can act it has already paid +0.83 %. The remaining drift is +0.10 % gross — below the round trip at any size under ₹73 k, and only +0.018 % net at ₹1 L.

### 2.3 Is the post-news move news, or just a pop? (L3, L4, L11)

This is the control the earlier daily study was missing. Same 200 symbols, same sessions, every 15th minute, **excluding any minute within 60 minutes of that symbol's own filing** — 967,703 quiet-minute observations (`docs/measurements/scratch/news_intraday3.js`). Entry delayed one bar in both tables, net of 0.10 %.

| 1-minute move | news (n) | news +30 m | news to close | quiet (n) | quiet +30 m | quiet to close |
|---|---|---|---|---|---|---|
| > +2 % | 153 | −0.29 % | −0.74 % | 79 | −0.64 % | **−1.12 %** |
| +0.7…+2 % | 243 | −0.17 % | −0.30 % | 2,575 | −0.16 % | −0.32 % |
| < −2 % | 107 | −0.17 % | −0.16 % | 36 | **+0.96 %** | **+0.80 %** |
| −2…−0.7 % | 175 | −0.11 % | −0.50 % | 1,641 | +0.09 % | +0.02 % |

**Two findings, and they point in opposite directions from the original idea:**

1. **A pop fades whether or not there is news — and news pops fade *less* than quiet pops** (−0.74 % vs −1.12 % to close). Shorting the news pop is strictly worse than shorting a random pop. L3/L4 die here.
2. **News removes the bounce.** A quiet stock that drops >2 % in a minute recovers +0.80 % by the close. The same move on a filing day does not recover at all (−0.16 %). The difference is ~1 percentage point and it is the only *news-specific* behaviour in the intraday data.

### 2.4 The one claim that survives its own tests (L11)

Daily bars, postclose filings only, filing day = the next session; control = the same 867 symbols with **every** filing session removed (`docs/measurements/scratch/fade_control2.js`, `docs/measurements/scratch/news_gapdown_oos.js`). Long at open, hold to close.

| gap band | filing n | filing O→C | control n | control O→C | delta | t |
|---|---|---|---|---|---|---|
| ≤ −5 % | 303 | +1.23 % | 397 | +3.16 % | **−1.93 %** | −5.0 |
| ≤ −3 % | 875 | +0.77 % | 1,610 | +2.06 % | **−1.29 %** | −7.6 |
| −3…−1 % | 3,795 | +0.21 % | 13,281 | +0.32 % | −0.12 % | −2.2 |
| flat | 19,635 | −0.13 % | 84,711 | −0.14 % | +0.00 % | 0.2 |
| +0.3…+1 % | 13,488 | −0.20 % | 58,151 | −0.25 % | +0.05 % | 2.2 |
| 1…3 % | 5,870 | −0.28 % | 21,705 | −0.28 % | +0.00 % | 0.0 |
| ≥ +3 % | 1,445 | −0.11 % | 2,726 | −0.47 % | +0.36 % | 2.7 |

The ≤ −3 % band passes everything that killed the fade buckets:

- **Out of sample:** first half −0.755 % (t=−3.6), second half **−2.03 %** (t=−6.9) — it strengthens, it does not decay.
- **Concentration:** 875 events over **431 symbols and 191 days**; delete the five worst names and the delta is −1.27 % (t=−7.3). Not a few names.
- **Cost:** the delta (−1.29 %) is an order of magnitude larger than the round trip (0.082 % at ₹1 L, 0.271 % at ₹20 k).

The −3…−1 % band does **not** survive: dropping five names takes it to −0.04 % (t=−0.8) and the second half is zero. Ignore it.

**How to read it honestly:** buying a gap-down at the open still makes money on filing days (+0.77 %). The news does not create a short signal — shorting it loses 0.77 %. What it does is **remove the bounce**, so the rule is an exclusion: *do not buy a deep gap-down on a stock that filed bad news; the usual +2 % recovery is not there.*

### 2.5 The 5-minute question (L10)

Fraction of the whole 5-minute post-filing move that is already inside the first minute:

| bucket | first minute | +5 m | share in minute one |
|---|---|---|---|
| ORDER | +0.389 % | +0.620 % | **63 %** |
| RESULTS | +0.052 % | +0.076 % | 68 % |
| CORPORATE_ACTION | +0.035 % | +0.057 % | 61 % |

And after entry, the residual drift is entirely inside 5 minutes (ORDER f5 +0.231 % vs f30 +0.182 % — it shrinks, nothing accumulates later).

**Verdict:** 5-minute bars are adequate to *measure* and to *exit*; they are too coarse to *enter*. A 5-minute signal acts after two-thirds of the move and after the whole of the only bucket that moves.

### 2.6 What the extra systems cost (all buckets)

Real Angel One intraday round trip, computed with the repo's own `angelone/charges.js` (brokerage 0.1 % capped ₹20/side, STT 0.025 % sell, exchange 0.00297 %, stamp 0.003 % buy, 18 % GST, SEBI):

| position size | round-trip cost | net on a +0.10 % gross edge |
|---|---|---|
| ₹20,000 | **0.271 %** | −0.171 % |
| ₹50,000 | 0.129 % | −0.029 % |
| **₹73,000** | **0.100 %** | **break-even** |
| ₹1,00,000 | 0.082 % | +0.018 % |
| ₹2,00,000 | 0.059 % | +0.041 % |
| ₹5,00,000 | 0.044 % | +0.056 % |

**Break-even is ~₹73,000, not ₹2 L.** A news trade whose entire remaining edge is +0.10 % gross is negative *below* ₹73 k and positive above it. Costs do not kill this idea at a retail size — they make it vanish. The honest statement of the problem is not "costs decide it", it is that the edge is **+0.018 % net at ₹1 L**: positive, but so thin that one bad fill, one slip or one wider-than-measured round trip erases it. The idea fails on the size of the edge, not on the cost.

---

## 3. Angel One: what it can and cannot measure

Researched from Angel One's SDK source, forum rate-limit notices and docs (links in §6). Where the published numbers conflict, both are given and the conservative one is recommended.

### 3.1 Hard limits

| Capability | Limit | Consequence for this idea |
|---|---|---|
| Historical `ONE_MINUTE` | 30 days per request | 1 year of 1-min history = 12 requests/symbol |
| Historical `FIVE_MINUTE` | 90 days per request (forum moderator says 100) | 1 year = 4–5 requests/symbol |
| Historical rate | 3 req/s, 180/min, 5,000/hour | 867 symbols × 1 year of 1-min ≈ 10.4 k requests ≈ 58 min of fetching |
| Reported 500-row response cap | user report, unconfirmed | always verify returned first/last timestamp, never assume the range was served |
| WebSocket subscriptions | 1,000 token-mode subs per session; 3 concurrent connections per client code | enough for the whole filing universe in SNAP_QUOTE (one mode each) |
| `DEPTH` mode | 20 levels, NSE cash only, ≤50 tokens per subscribe call | 20-level tape for at most 50 names per subscribe |
| `SNAP_QUOTE` | best-5 bid/ask + total buy/sell qty + day OHLC + avg price + last traded qty + **exchange timestamp** + circuit limits | this is the mode to record: it carries the fields a reaction study needs |
| Quote REST `FULL` | same fields as SNAP_QUOTE; 50 tokens/request; published 1 req/s (a separate table says 10) | use ≤1 req/s |
| Announcements / filings | **none** — no endpoint in the SDK or docs | news must come from NSE (or a paid feed). Angel One cannot time the news |
| Tick latency | anecdotal 20 ms (LTP), 100 ms–2 s (depth); no SLA | measure it ourselves from the packet's `exchange_timestamp` |

### 3.2 What the project already has

- `angelone/historical.js` — `getCandleData`, supports `ONE_MINUTE`/`FIVE_MINUTE`/`FIFTEEN_MINUTE`.
- `angelone/marketFeed.js` — WebSocket v2 with `LTP/QUOTE/SNAP_QUOTE/DEPTH`, correct binary packet parsing (ported from Angel's own SDK), 429 handling, reconnect.
- `angelone/marketQuote.js` — REST `FULL` quotes, 50 tokens/call, 1.1 s spacing.
- `strategies/orderflow/armCapture.js` — subscribes its **own** SNAP_QUOTE correlation id and records best-5 depth + total buy/sell quantity to the tape, joined by symbol.
- `data/ohlcv_1m_full/` — **1,033 symbols × ~220–340 sessions of 1-minute bars** (mostly 2025-07-18 → 2026-10-05). This is why §2 could be measured at all.
- `data/news/flash_history.jsonl` — 254,386 exchange-stamped filings, 2025-05-31 → 2026-10-21; 78,412 during market hours; **40,699** of those have 1-minute bars.

### 3.3 What is actually missing — the measurement spec

Nothing in the list above needs to be built from scratch. The gap is **event-triggered capture**: the tape currently arms on a board scan, not on a filing. If this idea goes ahead, this is the measurement to take:

**Per filing event, record**

| field | source | why |
|---|---|---|
| `ts` (exchange), `seenAt`, `lagMs` | NSE poll | the event time and our real latency, per event |
| last trade + best bid/ask immediately before `ts` | tape | the honest "before" price |
| every tick for 0–120 s: `exchange_timestamp`, ltp, ltq, volume, **totalBuyQty/totalSellQty**, best-5 depth | SmartAPI SNAP_QUOTE | resolves the first minute, which 1-min bars cannot |
| `NIFTY` 1-minute bars for the same minutes | `data/ohlcv_1m_full/NIFTY.json` | abnormal return, not raw return |
| circuit band / day high-low | SNAP_QUOTE | exclude band-locked observations, which are censored |

**Per event, compute**

1. **Immediate impact** at +5 s / +15 s / +30 s / +60 s (tick-based, not bar-based).
2. **Abnormal return** vs NIFTY over 1/5/15/30 min — the raw return is not a measure of the news (see §6).
3. **Depth reaction**: change in best-5 imbalance and spread, in the same windows.
4. **Volume surprise**: first-60 s volume vs the same stock's median volume in that minute-of-day.
5. **The tradeable version at our latency**: entry at `seenAt` + 5 s, then MFE/MAE at 5/15/30 min and at close.
6. **Censoring flags**: band-locked, <N trades in the minute, stale-price minutes — each reported separately, never silently dropped.

**Known pitfalls to design in from the start** (Indian intraday): 2/5/10/20 % price bands censor the tape; illiquid names print stale last-trades for minutes then jump; bid-ask bounce of half a tick materially moves a 1-minute return; timestamps must be dissemination time, not document or story time; simultaneous filings cannot be attributed to one item.

---

## 4. What survives, and what would have to be true

**Survives (as an exclusion rule, not a call):**
> A filing that is followed by a deep gap-down (≤ −3 %) does not produce the usual intraday bounce. Delta −1.29 % vs a gap-matched control, t = −7.6, 875 events across 431 symbols and 191 days, both halves of the sample negative, unaffected by removing the worst five names, and ~15× the round-trip cost.

**Repairable (L1, L2, L9, L10):** the latency line and the "news moves the stock" line should be restated with the measured numbers — ~1 minute, and only ORDER moves.

**Gone:** the fade, the news-specific fades, the ML lean, daily-bar measurement, and any live BUY/SELL call derived from direction alone.

**What would have to be true before a news *entry* could be called:**

| condition | required | measured | met? |
|---|---|---|---|
| a filing type whose jump is *small* relative to its subsequent drift | jump < drift | ORDER jumps **+0.83 %**, drifts **+0.10 %** — the reverse | **no** |
| latency that leaves the drift intact | ≲5 s | ~60 s median, and 61–68 % of the move is inside minute one | **no** |
| a position size whose round trip is below the edge | >₹73 k | ₹1 L already clears it at **+0.018 % net** | **yes — but trivially** |

The size condition, which the earlier draft of this document got wrong (~₹2 L, actual break-even
₹73 k), is the one that *is* satisfied. That is not good news: it means the trade is legal and
survivable and still not worth taking, because +0.018 % net per trade has no margin for error. The
idea fails on the first two rows, and no position size fixes them.

---

## 5. The implementation plan — and where it lives

Approved 2026-10-24 as three items. **This document is the plan of record**: every file it
spawned names this path in its own header, so nothing can be read as a finding detached from
the measurement behind it.

| # | plan item | status | file |
|---|---|---|---|
| 1 | Restate the docs that still quote the fade as a finding | **done** | `docs/NEWS-FLASH-LANE-2026-10-21.md` (correction banner added) — `docs/NEWS-WALKFORWARD-2026-10-21.md` needed none, it already concluded "the news tag does not beat the gap" |
| 2 | Add the gap-down exclusion where an entry is decided | **done** | `common/news/filingExclusion.js` (new) → wired into `common/market/liveStrategyEngine.js` |
| 3 | Arm tick capture on filings | **done** | `common/news/filingCapture.js` (new) → wired into `Server.js`'s flash poll |

### Item 1 — the restatement

`NEWS-FLASH-LANE-2026-10-21.md` described the postclose fade without a control. It now carries a
banner stating that the fade is gap-driven, not news-specific (§2.3 of this document), and that the
one news-specific effect is the opposite — a deep gap-down does not bounce.

### Item 2 — the gap-down exclusion

`common/news/filingExclusion.js` is the rule, and it is deliberately small:

- **`decide({hasPostcloseFiling, gapPct, side}, {strict})`** — pure, no store, no broker. BUY only;
a filing still earns +0.77 %, so this is never a short signal. Returns
`{excluded, code, basis}` where `basis` carries the measurement, so a refusal on the board can
state its own evidence rather than a bare code.
- **`NEWS_GAPDOWN_DEEP`** (gap ≤ −3 %) — the band with t=−7.6.
- **`NEWS_GAPDOWN_MODERATE`** (−3 % … −1 %) — the weaker band (t=−2.2). On by default because the
planner's whole job is refusing weak entries; set `strict: false` if a caller wants only the
strong band.
- **`loadFilingDays()`** — one synchronous pass over `flash_history.jsonl`, cached by mtime **and**
a 120 s floor. The floor exists because the poller appends during the session, so mtime alone
re-parses ~40 MB every 20 s inside the scan loop — a stall, not a refresh. Staleness is harmless:
the gap was fixed at the open, so a filing landing mid-session cannot change today's decision.
- **`previousSessionDay()` / `filedSessionBefore()`** find the trading session immediately before
today — skipping weekends and Indian exchange holidays — and exclude only if the symbol filed after
15:30 **on that exact session**. The first version walked back up to 7 calendar days and took the
first filing anywhere in the window; the backtest below caught it and it was excluding ~3× too many
sessions. See §5.1.

**Where it is wired.** `liveStrategyEngine.js`, in the one funnel every entry passes through. The
gap is computed from `bars[0].o / q.close − 1` (today's first 1-minute bar over the previous close,
from `liveQuoteEngine.js:125`). Two things were fixed during the wiring and are worth knowing:

- the exclusion set is declared **outside** the `isOrbLate` guard, because the "strategy that fired
  on nothing" fallback reads it too — declared inside, that fallback threw a `ReferenceError` on
every quiet strategy, which is most of them;
- that fallback row is a **display row, not an entry**, so the exclusion prefers an unexcluded name
  and only falls back to an excluded one when every candidate is excluded. Blank tier tables are
  the failure the tables were built to stop, and an exclusion must not reintroduce it.

### 5.1 The backtest of the rule — and the bug it found

`docs/measurements/scratch/gapdown_exclusion_backtest.js` · `data/news/gapdown_exclusion_backtest.json`

The daily study compared **means**. A lower mean does not by itself justify refusing trades: a
subset can earn less and still be worth taking. So the rule was backtested as a rule.

**Strategy under test** — the population the exclusion actually touches: a BUY at the open of a
session that gapped ≤ −3 %. Stop −2 %, target +2 %, time exit at the close. When both levels sit
inside one day's range the trade resolves to the **stop**, because daily bars cannot order the two
and the pessimistic answer is the only honest one. Net of the ₹1 L round trip (0.082 %).

898 symbols · 561 sessions · 2,494 qualifying trades · 2024-06 → 2026-10.

| | n | win | expectancy | profit factor | total |
|---|---|---|---|---|---|
| **without** the exclusion | 2,494 | 60.3 % | +0.394 % | 1.55 | +982 % |
| **with** the exclusion | 1,841 | 65.6 % | **+0.593 %** | **1.97** | +1,092 % |
| the 653 it removes | 653 | 45.6 % | −0.167 % | 0.83 | — |

**It passes the bar that was set for it: fewer bad trades, similar good ones.** Expectancy rises
+0.199 % per trade and profit factor rises +0.42, while the trades it refuses are genuine losers
(−0.167 %, PF 0.83, 45.6 % win) rather than the coin-flip they would have to be to be neutral.

| split | without | with | delta |
|---|---|---|---|
| first half (→ 2026-01-12) | +0.265 %, PF 1.34 | +0.469 %, PF 1.71 | **+0.204 %, PF +0.36** |
| second half (out of sample) | +0.437 %, PF 1.63 | +0.634 %, PF 2.06 | **+0.197 %, PF +0.44** |

The delta is almost identical in the two halves, which is what separates this from a fit. By year:
2025 +0.274 %, 2026 +0.198 %; 2024 shows no delta because the filing store begins 2025-05-31.

**Robustness across exits** — five stop/target settings, all of them improving expectancy and PF.
(These are computed with the study's session tagging rather than the shipped module, which differs on
~0.5 % of sessions and is why the 2 %/2 % row reads +0.233 % here and +0.199 % above. Both are honest;
the headline table is the rule that actually runs.)

| stop / target | expectancy | profit factor | total P&L |
|---|---|---|---|
| 1 % / 1 % | +0.102 % | +0.17 | **+291 %** |
| 2 % / 2 % | +0.233 % | +0.50 | **+114 %** |
| 3 % / 3 % | +0.286 % | +0.69 | −119 % |
| 2 % / 4 % | +0.311 % | +0.74 | −165 % |
| 3 % / 6 % | +0.351 % | +0.87 | −277 % |

**The honest caveat, and it matters.** At wide exits the refused trades are still *profitable*
(+0.16 % to +0.37 % each), so total P&L falls in three of the five settings even as per-trade quality
rises. The rule makes the book **better per trade, not necessarily bigger** — that is exactly the
bar it was asked to clear, but it must not be sold as a P&L lift. It only adds net rupees where the
exits are tight enough that the missing bounce actually costs a trade.

**What this does not prove.** The baseline's absolute profit factor (1.55–2.49) is not trustworthy:
the bar cache is survivorship-filtered (only symbols with data today) and the fills assume no
slippage. The comparison is valid because both arms are measured on the same population with the
same exits; the level is not.

**The bug the backtest found.** Tagging the trades showed the live rule excluded **34,884 sessions
on the first 200 symbols where the study excludes 11,358** — 3× too many. `filedSessionBefore` walked
back 7 calendar days and returned the first filing in that window, so a single filing suppressed
entries for up to a week, and a postclose filing even suppressed **its own session**, which had
already closed. After the fix the same comparison is 10,455 vs 11,358, with 0.5 % over-exclusion and
the remainder under-excluding only where the holiday calendar has no entry (it starts 2026), which
fails open. Pinned in `test/filingExclusion.test.js` (15 tests).

### Item 3 — arming capture on filings

`common/news/filingCapture.js` decides **which** names; the broker calls stay in `Server.js`. The
problem it closes: the capture's universe is fixed at startup (`board.okSymbols` + the GB01 list,
capped by `GB_TICK_CAPTURE_LIMIT`), so a filing on a name outside that list produced a headline and
**no tape** — and ticks cannot be regenerated. §2.5 measured the first minute as carrying 61–68 % of
the five-minute move, so that minute was being lost by construction.

The chooser encodes three constraints, each with a cost if ignored:

1. **Session quota.** Angel allows 1,000 token-mode subscriptions per session; the base arming takes
   up to `GB_TICK_CAPTURE_LIMIT` (default 500), so the headroom for filing arms is real but finite.
`FILING_CAPTURE_HEADROOM` is 400, and the live cap is `min(400, 1000 − armed.size)`.
2. **No re-subscribe.** The SDK ignores duplicates, but the call is not free and the caller would log
   a phantom arm. `armed` is a `Set` seeded from the base arming.
3. **Materiality.** A postclose filing's reaction is **tomorrow's** session, so subscribing now buys
tape for a session nobody watches. `duringSessionOnly` drops those; the clock is passed in rather
than read inside the chooser, so the rule stays testable.

On arrival, the token is **registered with the capture before the first tick** (a token registered
lazily stores a bare number the event can never find), then subscribed on `CAPTURE_CORRELATION` in
`ANGEL_MODE.SNAP_QUOTE` — the same mode and id as the base capture, because a different mode changes
what the tape records and a different id would silently switch the index feed's subscribers.

**Never throws.** A capture failure increments a counter and logs; it must not stop the flash lane
from recording the headline, and must never take the trading server down.

### 5.2 The Java implementation

`src/main/` · `./src/main/run.sh backtest` · readme at `src/main/README.md`

The key idea is now implemented twice — once in the Node server that trades, and once
as a standalone JVM module under `com.keyidea` — on the explicit instruction to complete
it in Java. Plain `javac`, no Maven/Gradle, no downloaded jars: the module reads the
same `flash_history.jsonl`, `_bars/*.json` and `tradingHolidays.json` through a
~150-line JSON parser of its own.

**Why a second implementation is not just duplication.** It is a parity test. An
independent parser, calendar and simulator reaching the same trades means the result is
not an artefact of one loop's edge cases:

| | Node | Java |
|---|---|---|
| trades | 2,494 | 2,494 |
| without: expectancy / PF | +0.394 % / 1.55 | +0.393 % / 1.55 |
| with: expectancy / PF | +0.593 % / 1.97 | +0.592 % / 1.97 |
| removed: n / expectancy | 653 / −0.167 % | 653 / −0.167 % |
| OOS delta, first / second half | +0.204 % / +0.197 % | +0.204 % / +0.197 % |

**What it emits.** Only two things, and it labels them by evidence rather than by
confidence: `AVOID` for a deep gap-down on a name that filed after the previous close
(firm, t=−7.6), and `CANDIDATE` for a deep gap-down the rule did *not* refuse — which
carries its own caveat about survivorship and slippage, because it is a daily-bar result
and not a news signal. There is **no directional news call**, for the reasons in §4.

**The same bug, pinned twice.** `TradingCalendar.previousSession` returns only the
immediately preceding trading day, and `SelfTest` asserts that a filing excludes the next
session but neither its own day nor any session after that. The Node equivalent is
`test/filingExclusion.test.js` (15 tests); the Java `selftest` runs 33 checks.

### 5.2b The live output — `GET /api/news/calls`

`common/news/keyIdeaCalls.js` · `test/keyIdeaCalls.test.js` (11 tests)

The plan was implemented but had no OUTPUT: the store recorded headlines,
`filingCapture` armed tape and `filingExclusion` refused entries, all into a console log.
Nothing ever said, in one place, "this name filed after the close, gapped X % today, and
here is the call with its basis". That join is now an endpoint and a durable book at
`data/news/keyidea_calls.json`.

Three kinds of row, deliberately different, because their evidence differs:

| kind | meaning | evidence |
|---|---|---|
| **AVOID** | the exclusion fired, a BUY is refused | firm — delta −1.29 % (t=−7.6); +0.199 %/trade and PF 1.55 → 1.97 as a rule |
| **CLEAR** | filed, but the gap is not deep enough | **not a signal.** no news entry edge exists (§4); the row says only that no exclusion applies |
| **NO_QUOTE** | filed, no usable quote | reported, never dropped — an absent quote is a fact about the feed, and dropping it would read as a clean bill of health |

**Two design points that matter.**

- **The endpoint refuses a past date.** It quotes LIVE, so scoring a historical session
  would compute that session's gap from today's open and previous close — a real number
  with a wrong label. `?day=` earlier than today returns 400 and names the backtests
  instead.
- **Quotes are batched 45 at a time.** The REST FULL endpoint documents 50 tokens per
  request at 1 req/s; a single 500-token POST is rejected, and a rejected quote turns
  every row into `NO_QUOTE`, which looks like a clean bill. `collectLive` takes its quote
  source as an argument so the batching, the error handling and the truncation reporting
  are covered by tests without a broker session.

**A measured limitation, not hidden.** On a live 2026-10-21 run the book returned 191
filed symbols: 3 AVOID, 14 CLEAR and **174 NO_QUOTE**. The quote feed resolves symbols
through the instrument master, and most small caps in the filing universe are not in it.
The rule can only speak about names it can price; the endpoint reports that split rather
than presenting 191 rows as if it had judged them all.

### 5.3 Which exit rules make the exclusion add rupees

`docs/measurements/scratch/gapdown_exit_rules.js` · `data/news/gapdown_exit_rules.json`

§5.1 reported that the exclusion raises per-trade quality at every exit but total P&L only
at tight ones. This asks which exits, and why.

**The identity that reduces the question to one thing.**

```
total(with) - total(without) = - SUM(net of the refused trades)
                             = - n_refused x expectancy(refused)
```

With a fixed trade count that is exact. So the exclusion adds rupees **if and only if the
trades it refuses would have lost**. There is no third case, and no amount of exits can
create one. "Which exits make it add rupees" is therefore "for which exits do filing-day
deep gap-downs lose" — and the boundary is set by the **target**, not the stop.

| stop / target | full | first half | second half | kept exp | verdict |
|---|---|---|---|---|---|
| 2 % / 1.5 % | +234 % | +89 % | +145 % | +0.352 % | **stable** |
| **2 % / 2 %** | **+114 %** | **+64 %** | **+50 %** | **+0.626 %** | **stable** |
| 3 % / 1.5 % | +161 % | +93 % | +68 % | +0.475 % | **stable** |
| 3 % / 1 % | +328 % | +129 % | +198 % | +0.158 % | **stable** |
| 4 % / 1 % | +292 % | +117 % | +176 % | +0.274 % | **stable** |
| 3 % / 2 % | +43 % | +63 % | −20 % | +0.743 % | sign flips |
| 3 % / 3 % | −119 % | +24 % | −143 % | +1.117 % | sign flips |
| 2 % / 6 % | −218 % | +14 % | −231 % | +1.447 % | sign flips |

**The target is the boundary, and the stop is nearly irrelevant** — the full-sample grid is
flat down each column. Every target at or below 2 % adds rupees at every stop from 0.5 % to
5 %; every target at 3 % or above takes them away. The sign flips across halves for 3/2, 3/3
and 2/6, so those are not usable — the first half alone would have said the wide targets
worked, and it would have been wrong.

**Why.** At 2 %/2 %, the refused trades reach their target **43.4 %** of the time against
**62.6 %** for the trades the rule keeps — that 19-point gap is the missing bounce, and with
a 1:1 payoff it decides the sign. Widen the target and the payoff per hit grows faster than
the hit rate falls (at 3 % the refused book is +0.068 %), so refusing starts to cost. Widen
it further and neither group reaches the target: both exit at the close, where filing
gap-downs **still earn their +0.77 % open-to-close** (§2.4) — so refusing forfeits real
money, not missing money.

**Every other exit family costs.** Close-only −429 %, trailing 1–5 % −128 % to −549 %,
hold 2/3/5 sessions −21 % to −195 %, stop-only −252 % to −338 %. All of them let the
positive open-to-close drift be collected, and that drift is the thing the exclusion is
built on top of, not against.

**The trap in the grid.** The highest total delta, 2 %/0.5 % at +559 %, has a kept book of
**−0.275 %** — a losing strategy made less losing. Ranking cells by total delta alone would
pick exactly the cell you must not trade. The usable cells are the ones that both add rupees
and keep a profitable book; of those, **2 %/2 %** is the cleanest, because it is the only
stable cell with a 1:1 payoff and a kept expectancy above half a percent.

The standard backtest config is already 2 %/2 %, so §5.1 was measuring the right thing.

### Not done, deliberately

- **No news-derived BUY/SELL call.** §4 states what would have to be true first. None of it is.
- **No new threshold for the over-move gates.** The over-move study bounds exhaustion on ordinary
  minutes; justifying a new number needs the live scan's own candidates
  (`docs/OVER-MOVE-ADDENDUM-2026-10-24.md`, §7).
- **No tick-level confirmation of the gap-down rule yet.** §5.1 backtests it on **daily** bars, which
  is the only resolution the measurement layer already holds for every filing symbol. Arming capture
  on filings is what makes the intraday version possible later; it does not perform it.
- **No claim that the exclusion raises total P&L.** §5.1 says the opposite at wide exits. It raises
  per-trade quality; whether that becomes rupees depends on the exit rules it is paired with.

---

## 6. Open questions this research did not settle

1. ~~Is the gap-down exclusion already in the gap-bounce logic?~~ **Answered during implementation:**
   no. `common/market/bounceSignals.js` is required by **nobody** — it is dead code, with no test. The
   exclusion is wired into `openCall`'s funnel instead, which is where every live entry actually goes.
2. **Does the effect hold on the 5-minute / intraday version of the same event?** §2.3 shows the
   intraday echo (no bounce after a news drop), but the tick-level version is unmeasured — and is now
   measurable, since capture arms on filings.
3. **How much of the −1.29 % is anticipation rather than reaction?** The daily study cannot separate a
   pre-news run-up from the filing itself.
4. **Would a licensed announcement feed fix the latency?** All measurements here are NSE-poll based; a
   paid feed was never tested, so the 60 s figure is a floor for this implementation, not for the idea.
5. **Sector-adjusted vs Nifty-adjusted**: only a broad-market benchmark is available locally; whether
   sector adjustment changes any sign is untested.

---

## 7. Sources

Angel One limits: [rate limits](https://smartapi.angelone.in/smartapi/forum/topic/4387/changes-in-api-rate-limit) · [historical range table](https://smartapi.angelone.in/smartapi/forum/topic/2597/historical-api-call-returning-max-500-records-for-any-time-frame) · [five-minute range moderator reply](https://smartapi.angelone.in/smartapi/forum/topic/4845/max-days-in-historical-data) · [WebSocket 2.0 quota, 3 connections](https://smartapi.angelone.in/smartapi/forum/topic/1861/user-feedback-websocket-2-0-beta-rollout-python-language) · [20-level depth](https://smartapi.angelone.in/smartapi/forum/topic/3987/explore-the-smart-api-websocket-2-0-user-guide-depth-20-beta-testing) · [50-symbol quote / 1 rps](https://smartapi.angelone.in/smartapi/forum/topic/4056/live-market-data-api-quote-endpoint-enhanced-with-50-symbol-bulk-fetch-and-1-request-per-second-rate-limit) · [FULL quote fields](https://smartapi.angelone.in/smartapi/forum/topic/3661/new-feature-announcement-enhanced-real-time-market-data-with-our-market-data-api) · [Python SDK packet layout](https://github.com/angel-one/smartapi-python/blob/main/SmartApi/smartWebSocketV2.py)

Indian intraday event-study evidence: no published NSE study found that reports seconds/minutes response or 1/5/30-minute shares of the move. Daily-window evidence only — [Bhattacharjee & De 2018](https://ideas.repec.org/a/aic/saebjn/v65y2018i1p31-50n95.html), [2022](https://www.uowoajournals.org/aabfj/article/id/966/), [Sehgal & Bijoy 2015](https://ideas.repec.org/a/sae/vision/v19y2015i1p25-36.html), [earnings timing, 2023](https://www.ijfmr.com/research-paper.php?id=4680). This is why §2 had to be measured here rather than cited.

---

## 8. Reproduce

```bash
# daily: gap-matched clean control + holdout + concentration
node docs/measurements/scratch/fade_control2.js
node docs/measurements/scratch/news_gapdown_oos.js

# intraday: reaction at the first fillable price, 0/1/2-minute entry delay, costs, holdout
node docs/measurements/scratch/news_intraday_study.js --symbols=250
node docs/measurements/scratch/news_intraday2.js --symbols=200

# intraday control: quiet minutes, same symbols and sessions
node docs/measurements/scratch/news_intraday3.js --symbols=200

# over-move: where the remaining move vanishes (docs/OVER-MOVE-ADDENDUM-2026-10-24.md)
node docs/measurements/scratch/overmoved_study.js --symbols=200

# the exclusion as a RULE, not a mean: with vs without, stop/target grid, OOS (§5.1)
node docs/measurements/scratch/gapdown_exclusion_backtest.js

# the same rule in Java, as a parity check (§5.2)
./src/main/run.sh backtest
./src/main/run.sh selftest
./src/main/run.sh scan 2026-10-21

# which exits make the rule add rupees rather than only quality (§5.3)
node docs/measurements/scratch/gapdown_exit_rules.js

# the live call book (§5.2b) — start the server, then:
curl -s 'http://127.0.0.1:4000/api/news/calls?refresh=1'

# the exclusion's own behaviour, against the real store
node -e "const f=require('./common/news/filingExclusion');const d=f.loadFilingDays();console.log(d.size,'symbols');"
```

Artifacts: `data/news/intraday_study.json`, `data/news/intraday_study_rows.json`, `data/news/intraday2.json`, `data/news/intraday3_control.json`, `data/news/gapdown_oos.json`, `data/news/gapdown_exclusion_backtest.json`, `data/news/gapdown_exit_rules.json`.

Tests: `test/filingExclusion.test.js` pins the bands and the previous-session matching.
