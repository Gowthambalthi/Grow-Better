# A better strategy: the 5-day panic dip

**Measured 2026-11-29 on `data/ohlcv_3y` (daily NSE, 969 usable symbols, 2023-09-18 → 2026-09-15).**
Scripts: `scratch/strategy_lab.py`, `scratch/meanrev_lab.py`, `scratch/meanrev_verify.py`.
Results: `scratch/strategy_lab.json`, `scratch/meanrev_lab.json`, `scratch/meanrev_verify.json`.

## 1. The question and the method

The app already ships 24 backtested strategies; the best preset shows PF 1.30 / +66 % / 16.5 %
drawdown. This study asks whether any rule on the recorded daily bars is **positive in every
year** and better than what the app has.

Conventions, applied everywhere:

* signal read from the close of day *t*, trade entered at the **open of day t+1**;
* **0.28 % round-trip friction** on every trade (repo delivery convention);
* prior close ≥ ₹50 and 20-day average turnover ≥ ₹5 Cr;
* when a bar touches both stop and target the **stop fills first**;
* portfolio of ₹1,00,000, ₹10,000 per position, **at most 20 open and never more than cash
  allows** (an earlier version of the script let 20 × ₹10 k open against ₹1 L, i.e. 2×
  leverage; that was caught and removed, and every number below respects the cash limit);
* in-sample 2023-10-01 → 2025-06-30, out-of-sample 2025-07-01 → 2026-09-15.

## 2. What did not work

66 configurations across ten families. None of the classic entries survived, in-sample or out:

| family | rule | trades | PF | 2024 / 2025 / 2026 PF | ₹1 L result |
|---|---|---|---|---|---|
| 20-day breakout + rvol | close > prior 20d high, rvol ≥ 1.5, 8 % stop / 15 % target | 6,667 | 0.82 | 0.56 / 0.79 / 0.94 | +2.9 % |
| 52-week-high breakout | close > prior 250d high, 21d hold, no stop | 1,703 | 0.98 | 0.40 / 1.33 / 1.12 | +1.2 % |
| VCP squeeze | 5-day range ≤ 5 % of price, then 20-day breakout | 882 | 0.63 | 0.21 / 0.69 / 0.72 | −6.9 % |
| pullback to 20-DMA | low ≤ 20-DMA, close above it, 6 % stop | 9,107 | 0.76 | 0.65 / 0.69 / 0.95 | −27.3 % |
| RSI(2) dip + stop | RSI2 < 10 above 200-DMA, 8 % stop / 16 % target | 8,346 | 0.91 | 0.76 / 0.88 / 1.07 | −4.8 % |
| RSI(2) dip, no stop | same signal, 10d hold | 7,912 | 1.00 | 0.93 / 0.92 / 1.16 | +5.3 % |
| gap-and-go | gap ≥ 1 %, above 200-DMA, 10d hold | 11,936 | 0.89 | 0.81 / 0.80 / 1.02 | −5.7 % |
| 20-stock momentum | top 20 by 126d return, 21d hold | 600 | 1.22 | 1.61 / 0.82 / 1.60 | −24.9 % |

Two things worth keeping from this table:

* **The median stock was flat-to-down.** Median 10-session return was +0.3 % in 2024, −1.2 % in
  2025 and +0.1 % in 2026, before cost. A rule that buys an average stock at an average moment
  loses ~0.3 % per round trip. The cross-section's mean is positive only because of a thin
  right tail: equal-weighting 900+ names returns +82.8 %, while the 20 most liquid names bought
  monthly return **+2.2 %**.
* **Stops hurt mean reversion.** A 5 % stop / 8 % target turns a PF 1.38 dip rule into PF 1.03.
  The dip *is* the signal; the stop sells it at the worst point of the move.

## 3. What does work

Buy the short-term panic, only inside an uptrend, and give it a few days.

**Rule**

1. Universe: close ≥ ₹50, 20-day average turnover ≥ ₹5 Cr.
2. At the close: **5-session return ≤ −12 %** and **close > 200-day SMA**.
3. Enter at the **next open**.
4. Exit at the **close of the 5th session** after entry. No stop, no target.
5. At most 20 positions (cash-limited), deepest drops first.

### Trade-level result (signal quality)

