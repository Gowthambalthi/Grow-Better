# Every strategy, backtested

Date: 2026-11-27. Two families, 21 strategies, all measured on real bhavcopy data.
Nothing here is hand-typed; every number comes from a run you can repeat with the
commands at the end.

## Method

**Scanner family (16)** - `scanner_preset_backtests.PRESETS` replayed by
`scanner_backtest` on `data/scanner_backtest_panel.parquet` (1,005 symbols,
659,562 rows). Next-session-open entries, 10,000 per position, 20 positions,
0.28 % round-trip friction, hold 15 sessions / stop 8 % / target 15 %.

- in-sample: 2024-01-01 → 2025-05-30
- holdout: 2025-06-01 → 2026-11-23

**Swing family (5)** - `scripts/backtest_engines_individually.py` over
`data/ohlcv_3y` (904 validated names, 3 years), its own designed exits: structural
stop at the 3-bar swing low (capped 5 %), +8 % first target with the stop moved to
breakeven, runner trailed on the 20 EMA.

The two families use different exits, so compare each row with the others in its
own table, not across tables.

## 1. Scanner strategies - in-sample vs holdout

Sorted by holdout return:

| strategy | IS trades | IS PF | IS ret % | OOS trades | OOS PF | OOS ret % | win % | max DD % |
|---|---|---|---|---|---|---|---|---|
| minervini_stage2 | 515 | 1.19 | +26.9 | 605 | **1.22** | **+36.3** | 43.6 | 18.6 |
| fresh_52w_high | 380 | 0.87 | −13.8 | 515 | **1.20** | **+24.6** | 44.7 | 13.1 |
| delivery_breakout | 405 | 1.13 | +14.0 | 432 | **1.21** | **+21.7** | 45.6 | 10.3 |
| gap_and_go | 339 | 1.11 | +11.0 | 477 | **1.12** | **+18.1** | 41.7 | 17.0 |
| delivery_pullback | 442 | 1.17 | +16.3 | 462 | **1.16** | **+17.3** | 46.8 | 20.0 |
| engine_2_trend_follow | 58 | 0.39 | −11.4 | 293 | 1.15 | +10.1 | 45.1 | 14.5 |
| rocket_breakout | 71 | 1.01 | +0.1 | 289 | 1.09 | +6.8 | 44.3 | 23.5 |
| sniper_vcp | 54 | 0.51 | −7.5 | 274 | 1.09 | +4.9 | 47.5 | 13.5 |
| delivery_exhaustion | 426 | 1.18 | +17.1 | 438 | 1.01 | +0.7 | 43.4 | 21.8 |
| delivery_accumulation | 453 | 1.15 | +14.0 | 411 | 0.99 | −0.5 | 44.0 | 23.2 |
| rocket_reversal | 77 | 0.53 | −14.2 | 279 | 0.97 | −2.2 | 41.9 | 20.9 |
| engine_1_breakout | 416 | 1.08 | +9.4 | 490 | 0.95 | −7.3 | 39.8 | 23.5 |
| momentum_leaders | 522 | 1.10 | +15.6 | 519 | 0.89 | −16.8 | 40.1 | 27.0 |
| volume_breakout | 523 | 0.98 | −3.4 | 517 | 0.83 | −29.6 | 37.3 | 34.8 |
| sniper_stage2 | 72 | 0.67 | −8.7 | 265 | 0.67 | −31.3 | 33.2 | 33.9 |
| gap_fade | 298 | 0.95 | −5.3 | 285 | 0.58 | −46.1 | 30.9 | 51.1 |

**Positive in both windows** (PF > 1 in IS *and* holdout): six of sixteen -
`minervini_stage2` (1.19 / 1.22), `delivery_breakout` (1.13 / 1.21),
`gap_and_go` (1.11 / 1.12), `delivery_pullback` (1.17 / 1.16), plus two marginal
ones: `delivery_exhaustion` (1.18 / 1.01) and `rocket_breakout` (1.01 / 1.09, on
only 71 in-sample trades).

The four in bold are the ones that were not carried by one good stretch; the last
two sit barely above break-even on the weaker side.
`fresh_52w_high` (0.87 → 1.20) and `engine_2_trend_follow` (0.39 → 1.15) turned
around in the holdout, but each had a losing in-sample half, and engine_2's IS
sample is only 58 trades, so neither is demonstrated.

`gap_fade` is the worst: 30.9 % wins, PF 0.58, −46 % with a 51 % drawdown. It stays
in the scanner because the live app has it, not because it works.

## 2. The five swing engines were deleted (2026-11-27)

Engine 1 Breakout through Engine 5 Accumulation were removed from the app at the
user's request. `backend_py/engine/swing_engines.py`, the `/api/swing/scan` route,
the `core_swing` block of the backtest aggregator and their result files
(`data/backtest_results/engine_1..5*.json`, `combined_portfolio.json`,
`summary_report.json`, `swing_engines_head_to_head.json`, the engine score
breakdowns) are gone; the files are parked in `_trash/removed_engines/` and
nothing in `backend_py/` imports them any more.

## 3. What this says

1. **The four scanner strategies above are the only ones with an edge in both
   halves.** Best case is roughly +30 % over 18 months on 20-position sizing at
   PF ~1.2 - real, modest, and not a reason to size up.
