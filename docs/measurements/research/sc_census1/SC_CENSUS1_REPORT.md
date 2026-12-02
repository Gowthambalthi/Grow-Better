# SCALPING OPPORTUNITY CENSUS 1
## Descriptive movement / cost-wall study — NORMAL NSE CASH EQUITIES ONLY

**This is not a strategy backtest.** There is no entry, stop, target, PF, win-rate, PASS or FAIL.
No parameter search, no threshold optimisation, no multiple-testing claim. SC Batch 1 is CLOSED;
this census does **not** consume a strategy slot and does **not** reopen any prior plan.

**Central question:** *Where in normal NSE cash equities is there regularly enough short-horizon
movement for a future strategy to have a realistic chance of overcoming 3 / 7 / 10 bp trading costs?*

---

## 0. Headline

| | |
|---|---|
| Observations | **1,894,657** eligible symbol-minutes |
| Unique symbols | **704** |
| Sessions | **12** (dev dense panel; locked 5 sessions NOT read) |
| Median ForwardRange10 | **31.7 bp** |
| 75th / 90th percentile | **51.3 bp / 82.3 bp** |
| P(range ≥ 25 bp) | **0.641** |
| P(range ≥ 30 bp) | **0.533** |
| P(range ≥ 40 bp) | **0.369** |
| P(range ≥ 50 bp) | **0.261** |
| Median movement / 7 bp cost | **4.53×** |
| 90th-pct movement / 7 bp cost | **11.76×** |

**Label: STRUCTURALLY PROMISING — with an INCONCLUSIVE-DUE-TO-DATA-LIMITATION caveat** (only 12
usable historical sessions; see §2). Movement is routinely several times the round-trip cost, but
this census measures *available movement*, not a directional edge.

---

## 1. Universe (point-in-time)

Normal NSE cash equities only. Excluded: futures, options, ETFs/index instruments, SME, T2T/restricted.
ETF-like tickers (`*BEES`, `NIFTY*`, `*ETF*`) removed. Stale bars (zero volume, or open=high=low=close)
skipped per bar.

Frozen PIT screen (identical to SC Batch 1, forward-causal — uses **prior** sessions only):
- trailing-5-session mean daily turnover ≥ **₹25 Cr**
- session first-bar price ≥ **₹100**
- ≥ **16 of the last 20** one-minute bars with nonzero volume
- minimum 5 prior sessions of history

Eligible symbols per session (point-in-time):

| Session | Eligible | Session | Eligible |
|---|---:|---|---:|
| 2026-09-07 | 47 | 2026-09-17 | 537 |
| 2026-09-08 | 535 | 2026-09-18 | 523 |
| 2026-09-09 | 533 | 2026-09-21 | 550 |
| 2026-09-10 | 535 | 2026-09-22 | 546 |
| 2026-09-11 | 542 | 2026-09-23 | 550 |
| 2026-09-15 | 545 | 2026-09-16 | 543 |

2026-09-07 is the PIT warm-up ridge (only 47 symbols clear the 5-prior-session history bar); the
screen then stabilises at ~520–550 names.

## 2. Data window — why this is descriptive, not final evidence

[Session/count detail in [session_summary.json](research/sc_census1/session_summary.json).]

- The corpus contains **22 complete dense sessions**; only **17** have the 5-session PIT warm-up.
- Of those 17, the chronological 70/30 split gives **dev = 12** and **locked = 5**
  (2026-09-24 … 2026-09-30). **The locked 5 sessions were not opened.**
- The other **5** dense sessions (earliest) lack 5 prior sessions and cannot produce PIT eligibility.
- The 4 tick-tape days were **not used** for any decision.
- Per-session observations are highly dependent (overlapping 10-minute windows within the same
  symbol-session); every bucket below is therefore also reported at the **session level** (§12).

Because only 12 sessions underpin every number here, the census is **descriptive**. Future sessions
(after today) should be accumulated for a separate, out-of-sample census update, and any post-today
observations must be labelled separately rather than folded into historical discovery.

## 3. Causality (explicit) and the one future-looking quantity

**All causal features are known at timestamp t:** 1m ATR, 5m ATR, recent realized volatility, recent
average range, trailing volume/range medians, 20-bar high/low, ROC, and every event classification
(§7). None of these use a bar after t.

**The only intentionally future-looking quantity is the measured outcome:**
`ForwardRange10_bp = (max HIGH − min LOW over the next 10 completed 1m bars) / close[t] × 10,000`,
plus the directional `ForwardUpMFE10_bp` and `ForwardDownMFE10_bp`. These are outcome labels, not
inputs. No future information touches universe selection, volatility buckets, event classification,
or baselines.