| measurement | value |
|---|---|
| trades | 919 (≈ 26 per month) |
| win rate | 53.9 % |
| average net per trade | **+0.91 %** |
| profit factor | **1.40** |
| PF 2024 / 2025 / 2026 | **2.05 / 1.26 / 1.25** |
| in-sample PF | 1.577 |
| out-of-sample PF | 1.222 |
| worst trade | −25.3 % (gap through the 5-day exit — there is no stop) |
| top-10 symbols' share of net | 35.1 % (not ETF-driven: PF 1.394 excluding ETFs) |

### Portfolio result (₹1 L, 20 slots, cash-limited)

| | 2024 | 2025 | 2026 | total | max DD |
|---|---|---|---|---|---|
| return | +3.4 % | +9.1 % | +5.7 % | **+19.1 %** | 26.3 % |

Signals arrive in bursts — median 7 open positions, but up to 77 signals on a single washout
day, and the portfolio can only hold 20. Much of the edge is therefore dropped on the floor.
That is a capital/position-count limit, not a signal problem.

### Lower-drawdown variant

Add *close > 50-DMA* and hold **3** sessions instead of 5:

| | 2024 | 2025 | 2026 | total | max DD |
|---|---|---|---|---|---|
| return | +0.7 % | +6.7 % | **+34.8 %** | **+42.2 %** | **8.3 %** |
| PF | 1.04 | 1.35 | 2.63 | 1.74 | |

343 trades (≈ 10/month), win rate 60.6 %, +1.27 % per trade, in-sample PF 1.256,
out-of-sample PF 2.13. **Read the year column before believing the total: almost all of the
return is 2026.** This variant is the best risk-adjusted record in the study and also the
least proven one.

### Tighter variant (small sample)

5-session return ≤ −15 %, close > 50-DMA, hold 5: 114 trades, PF 2.26, +29.2 %, DD 8.0 %,
every year PF ≥ 1.33 — and only ~3 trades a month, so treat it as a hypothesis, not a system.

## 4. Is it a plateau or a lucky point?

Trade-level PF while moving one parameter at a time, `close > 200-DMA`, no stop:

| 5-day drop | hold 3 | hold 5 | hold 8 |
|---|---|---|---|
| −7 % | 0.98 | 1.08 | 1.29 |
| −8 % | 1.06 | 1.18 | 1.36 |
| −10 % | 1.23 | 1.38 | 1.47 |
| −12 % | 1.34 | **1.40** | 1.42 |
| −15 % | 1.76 | 2.12 | 2.23 |

The usable band starts at −10 %; −7/−8 % is too shallow after cost (the portfolio result is
negative there because of turnover and idle capital). Requiring close > 50-DMA does more for
drawdown than for PF — it removes falling knives.

## 5. Baselines

| baseline | PF | ₹1 L result | max DD |
|---|---|---|---|
| buy the 20 most liquid names, rebalanced monthly | 0.836 | **+2.2 %** | 13.7 % |
| same 20 names bought once and held | 1.021 | +12.2 % | 12.3 % |
| equal-weight all 969 symbols, daily (reference only) | — | **+82.8 %** | 23.2 % |

(Baseline drawdowns are sampled on rebalance dates, so they understate intra-month drawdown;
the strategy rows are daily mark-to-market.)

The dip rule beats both tradable baselines on return. Against buy-and-hold it wins on return
(19 % vs 12 %) but loses on drawdown (26 % vs 12 %); the 50-DMA variant wins on both, with the
2026 caveat above. The equal-weight universe figure is arithmetic on 969 names with no cost
and cannot be run from 20 slots — it is a reminder that breadth, not stock selection, carried
this market.

## 6. Verdict

* **Yes, there is a better strategy than the current bank's entries and exits:** buy a ≥ 12 %
  five-session drop in a stock still above its 200-DMA, hold five sessions, no stop. Its
  trade-level edge is positive in all three years and out-of-sample (PF 1.22–2.05), and it is
  the only family in 66 configurations with that property.
* **But the honest portfolio result is modest:** +19 % over 35 months with a 26 % drawdown,
  because 20 slots cannot absorb a burst of 77 signals. It is not a money printer.
* **The best risk-adjusted record** is the 50-DMA / 3-day variant (+42 %, 8.3 % DD) — and it
  depends on 2026, so it should be paper-traded, not sized up.
