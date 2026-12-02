# Payoff grid — does a wider target ever clear PF 1.5?

**Question.** The Institutional Swing Breakout (`CODEX`) sits at netPF 1.08 with a 2×ATR stop and a
2R target. A 2R target on a breakout is a tight payoff for a trade that only wins ~39% of the time.
Does widening the target — letting the runner run — finally clear the ≥1.5 profit-factor bar the
project requires before an engine may emit a live call?

**Short answer: no.** The payoff curve rises from 1.08 to a ceiling of **1.22** and then flattens and
turns down. It never approaches 1.5, and the entire improvement is out-of-sample.

Measured with `node backtest/dailySwing.js --engine=CODEX --stopatr=S --targetr=T`, 925 symbols,
2023-09-18 → 2026-09-15, **net PF at a 12.5 bps round trip**. Every cell runs the real code path —
the engine's gates, the retest-limit entry, the fill rules, the harness's own stop/target execution —
rather than a re-implementation. The engine file was hashed before and after every run so no cell was
measured against a file that moved underneath it, and every cell was re-measured a second time after
the file changed (cosmetically — the numbers came back identical to the trade).

## 2×ATR stop

| target | trades | win% | netR | netPF |
| --- | ---: | ---: | ---: | ---: |
| 1R | 0 | — | 0.00 | — |
| 1.5R | 1,704 | 43.3 | +72.40 | 1.08 |
| 2R | 1,641 | 39.7 | +77.77 | 1.08 |
| 2.5R | 1,606 | 39.1 | +122.12 | 1.13 |
| 3R | 1,595 | 38.6 | +157.39 | 1.17 |
| 4R | 1,571 | 38.1 | +167.84 | 1.19 |
| 5R | 1,559 | 38.2 | +172.87 | 1.19 |
| 6R | 1,558 | 38.2 | +178.39 | 1.20 |
| **8R** | **1,555** | **38.2** | **+197.16** | **1.22** |
| 10R | 1,554 | 38.2 | +187.23 | 1.21 |
| time | 1,554 | 38.2 | +177.74 | 1.20 |

## 3×ATR stop

| target | trades | win% | netR | netPF |
| --- | ---: | ---: | ---: | ---: |
| 1R | 0 | — | 0.00 | — |
| 1.5R | 1,394 | 47.5 | +75.28 | 1.13 |
| 2R | 1,368 | 46.3 | +101.43 | 1.17 |
| 2.5R | 1,352 | 45.7 | +93.04 | 1.16 |
| 3R | 1,348 | 45.5 | +98.26 | 1.16 |
| 4R | 1,341 | 45.4 | +107.81 | 1.18 |
| 5R | 1,339 | 45.4 | +111.34 | 1.19 |
| 6R | 1,338 | 45.4 | +111.48 | 1.19 |
| 8R | 1,338 | 45.4 | +111.91 | 1.19 |
| 10R | 1,338 | 45.4 | +109.97 | 1.19 |
| time | 1,338 | 45.4 | +102.81 | 1.17 |

`time` means no target at all: the position runs to the 30-session hold cap. It is in the table to
show that the wider targets are not adding anything a plain time exit isn't already capturing.

Eight targets were requested; **1R is structurally unreachable**, not weak. The shared planner's
`minRR1: 1.2` floor refuses anything that pays less than 1.2R, so a 1.0R bracket is rejected before
it is ever simulated (0 trades). The grid's real range therefore begins at 1.5R. Cells at 6R, 8R and
10R were added beyond the request to locate the ceiling rather than infer it from a rising trend.

## What the grid says

**1. Widening the payoff helps, but it saturates far below the bar.** 2×ATR climbs 1.08 → 1.22 across
1.5R → 8R, a real +0.14, then falls back to 1.21 at 10R. The curve is flat from 6R onward. There is no
crossover, no knee, nothing that announces a payoff where the breakout starts paying properly. The
gap to 1.5 is not a matter of a few more R — the whole family of targets lives in a 1.08–1.22 band.

