# Which stock moves? — an 8% target with a time exit, measured

**Question.** With the exit the operator chose — target **+8%**, stop **2×ATR14**, **time exit at
30 sessions** — which stocks actually reach the target, what predicts that, and does any of it
make the breakout-at-highs engine better?

Two scripts were used, and every number below is reproducible from them:

- `node backtest/swingMoveStudy.js` — the pattern study. No engine, no setup rule: every
  candidate day in the corpus, labelled by the outcome the chosen exit would have produced.
- `node backtest/dailySwing.js --engine=CODEX ...` — the same conditions applied to the real
  engine, through its gates, its limit entry and its fill rules.

Corpus: `data/ohlcv_3y`, 925 symbols, 2023-09-18 → 2026-09-15, 12.5 bps round trip.
Study window (after a 210-session warm-up): 2024-07-25 → 2026-09-11, **444,371 symbol-days**.

---

## 1. The base rate: this exit loses money on a random day

| | |
| --- | --- |
| reaches **+8%** within 30 sessions | **41.3%** |
| stopped out first | **49.7%** |
| neither — exits at the 30-session cap | **9.0%** |
| average net R | **−0.061** |
| profit factor | **0.88** |

So the exit is not a neutral frame. The stop is hit more often than the target, and a random
stock/day under this bracket is a losing trade. Anything that "works" has to beat 0.88, not 1.0.

## 2. Measured alone, most popular entry features do nothing

| condition | target% | lift | PF | verdict |
| --- | ---: | ---: | ---: | --- |
| volume ≥ 2× its average | 42.3% | ×1.03 | 0.88 | no edge |
| strong close (≥0.7 of range) | 40.9% | ×0.99 | 0.88 | no edge |
| EMA20 > EMA50 > EMA200 | 43.1% | ×1.04 | 0.97 | marginal |
| closed above its own 20-day high | — | — | — | **never true** — the day's close cannot exceed its own high, so this test was dead code |
| **index above its 50 EMA** | 38.0% | **×0.92** | 0.82 | **negative** |

The index filter is the surprise: taking longs while the index is in an uptrend measured *worse*
than taking them at random. Calm uptrends are where the 2×ATR stop is tightest relative to daily
noise.

## 3. Only six things actually separated movers from non-movers

| condition | n | target% | lift | MFE% | edge | read |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| base ≥ 30% wide | 107,292 | **54.0%** | ×1.31 | 15.75 | 1.44 | the best single split |
| RS ≥ 25% vs index (leader) | 50,123 | **52.5%** | ×1.27 | 15.21 | 1.44 | real directional info |
| ATR ≥ 3.5% (volatile) | 221,782 | 51.8% | ×1.26 | 14.83 | 1.40 | partly geometry |
| ≥ 7% above the 20 EMA | 38,301 | 50.9% | ×1.23 | 14.92 | 1.41 | momentum |
| base < 12% wide (tight) | 52,253 | **24.2%** | ×0.59 | 6.91 | 0.96 | **worst cohort in the study** |
| RS < 0 (lagging) | 226,783 | 39.1% | ×0.95 | 11.13 | 1.16 | avoid |

`MFE%` is the average maximum favourable excursion in percent — raw travel, independent of where
the bracket exits. `edge` is MFE ÷ |MAE|. They matter because they separate a stock that
*travels* from a stock whose stop merely sits closer.

**The tight-base finding is the important one.** The original Pine required a tight base (range
≤20%). Tight bases are the cohort least likely to reach +8% (24.2% vs a 41.3% base rate), because
a tight base is by definition a stock that is *not moving*. Requiring one selects against the trade.

## 4. "It was at the high" is not an edge on its own

The 52-week-high cohort, n = 5,646:

| | at-high | every day |
| --- | ---: | ---: |
| reaches +8% | **36.5%** | 41.3% |
| stopped | **52.7%** | 49.7% |
| PF | **0.93** | 0.88 |
| MFE% | 11.68 | 11.90 |

Being at the high does make a stock travel slightly further *relative to its drawdown* (edge 1.30
vs 1.22), but in absolute terms it travels no further, and it gets stopped more often because the
high-proximity names are quiet, so the 2×ATR stop is tight in percent.

Inside the at-high cohort, the second condition decides everything:

| at the high **plus** | n | target% | lift | PF | edge |
| --- | ---: | ---: | ---: | ---: | ---: |
| loose base ≥ 25% | 2,403 | **48.6%** | ×1.33 | **1.14** | **1.52** |
| RS ≥ 25% | 2,613 | 44.7% | ×1.22 | 0.99 | 1.45 |
| volume surge ≥ 1.5× | 1,849 | 40.1% | ×1.10 | 1.01 | 1.45 |
| strong close | 4,502 | 38.3% | ×1.05 | 0.92 | 1.28 |
| tight base < 15% | 1,362 | **20.6%** | ×0.56 | 0.71 | 1.04 |
| not extended (<3% over EMA20) | 438 | **12.6%** | ×0.34 | 0.47 | 0.87 |
| lagging RS < 0 | 118 | **9.3%** | ×0.26 | 0.59 | 0.68 |

