# Deep research — Institutional Swing Breakout (mine, Engine 1) · CODEX / TB01

**Question asked:** is this breakout strategy good or wrong?

**Answer:** the *breakout idea* is sound and measurably better than a random entry. The
*implementation as shipped* is wrong in four specific places, and with the shipped exit it loses
money. One of those four is a porting defect that throws away the profit the original Pine made.

Everything below is measured, not asserted. The script that produces every number is
[backtest/breakoutResearch.js](../../backtest/breakoutResearch.js):

```
node backtest/breakoutResearch.js
```

Same universe, same window, same 12.5 bps cost, same bracket as
`node backtest/dailySwing.js --engine=CODEX`, so the two are directly comparable.

| | |
| --- | --- |
| symbol-days examined | 453,447 |
| 925 symbols | 2023-09-18 → 2026-09-15 |
| signals the strategy fires | 131 (96 once an open position suppresses new ones) |

---

## The headline

| measurement | result |
| --- | --- |
| As shipped, after cost | **96 trades · 37.5% win · netPF 0.93 · −4.47R** — losing |
| Raw forward return, +30 sessions, any random day | +1.43% |
| Raw forward return, +30 sessions, breakout only | **+2.05%** (t = 4.6 — a real edge) |
| Raw forward return, +30 sessions, **the full 8-gate strategy** | **+0.85%** — worse than random |
| Same signals, the Pine's own exit | netPF 0.77 — **worse**, see the retraction below |

Two facts sit side by side and both are true: the breakout carries an edge, and the strategy built
on top of it throws that edge away. The seven confirmation filters remove the good days.

---

## Defect 1 — `tightBase` destroys the edge (the big one)

The 30-session base must have a range ≤ 20%. Measured on its own, on top of a breakout:

| breakout + … | n | +30d forward |
| --- | ---: | ---: |
| *(breakout alone)* | 13,828 | **+2.05%** |
| `+ tightBase` | 5,439 | **+0.37%** |
| `+ rs` (RS ≥ 10%) | 8,753 | +2.64% |
| `+ volume` | 9,018 | +2.12% |
| `+ strongClose` | 7,138 | +2.08% |
| `+ trend` | 8,769 | +1.88% |
| `+ indexGate` | 10,152 | +1.76% |
| `+ coiling` | 8,147 | +1.97% |

`tightBase` alone cuts the edge from +2.05% to +0.37% — it removes four fifths of it while
rejecting 60% of the candidates. Removing it from the full strategy lifts +30d return from
**+0.85% to +2.34%**.

Mechanism: across 453k symbol-days only 44.2% have a base tighter than 20%. Intersected with
"outperforming the index by ≥10% over 60 sessions" and "above a 30-session high", it selects a
narrow, low-beta corner of an already-momentum-driven universe — stocks that ran up and then went
flat. The forward drift of a flat stock is nothing.

`rs` is the one gate that *adds* edge (+2.05% → +2.64%), which makes sense: relative strength is
what a breakout is a breakout *of*.

## Defect 2 — the "first break" test is dead code

```js
inPocket = day.close > minBreakoutPrice && day.close <= maxAllowedEntry && prev.close <= baseHigh
```

`prev.close <= baseHigh` **refused 0 of 453,447 days.** The previous session sits inside the
30-session base window, so its own high is part of `baseHigh`, and a close can never exceed its own
high. The condition is unsatisfiable-false — it cannot filter anything. The "buy pocket" is
therefore only the two price bounds, and the Pine's stated "clean breakout above pivot, not
extended" was never enforced as intended.

## Defect 3 — the "dynamic structural stop" is a fixed 5% stop

The stop is the 5-day swing low, floored at 2% and capped at 5% of price.

| | |
| --- | ---: |
| mean stop distance | 4.60% |
| pinned at the **5.0% cap** | **64.8%** of all days |
| pinned at the 2.0% floor | 0.5% |

Two thirds of all days land on the cap, so the clamp — not the market structure — decides the stop.
A stop that is a constant is not structural, and its consequence is arithmetic: a 5% stop against a
+10% target needs **>33.3%** winners just to break even before cost. The strategy wins 37.5%, so
the margin is almost nothing, and 61% of trades stop out.