2. **Every strategy's numbers now come from a run.** `data/scanner_backtest_presets.json`
   and `data/backtest_all_strategies.json` are both generated; the two scripts that
   used to write hand-typed win rates into these files are disabled.

## 4. Which single strategy is the best one (2026-11-28)

`scratch/best_strategy.py` ran **every preset in the bank x four exit sets** on the
same panel, sizing and friction as above, one full window (2024-01-01 →
2026-11-23), 64 runs; then the six leaders again year by year, 18 more. Ranked by
return per unit of drawdown (a strategy you can actually hold through), only runs
with at least 80 trades considered.

Top of the bank (full window, 20 positions, 0.28 % friction):

| rank | strategy | exits (hold/stop/target) | trades | PF | ret % | max DD % | ret/DD | win % |
|---|---|---|---|---|---|---|---|---|
| 1 | **delivery_breakout** | 20/10/20 | 686 | **1.35** | **+63.1** | 17.2 | **3.67** | 47.1 |
| 2 | gap_and_go | 20/10/20 | 718 | 1.27 | +67.5 | 18.6 | 3.62 | 46.0 |
| 3 | minervini_stage2 | 20/10/20 | 630 | 1.22 | +64.4 | 18.0 | 3.57 | 44.0 |
| 4 | delivery_breakout | 25/8/25 | 630 | 1.31 | +53.3 | 15.6 | 3.43 | 44.0 |
| 5 | minervini_stage2 | 15/8/15 | 632 | 1.18 | +60.7 | 19.6 | 3.09 | 44.6 |
| 6 | delivery_pullback | 20/10/20 | 686 | 1.27 | +53.7 | 17.8 | 3.03 | 49.6 |
| 7 | delivery_exhaustion | 20/10/20 | 657 | 1.36 | +60.2 | 21.0 | 2.86 | 48.2 |

Year by year for the six leaders - the deciding table, because a strategy carried by
one regime is not the best strategy, it is a lucky one:

| strategy | exits | 2024 PF / ret % | 2025 PF / ret % | 2026 PF / ret % | years PF>1 |
|---|---|---|---|---|---|
| **delivery_breakout** | **25/8/25** | 1.24 / +14.5 | 1.39 / +17.4 | **1.41 / +19.0** | **3/3** |
| delivery_breakout | 20/10/20 | 1.31 / +18.4 | 1.10 / +4.7 | 1.14 / +7.3 | 3/3 |
| gap_and_go | 20/10/20 | 1.55 / +31.9 | 1.26 / +15.3 | 1.03 / +2.7 | 3/3 |
| delivery_pullback | 20/10/20 | 1.59 / +32.0 | 1.03 / +1.2 | 1.44 / +25.2 | 3/3 |
| minervini_stage2 | 15/8/15 | 1.23 / +20.0 | 1.15 / +14.0 | 1.12 / +11.9 | 3/3 |
| minervini_stage2 | 20/10/20 | 1.59 / +38.5 | 1.15 / +11.4 | 0.99 / −0.8 | 2/3 |

**Answer: `delivery_breakout`.** Same rule whether it is run at 20/10/20 or 25/8/25,
and it is the only rule that is both near the top of the full-window table and
improving year over year. Use **25/8/25** going forward (PF 1.24 → 1.39 → 1.41, no
losing year, 9.1 % max drawdown in 2026); 20/10/20 is the choice if the goal is the
largest total return rather than the smoothest curve (+63 % vs +53 %, at 3.2 more
points of drawdown).

What the table also settles:

- **The exit matters more than the rule.** `delivery_breakout` at 15/8/15 makes
  +36 %; the same signals at 20/10/20 make +63 %; at 10/5/20 (stop too tight for a
  20-day hold) +11 %. Every 10/5/20 row in the sweep is at or below break-even.
- **`gap_and_go` is decaying**, not broken: PF 1.55 → 1.26 → 1.03. Still positive,
  no longer a leader.
- **The breakout family, measured per year** (`scratch/breakout_study.py`):
  `volume_breakout` PF 1.01 → 0.90 → **0.78** and −26.3 % in 2026 - the one rule to
  stop trading; `engine_1_breakout` 1.16 → 0.97 → 0.88; `fresh_52w_high` 0.90 →
  1.25 → 0.89 (regime-dependent); `rocket_breakout` 0.83 → **1.23** and +13.1 % in
  2026 but only 3 trades in 2024, so unproven. `delivery_breakout` is the only
  breakout rule positive in all three years at the 15/8/15 baseline.
- **The breadth/RS gates do not change the top rules.** `delivery_breakout` and
  `volume_breakout` gave byte-identical results with `USE_GATES` on and off (their
  rules never reach the gate branch); on `rocket_breakout` the gates cut 949 trades
  to 362 with the same PF (1.10 vs 1.11), i.e. smaller size, not a better edge.
- **Robustness check:** no strategy in the bank survives 10/5/20 exits, and none of
the four leaders depends on a single year.

## 5. Reproduce

```bash
# 16 scanner strategies, both windows (~2 min)
python scripts/backtest_all_strategies.py

# gates / exit A-B (see docs/SCANNER-STRATEGIES.md)
python scripts/ab_scanner_gates.py

# 16 presets x 4 exit sets, then the top six year by year (~10-25 min)
python -u scratch/best_strategy.py    # -> scratch/best_strategy.json, .log

# breakout family per year + gates + exit variants
python -u scratch/breakout_study.py   # -> scratch/breakout_study.json
```
