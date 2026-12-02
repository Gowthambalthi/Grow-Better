# 19 patterns, one exit, one ranking

Every classic shape the operator asked about, scored on the **same** outcome so the comparison
is like-for-like: entry next open, **+8% target**, **2×ATR14 stop**, **30-session time exit**,
12.5 bps round trip. Corpus `data/ohlcv_3y`: **923 symbols, 440,225 decision days**
(2024-07-25 → 2026-09-11). Split at **2025-04-01**.

Reproduce: `node backtest/patternScan.js` (about 12 s).

## Base rate

| | |
| --- | --- |
| reaches +8% | **41.3%** |
| stopped | **49.7%** |
| time exit | **9.0%** |
| avgR | **−0.060** |
| PF | **0.89** |
| MFE% / edge | 11.63% / 1.23 |

A random stock/day loses money on this exit. Every pattern below is measured against 0.89.

## The ranking

| pattern | what it is | n | target% | lift | stop% | avgR | PF | edge |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **gapUp** | gap >2% above the 20-session high | 2,587 | **53.2** | ×1.29 | 40.9 | **0.117** | **1.27** | 1.66 |
| inverseHS | inverse head & shoulders, above neckline | 12,208 | 44.8 | ×1.08 | 43.7 | 0.043 | 1.09 | 1.39 |
| cupHandle | cup and handle, rim cleared | 9,593 | 40.1 | ×0.97 | 47.5 | 0.009 | 1.02 | 1.33 |
| tripleBottom | three equal lows, above the peak | 2,368 | 39.0 | ×0.94 | 50.0 | −0.027 | 0.95 | 1.21 |
| doubleBottom | two equal lows, above the middle peak | 4,812 | 40.2 | ×0.97 | 49.9 | −0.031 | 0.94 | 1.22 |
| oversold | three down days, RSI < 30 | 17,346 | 43.3 | ×1.05 | 47.7 | −0.032 | 0.94 | 1.24 |
| vReversal | sharp drop then sharp recovery | 7,635 | 53.1 | ×1.28 | 41.4 | −0.034 | 0.92 | 1.35 |
| ascendingTri | flat resistance, rising lows, break | 5,254 | 37.2 | ×0.90 | 53.5 | −0.059 | 0.90 | 1.21 |
| highTightFlag | big run then tight flag, break | 1,562 | 45.3 | ×1.09 | 49.6 | −0.066 | 0.87 | 1.29 |
| baseOnBase | second box stacked on the first | 2,445 | 28.1 | ×0.68 | 59.3 | −0.081 | 0.87 | 1.10 |
| nr7 | narrowest range of 7, break | 40,987 | 41.0 | ×0.99 | 52.0 | −0.071 | 0.87 | 1.22 |
| threeUp | three up closes, close near the high | 30,303 | 40.4 | ×0.98 | 52.3 | −0.080 | 0.85 | 1.19 |
| bullFlag | pole then shallow flag, break | 12,295 | 43.5 | ×1.05 | 50.2 | −0.080 | 0.85 | 1.22 |
| pocketPivot | up day on volume above all down days | 44,216 | 42.2 | ×1.02 | 51.5 | −0.083 | 0.85 | 1.21 |
| insideBar | inside day, break of its high | 16,353 | 40.1 | ×0.97 | 51.7 | −0.088 | 0.84 | 1.19 |
| rectangle | tight box, close above the box | 2,081 | 25.4 | ×0.61 | 63.3 | −0.151 | 0.78 | 0.98 |
| squeeze | volatility contraction, break | 2,506 | 35.4 | ×0.86 | 58.0 | −0.171 | 0.72 | 1.07 |

Fourteen of nineteen patterns are **worse than doing nothing**. The tight-box family
(`rectangle` 0.78, `baseOnBase` 0.87, `squeeze` 0.72) is the worst, and it is the same family
the original Pine insisted on.

## A high target rate is not a profit