**2. The wider stop wins on win rate and loses on total.** 3×ATR raises the hit rate a lot (38% →
45–47%, because the stop is further from the noise) and drops trade count by ~250, but its ceiling is
*lower* (1.19 vs 1.22). Paying for a higher hit rate with a smaller per-trade win nets out slightly
negative. If the goal were psychological, 3×ATR is the more comfortable stop; it is not the better one.

**3. The pooled improvement is entirely out-of-sample.** This is the finding that decides the issue.
Split at 2025-03-16 (equal halves):

| config | IS trades | IS netPF | OOS trades | OOS netPF |
| --- | ---: | ---: | ---: | ---: |
| 2×ATR / 1.5R | 383 | 0.84 | 1,326 | 1.15 |
| 2×ATR / 2R (default) | 370 | 0.81 | 1,276 | 1.17 |
| 2×ATR / time | 355 | 0.80 | 1,206 | 1.33 |
| 2×ATR / 8R | 355 | 0.82 | 1,207 | 1.35 |
| 3×ATR / 8R | 283 | 0.84 | 1,062 | 1.29 |

**In-sample the engine loses at every payoff setting** — PF 0.80 to 0.84, netR −23 to −45, across all
five configurations and both stop widths. Widening the target does not repair that half; it moves
1.33 → 1.35 out-of-sample and leaves the in-sample half exactly where it was. The 1.22 headline is
one window's result, not a property of the strategy.

**4. The loss is not explained by market direction — and neither is the profit.** The obvious defence
of a long-only breakout is "it lost because the tape fell". That defence is unavailable here:

| window | index move | strategy |
| --- | ---: | --- |
| in-sample (2023-09-18 → 2025-03-16) | **+13.13%** | PF 0.81, −44.7R |
| out-of-sample (2025-03-17 → 2026-09-15) | **+4.92%** | PF 1.17, +117.4R |

The engine lost 44R **while the index rallied 13%**, and made 117R in a window where the index rose
less than 5%. So the in-sample loss is not a down-market artifact — breakouts genuinely failed during
a rising tape — and the out-of-sample profit is not drift either, since it out-earned the index by
far more than the index moved. What separates the two halves is the *regime's treatment of
breakouts*, not the direction of the market. That is a harder problem than payoff geometry, and no
target multiple addresses it.

**5. It is not a warm-up artefact.** The in-sample half carries ~355 trades against ~1,207
out-of-sample on equal-length windows, because a 210-session warm-up eats most of a 742-session
corpus's first half. That explains the trade-count asymmetry; it does not explain a 0.82. Three
hundred and fifty-five trades losing 44R is a measured negative result, not a sample too small to
read.

## Verdict

**No cell clears PF 1.5, and the wider payoff does not rescue the engine.** `CODEX` stays
`enabled: false`.

The default is deliberately left at **2×ATR / 2R**, even though 8R measures 1.22 against its 1.08.
Selecting 8R after seeing the grid would be fitting the payoff to the window that made it look good;
the in-sample half is 0.82 at 8R exactly as it is at 2R, so the change buys nothing that generalises.
If the payoff is ever revisited, the reason to move it should be a structural argument about how far
a breakout of this size actually travels — not this table's maximum.

What would actually justify re-testing: a gate that separates the two regimes. The measured problem
is that the *same* setup is profitable in one 18-month stretch and loss-making in the next at every
payoff. That is a question about entry conditions (which breakouts in which tape), and the payoff
grid is the wrong instrument for it.

## Reproduce

```
node backtest/dailySwing.js --engine=CODEX                              # default 2xATR/2R
node backtest/dailySwing.js --engine=CODEX --stopatr=2 --targetr=8     # the 1.22 cell
node backtest/dailySwing.js --engine=CODEX --stopatr=3 --targetr=8
node backtest/dailySwing.js --engine=CODEX --stopatr=2 --targetr=time
node backtest/dailySwing.js --engine=CODEX --from=2023-09-18 --to=2025-03-16   # in-sample
node backtest/dailySwing.js --engine=CODEX --from=2025-03-17 --to=2026-09-15   # out-of-sample
```

Each run prints two rows per engine: the first at zero cost, the second at the 12.5 bps round trip.
Every figure above is the second row.