## Defect 4 — RETRACTED. The exit swap was not the problem.

**An earlier version of this document claimed the trailing exit was worth +0.4 of profit factor
(netPF 0.94 → 1.34) and that the port had thrown it away. That claim was wrong — it came from a bug
in this document's own research script, now fixed.**

The bug: `exitPine()` in `backtest/breakoutResearch.js` computed every exit as
`half_booked + 0.5 × move`. Until T1 books, the position is **full size**, so a stop is worth its
whole −1R, not −0.5R. The script was recording every losing stop at half size and every trailing
exit at half size, which flatters a stop-heavy scheme enormously. When the real engine was given
the same exit and run through the real harness, the two disagreed loudly — 1.27 here versus 0.73
there — and the harness was right.

Corrected, on the same v1 signals, the fixed target WINS:

| exit scheme | trades | win% | avgR | netPF | 95% CI of avgR |
| --- | ---: | ---: | ---: | ---: | --- |
| shipped: +10% half / +25% fixed | 131 | 36.6 | −0.091 | **0.86** | [−0.31, 0.13] |
| Pine: +10% half, BE, then 20EMA trail | 131 | 31.3 | −0.141 | 0.74 | [−0.33, 0.04] |
| full trail below 20 EMA | 131 | 29.8 | −0.235 | 0.58 | [−0.43, −0.04] |
| 2×ATR stop, 2R target | 131 | 38.2 | −0.033 | 0.95 | [−0.26, 0.19] |

Under the harness's own overlap rule it reads 0.94 shipped vs 0.77 Pine-style (121 / 124 trades).

So the fixed +25% target is still a poor choice — it printed once in 131 trades because the average
30-session forward move is under 1% — but the original's trail does not repair it either. The
failure cut alone fires on 42 of 131 trades, many of which would have recovered. **No exit scheme
available here gets above 0.95.**

The lesson is kept rather than deleted, because it is the reason this document insists the harness
is the authority and the research script is a convenience: a single `0.5` in a payoff formula
manufactured a 0.4-PF conclusion that survived two rounds of review.

---

## The other findings

**The harness banner is wrong about its own exits.** It prints `T1 (2R) / T2 (3R)` but the code
uses the plan's `+10%` and `+25%` of the fill. With a 5% stop T1 is 2R; with a 2% stop it is 5R. Two
trades quoted "in R" are not comparable, so every R-statistic mixes payoff ratios.

**The edge is regime-dependent, not market-neutral.** Split at 2025-04-01:

| gate set | n | +30d all | +30d in-sample | +30d out-of-sample | netPF |
| --- | ---: | ---: | ---: | ---: | ---: |
| BASELINE (every day) | — | — | **−1.14%** | **+2.69%** | — |
| as shipped: all gates | 131 | +0.85% | −0.71% | +1.15% | 0.86 |
| breakout only | 14,938 | +2.05% | −1.67% | +3.34% | 0.95 |
| breakout + rs | 9,586 | +2.64% | −1.07% | +3.90% | 1.00 |
| breakout + rs + strongClose + volume | 3,173 | **+3.07%** | −0.88% | **+4.49%** | 1.05 |
| all gates MINUS tightBase, coiling | 621 | +3.12% | −0.25% | +4.47% | 0.96 |

Every breakout variant is *negative* in the down market and *positive* in the up market — that is
beta, not alpha. The only set that beats the baseline in **both** halves is
`breakout + rs + strongClose + volume` (−0.88% vs −1.14%, and +4.49% vs +2.69%), and its netPF is
**1.05**, which is break-even plus noise. Note also that the shipped strategy is the one set that
beats the baseline while the market falls and loses to it while the market rises — the exact
inverse of what a breakout system is supposed to do.

**The EMA200 is reading a 15-month-old price.** `dailyBars.ema()` seeds on the first value of the
slice it is handed, and the ring buffer keeps 320 sessions. An EMA200 advanced only 120 steps from
that seed still carries ~30% of its weight on a close from 320 sessions back. The trend verdict
flips on **1.1%** of days versus a full-history EMA200.

**The gate funnel** (each test counted alone, not cumulatively):