`vReversal` reaches +8% on **53.1%** of trades — the third-highest in the table — and still
**loses money** (PF 0.92). The reason is payoff, not accuracy: a stock that just bounced is
volatile, so the 2×ATR stop sits far in percent, and 8% from entry becomes *less than 1R*. It
wins more often than it loses and still bleeds. Any ranking by hit rate alone would have
selected it.

## Combinations

The three best patterns crossed with the conditions that measured positive earlier:

| combination | n | target% | stop% | avgR | PF | IS n | **IS PF** | OOS n | **OOS PF** |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| gapUp + at 52-week high | 407 | 54.8 | 38.6 | 0.208 | **1.51** | 68 | 0.84 | 339 | 1.70 |
| **gapUp + at high + RS ≥ 25%** | **300** | **58.0** | **39.0** | **0.157** | **1.39** | **51** | **1.06** | **249** | **1.47** |
| gapUp | 2,587 | 53.2 | 40.9 | 0.117 | 1.27 | 518 | 0.81 | 2,069 | 1.43 |
| cupHandle + RS ≥ 25% | 712 | 56.5 | 40.3 | 0.111 | 1.27 | 128 | 0.88 | 584 | 1.37 |
| inverseHS + RS ≥ 25% | 2,242 | 58.0 | 36.4 | 0.102 | 1.26 | 546 | 0.52 | 1,696 | 1.71 |
| gapUp + base ≥ 25% | 1,785 | 56.1 | 39.8 | 0.099 | 1.24 | 373 | 0.77 | 1,412 | 1.41 |
| inverseHS + base ≥ 25% | 7,090 | 53.6 | 38.8 | 0.089 | 1.21 | 1,562 | 0.68 | 5,528 | 1.44 |
| gapUp + RS ≥ 25% | 1,023 | 55.0 | 41.3 | 0.085 | 1.20 | 231 | 0.92 | 792 | 1.29 |
| cupHandle | 9,593 | 40.1 | 47.5 | 0.009 | 1.02 | 1,837 | 0.61 | 7,756 | 1.15 |

## The best — and the one caveat that matters

**A gap up above the 20-session high, taken while the stock is within 1% of its 52-week high and
outperforming the index by ≥25% over 60 sessions.**

| | |
| --- | --- |
| signals | **300** |
| reaches +8% | **58.0%** (base 41.3%, ×1.40) |
| stopped | **39.0%** (base 49.7%) |
| avgR | **+0.157** |
| PF | **1.39** |
| in-sample (51 trades) | PF **1.06** |
| out-of-sample (249 trades) | PF **1.47** |

It is the **only** configuration in this entire research series that is profitable in *both*
halves. Every other winner — including the higher-PF `gapUp + at 52-week high` at 1.51 — is
negative in-sample (0.84) and profitable only in the post-April-2025 rally. That distinction is
the whole reason to prefer the 1.39 over the 1.51.

**Caveats, stated plainly:**
- 300 signals over ~26 months across 923 symbols is roughly **11 setups a month**. Thin.
- In-sample is 51 trades. A PF of 1.06 on 51 trades is not statistically distinguishable from
  1.0; the claim is "does not lose", not "wins".
- It is not wired into any engine. It is measured, not shipped.
- Gap-up entries violate the current CODEX no-chase design (the close must sit within 0.8 ATR of
  the base), which is why this cannot be added as a filter to the existing engine — it is a
  different entry, not a stricter one.

## Bottom line

Of 19 patterns plus 14 combinations, tested on 440,225 days with an in-sample/out-of-sample
split:

- **Best single pattern:** gap up above the 20-session high — PF 1.27, 2,587 signals.
- **Best combination:** gap up + at the 52-week high + RS ≥ 25% — PF 1.39, 300 signals, the only
  finding that holds in both halves.
- **Worst family:** tight boxes and volatility squeezes (0.72–0.87), i.e. exactly the "quiet base,
  then break" premise the strategy was built on.