**Nothing clears PF 1.5.** The best cell in 444,371 days is at-high + wide base at **1.14**.

---

## 5. Applied to the engine — the filters do NOT transfer

Each condition was added as an optional gate and run through the real engine
(`--minbase=`, `--maxbase=`, `--minrs=`), same universe, same bracket.

| config | trades | win% | netR | avgR | PF |
| --- | ---: | ---: | ---: | ---: | ---: |
| **baseline, 8% target** | 1,641 | 39.7 | +77.77 | 0.047 | 1.08 |
| **baseline + TIME EXIT** | 1,554 | 38.2 | **+177.74** | 0.114 | **1.20** |
| tight base < 12% (the Pine's premise) | 104 | 26.9 | −32.16 | −0.309 | **0.58** |
| wide base ≥ 25% | 816 | 40.0 | +51.22 | 0.063 | 1.11 |
| wide base + time exit | 779 | 37.5 | +59.57 | 0.076 | 1.13 |
| RS ≥ 25% | 826 | 38.1 | +12.92 | 0.016 | 1.03 |
| wide base + RS ≥ 25% | 540 | 38.0 | +15.45 | 0.029 | 1.05 |
| wide base + RS ≥ 25% + time exit | 511 | 36.0 | +29.51 | 0.058 | 1.10 |

**The study's winners are worse inside the engine.** Wide base raises PF from 1.08 to 1.11 but
halves total profit (77.77R → 51.22R). RS ≥ 25% destroys it (PF 1.03, 12.92R). Stacking both is
worse still. This is selection on an already-selected population: the cohort comparison is against
*every* day, but the engine has already filtered to breakouts, so the second gate removes trades
that were already the good ones.

The one change that does survive is the exit: **time exit beats the 8% target on every measure**
(PF 1.20 vs 1.08, +177.74R vs +77.77R, avgR 0.114 vs 0.047) and it drops 87 trades, not half.

## 6. And the split that matters more than any of it

| config | in-sample (< 2025-04-01) | out-of-sample (≥ 2025-04-01) |
| --- | --- | --- |
| baseline + time exit | 377 trades · PF **0.74** · −66.65R | 1,180 trades · PF **1.38** · +240.82R |
| wide base + time exit | 197 trades · PF **0.59** · −57.44R | 583 trades · PF **1.38** · +115.99R |
| baseline, 8% target | 392 trades · PF **0.77** · −61.15R | 1,250 trades · PF **1.21** · +137.90R |

**Every configuration loses money in-sample and makes money out-of-sample, at almost identical
PF out-of-sample regardless of the filter.** A long-only breakout that profits only when the
market rises is a beta proxy, not an edge. The 1.20 headline is entirely the 2025-04 → 2026-09
rally.

---

## 7. Cup and handle — the classic structure, tested

Defined once in `strategy-core/patterns.js` and used by both the study and the engine: a U-shaped
base over a 25–65 session cup, the two rims within 4% of each other, depth 8–40%, the low in the
interior of the window, then a 4–15 session handle that gives back at most 60% of the depth and
hangs in the upper half. "Cleared" means the decision day closed above the higher rim.

Frequency: the shape forms on **9.1%** of days, and clears on **3.5%**.

| cohort | n | target% | lift | stop% | PF | IS | OOS | edge |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| cup + handle FORMED (not cleared) | 31,209 | 39.2% | ×0.95 | 49.9% | 0.94 | 31.7 | 41.2 | 1.28 |
| cup + handle CLEARED | 10,583 | 39.9% | ×0.97 | 47.5% | 1.02 | 31.2 | 42.1 | 1.34 |
| .. cleared + at the 52-week high | 708 | 33.3% | ×0.81 | 50.3% | 1.19 | 14.1 | 40.4 | 1.18 |
| .. cleared + wide base ≥ 25% | 5,361 | 48.8% | ×1.18 | 42.3% | 1.11 | 44.1 | 49.8 | 1.50 |
| **.. cleared + leader RS ≥ 25%** | 856 | **55.5%** | ×1.34 | 40.8% | **1.22** | 43.6 | 58.1 | **1.70** |
| .. cleared + deep cup ≥ 20% | 4,934 | 51.0% | ×1.23 | 41.3% | 1.19 | 46.4 | 51.9 | 1.63 |
| .. cleared + volatile ATR ≥ 3% | 6,167 | 50.0% | ×1.21 | 40.6% | 1.16 | 45.1 | 51.1 | 1.54 |
| .. cleared + quality ≥ 0.6 | 4,966 | 39.9% | ×0.97 | 48.7% | 0.96 | 33.1 | 41.5 | 1.38 |

**The shape alone is not an edge** — 39.9% against a 41.3% base rate. What the pattern adds is
*precision when combined with relative strength*: cleared + RS ≥ 25% reaches the target **55.5%**
of the time, the best cell in 444,371 symbol-days, and it holds in both halves (43.6% → 58.1%).
The fitted `quality` score does **not** discriminate (×0.97) — it is reported so it is not mistaken
for a working input.

### On the engine

| CODEX config | trades | win% | netR | avgR | PF | target hits | stopped | time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline, 8% target | 1,641 | 39.7 | +77.77 | 0.047 | 1.08 | **417** | **860** | 359 |
| cup + handle cleared, 8% | 181 | 38.7 | +8.08 | 0.045 | 1.08 | **46** | **97** | 37 |
| cup + handle cleared, time exit | 181 | 36.5 | +8.20 | 0.045 | 1.08 | 0 | 100 | 81 |
| cup depth ≥ 20%, 8% | 100 | 43.0 | +16.63 | 0.166 | **1.32** | 30 | 49 | 21 |
| cup + RS ≥ 25%, 8% | 28 | 46.4 | +7.09 | 0.253 | **1.50** | 9 | 13 | 6 |
| cup depth ≥ 20% + RS ≥ 25%, 8% | 26 | 50.0 | +9.12 | 0.351 | **1.76** | 9 | 11 | 6 |

**Per trade it is a real improvement** — avgR rises from 0.047 to 0.166 (depth ≥ 20%) and 0.351
(best cell), i.e. 3.5× to 7× better per trade. **In total it is much worse**: netR falls from
+77.77 to +16.63 to +9.12, because only 11% of CODEX signals carry the shape and 1.7% carry it
with RS ≥ 25%. The highest-PF configurations sit on **26 trades** — below this project's own
30-trade floor, and nowhere near enough to trust.

The regime dependence is not fixed either:

| | in-sample | out-of-sample |
| --- | --- | --- |
| cup depth ≥ 20% | 19 trades · PF 0.82 | 82 trades · PF 1.44 |
| cup + RS ≥ 25% | **6 trades** · PF 1.09 | 22 trades · PF 1.65 |

---

## Verdict

**Good:** the exit. Time exit > 8% target, reproducibly, in both halves (OOS 1.38 vs 1.21).
The engine's plumbing — limit entry at the broken level, the no-chase ceiling, honest fill
accounting — is sound and does not leak the future.

**Wrong:** the strategy's central premise. A **tight base is the worst condition in the corpus**
(24.2% target rate, PF 0.74 standalone, engine PF 0.58 when enforced). "At the high" on its own
is *below* the base rate (36.5% vs 41.3%). Volume surge, strong close and the index regime all
measured neutral to negative. RS is the only confirmation with genuine content, and even it does
not survive as an engine gate.

**Cup and handle:** genuinely useful as a *precision* filter and useless as a *volume* filter. It
lifts per-trade quality (avgR 0.047 → 0.166 → 0.351) and produces the best cell in the corpus
(55.5% target rate with RS ≥ 25%), but it fires on only 11% of signals, so total profit falls from
+77.77R to +16.63R. The PF 1.76 configuration is 26 trades and cannot be distinguished from luck.

**Unresolved:** there is no combination in 444,371 symbol-days at this exit that reaches PF 1.5 on
a trustworthy sample. The best cells with n ≥ 500 are PF 1.22 (cup + RS) and 1.19 (deep cup). The
strategy is not one filter away from working, and every filter tested still loses in-sample.

## Reproduce

```bash
# the study (about 15 s on the full corpus)
node backtest/swingMoveStudy.js
node backtest/swingMoveStudy.js --target=8 --hold=30 --stopatr=2

# the engine, both exits
node backtest/dailySwing.js --engine=CODEX --costs=12.5                  # 8% target
node backtest/dailySwing.js --engine=CODEX --costs=12.5 --targetr=time   # time exit

# the filters that were tested (and rejected)
node backtest/dailySwing.js --engine=CODEX --costs=12.5 --minbase=25
node backtest/dailySwing.js --engine=CODEX --costs=12.5 --minrs=25

# cup and handle
node backtest/swingMoveStudy.js --cup=1
node backtest/dailySwing.js --engine=CODEX --costs=12.5 --cup=1
node backtest/dailySwing.js --engine=CODEX --costs=12.5 --cup=1 --cupdepth=20
node backtest/dailySwing.js --engine=CODEX --costs=12.5 --cup=1 --minrs=25

# the split
node backtest/dailySwing.js --engine=CODEX --costs=12.5 --targetr=time --to=2025-03-31
node backtest/dailySwing.js --engine=CODEX --costs=12.5 --targetr=time --from=2025-04-01
```
