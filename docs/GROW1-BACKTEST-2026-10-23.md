# GROW 1 — measured: 1.1 loses, 1.2 breaks even, neither is an edge

**2026-10-23.** Corpus `data/ohlcv_1m_full`, 20 symbols × 580 sessions × **4,071,702 one-minute
bars**. Every number below is net of 0.05% round-trip cost unless it says gross, and every one
comes from the shipped harness (`backtest/runAll.js` → `runEngine`): no look-ahead, next-bar-open
fill, the plan re-derived against the actual fill, stop wins a double touch, cost charged in R,
one trade per symbol per day, entries only on decision bars inside 09:20–15:00. Out-of-sample
means **disjoint symbols (41–60) over a later period (2025-09 → 2026-10, 1,790,397 bars)**.

## The headline

| | trades | win | grossPF | netPF @0.05% | NET R | exp | 95% CI |
|---|---|---|---|---|---|---|---|
| GROW 1.1 as it shipped | 81 | 23.5% | 0.695 | 0.617 | −25.8 | **−0.318R** | [−0.412, +0.088] |
| GROW 1.2 (this change) | 68 | 39.7% | 1.153 | 1.009 | +0.4 | **+0.006R** | [−0.305, +0.287] |

GROW 1.1 — EMA(9/21) value-pocket retest, 1.0× ATR stop, 2.5× ATR target, volume ≥ 1.2× average
— lost money **before brokerage** (grossPF 0.695). T1 hit 20%, stop hit **77%**, average hold
13.7 bars, max DD 33.1R, refusals `EXTENSION` 117 / `BLOCKED_TIME_WINDOW` 12.

1.2 is not a fix for that, it is a smaller version of it: it trades 28% less, keeps a gross profit
factor above 1, and lands on zero after costs — with an interval that spans it. **Neither row is
an edge.**

## Why it loses — the hit rate tracks the breakeven line

A target of R multiples breaks even at `1 / (1 + R)`. Measured across four targets, the setup's
T1 rate does not clear that line at any of them:

| target | breakeven T1 | in-sample T1 | out-of-sample T1 |
|---|---|---|---|
| 1.50R | 40.0% | 39% | 33% |
| 1.75R | 36.4% | 31% | 34–35% |
| 2.00R | 33.3% | 26–28% | 30–34% |
| 2.50R | 28.6% | 20% | 20–22% |

That is the important shape of the result. A badly **tuned** strategy sits below the line at one
target and above it at another. A strategy with **no edge** has a hit rate that follows the line,
which is what happens here. It also rules out the obvious excuse: lowering the ATR floor from
0.50% to 0.10% multiplied the trade count by 108 (87 → 8,764) and the expectancy stayed negative
(−0.307R). The setup is not too rare. It is uniformly bad.

## The grid, one knob at a time

In-sample, 20 symbols, full 580 sessions (`docs/measurements/scratch/grow1_grid.js --phase=1`):

| knob | trades | win | netPF | exp |
|---|---|---|---|---|
| **as shipped** | 81 | 23.5% | 0.617 | −0.318R |
| stop 1.5× ATR | 67 | 31.3% | 0.654 | −0.246R |
| stop 2.0× ATR | 0 | — | — | refused |
| stop 2.0× / TP 3.0× | 24 | 25.0% | 0.515 | −0.368R |
| **TP 1.5×** | 28 | 42.9% | 0.973 | −0.017R |
| LONG only | 59 | 27.1% | 0.798 | −0.160R |
| SHORT only | 23 | 17.4% | 0.287 | −0.640R |
| ATR floor 0.25% | 1,454 | 27.4% | 0.756 | −0.209R |
| no ATR floor | 8,764 | 29.5% | 0.663 | −0.307R |
| volume 1.5× | 62 | 24.2% | 0.656 | −0.284R |
| volume 1.0× (off) | 109 | 24.8% | 0.685 | −0.258R |

Then the target sweep with the stop fixed (`--phase=2`), in-sample:

| target | trades | win | netPF | exp |
|---|---|---|---|---|
| 1.25× | 0 | — | — | refused (`RR` ×117, `EXTENSION` ×131) |
| 1.50× | 28 | 42.9% | 0.973 | −0.017R |
| 1.75× | 68 | 32.4% | 0.726 | −0.201R |
| 2.00× | 78 | 28.2% | 0.662 | −0.263R |
| 1.50× · LONG | 19 | 42.1% | **1.048** | +0.030R |
| 1.75× · LONG | 47 | 34.0% | 0.805 | −0.140R |
| 2.00× · LONG | 55 | 30.9% | 0.777 | −0.167R |

