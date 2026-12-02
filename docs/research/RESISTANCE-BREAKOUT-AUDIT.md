# Resistance Breakout — audit of the two live files

**Date:** 2026-11-03 (v2 section added after the engine was rewritten mid-audit)
**Files audited:** `strategies/mine/resistanceBreakoutStrategy.js`, `strategies/mine/resistance_breakout_v6.pine`, `strategies/mine/README.md`
**Harness:** `backtest/resistanceBreakoutStudy.js` (new — imports the real class, calls the real `evaluateBreakout()`)
**Corpus:** 931 NSE symbols, daily, 2023-09-18 → 2026-09-15 (`data/ohlcv_3y`)
**Cost:** 41.56 bps round trip (the README's own Zerodha/NSE delivery toll), applied in R
**Entry:** next session's open (never the signal bar's close). Hold cap 30 sessions. Cooldown 5 sessions.

---

## 1. The headline

The README claims **65.11% win rate, profit factor 2.38, 10.8% stop-out rate** on 905 stocks over three years.

Nothing reproduces it. Across **28 stop × target combinations**, **3 ceiling-touch settings**, **4 rule-ladder steps** and **3 base-depth bands** — 38 measured configurations — the strategy **never once reached PF 1.5**, and reached PF 1.0 only in a 63-trade cell whose neighbours contradict it.

Measured, as written:

| Configuration | Trades | Win% | PF | avgR |
|---|---|---|---|---|
| JS engine, measured-move target | 811 | **49.9** | **0.80** | −0.057 |
| JS engine, +8% target | 810 | **51.4** | **0.77** | −0.065 |
| JS engine, +8% + README's surveillance exit | 831 | 57.8 | 0.66 | −0.071 |
| Pine file, measured-move target | 1470 | 47.0 | 0.88 | −0.036 |
| JS engine, measured-move, **2026 only** | 217 | **46.1** | **0.69** | −0.097 |
| JS engine, +8%, **2026 only** | 217 | **48.4** | **0.65** | −0.103 |

**This year's win rate: 46–48%.** Not 65%.

By year (JS, +8% target): 2023 58.1% / PF 1.54 (62 trades) · 2024 55.2% / PF 0.86 · 2025 48.8% / PF 0.67 · 2026 48.4% / PF 0.65. The edge decays monotonically.

---

## 2. Why it cannot win: the target and the stop are the same number

The engine sets:
- stop = `floor × 0.985`
- target = `ceiling + (ceiling − floor)`

Both are derived from the **same base height**. Entry happens at roughly the ceiling. So the target distance is ≈ base height, and the stop distance is ≈ base height + 1.5%. **The measured move is structurally less than 1R.** A strategy whose target is 0.9R cannot be saved by a stop change or a filter.

Measured average stop width: **15.8% of price**. A +8% target on that is **0.51R**.

Break-even win rate for 15.8% risk / 8% target = `15.8 / (15.8 + 8)` = **66.4%** before costs. The strategy delivers 48–51%. That is the whole story; the gap is not a detail.

This is the same structural error the professional literature warns about. O'Neil/IBD cap risk at **7–8%** measured from the pivot; Minervini uses **3–6%**, absolute ceiling 8%; Darvas' box floor is tight *because a wide box is not his setup*. Nobody stops below a 20%-deep base, because the trade then needs a 65%+ hit rate to break even.

---

## 3. Every stop family was tested. None rescues it.

Profit factor, all years / 2026 only:

| Stop | risk% | measured | +8% | 2R | 3R |
|---|---|---|---|---|---|
| floor×0.985 (as written) | 15.8 | 0.80 / 0.69 | 0.77 / 0.65 | 0.90 / 0.82 | 0.91 / 0.82 |
| floor (no buffer) | 14.5 | 0.78 / 0.67 | 0.75 / 0.63 | 0.87 / 0.79 | 0.89 / 0.80 |
| 8% cap | 8.0 | 0.80 / 0.70 | 0.76 / 0.63 | 0.84 / 0.77 | 0.88 / 0.83 |
| 5% cap | 5.0 | 0.74 / 0.54 | 0.71 / 0.50 | 0.72 / 0.49 | 0.78 / 0.55 |
| 2× ATR | 5.2 | 0.80 / 0.58 | 0.75 / 0.54 | 0.78 / 0.58 | 0.81 / 0.65 |
| 1.5× ATR | 3.9 | 0.71 / 0.47 | 0.67 / 0.44 | 0.66 / 0.48 | 0.69 / 0.50 |
| 10-bar swing low | 9.4 | 0.79 / 0.59 | 0.74 / 0.54 | 0.81 / 0.65 | 0.88 / 0.73 |

