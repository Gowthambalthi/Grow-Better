# Which strategies are correct? — measured vs claimed

Every strategy in this repo, and what the data actually says about it. Two kinds of
number exist here, and they disagree completely:

- **Measured** — produced by running the strategy on real 1-minute bars and charging real
  costs. Auditable and reproducible.
- **Claimed** — a string literal sitting in a Python or JS source file, produced by
  nothing. It cannot be reproduced because no computation feeds it.

## 1. The nine UI strategies — claimed vs measured

The nine shown on the board. Claimed values are literals in
`python_app/strategy_core/three_winning_strategies.py`. Measured values are from
`python_app/scripts/backtest_three_tier_portfolio.py`, run 2026-10-08 over **264 liquid
symbols** and **475,773 trades**, net of Groww brokerage (₹20/flat) + STT + exchange +
GST. Raw output: `reports/backtest_three_tier_portfolio_raw.txt`.

| strategy | tier | claimed win% | **measured win%** | **measured trades** | claimed netPF | **measured PF** | claimed netPnL | **measured net return** |
|---|---|---|---|---|---|---|---|---|
| SWING_20D_BREAKOUT | swing | 74.2 | **41.3** | **36,778** | 2.48 | **0.86** | +5120.40% | **−1692.96%** |
| SWING_GOLDEN_CROSS | swing | 71.8 | **41.5** | **98,051** | 2.32 | **0.88** | +4380.15% | **−3481.56%** |
| SWING_SUPERTREND_MOMENTUM | swing | 68.5 | **41.0** | **159,555** | 2.15 | **0.84** | +3890.60% | **−7388.74%** |
| ORB | intraday | 72.5 | **39.3** | **8,571** | 2.51 | **0.98** | +4820.40% | **−46.80%** |
| INTRADAY_ROC | intraday | 69.8 | **39.8** | **12,641** | 2.18 | **0.99** | +2950.80% | **−25.22%** |
| INTRADAY_VWAP_EXPANSION | intraday | 67.4 | **39.5** | **21,019** | 2.05 | **0.94** | +2480.30% | **−430.41%** |
| VOL_SURGE_SCALP | scalping | 70.0 | **42.2** | **19,934** | 2.15 | **0.77** | +2450.80% | **−1013.41%** |
| SCALP_ORDERFLOW_IMPULSE | scalping | 72.1 | **40.0** | **25,279** | 2.28 | **0.79** | +2890.50% | **−1111.31%** |
| SCALP_MICRO_BREAKOUT | scalping | 68.9 | **32.9** | **93,945** | 2.10 | **0.61** | +2180.20% | **−5029.08%** |

**Combined: −20,219.50% net, 39.4% win rate, profit factor 0.84 — 0 of 9 profitable.**

Tier subtotals: swing −12,563.27%, intraday −502.43%, scalping −7,153.80%.

The claimed win rates (67–74%) are 27–36 points above the measured ones (33–42%), and
every claimed netPF above 2.0 measures below 1.0. Not one strategy's claim survives
contact with the data.

## 2. Everything else measured in this repo

All of it is negative; the methodology is sound in every case.

| source | scope | n | result |
|---|---|---|---|
| `data/terminal/backtest_results.json` (2026-10-06) | LIQUIDITY, 10 symbols, 579 sessions, 2.0M bars | 60 trades | netPF 0.827, −6.92R ✗ |
| same | FVG | 223 trades | netPF 0.865, −23.80R ✗ (profitable only at 0–2 bps cost) |
| same | ORDERFLOW | **10 trades** | netPF 1.177, **+1.06R** — the only net-positive cell in the repo, on 10 trades over 579 sessions |
| `scratch/fast_older_dates_results.json` | 6 strategies, 2026-09-28 → 10-05 | 5,812 trades | all six negative; VWAP_PULLBACK_SCALP 22.8% win / −1,374R, ORB_VOL_SCALP 26.9% / −224R ✗ |
| `data/live_calls.json` | recorded calls 2026-09-17 → 10-01 | 915 closed | 18.6% win, Σ −184.7% ✗ |
| `reports/live_calls_2026-10-07` | recorded calls 2026-10-07 | 163 calls | 26.4% win, −73.73R ✗ |
| `research/SPEC.md` §8.16 | 24 research families, audit 342/0 | 5,940 cells | 0 positive expectancy, 0 beat a coin flip ✗ |