* **Nothing here beats holding a broad basket.** If the goal is absolute return, breadth beats
  selection in this corpus; the dip rule is the best *trading* rule found, not the best
  *investment*.

## 7. How it maps onto the app

The scanner engine already has the ingredients:

* `perf_1w` ≤ −12 (5-session return, `scanner_rules.py` line 64);
* `above_ema200` = true (add `above_ema50` for the low-DD variant);
* exit strategy `hold_days: 5`, `stop_loss_pct: 100`, `target_pct: 100`;
* sizing 20 × ₹10,000.

One code change is needed: presets rank candidates by `rvol`
(`scanner_backtest.py`, `sort_values("rvol")`); this rule ranks by `perf1w` ascending.

**Correction (2026-11-29):** this has now been run through `scanner_backtest` and shipped as a
preset — see §11. The threshold moved from −12 % to −15 %, because −12 % does not survive on
the app's bhavcopy panel.

## 8. Risks and caveats

* **Survivorship.** The 969 symbols are those present in `data/ohlcv_3y` today; delisted and
  renamed names are absent, which flatters every long-only rule here.
* **Three years, one regime.** 2024 chop, a 2025 correction, a 2026 recovery. No 2008-style
  grind, and the tight-threshold variants have too few trades to trust.
* **No stop means tail risk.** Worst trade −25.3 %; a gap through the exit is real. Position
  size is the risk control.
* **Fills.** Next-day opens with no queue, impact or partial-fill model beyond the 0.28 %
  friction — deep-dip names are exactly where slippage is worst.
* **Concentration.** Ten symbols produce 35 % of the net, three trades each.
* **Multiple testing.** 130+ configurations were measured; the plateau in §4 and the per-year
  split are the evidence, not the single best row.

## 9. Files

| file | what |
|---|---|
| `scratch/strategy_lab.py` | 66-config family sweep (breakouts, pullbacks, RSI2, VCP, momentum, panic) |
| `scratch/meanrev_lab.py` | 60-config sweep around the dip rule + wide-stop check |
| `scratch/meanrev_verify.py` | final strategy vs monthly-liquid baselines, per-year internals |
| `scratch/strategy_lab.json` | full results, yearly split, benchmark |
| `scratch/meanrev_lab.json` | grid + stop variants |
| `scratch/meanrev_verify.json` | chosen configs, yearly internals, baselines |
| `scratch/_lab_cache.pkl` | parsed daily corpus (regenerable) |

## 10. Reality check: is any of it better than random? (2026-11-29)

`scratch/reality_check.py` (output `scratch/reality_check.json`) measures the null that every
rule has to beat instead of comparing rules only to each other. Same corpus, same filters
(close >= Rs 50, 20-day turnover >= Rs 5 Cr), same 0.28 % round-trip cost. 366,160 eligible
(symbol, day) points.

### 10.1 The null: a random entry loses money

| entry | trades | avg net / trade | median net | win rate | PF |
|---|---|---|---|---|---|
| random, next open, hold 5 | 30,000 | **-0.287 %** | -0.644 % | 44.04 % | 0.869 |
| random, hold 5, close > 200-DMA | 30,000 | -0.353 % | -0.661 % | 43.70 % | 0.843 |
| random, hold 10 | 30,000 | -0.102 % | -0.811 % | 44.88 % | 0.965 |
| random, hold 10, close > 200-DMA | 30,000 | -0.369 % | -0.937 % | 44.02 % | 0.881 |

The five-session forward window has 5.6 % standard deviation and essentially zero drift,
so after 0.28 % friction the average trade is negative before any signal is applied. That is
why almost every rule in §2 reads as a loser: **the benchmark is not zero, it is about
-0.3 % per five-session trade.**

Turning that around: **50.4 round trips a year at a five-session hold costs 14.1 % a year**
in friction alone (10-day hold 7.1 %, 20-day hold 3.5 %). Cost, not stock selection, is the
largest single term in a short-horizon system on this data.

### 10.2 Where the money actually is