*(Construction note: observations require ≥20 bars of session context, so the earliest censused
timestamp is ≈09:35 — the 09:15–09:30 window is empty **by construction**, not by absence of movement.)*

## 4. Primary measure and the cost wall

ForwardRange10 is non-directional; it answers *"how much movement was available after this point?"*

| Threshold | P(range ≥ threshold) |
|---|---|
| 5 bp | 0.999 |
| 10 bp | 0.974 |
| 15 bp | 0.889 |
| 20 bp | 0.766 |
| **25 bp** | **0.641** |
| **30 bp** | **0.533** |
| **40 bp** | **0.369** |
| **50 bp** | **0.261** |
| 75 bp | 0.122 |
| 100 bp | 0.063 |

Full distribution (bp): median 31.7 · p75 51.3 · p90 82.3 · p95 109.9 · p99 189.9 · mean 42.7.

At the key levels: the market produces ≥25 bp of 10-minute range about **64%** of eligible
symbol-minutes and ≥50 bp about **26%**. **Reaching 25–50 bp does NOT imply a directional edge** — it
only says the raw movement is there for a mechanism to try to capture.

## 5. Volatility buckets (fixed quantiles)

Each causal volatility feature is split into fixed quintiles Q1–Q5 over the pooled distribution
(boundaries fixed at the 20/40/60/80th percentiles; not optimised).

### 1m ATR% (bp)

| Bucket | n | Symbols | Sessions | median | mean | p75 | p90 | P≥25 | P≥30 | P≥40 | P≥50 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Q1 | 378,932 | 704 | 12 | 19.5 | — | 28.6 | 42.4 | 0.329 | 0.227 | 0.115 | 0.065 |
| Q2 | 378,931 | 704 | 12 | 24.3 | — | 34.8 | 50.5 | 0.476 | 0.341 | 0.181 | 0.103 |
| Q3 | 378,931 | 704 | 12 | 29.7 | — | 42.6 | 61.5 | 0.636 | 0.493 | 0.288 | 0.171 |
| Q4 | 378,931 | 704 | 12 | 38.1 | — | 54.7 | 78.2 | 0.807 | 0.684 | 0.463 | 0.304 |
| **Q5** | 378,932 | 704 | 12 | **63.4** | — | 95.0 | 140.1 | **0.959** | 0.917 | 0.797 | **0.663** |

**Volatility is the single strongest correlate of subsequent movement.** The top ATR quintile
produces a median 10-minute range of **63.4 bp (≈9× the 7 bp cost)** and >50 bp in **66%** of
observations. The same monotone pattern holds for 5m ATR, 10-minute realized volatility and 20-bar
average range ([bucket_summary.json](research/sc_census1/bucket_summary.json)); see §11 for ratios.

Session-level robustness: Q1 never has a session median above 25 bp (0/12); **Q5 exceeds a 50 bp
median in 12/12 sessions** — this is not one volatile day.

## 6. Time-of-day (one of the most important outputs)

| Window | n | median | p75 | p90 | P≥25 | P≥30 | P≥40 | P≥50 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 09:15–09:30 | 0 | — | — | — | — | — | — | — |
| **09:30–10:00** | 145,155 | **49.9** | 79.9 | 123.2 | **0.863** | 0.786 | 0.630 | 0.499 |
| 10:00–10:30 | 171,858 | 39.9 | 63.2 | 97.8 | 0.779 | 0.676 | 0.499 | 0.367 |
| 10:30–11:00 | 169,076 | 35.3 | 55.5 | 87.3 | 0.712 | 0.602 | 0.423 | 0.300 |
| 11:00–11:30 | 167,252 | 32.2 | 50.2 | 79.4 | 0.661 | 0.546 | 0.369 | 0.252 |
| 11:30–12:00 | 165,548 | 29.5 | 46.3 | 72.9 | 0.608 | 0.490 | 0.321 | 0.217 |
| 12:00–12:30 | 164,263 | 27.0 | 42.6 | 68.3 | 0.549 | 0.433 | 0.280 | 0.188 |
| 12:30–13:00 | 163,552 | 26.1 | 40.7 | 64.3 | 0.528 | 0.411 | 0.258 | 0.170 |
| 13:00–13:30 | 163,665 | 25.7 | 40.6 | 64.4 | 0.517 | 0.405 | 0.257 | 0.170 |
| **13:30–14:00** | 164,110 | **25.5** | 39.8 | 63.2 | 0.515 | 0.397 | 0.248 | 0.161 |
| 14:00–14:30 | 165,740 | 27.0 | 42.7 | 68.0 | 0.551 | 0.436 | 0.279 | 0.185 |
| **14:30–15:00** | 170,126 | **32.9** | 52.0 | 81.9 | 0.669 | 0.558 | 0.382 | 0.268 |

