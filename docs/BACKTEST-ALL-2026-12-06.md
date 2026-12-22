# Every strategy, backtested (2026-12-06)

The question was "we have a lot of strategies, backtest all of them". This is that run, and
what it says about each one.

Two catalogues exist in the app. Both were measured.

| catalogue | where | count | measured by |
|---|---|---|---|
| Swing strategies (the product) | `vendor/market-lab/lab/swing.py` | **23 strategies across 7 exit rules = 141 combinations** | `python -m lab.swing` |
| Intraday strategies (incl. the sweep family) | `vendor/market-lab/lab/strategies.py` | **39 rules x 8 exit rules, long and short, 2 trend masks** | `scripts/intraday_backtest_all.py` |
| Daily JS engines | `strategy-core/engines.js` -> `backtest/dailySwing.js` | **1 of 6 still exists (SWPT)** | `node backtest/dailySwing.js` |

---

## 1. The swing catalogue

Command, as run:

```
cd vendor/market-lab && python -m lab.swing          # 624,028 trades, 465 stocks, 50 s
cd ../.. && python scripts/backtest_all_strategies.py
```

**The rules the harness applies to every strategy, identically:**

- signal at a day's **close**, entry at the **next day's open** (never the signal bar's own close);
- the stop is set **before** entry, so risk in rupees is known when the trade is taken;
- one position per symbol at a time, so a strategy cannot stack into its own signal;
- exits checked day by day and **a gap through the stop fills at the open**, not at the stop;
- **full delivery cost 0.341%** a round trip (STT both sides, stamp, exchange, SEBI, DP, slippage);
- longs only (delivery cannot short), so this is not a market-neutral result;
- splits and bad prints are excluded (`|day change| > 35%` on or around the trade).

**The selection is in-sample only.** Each strategy has 7 exit rules. The exit was chosen on
trades **before 2024-07-01**, and the headline below is what *that same rule* did **after**
it. Choosing the best exit over the whole history and quoting that number would be picking
the winner after seeing the race.

**Universe:** 465 NSE stocks, 2022-12-22 -> 2026-12-03, 624,028 trades.

### The table

`IS` = in-sample (chosen on), `OOS` = out-of-sample (what it actually did afterwards).

| # | strategy | exit | IS n | IS net% | IS PF | OOS n | OOS net% | OOS PF |
|---|---|---|---|---|---|---|---|---|
| 1 | Earnings-style gap & go | trail3 | 283 | +4.21 | 2.15 | 421 | **+0.76** | 1.22 |
| 2 | Golden cross | trail3 | 372 | +7.23 | 3.81 | 770 | **+0.03** | 1.01 |
| 3 | VCP tightening break | rr3_40 | 1,435 | +7.10 | 3.02 | 1,270 | **+0.01** | 1.00 |
| 4 | RS leader dip-buy | trail3 | 1,308 | +4.76 | 2.42 | 1,413 | -0.08 | 0.98 |
| 5 | 52-week high + volume | rr3_40 | 1,528 | +5.16 | 2.27 | 1,126 | -0.21 | 0.96 |
| 6 | 55-day breakout (Turtle) | rr3_40 | 2,036 | +4.33 | 2.04 | 1,715 | -0.26 | 0.95 |
| 7 | 3 down days in uptrend | trail3 | 2,442 | +5.96 | 3.04 | 2,875 | -0.31 | 0.92 |
| 8 | MACD cross > 0 | trail3 | 1,698 | +4.55 | 2.30 | 1,567 | -0.48 | 0.89 |
| 9 | 20-day breakout | trail3 | 2,038 | +3.72 | 2.10 | 1,919 | -0.49 | 0.87 |
| 10 | Hammer @MA | trail3 | 2,055 | +3.62 | 2.78 | 2,629 | -0.50 | 0.79 |
| 11 | Bullish engulfing @EMA | trail3 | 1,240 | +3.32 | 2.28 | 1,666 | -0.55 | 0.82 |
| 12 | Inside-day breakout | trail3 | 1,449 | +3.79 | 2.34 | 1,458 | -0.55 | 0.84 |
| 13 | ADX trend dip-buy | trail3 | 1,365 | +5.33 | 2.80 | 1,327 | -0.58 | 0.85 |
| 14 | NR7 breakout | trail3 | 2,224 | +3.05 | 2.17 | 2,362 | -0.59 | 0.80 |
| 15 | Pullback to 20 EMA | trail3 | 2,538 | +4.71 | 2.74 | 2,903 | -0.59 | 0.83 |
| 16 | RSI(2) dip | trail3 | 3,144 | +6.25 | 3.14 | 4,301 | -0.63 | 0.85 |
| 17 | Close under lower Bollinger | trail3 | 1,506 | +6.30 | 3.22 | 2,004 | -0.68 | 0.84 |
| 18 | Bull flag | trail3 | 390 | +6.19 | 2.40 | 572 | -0.72 | 0.85 |
| 19 | Pullback to 50 SMA | trail3 | 3,052 | +4.15 | 2.69 | 4,055 | -0.72 | 0.77 |
| 20 | EMA20/SMA50 cross | trail3 | 1,195 | +5.47 | 2.81 | 1,612 | -1.14 | 0.73 |
| 21 | Supertrend flip | rr3_40 | 1,396 | +5.52 | 2.49 | 1,759 | -1.19 | 0.79 |
| 22 | Pocket pivot | trail3 | 1,757 | +4.56 | 2.48 | 1,960 | -1.32 | 0.66 |
| 23 | Volatility squeeze break | trail3 | 491 | +4.65 | 2.47 | 693 | -1.61 | 0.61 |

### What it says

**3 of 23 strategies still make money out of sample, and only one of those is more than a
rounding error.** Every strategy looked good on the first half - average +5.4% a trade,
profit factor ~2.6 - and the median strategy then lost money on the second half. That gap
is not a market change; it is what fitting looks like. The harness did not do anything
clever to produce it: same code, same rules, the calendar cut in two.

- **Earnings-style gap & go** (+0.76% a trade over 421 held-out trades, PF 1.22) is the only
  strategy whose held-out result is both positive and above its own cost.
- **Golden cross** and **VCP tightening break** are flat (PF 1.01 / 1.00) - they neither make
  nor lose, which after cost is the same as a coin toss with more steps.
- **Everything else is negative out of sample**, and the losers are the ones that looked
  best in sample (Volatility squeeze +4.65% -> -1.61%, Pocket pivot +4.56% -> -1.32%).
- The **3-ATR trailing stop** is the selected exit for 17 of 23. That is not because it is
  best in principle: it is the only exit that lets a winner run longer than 20 sessions,
  and the 20/40-day caps were truncating the right tail.

### Read the yearly rows before trusting any of it

`data/swing_backtest_all.json` carries each strategy's year-by-year net %, the full 7-exit
grid per strategy (`byExit`), and every one of the 141 combinations (`allCombos`). A
strategy whose whole edge sits in one year is a story about that year.

---

## 2. The intraday catalogue - including the sweep family

This is the set that was missing from the first pass: the 39 intraday rules in
`vendor/market-lab/lab/strategies.py`, among them **PDL sweep** and **OR-low sweep** (the
liquidity-sweep rules), BOS, BOS 50% pullback, order block, FVG retest, ORB 15m/30m, PDH
breakout, CPR, VWAP reclaim/pullback, Donchian, Keltner, NR7+ORB, Supertrend flip, MACD, RSI
pullback, RSI2 dip, ADX, Heikin-Ashi, and the candle patterns.

The app had no 5-minute bars on disk, only the 8.4 GB 1-minute corpus. `scripts/build_intraday_bars.py`
resamples that corpus into `data/bars/5m` (454 symbols, 8,770,961 bars, 3.7 min) so the existing
test engine can run - no fetching, no synthetic bars.

```
python scripts/build_intraday_bars.py --tf=5     # 1-minute corpus -> 5-minute pickles
python scripts/intraday_backtest_all.py          # 4,160,065 trades, 454 symbols, 8 workers
```

Same discipline as the swing run: signal on a closed bar, **entry at the next bar's open**,
stop placed before entry, one trade per strategy per symbol per day, and every trade charged
the full intraday round trip (brokerage, STT, exchange, SEBI, stamp, GST, 0.02% slippage a
side) **expressed in R**, so a tight stop pays proportionally more. Exit chosen in sample
(before 2026-03-01) and scored on the held-out half.

**Same result, harder: 0 of 39 rules make money out of sample.**

| # | strategy | exit | OOS trades | OOS win% | OOS R | OOS avg R | OOS PF |
|---|---|---|---|---|---|---|---|
| 1 | Gap & go | rr2 | 4,741 | 45.6 | -92 | -0.019 | 0.95 |
| 2 | ORB+VWAP+RVOL | rr2 | 10,023 | 41.9 | -708 | -0.071 | 0.86 |
| 3 | Supertrend flip | rr3 | 36,738 | 42.3 | -3,494 | -0.095 | 0.78 |
| 4 | Afternoon HOD | rr3 | 17,014 | 41.3 | -1,709 | -0.100 | 0.80 |
| 5 | ORB 30m | rr3 | 54,657 | 40.5 | -5,554 | -0.102 | 0.80 |
| 6 | Donchian 20 | rr3 | 83,072 | 39.9 | -8,824 | -0.106 | 0.80 |
| 7 | NR7 + ORB | rr3 | 9,143 | 38.4 | -994 | -0.109 | 0.81 |
| 8 | ORB 15m | rr3 | 58,650 | 38.6 | -6,894 | -0.118 | 0.79 |
| ... | | | | | | | |
| 36 | **PDL sweep** | eod | 12,775 | 23.3 | -4,876 | **-0.382** | 0.64 |
| 37 | **OR-low sweep** | eod | 24,688 | 22.8 | -9,631 | **-0.390** | 0.64 |
| 38 | Hammer @VWAP | eod | 40,651 | 19.4 | -18,360 | -0.452 | 0.60 |

### Why: the cost, not the idea

Re-run over 30 symbols with the cost line separated out, and the picture inverts:

| strategy | gross R / trade | cost in R | net R |
|---|---|---|---|
| Bull flag | +0.130 | -0.320 | -0.190 |
| ADX trend | +0.122 | -0.307 | -0.185 |
| FVG retest | +0.099 | -0.393 | -0.294 |
| VWAP reclaim | +0.085 | -0.211 | -0.125 |
| Gap & go | +0.081 | -0.064 | **+0.018** |
| OR-low sweep | +0.050 | -0.435 | -0.385 |
| PDL sweep | -0.034 | -0.635 | -0.669 |

**Almost every intraday rule has a real, small gross edge - and pays two to five times that
edge in cost.** The cost is in R, not percent, because these rules put their stop a few tenths
of a percent away: a 0.09% round trip against a 0.15% stop is 0.6R of friction per trade
before anything happens. That is the whole story of the intraday catalogue. It is not that
the patterns do not work; it is that they cannot be traded at these stop distances.

**The sweep family is the worst case of exactly that:** PDL sweep is the only rule whose gross
edge is negative *before* cost (-0.034R), and its stop is so tight that each round trip costs
0.635R. It needs a wider stop and fewer trades before it is worth measuring again.

### What would fix it, concretely

1. **Widen the stop** to at least 3x the round-trip cost in price terms, which for these is
   ~0.3%, and accept fewer, larger trades.
2. **Trade only the strongest filter.** `Gap & go` was the only rule whose cost (0.064R) was
   under half its gross edge - its stop is naturally wide and its frequency low.
3. **Batch the entry.** The whole catalogue rests on one entry per day per symbol; at 4.1M
   trades the cost is being paid 4.1M times for a 0.05R edge.

## 2b. The daily JS engines

`backtest/dailySwing.js` could not run at all before today: it hard-required six modules
that were deleted when the Grow18 artefacts were removed on 2026-11-01. It now loads what
exists, names what does not, and still measures.

```
node backtest/dailySwing.js
not measured - strategy module no longer exists: GROW, CODEX, SWING, GROW_IMPROVED, GROW_BREAKOUT_RETEST
```

**SWPT - Swing-Point Pullback** (900 symbols, 2023-09-18 -> 2026-09-15, hold cap 30 sessions,
next-day-open entry, engine-declared exits):

| cost | trades | win% | net R | avg R | net PF | outcomes |
|---|---|---|---|---|---|---|
| 0 bps | 1,869 | 44.1 | -2.69 | -0.001 | 1.00 | STOP 986 / MAX_HOLD 444 / T1 412 / T2 27 |
| 12.5 bps | 1,869 | 43.8 | -34.79 | -0.019 | **0.97** | same trades repriced |

Break-even before cost, losing after it. It refuses 422,521 bars on `NO_SIDE` alone - the
setup is rare by design - and its 52.7% stop-out rate with only 27 T2 hits means the second
target almost never arrives inside the 30-session cap.

**The other five daily engines (CODEX/TB01, SWING/SW01, GROW variants) cannot be measured
because their source files no longer exist in the tree.** Their numbers in older docs
describe code that is not here any more.

---

## 3. What is NOT in this run

- **The named sweep variants that exist only as specs** - `docs/strategies/liquiditySweep.md`,
  `luxSweepWick*.md`, `liqSweepOb.md`, `liqOrb.md`, `sweepReversalOte.md`. Their code was
  removed from `strategies/` (the `.freebuff/reorg-backup-20261013-*` copies are backups, not
  shipped engines), so what was measured is the sweep logic that still runs - PDL sweep and
  OR-low sweep - not those documents. Measuring a spec means writing the rule again first.
- **The Smart Money / SMC setups** counted on `/smart.html`. Those are event counts over
  today's session, not a P&L strategy with a stop and a target, so there is nothing to
  backtest until an entry/exit is defined.
- **Anything chosen after seeing the held-out half.** If a strategy is picked *because* its
  out-of-sample number is good, that number is now in-sample. The only trustworthy read is
  a strategy that was already live before 2024-07-01.

---

## 4. How to re-run

```bash
cd vendor/market-lab && python -m lab.swing            # ~50 s, writes data/swing_trades.pkl
cd ../.. && python scripts/backtest_all_strategies.py  # writes data/swing_backtest_all.json
python scripts/build_intraday_bars.py --tf=5           # ~4 min, 1-minute corpus -> 5-minute bars
python scripts/intraday_backtest_all.py                # ~9 min, 8 workers
node backtest/dailySwing.js                            # daily JS engines
```

Artifacts: `data/swing_backtest_all.json`, `data/intraday_backtest_all.json`,
`data/backtests/daily_swing_results.json`, `vendor/market-lab/data/swing_trades.pkl`
(previous log kept at `swing_trades.pkl.bak_preall`).