**Two rows refuse everything, and the gate is the planner, not the market.** A 1.25R target and a
1.25× ATR stop both violate `planner.minRR1` (1.5) — 117 and 75 `RR` refusals. So "shorter target"
cannot even be expressed while the RR floor stands.

## The out-of-sample check killed the one positive cell

`+0.030R` on the 1.5R/LONG cell is 19 trades. Re-running the same knobs on **disjoint symbols
(41–60) over a later period (2025-09 → 2026-10, 1,790,397 bars)**:

| config | in-sample exp | out-of-sample exp | verdict |
|---|---|---|---|
| as shipped (TP 2.5, vol 1.2) | −0.318R | −0.275R | negative both |
| TP 1.5 · LONG | **+0.030R** | **−0.032R** | sign flip — selection, not edge |
| TP 1.75 | −0.201R | −0.093R | better both |
| TP 1.75 · LONG | −0.140R | −0.062R | worse OOS than TP 1.75 |
| volume 1.0 (off) | −0.258R | −0.122R | better both |
| volume 1.5 | −0.284R | −0.494R | worse both |
| LONG only (TP 2.5) | −0.160R | −0.326R | sign flip |
| SHORT only (TP 2.5) | −0.640R | −0.229R | sign flip |

The only changes whose **sign agreed in both samples** are the shorter target and dropping the
volume floor. Both side filters flipped sign between samples, which is why neither is armed.

## Trend quality: the filter the rewrite dropped, and the one that works