A clean **intraday U-shape**: the opening half-hour is by far the richest (median 49.9 bp, 86% of
minutes ≥25 bp), movement decays into the **13:30–14:00 trough** (median 25.5 bp), then rises into
the close. Session-level: the 09:30–10:00 window clears a 25 bp session median in **12/12** sessions
and 50 bp in **5/12**.

## 7. Event vs non-event movement (descriptive only)

Event buckets are defined from information known at t (no look-ahead) and compared with all other
eligible minutes. Thresholds are causal trailing multiples (e.g. |ret| ≥ 3× trailing 20-bar median).

| Bucket | n | median | p90 | P≥25 | P≥30 | P≥40 | P≥50 |
|---|---:|---:|---:|---:|---:|---:|---:|
| **A. big 1m return** | 240,668 | 33.0 | 87.8 | 0.662 | 0.556 | 0.393 | 0.283 |
| A. non-event | 1,653,989 | 31.5 | 81.5 | 0.638 | 0.529 | 0.365 | 0.258 |
| **B. big 3m return** | 209,714 | 34.6 | 91.1 | 0.688 | 0.584 | 0.418 | 0.304 |
| B. non-event | 1,684,943 | 31.3 | 81.2 | 0.636 | 0.526 | 0.363 | 0.256 |
| **C. high relative volume** | 337,539 | 34.0 | 88.5 | 0.682 | 0.574 | 0.407 | 0.293 |
| C. non-event | 1,557,118 | 31.2 | 80.9 | 0.633 | 0.523 | 0.361 | 0.254 |
| **D. range expansion** | 108,171 | 37.9 | 100.9 | 0.729 | 0.633 | 0.470 | 0.352 |
| D. non-event | 1,786,486 | 31.3 | 81.1 | 0.636 | 0.526 | 0.363 | 0.255 |
| **E. price + volume expansion** | 86,002 | **39.1** | 102.4 | **0.747** | 0.651 | 0.486 | 0.366 |
| E. non-event | 1,808,655 | 31.4 | 81.3 | 0.636 | 0.527 | 0.363 | 0.256 |
| F. at 20-bar high/low | 912,003 | 26.4 | 66.0 | 0.533 | 0.420 | 0.267 | 0.177 |
| F. non-event | 982,654 | 37.6 | 94.6 | 0.741 | 0.637 | 0.463 | 0.339 |
| **G. ROC acceleration** | 88,968 | 34.7 | 92.2 | 0.688 | 0.586 | 0.421 | 0.307 |
| G. non-event | 1,805,689 | 31.5 | 81.8 | 0.639 | 0.530 | 0.366 | 0.259 |
| H. ROC deceleration | 87,701 | 33.8 | 88.6 | 0.676 | 0.571 | 0.404 | 0.293 |
| H. non-event | 1,806,956 | 31.6 | 82.0 | 0.640 | 0.531 | 0.367 | 0.259 |

Findings:
- **Range expansion (D) and combined price+volume expansion (E)** give the largest lift
  (E: median 39.1 vs 31.4 bp; P≥40 0.486 vs 0.363). **High relative volume (C)** and **big 3m
  return (B)** lift moderately.
- **Sitting at a 20-bar high or low (F) REDUCES subsequent movement** (median 26.4 vs 37.6 bp for
  non-F). Being at an extreme is associated with *quieter* forward range in this panel — the opposite
  of the usual breakout intuition. Accelerating/decelerating ROC add little (G/H ≈ 1.1× baseline).

## 8. Stock cross-section and concentration

Per-symbol full tables and rankings in [symbol_summary.json](research/sc_census1/symbol_summary.json).

Concentration of movement:
- Top **10% of symbols** carry **21.4%** of the summed forward range; the **single largest symbol
  carries only 0.57%**. Movement is therefore **broad, not concentrated in a handful of names.**

Turnover buckets (point-in-time, prior-based):

| Turnover | Symbols | n | median FWD10 | P≥25 | P≥50 |
|---|---:|---:|---:|---:|---:|
| ≥1000 Cr | 5 | 18,319 | 23.2 | 0.453 | 0.165 |
| 250–1000 Cr | 77 | 281,099 | 27.4 | 0.558 | 0.193 |
| 100–250 Cr | 150 | 539,059 | 29.1 | 0.596 | 0.213 |
| 50–100 Cr | 145 | 472,469 | 33.4 | 0.669 | 0.286 |
| 25–50 Cr | 198 | 476,925 | **35.5** | 0.699 | 0.313 |