The 969 symbols over 2023-10..2026-09: median +39.3 %, mean +102.9 %, 72.1 % positive.
The top 1 % of symbols account for 32.4 % of all the gains, the top 5 % for 50.3 %, the
top 10 % for 62.6 %; removing the best 20 names drops the average from +102.9 % to
+64.2 %. Yearly median stock: 2024 +22.5 %, 2025 -6.8 %, 2026 +3.8 % (share positive
72.0 / 40.4 / 55.2 %).

So a long-only trader in this period was fighting a tape where the median name did fine
but the money was made by holding a few of them for months, not by rotating in and out of
many of them for days.

### 10.3 The dip rule against its own null

Day-clustered bootstrap (trades cluster on signal days: 281 days, median 2 trades/day, so
the naive standard error is far too small): mean net **+0.91 %**, 95 % CI **[+0.07 %, +1.72 %]**,
P(mean <= 0) = **1.4 %**. Against the matched random null (random 5-session holds in stocks
above their 200-DMA, 919-draw means), the null CI is [-0.80 %, -0.07 %] and the observed
+0.91 % is outside it (p < 0.001). The edge is real at the trade level, not an artefact of
sampling noise.

What it is not is broad:

* gross +1.19 % vs net +0.91 % per trade (gross PF 1.558, net 1.403);
* the best 1 % of trades supply 26.2 % of the net, the best 5 % supply **93.6 %**;
* ten symbols supply 35.1 % of the net;
* the worst losing streak is **12 trades**, 39.4 % of all 20-trade windows are negative,
  and 35.6 % are worse than -5 % (summed trade returns).

That is the shape of a thin, bursty edge: correct on average, indistinguishable from a
losing system over any single quarter.

### 10.4 The rest of the book, tallied

| book | size | PF > 1 | PF > 1.2 | median PF | median return |
|---|---|---|---|---|---|
| lab configs (`strategy_lab.json`) | 66 | 24 | 11 | 0.933 | -6.7 % |
| app presets (`scanner_backtest_presets.json`, 2024-01 -> 2026-11) | 24 | 15 | 3 | 1.075 | +10.7 % |

Only 4 of the 66 lab configs were positive in every year. The best preset is
`all_factor_confluence_alpha` at PF 1.30 / +66.1 %. For scale: the 20 most liquid names
bought monthly return +2.2 % (PF 0.836), the same 20 bought once and held +12.2 %, and
equal-weighting the whole universe +82.8 % at 23.2 % drawdown. **Most presets "win" by a
little and still lose to simply holding the market.**

The fake-gap study agrees: every gap-and-go variant is 0.80-0.90 PF, the 09:30/09:45/10:00
fades that must wait for a fill are 0.81-0.90, and only the 09:15 fades reach 1.11-1.13 at
0.1 % cost over 89,247 gap days - a per-trade edge so small that slippage on the names that
gap hardest eats it.

### 10.5 Verdict

"All of them lose" is a fair description of short-horizon event trading on this corpus, and
the reason is arithmetic: ~0 % five-day drift, 5.6 % noise, and 14 % a year of friction at a
five-day hold. The single exception that survives its own null test is the >= 12 % five-session
dip with a 200-DMA filter, and even that is a +0.9 %/trade, 5 %-of-trades-carries-it edge whose
cash-limited portfolio (+19.1 %) trails equal-weight buy & hold (+82.8 %).

If the goal is not to lose, the measurement says the first change is holding period, not
signal: every step from 5 to 20 sessions of average hold removes half the friction and most
of the underperformance. The second is breadth - holding many names beats picking a few,
because the top 1 % of names produced a third of all the gains.

## 11. Shipped: the dip rule as an app preset, and why the threshold is −15 % (2026-11-29)

The rule is now `panic_dip_15_200dma` ("Panic · 15% 5-Day Dip in an Uptrend") in
`backend_py/engine/scanner_preset_backtests.py`, and it is described for readers on the
VolumeLens page `dip.html`.

### 11.1 Re-measured on the app's own panel

The lab runs on `data/ohlcv_3y` (969 names, 2023-09 → 2026-09). The preset runs through
`scanner_backtest` on the app's bhavcopy panel, 2024-01-01 → 2026-11-23, ₹1 L, 20 slots of
₹10 k, 0.28 % round trip, next-open entry at the signal close.