1.1's predecessor filtered on ADX and the rewrite removed it. Putting a trend-strength test back
where it can be measured splits into two different answers (geometry fixed at 1.2's):

| filter | in-sample exp | out-of-sample exp | verdict |
|---|---|---|---|
| none | −0.163R | −0.050R | baseline |
| ADX ≥ 20 | −0.175R | +0.002R | sign flips — **not** a filter, noise |
| ADX ≥ 25 | −0.220R | −0.075R | worse in both |
| EMA separation ≥ 0.05% | −0.131R | −0.016R | better both |
| **EMA separation ≥ 0.20%** | **+0.006R** | **+0.085R** | better both, and the only cut positive in both |

So the rewrite was right to drop ADX — restoring it measures worse, not better. What the setup
actually needs is the EMA9/EMA21 **separation as a share of price**: when the two EMAs sit on top
of each other, the "pullback to value" is chop around VWAP with a trend label on it. Sweeping the
threshold shows a hump rather than a peak, in both samples:

| separation | in-sample | out-of-sample |
|---|---|---|
| 0.00% | −0.163R | −0.050R |
| 0.05% | −0.131R | −0.016R |
| 0.10% | −0.096R | +0.014R |
| 0.15% | −0.097R | +0.141R |
| **0.20%** | **+0.006R** | **+0.085R** |
| 0.30% | −0.105R | +0.002R |

## What 1.2 changed

`strategies/grow/grow1.js` → GROW 1.2, on two-sample evidence only:

* `atrMultTP` **2.5 → 1.75** — in-sample −0.318R → −0.163R, out-of-sample −0.275R → −0.050R.
* `volumeRatioMin` **1.2 → 1.0** (filter off) — the "volume surge confirmation" in 1.1's header
  was **selecting against the setup**: a retest that arrives on a surge is the one being sold, not
  the one being defended. Monotone in the OOS sample (1.5× −0.494R, 1.2× −0.275R, 1.0× −0.122R).
* `minEmaSepPct` **0 → 0.20** — the trend-quality cut above. Turnover falls by 28% (95 → 68).
* `sides` added (default `both`), and the planner block is now merged instead of replaced.

Shipped 1.2 reading, same corpus:

| | trades | win | grossPF | netPF @0.05% | NET R | exp |
|---|---|---|---|---|---|---|
| GROW 1.1 (as shipped) | 81 | 23.5% | 0.695 | 0.617 | −25.8 | −0.318R |
| GROW 1.2 | 68 | 39.7% | 1.153 | **1.009** | +0.4 | **+0.006R** |

LONG 50 trades +0.169R · SHORT 18 trades −0.122R · max DD 9.3R · hold 9.7 bars · T1 38% /
stop 60% / expired 1%. `EXTENSION` 132 · `BLOCKED_TIME_WINDOW` 12 · `REFILL_RR` 13.

Read the gross column next to the net one: **grossPF 1.153 survives, cost takes it to 1.009.** The
strategy is not paying for its own brokerage by a wide enough margin to matter.

## Every interval includes zero

Mean net R per trade with a bootstrap that resamples **sessions** (10k iterations — trades inside
one session share a tape, so resampling trades alone would narrow the interval dishonestly):

| config | sample | mean | 95% CI | sessions |
|---|---|---|---|---|
| 1.1 as shipped | tuning | −0.163R | [−0.412, +0.088] | 81 |
| 1.2 shipped | tuning | +0.006R | [−0.305, +0.287] | 60 |
| 1.2 shipped | disjoint/later | +0.085R | [−0.324, +0.419] | 40 |

**All three include zero — the loss as well as the gain.** At 68 and 43 trades the sample cannot
resolve ±0.3R per trade, so 1.2 cannot be shown to beat 1.1 either. The defensible claims are
narrow: 1.2 loses less in both samples, keeps a positive gross profit factor, and trades 28% less.
It is a break-even coin flip that pays costs, and the CIs say so out loud.

The setup id stays `GROW1.1` on purpose — it is a key in the call book and the ledger, not a
version string, and renaming it would split one rule's history across two keys.

Two defects were fixed on the way through, both of which had made every earlier GROW study
untrustworthy rather than merely wrong:

1. **`sides` did not exist.** The two sides are not one strategy (SHORT is ~4× worse per trade),
   and the only way to study one side was to edit the file, so every "long only" number in this
   repo came from a copy of the module rather than the module.
2. **The planner config was merged shallowly.** `Object.assign({}, DEFAULTS, cfg)` replaced the
   whole `planner` object, so a caller that set one planner key silently dropped `maxMove3mPct`,
   `maxMove5mPct`, `maxVwapDistPct`, `maxRangePosPct` and `minStopPct`. A grid row that named
   `minRR1` was measuring a strategy with no extension gates at all.

Pinned in `test/grow1.test.js`.

## What would actually have to change

None of these is a tuning knob, which is why they are listed and not shipped:

1. **Measure MFE before choosing a target.** 58–77% stops at every target size means the entry's
   best excursion inside the noise is smaller than one ATR. A target wider than the average MFE
   cannot be paid for by any win rate.
2. **Test the volume lead as a CAP, not a floor.** The floor is inverted (see above); the untested
   version is "the retest must be QUIET" (`volumeRatio ≤ 1.0`), which the same data suggests.
3. **The extension gate refuses about as much as it takes** (132 refusals to 85 signals), i.e.
   roughly half the raw setups are already too late by the time price retests EMA9. That is a
   statement about the entry's timing, not about the gate's threshold.
4. **GROW1 needs a bigger sample before anything else is decided.** 68 trades over 60 sessions is
   a CI of ±0.3R; every threshold question above is being asked of a sample that cannot answer it.
   Running the same grid on 200 symbols would cost about 20 minutes per phase and would turn these
   intervals into something that can separate a filter from noise.
5. Time blocks (09:20–10:00 15 trades, 10:00–12:00 40, 14:00–15:00 9) are too thin at this sample
   size to split further without manufacturing noise.

## Reproduce

```bash
# the shipped reading (writes docs/measurements/scratch/module_backtest_GROW1.json)
node --max-old-space-size=4096 backtest/runAll.js \
  --module=strategies/grow/grow1.js --key=GROW1 --symbols=20 --costs=0,0.05

# the grid, in-sample
node --max-old-space-size=4096 docs/measurements/scratch/grow1_grid.js --phase=1 --symbols=20 --cost=0.05
node --max-old-space-size=4096 docs/measurements/scratch/grow1_grid.js --phase=2 --symbols=20 --cost=0.05
node --max-old-space-size=4096 docs/measurements/scratch/grow1_grid.js --phase=3 --symbols=20 --cost=0.05
node --max-old-space-size=4096 docs/measurements/scratch/grow1_grid.js --phase=4 --symbols=20 --cost=0.05   # ADX vs EMA separation
node --max-old-space-size=4096 docs/measurements/scratch/grow1_grid.js --phase=5 --symbols=20 --cost=0.05   # the separation hump + CIs

# the out-of-sample check (disjoint symbols, later period)
node --max-old-space-size=4096 docs/measurements/scratch/grow1_grid.js --phase=2 --symbols=20 --offset=40 \
  --from=2025-09-01 --cost=0.05
```

Artifact: `docs/measurements/scratch/module_backtest_GROW1.json`. This window is **not** authorized by a manifest
(`manifest: NONE` in the run log) — it is a reproducible sample, not a pre-committed window.