Larger movement is concentrated in the **lower-liquidity** end of the (already liquid) screen:
25–50 Cr names have a median ~1.5× that of the mega-liquid ≥1000 Cr names. **Caution:** these names
also carry higher real slippage/spread than the 7 bp assumption, so more raw movement does not
translate 1:1 into usable movement. **No individual stock is recommended for trading.**

## 9. Market-day conditions (descriptive)

Sessions classified by NIFTY session range tertiles.

| NIFTY day | Sessions | n | median | P≥25 | P≥30 | P≥40 | P≥50 |
|---|---|---:|---:|---:|---:|---:|---:|
| low-range | 4 | 677,564 | 29.3 | 0.593 | 0.486 | 0.332 | 0.233 |
| medium-range | 4 | 529,480 | 32.9 | 0.659 | 0.553 | 0.390 | 0.281 |
| high-range | 4 | 687,613 | 33.2 | 0.675 | 0.562 | 0.389 | 0.273 |

Stock movement drifts up modestly with NIFTY range (median 29.3 → 33.2 bp), but the effect is far
smaller than the stock's own volatility (§5) or time-of-day (§6). **Do not interpret this as
proof of a tradeable stock-specific edge.**

## 10. Directional asymmetry

| Measure | Up MFE10 | Down MFE10 |
|---|---:|---:|
| median | 12.51 bp | **13.96 bp** |
| p75 | 26.07 | 27.18 |
| p90 | **49.60** | 47.68 |
| mean | 21.41 | 21.30 |
| P ≥ 25 bp | 0.263 | 0.279 |
| P ≥ 50 bp | 0.099 | 0.091 |

(Full per-side threshold probabilities in [results.json](research/sc_census1/results.json).)

The two sides are **close to symmetric**: the downside median is slightly larger (+1.45 bp), the
upside p90 is slightly larger (+1.9 bp). **There is no meaningful directional asymmetry** in this
panel — a future mechanism cannot lean on a persistent skew; it must be **directional on the signal,
not on the drift**.

## 11. Movement / cost ratio — the cost wall

Median / p75 / p90 ForwardRange10 divided by each cost level:

| Statistic | ÷ 3 bp | ÷ 7 bp | ÷ 10 bp |
|---|---:|---:|---:|
| median | 10.6× | **4.5×** | 3.2× |
| p75 | 17.1× | 7.3× | 5.1× |
| p90 | 27.4× | **11.8×** | 8.2× |

By time-of-day (÷7 bp, median): 09:30–10:00 ≈ **7.1×**, decaying to ≈3.7× at the 13:30–14:00 trough,
≈4.7× into the close. By ATR quintile (÷7 bp, median): Q1 ≈2.8×, Q5 ≈**9.1×**.

**Interpretation:** for a mechanism to clear a 7 bp round-trip, the *available* 10-minute range must
be several times 7 bp. That condition holds broadly (global median 4.5×) and strongly in the richest
pockets — high causal volatility, the opening half-hour, range/volume-expansion events, and the
closing half-hour — where the median is ~7–9× the cost and the 90th percentile is 12–20×.

## 12. Sample / dependence

- Total observations **1,894,657**; unique symbols **704**; sessions **12**.
- Observations per session: 13,712 (warm-up 2026-09-07) then 164,589–175,046.
- Observations per symbol: mean ≈2,691 (range from a few hundred to ~4,000).
- **Minutes are not independent** (overlapping 10-minute windows). Session-level distributions are
  therefore reported for every major bucket in the JSON artifacts.

Session-level robustness (median across the 12 sessions):

| Bucket | session-median FWD10 | IQR across sessions | sessions with median >25 bp | >50 bp |
|---|---:|---|---:|---:|
| 09:30–10:00 | 47.5 | [45.7, 50.4] | **12/12** | 5/12 |
| 14:30–15:00 | 32.7 | [31.1, 35.0] | **12/12** | 0/12 |
| 13:30–14:00 trough | 25.4 | [23.0, 27.9] | 6/12 | 0/12 |
| ATR Q1 | 20.1 | [19.2, 21.3] | 0/12 | 0/12 |
| ATR Q5 | 62.1 | [60.7, 64.1] | **12/12** | **12/12** |
| Event E (price+vol) | 39.7 | [36.5, 41.6] | **12/12** | 0/12 |
| E non-event | 30.6 | [29.3, 33.8] | 12/12 | 0/12 |