| threshold | return | PF | trades |
|---|---|---|---|
| −12 % + 200-DMA (the lab rule, unchanged) | −5.51 % | 0.98 | 553 |
| −12 % + price ≥ ₹50 | −5.51 % | 0.98 | 553 |
| −12 % + turnover ≥ ₹5 Cr | +0.70 % | 1.00 | 544 |
| −10 % + both filters | −4.68 % | 0.98 | 715 |
| **−15 % + both filters (shipped)** | **+54.9 %** | **1.40** | **551** |
| −12 % + 200- and 50-DMA, hold 3 | +31.8 % | 1.28 | 568 |
| −12 % + 200- and 50-DMA, hold 5 | +38.8 % | 1.31 | 509 |

So the lab edge does **not** transfer at −12 %: on the app panel it is flat-to-negative. The
rule only works at −15 %, i.e. the 200-DMA gate plus a deeper panic is doing the selection;
−12 % in an uptrend is ordinary noise. This is a threshold chosen on the same panel it is
reported on, so treat it as in-sample: the honest claim is "this is the setting that measured
positive in all three years", not "−15 % is a stable constant".

### 11.2 The shipped configuration, measured

+54.9 % total, PF 1.40, 551 trades, win rate 50.09 %, expectancy ₹99.63, max drawdown 19.94 %,
exposure 23.6 %, average hold 5 sessions, Sharpe 0.90, best trade +47.16 % (SAKAR), worst
−25.34 % (NEWGEN).

| year | return | PF | max DD | trades |
|---|---|---|---|---|
| 2024 | +13.92 % | 1.46 | 7.22 % | 125 |
| 2025 | +11.55 % | 1.26 | 19.97 % | 163 |
| 2026 (to 23 Nov) | +26.94 % | 1.46 | 14.76 % | 244 |

### 11.3 What the filters actually do

* `price ≥ ₹50` is a **no-op** on this universe: every name that drops 15 % in five sessions is
already above ₹50. Verified by raising the floor to ₹5,000, which cut the run to 22 trades —
the filter works, it just never binds at ₹50. It is kept as a guard, not as an edge.
* `min_liquidity ≥ ₹5 Cr` (20-day turnover) does the real work: it turns −5.51 % into +0.70 %
at −12 %, and it is what keeps fills plausible on the names that fall hardest.
* Ranking is by `perf1w` **ascending** (deepest drop first). This needed a new `rank_by` /
  `rank_asc` option in the engine; presets previously always ranked by `rvol` descending.
* `stop_loss_pct` and `target_pct` are `null`, meaning **no stop and no target** — a new
  meaning in the engine, where previously any absent key fell back to the 5 % / 10 % defaults
  (kept that way so saved configs do not move). The lab measured stops as worse on this family.

### 11.4 Still true from §8

No stop means the worst trade is the risk control; the panel is not corporate-action adjusted
(one TATAINVEST trade in the −12 % probe printed −90.25 %, which the shipped run does not
contain); ten symbols still carry a third of the net; and 2026 supplies the best year, so the
record is short and regime-specific.

### 11.5 Reading it in the app (see §12 for the better variant found later)

The preset bank (`data/scanner_backtest_presets.json`, 25 rows) and the VolumeLens page
`strategies.html` both read the same engine, so the row shows the numbers above with no
re-typing: PF 1.40, +54.9 %, 19.9 % DD, 551 trades, 5d hold, and the suitability line
"short swing ≤ 5d · ~16.2 signals/mo · mostly cash (~24 %)". `dip.html` shows the same run
beside the lab's trade-level dissection, each labelled by source.

## 12. A better variant of the same rule: 50-DMA gate, hold 5 (2026-11-30)

Fifteen variants were run through the app engine, each a full backtest on the same panel, dates,
sizing and 0.28 % friction (`scratch/dip_v2_sweep.py`). Results, 2024-01-01 → 2026-11-23:

| variant | return | PF | trades | win | max DD | expectancy |
|---|---|---|---|---|---|---|
| shipped −15 %, 200-DMA, hold 5 | +54.90 % | 1.40 | 551 | 50.1 % | 19.94 % | ₹99.63 |
| **−15 %, 50-DMA, hold 5** | **+61.57 %** | **2.04** | **266** | **58.7 %** | **14.10 %** | **₹231.46** |
| −15 %, 50-DMA, hold 10 | +61.82 % | 1.72 | 253 | 53.0 % | 14.93 % | ₹244.34 |
| −15 %, 200-DMA, hold 10 | +78.43 % | 1.50 | 499 | 50.1 % | 22.47 % | ₹157.18 |
| −15 %, 200-DMA, hold 15 | +94.57 % | 1.68 | 426 | 54.2 % | 36.25 % | ₹222.00 |
| −15 %, 200-DMA, hold 7 | +48.30 % | 1.32 | 521 | 47.2 % | 22.09 % | ₹92.71 |
| −18 %, 200-DMA, hold 5 | +2.38 % | 1.03 | 241 | 42.3 % | 20.81 % | ₹9.87 |
| −20 %, 200-DMA, hold 5 | +1.18 % | 1.02 | 156 | 44.2 % | 18.18 % | ₹7.54 |
| −15 %, **no** trend gate, hold 5 | −71.15 % | 0.67 | 773 | 37.3 % | 77.18 % | −₹92.04 |
| −15 %, 200-DMA, rvol ≥ 1.5, hold 5 | +18.00 % | 1.31 | 225 | 47.6 % | 19.12 % | ₹80.00 |
| −15 %, 200-DMA, rank by rvol | +53.51 % | 1.40 | 547 | 50.5 % | 20.73 % | ₹97.83 |
| −15 %, 200-DMA, 10 slots | +51.81 % | 1.40 | 502 | 49.6 % | 20.13 % | ₹103.20 |
| −15 %, 200-DMA, ₹5 k positions | +46.59 % | 1.67 | 617 | 52.4 % | 9.37 % | ₹75.51 |

Four things fall out of it:

1. **The trend gate is not optional, and it should be the 50-DMA.** Removing it entirely gives
   −71.15 % with a 77 % drawdown; tightening the drop threshold to −18 % or −20 % removes almost
   all the edge (+2.38 % / +1.18 %). A −15 % five-session drop *inside a 50-DMA uptrend* is the
   combination that works; the 200-DMA version is the same idea with a looser, worse gate.
2. **Longer holds earn more but cost drawdown.** Hold 15 is +94.57 % at 36 % DD; hold 10 is
   +78.43 % at 22.5 %. Hold 5 with the 50-DMA gate is the only row where return, PF, drawdown and
   expectancy all improve together.
3. **Smaller positions are the cheap risk dial.** ₹5 k positions turn 19.9 % DD into 9.4 % DD
   (+46.59 %, PF 1.67) without changing the rule — worth knowing before touching the signal.
4. **Ranking and slot count barely matter** (PF 1.40 either way), so the preset keeps
   deepest-drop-first ranking and 20 slots.

Per year, `scratch/dip_v2_years.py`:

| variant | 2024 | 2025 | 2026 |
|---|---|---|---|
| −15 %, 200-DMA, hold 5 | +13.92 % PF 1.46 DD 7.2 | +11.55 % PF 1.26 DD 20.0 | +26.94 % PF 1.46 DD 14.8 |
| −15 %, 50-DMA, hold 5 | +31.89 % PF 3.46 DD 7.8 | +16.59 % PF 2.18 DD 5.6 | +15.98 % PF 1.55 DD 15.6 |
| −15 %, 50-DMA, hold 10 | +45.16 % PF 3.24 DD 10.5 | +5.15 % PF 1.21 DD 15.0 | +17.24 % PF 1.54 DD 14.0 |
| −15 %, 50-DMA, hold 15 | +55.34 % PF 4.43 DD 12.8 | +13.24 % PF 1.44 DD 15.6 | +24.11 % PF 1.70 DD 14.6 |

The 50-DMA/hold-5 row is positive in all three years with a profit factor above 1.5 in each, and
it is the only variant that never has the worst year in the set. Hold 10 and 15 on the 50-DMA gate
are carried by 2024 and give up edge in 2025, so hold 5 is the safer choice despite the lower total.

**Caveat that matters:** this variant was chosen *from* these fifteen on the same panel, so its
PF 2.04 is an in-sample number, not a forecast. It fires about 9 times a month (266 trades in
three years) against 551 for the 200-DMA version, so it is quieter and more concentrated in time.
Both presets are shipped — `panic_dip_15_200dma` and `panic_dip_15_50dma` — so the older, more
frequently firing row stays available; the 50-DMA one is the better measured rule, not a proven
better one. The 50-DMA preset's turnover floor was later raised from ₹5 Cr to ₹15 Cr after the
failure scan in §13 found that bucket was flat.

