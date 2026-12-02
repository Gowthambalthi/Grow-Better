# Where the trades formed

Every fill the harness made, joined back to its own daily series and to the pattern library, so
the question "where do these trades actually come from" has a measured answer instead of an
assumption.

Source: `data/backtests/daily_swing_results.json` (CODEX, 12.5 bps round trip, 925-symbol
universe).  Reproduce: `node backtest/tradeOrigins.js`.  Full data:
`data/backtests/trade_origins.json`.

## The set

| | |
| --- | --- |
| signals | 405 |
| filled | **317** |
| decision days | 2024-07-16 → 2026-09-09 |
| distinct symbols | **217** |
| win rate | 33.8% |
| grossR | **−0.54** |
| round-trip cost (12.5 bps) | **−10.11** |
| **net** | **−10.66** |
| PF (net) | **0.95** |
| stopped | **64.7%** |

Every R figure in the tables below is **gross** of the round trip, so the buckets can be compared
like-for-like; the cost is a flat ≈0.03R per trade and does not change any ranking.

Two thirds of the fills are stopped out. Once cost is paid the engine is **below** break-even
(−10.66R net, PF 0.95) even though it is flat gross, and the breakdown below says which of those
stops were avoidable.

## Where — by location

**Distance from the 52-week high** (the location the strategy is named for):

| bucket | trades | share | win% | avgR | PF | grossR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **AT the high (≥ −1%)** | 156 | **49%** | 32.1 | −0.008 | **0.99** | **−1.22** |
| **−1% to −5%** | 40 | 13% | 42.5 | 0.322 | **1.61** | **+12.87** |
| −5% to −15% | 70 | 22% | 37.1 | 0.052 | 1.08 | +3.64 |
| below −15% | 51 | 16% | 27.5 | −0.310 | **0.62** | **−15.82** |

Half the trades form exactly at the 52-week high — and that is the **only** major location that
does not pay (PF 0.99). The profitable location is one step back from the high, at **−1% to −5%**
(PF 1.61). Trades formed well below the high lose heavily.

**Daily range at the signal:**

| bucket | trades | share | win% | avgR | PF | grossR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **< 2% (quiet)** | 54 | 17% | 24.1 | −0.325 | **0.56** | **−17.57** |
| **2–3%** | 198 | **62%** | 37.4 | 0.110 | **1.17** | **+21.84** |
| 3–4.5% | 64 | 20% | 31.3 | −0.060 | 0.91 | −3.82 |

Quiet names are the second-biggest loss centre: 17% of trades, −17.6R. The whole engine's result
is carried by the 2–3% ATR middle.

**30-session base width:**

| bucket | trades | share | win% | avgR | PF | grossR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **tight < 12%** | 60 | 19% | 20.0 | −0.440 | **0.44** | **−26.37** |
| 12–20% | 140 | 44% | 37.9 | 0.092 | 1.14 | +12.91 |
| 20–30% | 86 | 27% | 34.9 | 0.084 | 1.13 | +7.22 |
| **wide ≥ 30%** | 31 | 10% | 38.7 | 0.184 | **1.30** | +5.70 |

The tight-base bucket is the single worst location in the whole report: 60 trades, PF 0.44,
−26.4R. This is the third independent confirmation of the same finding (see
`SWING-MOVE-STUDY.md` and `BREAKOUT-CODEX.md`) — and it is still where 19% of the live trades
form.

**Relative strength:** 68% of trades sit at RS 10–25% (PF 1.01), 30% at RS ≥ 25% (PF 1.05), and
the 5 lagging ones cost −5.1R. RS barely separates trades here.

## Which — by pattern present on the decision day

| pattern | trades | share | win% | avgR | PF | grossR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| nr7 | 312 | 98% | 33.7 | 0.015 | 1.02 | +4.57 |
| ascendingTri | 216 | 68% | 32.9 | 0.022 | 1.03 | +4.73 |
| pocketPivot | 178 | 56% | 33.1 | 0.001 | 1.00 | +0.14 |
| threeUp | 117 | 37% | 35.0 | 0.028 | 1.04 | +3.33 |
| bullFlag | 115 | 36% | 33.9 | 0.107 | 1.17 | +12.30 |
| doubleBottom | 85 | 27% | 34.1 | 0.034 | 1.05 | +2.90 |
| baseOnBase | 77 | 24% | 31.2 | −0.008 | 0.99 | −0.61 |
| **squeeze** | 60 | 19% | 45.0 | **0.500** | **1.94** | **+30.00** |
| tripleBottom | 52 | 16% | 30.8 | −0.080 | 0.88 | −4.17 |
| **rectangle** | 48 | 15% | 18.8 | −0.460 | **0.42** | **−22.06** |
| insideBar | 48 | 15% | 37.5 | 0.131 | 1.22 | +6.31 |
| **cupHandle** | 35 | 11% | 40.0 | 0.158 | **1.26** | +5.53 |
| inverseHS | 28 | 9% | 35.7 | −0.011 | 0.98 | −0.31 |
| highTightFlag | 10 | 3% | 20.0 | −0.423 | 0.47 | −4.23 |
| gapUp | 3 | 1% | 100.0 | 1.946 | — | +5.84 |

Note these overlap — a trade usually carries several tags — so this is "what was on the chart",
not a partition.

Two stand out. **`squeeze` (volatility contraction) is present on 19% of the trades and those
trades run PF 1.94 for +30R** — the best tag in the report, and it is the only one big enough to
matter. **`rectangle` is present on 15% and those trades run PF 0.42 for −22R.** Both are highly
volatile, so treat them as leads to test separately, not conclusions: with ~20 tags over 317
trades, a single strong cell can appear by chance.

## When

The signals are spread across 26 months with no trend, but the damage is concentrated:

| month | trades | grossR |
| --- | ---: | ---: |
| 2025-10 | 11 | **+14.6** |
| 2026-06 | 14 | **+13.4** |
| 2026-04 | 18 | +13.0 |
| 2025-08 | 14 | +10.9 |
| … | | |
| 2026-02 | 22 | **−18.4** |
| 2026-05 | 16 | −10.0 |
| 2024-12 | 16 | −7.6 |
| 2026-01 | 7 | −7.0 |

No month produces more than 24 of 317 trades, so this is not a handful of clustered bets — but the
worst four months (−43R) more than account for the whole −0.54R net.

## Which names

217 distinct symbols across 317 trades; the most repeated is AUBANK with 7. No single name
dominates, so the result is not one stock's story.

## What this says

The trades form where the strategy was designed to look — **at the 52-week high, in 12–20% bases,
on 2–3% ATR names with 10–25% relative strength**. Three of those four locations are fine. The
problem is the two that are not:

1. **being exactly at the high adds nothing** (49% of trades, PF 0.99), while one step back
   (−1% to −5%) pays 1.61;
2. **tight bases are actively harmful** (19% of trades, PF 0.44, −26.4R) and quiet sub-2% ATR
   names likewise (PF 0.56, −17.6R).

Together those two locations account for roughly **−44R** of a −0.54R result: removing them would
have left the engine clearly positive on this sample. That is the concrete, measured answer to
"where do the trades form, and where should they not".