Every headline pattern is present in all or nearly all sessions — no single day dominates.

## 13. No multiple-testing / significance claim

This is descriptive exploration. The buckets are **pre-declared measurement categories**, not
searched thresholds. **No Holm correction is applied and no statistical significance for a trading
edge is claimed.** The census does not rank arbitrary parameter combinations and does not consume
one of the 20 strategy slots.

---

## 14. Answers to the eleven required questions

1. **How large is the typical 10-minute movement?** Median **31.7 bp** (p75 51.3, p90 82.3, mean 42.7).
2. **How often does it exceed 25 bp?** **64.1%** of eligible symbol-minutes.
3. **How often does it exceed 30 bp?** **53.3%**.
4. **How often does it exceed 40 bp?** **36.9%**.
5. **How often does it exceed 50 bp?** **26.1%**.
6. **Which times of day have the largest movement?** The **opening 09:30–10:00** (median 49.9 bp,
   86% ≥25 bp), then a decay to the **13:30–14:00 trough** (25.5 bp), then a **14:30–15:00** ramp
   (32.9 bp). Clean U-shape; opening wins by a wide margin.
7. **Which volatility regimes have the largest movement?** **High causal volatility** dominates:
   1m-ATR Q5 → median **63.4 bp**, 96% ≥25 bp, 66% ≥50 bp; the relationship is monotone across all
   four volatility features.
8. **Do high-volume/high-momentum events materially increase subsequent movement?** **Yes, modestly.**
   Price+volume expansion (E) lifts the median from 31.4 → **39.1 bp** (+25%) and P≥40 from 36% → 49%;
   range expansion (D) is similar. Single-bar return / acceleration events add little. Notably, being
   **at a 20-bar high/low reduces** subsequent movement (26.4 vs 37.6 bp).
9. **Is movement concentrated in a small group of stocks?** **No.** Top 10% of symbols = 21.4% of
   summed range; largest single symbol = 0.57%. It is broad, with a mild tilt to lower-liquidity
   (25–50 Cr) names.
10. **Is there meaningful upside/downside asymmetry?** **No meaningful asymmetry** — up/down MFE
    medians differ by ~1.5 bp and p90s by ~1.9 bp, in opposite directions.
11. **Which conditions have the best movement-to-cost ratio?** High causal volatility (ATR Q5 ≈9.1×
    the 7 bp cost at the median), the **opening 09:30–10:00 window** (≈7.1×), the **price+volume /
    range expansion events** (median 39.1 bp ≈5.6×), and the **closing 14:30–15:00 window** (≈4.7×).

---

## 15. Final interpretation

**Label: STRUCTURALLY PROMISING (movement opportunity), with INCONCLUSIVE-DUE-TO-DATA-LIMITATION
on precision.** The movement is not the bottleneck: median 10-minute range is ~4.5× the 7 bp cost,
and in the richest regimes it is ~7–9×. There is no directional skew to exploit, so any future
mechanism must supply its own directional signal within these high-movement conditions.

This is **not** a strategy and **not** a candidate. Per the standing rule, the census **stops** here:
no strategy is optimised next. The next single mechanism should be designed around the strongest
descriptive conditions below.

### The 3–5 strongest descriptive conditions for future mechanism design

1. **High causal volatility regime (1m/5m ATR upper quintile, 10m realized vol, 20-bar avg range).**
   Median 10-minute range ≈63 bp, ≥50 bp in 66% of minutes, and >50 bp session median in all 12
   sessions. The single most reliable movement source.
2. **Opening window 09:30–10:00.** Median 49.9 bp, 86% of minutes ≥25 bp, 50 bp in 5/12 sessions;
   the highest-movement fixed time window.
3. **Price + volume expansion event (and, more weakly, range expansion).** Median 39.1 bp vs 31.4 bp
   baseline; P≥40 49% vs 36%. A measurable, causal "movement begets movement" condition.
4. **Closing window 14:30–15:00.** Median 32.9 bp, 67% ≥25 bp; the second liquid high-movement window.
5. **Lower-liquidity (25–100 Cr) liquid names** — higher raw range (median 33–35 bp) than mega-caps,
   but flagged with an explicit slippage caveat, so treated as a *supporting* dimension rather than a
   stand-alone condition.

*Explicit non-condition:* extremes (new 20-bar high/low) are associated with **less** forward movement
and should not be assumed to be the high-opportunity regime.

**No strategy is created, tuned, or approved by this census. The 3–5 conditions above are the input
to designing the NEXT single directional mechanism.**