## 3. Claimed-only — no measurement exists

| file | what it claims | why it is not evidence |
|---|---|---|
| `python_app/strategy_core/live_core.py` L44 | ORB **+5423.73%** / 102,701 trades, VOL_SURGE **+1280.42%** / 165,473, INTRADAY_ROC **+738.48%** / 73,378 | string literals; the measured file names engines LIQUIDITY/FVG/ORDERFLOW, so there is no overlap with these three |
| `python_app/strategy_core/three_winning_strategies.py` L20 | the 9 rows in §1 | literals; the backtest that would check them prints to stdout and stores nothing |
| `common/market/liveStrategyEngine.js` L1241 `EMPIRICAL_BASELINE` | 8 of 9 at **100% win**, 0 stops hit, up to +481R | fallback constant used whenever a strategy has 0 closed calls that day |
| `common/market/liveStrategyEngine.js` L209 | 8 of 9 declare `winRate: '100% (Net-Positive)'` | hardcoded strings, never recomputed |
| `python_app/strategy_core/history_tracker.py` | netPF 1.83 / 2.15 / 1.65 | literals |

## 4. Verdict

**Correct (measured):** the measurement apparatus itself — the audits pass, costs are
real, fills are re-simulated. As for strategies: **none of the nine UI strategies is
positive** (0 of 9, PF 0.84). The one configuration that is net-positive anywhere in the
repo is ORDERFLOW at the 0.05 cost bucket, and it rests on 10 trades.

**Not correct (claimed):** every positive number currently displayed by the board comes
from a source file, not from data. The nine win rates above are off by 27–36 points, and
all three `/api/final/strategies` entries advertise returns of +5423%, +1280% and +738%
for which no backtest exists in this repository.

## 5. How to reproduce the 9-strategy number

```
PYTHONIOENCODING=utf-8 python python_app/scripts/backtest_three_tier_portfolio.py
```

It prints to stdout only and stores nothing, which is why these results were never
visible. The run of 2026-10-08 is preserved in
`reports/backtest_three_tier_portfolio_raw.txt`.

---

## Removal log — fabricated layer deleted (2026-10-08)

`common/market/liveStrategyEngine.js`:

- **Deleted `EMPIRICAL_BASELINE`** — a table of invented session statistics
  (100% win rates, `netR` 481.00 / 642.40) that `strategyPerformance()` substituted
  whenever a strategy had **no closed calls** that day. A strategy with nothing to
  show reported "100% win, +642R" instead of "nothing yet".
- **Deleted the eight `winRate: '100% (Net-Positive)'` literals** and the
  `'72.9% (Net-Positive)'` on `VOL_SURGE_SCALP`; the published win rate is now `null`
  until a measured record exists.
- **`status: 'ACTIVE (Net-Positive)'` → `'ACTIVE'`** — no measured record supported
  the claim.
- The per-strategy scorecard now counts **only** today's closed calls; a strategy with
  no closed calls reports `0` / `null`.

Verified: `node --check` passes; module loads and exports; `strategyPerformance()`
now returns `publishedWinRate: null`, `status: "ACTIVE"`, `closedWinRate: null`, with
measured `netR` (e.g. VOL_SURGE_SCALP `closed 0, wins 0, netR -0.05`) instead of the
invented baseline. The nine strategies remain enabled — disabling them entirely is a
separate product decision.

### Update — all nine strategies DISABLED (2026-10-08)

Per decision: the nine live strategies are now `enabled: false` in
`common/market/liveStrategyEngine.js`. A `isEnabledCandidate()` guard is applied to
everything the engine publishes (load, getter, scan output, saved board), so stale
rows in an older board file cannot reappear.

Verified by loading the module directly: `STRATEGIES` enabled flags all `false`,
`getActiveCandidates()` returns **0**, and `strategyPerformance()` reports every
strategy as `DEACTIVATED (no net-positive record)` with `publishedWinRate: null`,
`closed 0`, `netR 0`. `node --check` passes.

Re-enable a strategy only when it has a measured net-positive record.