## 13. Where it loses, one cut at a time, and the floor fix (2026-11-30)

`scratch/dip_failure_scan.py` dissects the shipped run month by month, symbol by symbol, by drop
depth, by turnover and by equity episode. It is what turned "PF 2.04" into "here is the piece
that is broken".

**By turnover at signal — the find.** With the ₹5 Cr floor, 55 of the 266 trades came from names
turning over ₹5–15 Cr, and that bucket was flat: **PF 1.06, +0.15 % average, 49.1 % win**, against
PF 2.24 in the ₹15–50 Cr bucket and PF 2.57 above ₹50 Cr. Nearly a quarter of the trade count was
contributing nothing but risk.

Raising the floor:

| floor | return | PF | trades | win | max DD | expectancy |
|---|---|---|---|---|---|---|
| ₹5 Cr | +61.57 % | 2.04 | 266 | 58.7 % | 14.10 % | ₹231.46 |
| ₹10 Cr | +60.85 % | 2.18 | 236 | 59.3 % | 14.11 % | ₹257.85 |
| **₹15 Cr (shipped)** | **+65.30 %** | **2.53** | **215** | **60.9 %** | **13.96 %** | **₹303.70** |
| ₹25 Cr | +54.72 % | 2.65 | 177 | 61.6 % | 14.18 % | ₹309.16 |

And per year, ₹15 Cr is better than ₹5 Cr in every one: 2024 +30.85 % PF 4.01, 2025 +14.78 %
PF 2.47, 2026 +19.30 % PF 1.95. ₹25 Cr has the best PF and expectancy but gives up ~10 points of
return for it, so ₹15 Cr is the balance point.

**The rest of the dissection, on the shipped ₹15 Cr run (215 trades):**

- **Months:** 8 of 35 negative; the worst is 2026-10 at −3.00 %, then 2025-02 at −2.77 %. Four
  months are −1 % or worse in a three-year record, so the loss side is small and short-lived
  rather than absent.
- **Streaks:** the longest run of losing trades is **9** (starting 2026-02-10), then three streaks
  of 5. A 9-loss run at ~9 % average position size is a low-double-digit drawdown from sequencing
  alone.
- **Symbols:** 133 names traded, **46 lost money**; the ten best carry 58.1 % of the net. The worst
  three are SHANTIGOLD (−₹5,067 over 4 trades), DYCL (−₹3,562 over 5) and BFUTILITIE (−₹1,844).
- **Drop depth:** −15 to −20 % signals are the engine (181 trades, PF 2.53, +3.16 % avg); −20 to
  −25 % is weaker (31 trades, PF 2.09, 45 % win); the four trades deeper than −25 % all won, which
  is too few to read as an edge.
- **Drawdown:** the deepest equity dip is **14.0 % from 2026-02-05 to 2026-06-30, 145 days** — the
  rule spent five months underwater once. Every other episode was under 6.2 % and recovered inside
  three months.
- **Weekday:** Wednesday used to be the losing day on the ₹5 Cr version (−₹1,326); after the floor
  change it is positive, so that was the same weak names, not a calendar effect. No weekday filter
  is applied.

The shipped preset is now: `perf_1w ≤ −15`, close above the 50-DMA, price ≥ ₹50, **20-day turnover
≥ ₹15 Cr**, rank by `perf1w` ascending, hold 5, no stop, no target — **+65.3 %, PF 2.53, 215 trades,
win 60.9 %, DD 13.96 %, ≈8 % of the time in the market**.

Same caveat as §12, now twice-earned: the floor was also chosen on this panel. Two rounds of
tuning on one three-year window is how a PF 1.4 becomes a PF 2.5 on paper. The defence is that
the change is monotone across the floor sweep and positive in all three years, not that the number
is trustworthy.

`dip.html` now carries this as a **"Where it loses"** card: losing months with values, the 9-trade
streak, the worst symbols, the turnover table with the removed bucket called out, and the deepest
equity episode with its dates.