**Seven stop families × four targets = 28 cells, best PF 0.91.** Tightening the stop makes it *worse* (PF 0.50–0.65), because a 3–5% stop on a stock that just broke out of a 15%-wide base is inside normal noise. The literature's tight stops work on tight bases — that is the missing condition, not the stop itself.

---

## 4. The "quality" filters do not filter for quality

### 4a. The 3-touch ceiling rule makes it worse

| Requirement | Trades | Win% | PF |
|---|---|---|---|
| ≥1 touch (any 45-day high in a 4–18% base) | 2373 | 52.0 | **0.92** |
| ≥2 touches | 1715 | 50.8 | 0.88 |
| ≥3 touches (as written) | 811 | 49.9 | **0.80** |

Requiring three touches removed **66% of the trades and lowered the profit factor**. On this corpus the requirement systematically selects *worse* breakouts. There is also no published backtest isolating touch-count as a variable — it is folklore, and here it measures negative.

### 4b. Volume, gap, surveillance — the README's rules are not in the code

Verified by inspection:

- **`minVolSurge` is dead config.** The JS engine computes `volRatio` and feeds it into a 0–10 score. It **never rejects** a low-volume breakout. The README says volume ≥ 1.8× is mandatory. It is not implemented.
- **The Pine file has the same hole.** `volRatio` is computed at line 28 and appears in no condition at line 35.
- **The 2% gap filter does not exist in either file.** Zero occurrences of "gap".
- **The +3% surveillance exit does not exist in either file.** Neither file contains an exit of any kind — `grep -c "stop|strategy.exit|strategy.entry"` on the Pine file returns **0**. It is a scanner, not a strategy.
- **`ema200` is computed and never used.**

When added to the JS engine and measured, the README's rules do this:

| Added rule | Trades | Win% | PF | avgR |
|---|---|---|---|---|
| (baseline, +8% target) | 810 | 51.4 | 0.77 | −0.065 |
| + green breakout only | 810 | 51.4 | 0.77 | −0.065 |
| + volume ≥ 1.8× | 470 | 52.1 | 0.82 | −0.048 |
| + gap < 2% | 430 | 52.6 | 0.82 | −0.048 |
| + surveillance exit | 435 | **58.2** | **0.71** | −0.056 |

Volume and gap are weak positives (PF 0.77 → 0.82) that still lose. **The surveillance exit raises the win rate from 51% to 58% and lowers the profit factor from 0.77 to 0.71** — it buys win rate by amputating winners. This is the trap in the README's own headline metric: the configuration with the best-looking win rate is the worst-performing one.

---

## 5. The only cell that looked good was noise

Restricting the base to **4–8% deep** with a **2R target** returns PF **1.44** (63 trades, +0.127R). It is not a discovery:

| Base band | Trades | PF (2R) |
|---|---|---|
| 4–8% | 63 | **1.44** |
| 5–9% | 114 | 0.89 |
| 4–10% | 187 | 0.77 |

Two percentage points of extra allowed depth collapses PF from 1.44 to 0.77 while **tripling** the sample. A cliff that sharp between adjacent bands is the signature of small-sample overfitting, and by year the cell holds 4 / 16 / 31 / 12 trades (2023→2026) — 2023's number is four trades.

Honest reading: **no measured edge.** Not proof that tight bases cannot work — 63 trades cannot prove anything either way — but nothing here earns a live allocation.

---

## 6. Confirmed code defects