| gate | admits | | gate | admits |
| --- | ---: | --- | --- | ---: |
| tightBase | 44.2% | | pocket floor (> base + 0.1 ATR) | **3.3%** |
| coiling | 70.4% | | pocket ceiling (≤ base + 0.6 ATR) | 98.7% |
| strongClose | 15.3% | | prevUnderBase | **100.0%** |
| volume | 15.4% | | trend | 34.1% |
| rs | 27.9% | | indexGate | 57.2% |

The binding constraint is the pocket floor at 3.3%; the ceiling refuses almost nothing (98.7%
admit), so the "don't chase" rule the Pine was proud of is nearly inert. And chasers did fine:
breakout days **above** the ceiling returned **+0.96 netPF**, better than inside it (0.94). The
Pine's refusal to chase was refusing the better half.

---

## Verdict

**The code is a faithful port of a strategy that does not work, plus one defect that made it worse
than the original.**

Correct as implemented:
- the base, ATR, volume, close-location, wick, trend and RS arithmetic — all verified against the Pine
- next-open fill anchoring and the stop re-derived from the price actually paid (the port's own fix to the Pine)
- the index gate is honest about being `skipped (no index series)` rather than silently passing

Wrong:
1. `tightBase` — removes 82% of the breakout's edge. Drop it.
2. `prevUnderBase` — dead condition, 0 refusals in 453,447 days.
3. The stop clamp — lands on 5% for 65% of days, so it is a fixed stop wearing a structural disguise.
4. The exit — a fixed +25% target the strategy's own drift cannot reach. (The originally
   suspected cause, that the port discarded the Pine's trail, was **retracted**: measured, the
trail is slightly worse. See the defect-4 retraction.)

Still not fixed by any of the above: **netPF 1.05** on the best gate subset found, and that subset
was chosen after looking at the data, so even 1.05 is optimistic. Against a 30-trade floor and a
PF ≥ 1.5 bar, this engine does not qualify. It is registered `enabled: false` and should stay there.

## v2 — built, and it does not rescue the strategy

The engine was rebuilt on this research (2026-11-01): `tightBase` is no longer a gate, relative
strength is kept as the one additive filter, and the signal now carries an `exitPlan` that
`backtest/dailySwing.js` executes as a real trailing exit rather than approximating with targets.

Both changes were then run through the harness in all four combinations, because attributing an
outcome to two simultaneous edits is not measurement:

| configuration | trades | win% | netR | netPF |
| --- | ---: | ---: | ---: | ---: |
| **v1 gates + fixed targets (the original)** | 96 | 37.5 | −4.47 | **0.93** |
| v1 gates + Pine exit | 98 | 30.6 | −14.37 | 0.73 |
| v2 gates (no tightBase) + fixed targets | 218 | 34.9 | −15.09 | 0.89 |
| **v2 gates + Pine exit (shipped v2)** | 220 | 28.6 | −24.58 | 0.81 |

Reachable directly:

```
node backtest/dailySwing.js --engine=CODEX --tightbase=1 --exit=fixed   # the original, 0.93
node backtest/dailySwing.js --engine=CODEX --tightbase=0 --exit=pine    # v2, 0.81
```

**Every configuration loses money.** Dropping `tightBase` improves the *buy-and-hold forward
return* (+0.85% → +2.34% over 30 sessions) but slightly *worsens* the traded result (0.93 → 0.89),
and the two are both true because they measure different things: the bracket is dominated by how
often a 2–5% stop is touched, not by drift. The trailing exit, once measured honestly, also costs
rather than pays.

So v2 is a faithful answer to the instruction and an honest record of a hypothesis that did not
survive its own test. The engine stays `enabled: false`.

## v3 — and the harness bug that had been hiding the truth

### First: the harness was throwing away 14 months of history

`backtest/dailySwing.js` opened its bar loop at `i = 210`. A daily engine folds sessions as bars
arrive and refuses to decide until it holds 205 of them — but the fold only ever saw bars from 210
onward, so its warm-up completed at bar **415**, not 205. Every daily engine measured by this
harness had been blind to roughly its first 205 sessions.

The symptoms were already on the page and I read past them three times:

- the harness found **96** trades where the independent analysis found **131** for the same setup;
- splitting the window returned **zero** in-sample trades and put **all** of them out-of-sample;
- a decile probe showed breakouts in 2024 that never became signals.

