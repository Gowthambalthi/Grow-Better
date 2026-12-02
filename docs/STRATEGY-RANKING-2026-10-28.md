# Strategy ranking against the measured toll — 2026-10-28

**Question.** GROW's gross expectancy is ~0. Which of the other engines has a gross expectancy
meaningfully above the **measured** 12.5 bps round trip, over the longest sample available?

**Answer.** Only **FVG** has both a real gross edge and enough trades to rely on. **ORDERFLOW**
has a larger edge but fires too rarely to trust. **GB06**, **KEYIDEA** (as currently configured)
and **GROW** do not clear the toll.

---

## 1. Method

`backtest/runAll.js` replays every registered engine under identical rules — no look-ahead,
next-open fill, plan re-derived against the fill, stop-first on a double touch, cost charged in
R on its own stop geometry, hold ended at its session close. That last point is why the
comparison is in **R and not bps**: a tight stop pays proportionally more of the toll, and the
harness charges each engine accordingly.

Window: **250 symbols × 250 sessions (current code)**. Second sample: the whole-corpus run of
2026-10-23 (`data/terminal/backtest_results.json`), which is the longest sample in the tree.

Cost: **12.5 bps** — the measured figure (statutory+brokerage 5.17 bps at the real ₹2.84L
notional, plus median implied spread 7.3 bps), *not* the frozen 41.5578.

## 2. Ranking (250 syms × 250 sessions, current code)

| # | Engine | Trades | Sessions | Win% | Gross R | **Net @12.5 bps** | Gross PF | approx t |
|---|---|---|---|---|---|---|---|---|
| 1 | ORDERFLOW (OF03) | 23 | 21 | 60.9 | +0.949 | **+0.901** | 3.43 | 2.91 |
| 2 | FVG (FG01/FG02) | 188 | 130 | 34.6 | +0.308 | **+0.270** | 1.47 | 2.34 |
| 3 | KEYIDEA (KI01) | 14 | 13 | 50.0 | +0.057 | +0.049 | 1.13 | 0.22 |
| 4 | GROW (GS01/GS05) | 26,114 | 251 | 42.9 | −0.003 | **−0.038** | 0.99 | −0.48 |
| 5 | GB06 (EMA01) | 53,234 | 249 | 36.9 | +0.011 | **−0.042** | 1.02 | 2.01 |

## 3. Does it reproduce on the other sample?

The tie-breaker for anything above is whether an independent run agrees.

| Engine | 250×250 run | whole-corpus run (2026-10-23) | Agreement |
|---|---|---|---|
| **FVG** | 188 trades, gross **+0.308R**, net@12.5 **+0.270R** | 191 trades, gross **+0.379R**, net@12.5 +0.341R | ✅ yes — two runs, ~190 trades each, same magnitude |
| **ORDERFLOW** | 23 trades, gross **+0.949R**, net@12.5 +0.901R | 25 trades, gross **+0.839R**, net@12.5 +0.789R | ✅ yes, but **25 trades is not a sample** |
| KEYIDEA | 14 trades, +0.057R | 182 trades, net@12.5 **+0.124R** | ⚠️ current code fires ~13x less often; unmeasurable now |
| GB06 | 53,234 trades, gross +0.011R | 46,975 trades, gross +0.017R | ✅ yes — and consistently **below the toll** |

## 4. What the numbers say, engine by engine

**FVG — the only engine with a real edge and a real sample.** ~+0.27R net after the measured
toll, reproduced at +0.34R on a longer 2026-10-23 sample. 188 and 191 trades in different
windows agreeing to within 0.07R is the strongest evidence in this codebase of a live edge. At
~1.4 trades/day it is a low-frequency system, which is appropriate: it needs a 35% win rate
carrying 3R average winners, and that is what it produces.

**ORDERFLOW — biggest edge, smallest sample.** +0.95R over 23 trades, +0.84R over 25 trades in
the other sample. Two agreeing samples matter, but ~24 trades total is a handful of events, not
a distribution. It should be traded small and *measured forward*, not sized on this evidence.

**GB06 — the clearest demonstration of why the toll matters.** 53,234 trades, gross **+0.011R**
(t = 2.01, so the tiny gross edge is statistically real) and yet **−0.042R net**: its stop
geometry pays 0.054R of toll per trade. A real edge smaller than the cost is a loss, and with
53k trades there is no sampling luck left to blame. Trade count is also a cost: it puts ~2,300R
of charges through the account per 250 sessions.

**KEYIDEA — now effectively switched off.** The 2026-10-23 sample had 182 trades at +0.124R
net. The current configuration produced **14 trades in 250 sessions × 250 symbols** (13
sessions with any trade at all): the restored prior-5m volume gate plus the planner target
ceiling cut the flow by more than an order of magnitude. Its edge cannot be measured at that
frequency, and a strategy that fires once a fortnight is not a strategy. This is a regression I
introduced on 2026-10-28 and it should be re-tested before the engine is trusted either way.

**GROW — zero, confirmed at scale.** 26,114 trades: gross −0.003R (PF 0.993). This is the
largest sample in the tree and it lands on zero to three decimals, matching the 62-session
study. See `docs/GROW-EDGE-STUDY-2026-10-28.md`.

## 5. Recommendation

1. **FVG is the engine to run.** It is the only one whose edge (a) exceeds the measured toll,
   (b) rests on ~190 trades, and (c) reproduced on a second, different window.
2. **ORDERFLOW: keep, at small size, with forward measurement.** The evidence is promising but
   too thin to size on.
3. **GB06: retire.** Positive gross, negative net, 53k trades of pure cost.
4. **GROW: retire** (it has no edge at all, measured twice).
5. **KEYIDEA: restore frequency first.** My 2026-10-28 gate change is the prime suspect; its
   older 182-trade sample was the second-best net in the set.

## 6. Reproduce

```bash
# 250 symbols x 250 sessions, all engines, current code
node backtest/runAll.js --symbols=250 --days=250 --costs=0,0.0125,0.02 \
  --out=data/terminal/rank-2026-10-28.json

# GROW on the identical window (it needs its own harness; runAll cannot follow its plan shape)
node scripts/backtestGrowScalping.js --symbols=250 --days=250 --costs=0.0125 \
  --gs15=0 --maxTime=1130 --tradesOut=data/terminal/rank-grow-trades.json
```

Caveats: the t statistics are approximated from each engine's own win rate and average win/loss
(losses are −1R by the harness rule), not computed from per-trade returns, because `runAll.js`
does not persist trade detail. The two-sample agreement in §3 is therefore the stronger evidence
than any single t figure.