1. **`BREAKOUT_CONFIRMED` (stage 2) is unreachable.** Line 123 tests `close > high`, which no valid OHLC bar can satisfy, so `isContinuation` is always false. Measured: **0 of 810 signals** were stage 2. The entire second stage of the documented state machine is dead.
2. **The measured-move target is < 1R by construction** (§2).
3. **Volume gate, gap filter and surveillance exit are documented but not implemented** (§4b).
4. **`minVolSurge` and `ema200` are dead code.**
5. **Base-depth denominator differs between files.** JS: `(ceiling − floor) / ceiling`. Pine: `(ceiling − floor) / floor`. The same base is classified differently by the two files.
6. **The Pine file is not a strategy.** It has no entry, no stop, no target. It cannot be measured or traded as-is.

---

## 7. What the evidence says would have to change

Not implemented — recorded so the next attempt starts from the arithmetic instead of from a headline:

1. **Target must be a multiple of risk, not of the base.** Deriving both from base height guarantees RR < 1. Use 2R–3R.
2. **Risk must be capped at ~8% of price.** If structure sits further away, the base is too loose to trade — skip it or halve size. Do not widen the stop to the structure.
3. **The entry must be the pivot, not an extended close.** The current entry is a close ≥ ceiling × 1.002; it is already extended above the base floor by the whole base height.
4. **Do not add win-rate filters.** Every filter tested raised win rate and lowered PF.
5. **Expect ~55–65% of daily breakouts to throw back** (Bulkowski, 26,542 patterns) and 30–40% to fail outright. Any design must survive the throwback, not fight it.

---

---

# PART 2 — the file was replaced by a v2 during this audit

The engine was rewritten while this audit was running. The v2 has a different contract: no
`status` field, a 10/10 score rubric, a 40-day base, 2 touches, an ATR stop, and a header
claiming **PF 1.25, E(R) = +0.199R, payoff 1.70:1** out-of-sample.

The harness was extended to measure it (it needs `atr14`, `ema20` and `turnoverCr` on each bar,
which it now computes causally). Everything below is against the v2 code as it stands on disk.

## 2.1 Measured: v2 as written, 931 symbols, 2023-09 → 2026-09

| Target | Trades | Win% | PF | avgR | Risk% |
|---|---|---|---|---|---|
| the engine's own +1.5R T1 | 3630 | 41.2 | 0.79 | −0.149 | 2.82 |
| 2R | 3561 | 34.6 | 0.82 | −0.141 | 2.82 |
| 3R | 3464 | 27.0 | 0.86 | −0.119 | 2.84 |
| measured move | 3366 | 21.6 | 0.92 | −0.077 | 2.85 |

**This year (2026): `R2` → win 33.2%, PF 0.79. Measured move → win 20.3%, PF 0.74.**

By year (R2): 2023 38.5%/0.96 · 2024 30.5%/0.71 · 2025 31.3%/0.71 · 2026 33.2%/0.79.
In-sample (to 2025-03) PF 0.72 · out-of-sample (2025-04 on) PF 0.77.

The ATR stop works as designed — risk falls from 15.8% to **2.8%**, exactly the O'Neil/Minervini
range — but the win rate collapses to 33% in exchange. Profit factor never clears 1.0. The
claimed PF 1.25 does not reproduce.

## 2.2 The lookahead that carries the result

v2's score gate reads `dailyBars[currentIndex + 1]`:

```js
if (nextBar && nextBar.close >= ceiling) score += 1;   // tomorrow's close decides today's signal
if (score < 7) return null;
```

At the close of day *t* you cannot know day *t+1*'s close. Tagging every trade whose score is
exactly 7 and whose acceptance therefore depends on that point:

| Subset | Trades | Win% | PF | avgR |
|---|---|---|---|---|
| as written | 3561 | 34.6 | 0.82 | −0.141 |
| needs tomorrow's close | 740 (20.8%) | 44.3 | **1.13** | **+0.089** |
| lookahead removed | 2821 | 32.0 | **0.74** | **−0.201** |

**The only profitable slice of v2 is the 21% of trades that could not have been taken live.**
The honest remainder loses harder than the headline. This is the single most important defect
found in either version: it does not just bias the score, it is the entire source of profit.