The research script indexes raw sessions from 205 and was right all along; the harness was wrong.
It now starts at bar 0. Everything below is measured on the fixed harness. **The v2 table above
was measured with the warm-up bug**, which is why its trade counts are so much smaller — its
relative conclusions survive (all four arms lost the same history, and the exit ranking was
independently reproduced on the raw session series in section 9), but its absolute counts do not.

### What v3 changes

1. **The entry is a limit at the broken level**, good for 5 sessions (`limitWait`). The market
   entry pays a 0.44% overnight gap on average, and on the 67.7% of signals where price comes back
   to the level, buying there instead is worth **+2.27pp** at every horizon from +10 to +45
   sessions. The trade either fills or does not happen.
2. **The stop is 2×ATR14 below that limit**, and the target is **2R** over a 30-session cap. This
   is the only payoff measured with positive alpha over an arbitrary day in *both* halves of the
   window. The old 2–5% percentage clamp landed on its 5% cap on 65% of days; it was a fixed stop
   wearing a structural disguise.
3. **The confirmation gates are off by default.** On top of a breakout, the trend test returned
   +1.88% over 30 sessions against +2.05% unfiltered, the index-regime gate +1.76%, and volume was
   neutral — stacked, they cut the harness result. `--strict=1` restores them.

### Measured on the fixed harness

| configuration | trades | win% | netR | avgR | netPF |
| --- | ---: | ---: | ---: | ---: | ---: |
| v1 port (original, buggy harness) | 96 | 37.5 | −4.47 | −0.047 | 0.93 |
| v2 (no tight base, Pine exit, buggy harness) | 220 | 28.6 | −24.58 | −0.112 | 0.81 |
| **v3 default** | **1,020** | **39.5** | **+48.09** | **+0.047** | **1.08** |
| v3 + `--regime=1` | 739 | 37.3 | −6.27 | −0.008 | 0.99 |
| v3 + `--strict=1` | 266 | 37.2 | +1.26 | +0.005 | 1.01 |

And split at 2025-04-01, which is what actually matters:

| window | trades | win% | netR | netPF |
| --- | ---: | ---: | ---: | ---: |
| in-sample  (≤ 2025-03-31) | 229 | 32.3 | −29.20 | **0.80** |
| out-of-sample (> 2025-03-31) | 792 | 41.5 | +76.27 | **1.18** |

The regime gate was the obvious candidate to repair the in-sample half — a long breakout taken
while the index is under its own EMA50 is a bad trade — and it did not work: PF 0.99 overall and
0.81 in-sample, i.e. the same in-sample loss with a fifth of the trades removed for nothing. It is
the one gate with a plausible mechanism that the data refuses, so it is documented rather than
deployed.

### Verdict on v3

The strategy is now **profitable overall (netPF 1.08, +48R over 1,020 trades)** where it was losing
(0.93, then 0.81), and every change is attributable to a measured cause. It is still **not a good
strategy**, for one reason that no parameter fixes:

> it is a long-only breakout in a market that goes up. In-sample the market fell and it lost
> (0.80); out-of-sample the market rose and it won (1.18). The +0.76pp forward edge is real, but
> it is a fraction of the noise around it, so the result is dominated by which way the index went.

It does not clear the ≥30-trade and netPF ≥1.5 bar on out-of-sample data, so it stays
`enabled: false`. What can honestly be claimed is that the engine now measures the idea correctly
and that the idea is worth about 1.08 in a rising market and 0.80 in a falling one.

## What would have to be true

- **Change the payoff, not the entry.** The best fixed bracket here is a 2×ATR stop with a 2R
target at netPF 0.95, and the best subset by forward return still measures 1.05. Until something
clears 1.5 on out-of-sample data, no gate edit matters.
- Re-measure on a longer history than 3 years; 131–220 trades is not enough to separate 0.9 from 1.0.
- Stop claiming "2R/3R" in the harness banner — done: it now says the exits are whatever the plan
supplies, and an engine may declare its own.
- Give `dailyBars` full history for the EMA200 so the trend gate reads the present.
- Judge it on out-of-sample forward return, not on a profit factor produced by a bracket.