## 2.3 A result that looked real, and was not

Entering on the throwback — a limit at the broken ceiling, requiring the bar to close back above
it — produced the first genuinely positive configuration measured in this whole audit:

| Entry mode | Trades | Win% | PF | avgR |
|---|---|---|---|---|
| next-day open (v2 default) | 3561 | 34.6 | 0.82 | −0.141 |
| limit at ceiling, no confirmation | 1264 | 16.4 | 0.80 | −0.200 |
| limit at ceiling + close back above (fills on that bar) | 622 | 29.6 | **1.81** | +0.706 |
| **same confirmation, entry next open (honest)** | 976 | 23.4 | **0.86** | **−0.126** |

That 1.81 was stable across every neighbouring parameter — touches 1/2/3 → 1.80/1.81/1.80; base
depth 10/14/20% → 1.83/1.93/1.81; wait 3/5/10 bars → 1.79/1.81/1.82; positive in every year and
in both IS (1.88) and OOS (1.76). It also survived removing the 21% contaminated trades.

It was still false. The fill priced the entry **at the ceiling, on the bar whose close had to
be known in advance** to qualify. Move the order to the next session's open — the only fill a
trader can actually get — and the profit factor falls to **0.86, with every year negative**
(2023 0.89, 2024 0.75, 2025 0.57, 2026 0.72).

The tell was in the distribution: the optimistic version's median trade was **−1.25R** with a
maximum of **+397R**, i.e. the mean was manufactured by degenerate near-zero-risk trades. With
the honest fill, max R is 2.0 and min −1.41 — a well-behaved distribution of a losing system.

**Lesson recorded here so it is not repeated:** a parameter grid that is flat across its
neighbourhood, positive in every year, and positive in- and out-of-sample can still be pure
lookahead. Stability proves the artifact is systematic, not that the edge is real. The only
test that settled it was asking what fill price a trader could actually get.

## 2.4 Verdict on v2

Neither version has a measured edge on this corpus.

- v1 fails on payoff arithmetic (measured move < 1R against a 15.8% stop).
- v2 fixes the stop (2.8%) but the entry itself carries no edge, and its reported PF comes from
tomorrow's close.
- Changing the payoff does not create an edge where the entry has none. Stop width moved
  between 2.8% and 15.8%; profit factor moved between 0.69 and 0.92; win rate between 20% and
  51%. It never crossed 1.0 without lookahead.

What is worth keeping from this work: the honest measurement harness, the identification of the
lookahead, and the negative result. Those are worth more than another parameter sweep.

---

## Sources

- Bulkowski, *Encyclopedia of Chart Patterns* — rectangle tops: 78% meet measure rule, 15% break-even failure, 66% throwback. https://thepatternsite.com/recttops.html · https://thepatternsite.com/rectbots.html
- Bulkowski volume study, 8,000+ patterns: above-average-volume breakouts gain 1.8pp more but **fail 3× more often** and throw back 3× more often. https://thepatternsite.com/VolumeStudy.html
- Bulkowski throwbacks, 26,542 patterns: 55% of breakouts throw back; 30% keep falling. https://www.traderslog.com/throwbacks-and-pullbacks
- O'Neil 7–8% stop rule, measured from the pivot, paired with 20–25% targets. https://marketgenius.app/articles/explainers/what-is-the-7-percent-sell-rule
- Minervini stop distances (3–6%, 8% absolute ceiling). https://www.finermarketpoints.com/post/mark-minervini-s-sepa-methodology-complete-framework-explained
- Weinstein / Darvas stop placement at nearest support and box floor. https://www.stockopedia.com/academy/articles/breakout-momentum/ · https://tradethatswing.com/the-technical-foundations-of-nicolas-darvass-trading-strategy/
- Davey, ~950,000 exit backtests: structure/MA/channel exits rank **worst** of 21 exit types; stop+target combinations always worst. https://kjtradingsystems.com/algo-trading-exits.html
- Win rate vs expectancy: raising win rate by cutting winners lowers expectancy. https://crosstrade.io/learn/performance-metrics/win-rate-vs-expectancy
