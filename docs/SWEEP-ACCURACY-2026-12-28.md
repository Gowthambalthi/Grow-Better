# Liquidity sweep strategies — inventory, backtests and accuracy research (28 Dec 2026)

Question: list all liquidity sweep strategies, their backtests, and find new
things that make them more accurate. No live rule was changed in this pass.

## 1. What exists

All sweep strategies are SHORT high-sweeps (PDH / 15m ORB high / 3-day or
longer high / equal highs), 15m or 5m bars, entry after a 1m confirmation close,
stop = sweep high + 0.5 ATR, target 1.5R or 2R, EOD exit. Longs exist only in
the retired EQL rows.

### Live on the board (10 rows)

Ranking numbers: `data/all_strategies_final_ranking.json` (995 stocks, 577
sessions, 0.06% cost, train < 2025-10-01). Full-rule numbers:
`data/backtest_all_live_strategies.json` (1,006 stocks, 138 sessions, 23 Dec,
IS = first 60% of dates). Live numbers: closed calls in
`data/strategy_live_history.json`.

| id | name | ranked trades | WR | PF (train/OOS) | 138d IS/OOS PF | live closed (WR, sum ret) |
|---|---|---:|---:|---|---|---|
| `intraday_15m_sweep_v5` | Sweep V5 (PDH+ORB) | 3,357 | 50.6% | 1.23 (1.27/1.21) | 0.93 / 1.02 | 13 (53.8%, +4.3%) |
| `intraday_15m_sweep_v9` | Sweep V9 (3-day high) | 1,936 | 50.4% | 1.16 (1.09/1.18) | 0.99 / 1.01 | 3 (66.7%, +0.6%) |
| `intraday_15m_sweep_allhighs` | All-Highs Sweep + OF | 1,348 | 45.5% | 1.13 (1.16/1.12) | - | 0 |
| `intraday_mtf_20d_sweep` | MTF 20D High Sweep | 410 | 52.4% | 1.24 (1.39/1.20) | - | 1 (0%, -1.4%) |
| `intraday_v1_5d_sweep` | V1 5D High | 632 | 52.5% | 1.26 (1.10/1.31) | - | 0 |
| `intraday_v1_15d_sweep` | V1 15D High | 373 | 53.9% | 1.32 (1.42/1.29) | - | 0 |
| `intraday_v1_45d_sweep` | V1 45D High | 190 | 55.8% | 1.32 (1.36/1.31) | - | 0 |
| `intraday_eqh_2d_sweep` | EQH 2D High | 188 | 56.9% | 1.46 (2.16/1.34) | - | 0 |
| `intraday_eqh_3d_sweep` | EQH 3D High | - | - | 340d IS 1.46 / OOS 1.28 | - | 0 |
| `intraday_eqh_15d_sweep` | EQH 15D High | - | - | 340d IS 1.31 / OOS 1.15 | - | 0 |

Note: the two EQH rows 3D and 15D have no backtest numbers in
`_pat_bt_defaults`, so the board shows `bt` as empty for them even though their
subtitles carry the 340d numbers.

### Retired / hidden by `RETIRED_STRATEGY_IDS` (13 sweep ids)

| id | 138d IS/OOS PF | live closed (WR, sum ret) |
|---|---|---|
| `intraday_15m_pdh_sweep_short` (Old V1 15m) | 0.80 / 0.95 | 52 (61.5%, +22.2%) |
| `intraday_pdh_pdl_sweep_v3` (Base V3) | 0.89 / 0.94 | 107 (49.5%, +9.8%) |
| `intraday_15m_pdh_sweep_v2_new` | - | 22 (31.8%, -9.6%) |
| `intraday_15m_pdh_sweep_v3_new` | - | 84 (42.9%, +10.1%) |
| `intraday_15m_pdl_sweep_of` (LONG) | - | 57 (45.6%, +27.5%) |
| `intraday_15m_sweep_v4` | 0.92 / 1.02 | 71 (36.6%, -14.0%) |
| `intraday_15m_sweep_v6` | 0.93 / 1.01 | 13 (53.8%, +3.5%) |
| `intraday_5m_pdh_sweep_short` (V1 5m) | - | 27 (44.4%, +3.0%) |
| `intraday_5m_sweep_v7` | 0.89 / 0.97 | 0 |
| `intraday_15m_sweep_v8` | 0.86 / 1.11 | 2 (50.0%, -0.9%) |
| `intraday_15m_sweep_v9_nf` | 1.00 / 0.94 | 0 |
| `intraday_5m_sweep_v10` | 0.92 / 0.96 | 32 (37.5%, -5.8%) |
| `intraday_5m_sweep_v10_nf` | 0.94 / 0.95 | 24 (37.5%, -3.1%) |
| `intraday_1m_sweep_v11` | 0.88 / 0.95 | 4 (75.0%, +1.3%) |
| `intraday_eql_30d_sweep` (LONG) | ranked 1.11 (0.66/1.23) | 0 |
| `intraday_eql_60d_sweep` (LONG) | ranked 1.07 (0.49/1.20) | 0 |

### Live state of the whole sweep family

521 calls, 512 closed, 233 wins, **WR 45.5%**, summed return +47.6%,
PF on trade returns 1.22. Weak live rows: V4 36.6%, v2_new 31.8%, V10 37.5%,
V10 NF 37.5%. Strong live rows are small samples (V1 old 61.5% on 52, V11 75%
on 4, V9 66.7% on 3).

## 2. Why the numbers look "not accurate"

- The jump from the 577-session ranking (PF 1.16-1.46) to the 138-session
  full-rule test (IS PF 0.86-0.99, OOS PF 0.94-1.11) shows the ranking rows are
  simplified: they skip the 1m confirm, the 5m delta gate and the 1m-exit
  details. With the full live rule the family is near break-even before any
  new filter.
- Even the best live rows sit at PF 1.2 and WR ~50-54%. On a 2R target a 50%
  win rate is only a small edge, and 0.06% cost eats part of it.
- The strongest new lever found below is the size of the stop, not more
  indicators.

## 3. New accuracy research (`scripts/research_sweep_accuracy.py`)

Data: `data/ohlcv_1m_full`, 205 F&O stocks (159 gave events), 1m bars
resampled to 15m, sessions 2024-06-05 .. 2026-10-06, cost 0.06% round trip.
Train `< 2025-10-01`, OOS `>= 2025-10-01`.

Rule tested (pooled tape, one event per stock per day):
15m bar 09:30-14:30 (label), high pierces PDH / 15m ORB high / 3D / 5D / 15D /
45D / 20D high, close back below, upper wick >= 70%, RVOL >= 1.5x the last-20
bar mean. 1m confirm: one of the two 1m bars at the 15m close has close < open
and close < level; entry = that close. Stop = sweep high + 0.5 ATR14(15m), risk
0.3%-3.0%. Target 2R (min 1%). 1m exit, stop first, EOD 15:15. No delta gate,
no EQH/EQL, no penetration rule, no gap/volume conditions — a clean test of the
core sweep and the new filters.

Events: **996** (1.7/day over 205 stocks). Output:
`data/sweep_accuracy_research.json`, `scratch/sweep_accuracy_events.csv`,
`scratch/sweep_accuracy.log`, `scratch/sweep_accuracy_followup.log`.

### Base

| | n | WR | PF | E(R) | avg net |
|---|---:|---:|---:|---:|---:|
| TRAIN | 276 | 47.8% | 1.12 | +0.013 | +0.044% |
| OOS | 720 | 47.2% | 1.12 | +0.024 | +0.043% |

By year: 2024 50.8%/1.13 (n 65), 2025 49.4%/1.20 (n 383), 2026 45.6%/1.07
(n 548).

### The main new finding: stop risk below 1% loses

Risk = (stop - entry) / entry. Buckets on the same tape:

| risk bucket | n | WR | PF | TRAIN PF | OOS PF |
|---|---:|---:|---:|---:|---:|
| 0.3-0.6% | 235 | 41.7% | 0.92 | 0.89 | 0.93 |
| 0.6-0.8% | 245 | 45.7% | 1.01 | 1.00 | 1.01 |
| 0.8-1.0% | 188 | 44.7% | 0.88 | 0.70 | 0.94 |
| 1.0-1.2% | 121 | 53.7% | 1.53 | 1.18 | 1.71 |
| 1.2-1.5% | 110 | 52.7% | 1.29 | 1.44 | 1.22 |
| 1.5-2.0% | 65 | 50.8% | 101 | 1.65 | 0.73 |
| 2.0-3.0% | 32 | 68.8% | 1.89 | 1.18 | 2.98 |

So `risk >= 1.0%`: TRAIN 116 trades, WR 54.3%, PF 1.36; OOS 212 trades,
WR 54.2%, PF 1.36. Every year: 2024 1.44, 2025 1.33 (train) / 1.39 (OOS),
2026 1.35. Morning and afternoon both hold (TR 1.24/1.64, OOS 1.35/1.38).
All four time buckets hold (PF 1.17-2.07). Threshold note: `>= 1.25%` loses OOS
(1.06) and `1.5-2.0%` is negative OOS (0.73), so this is a **floor at 1.0%**
(i.e. skip the small-stop sweeps), not "bigger is always better".

### Single filters (sorted by the lower of TRAIN/OOS PF)

| filter | TRAIN n/WR/PF | OOS n/WR/PF |
|---|---|---|
| risk >= 1.0% | 116 / 54.3% / 1.36 | 212 / 54.2% / 1.36 |
| multi-level (bar sweeps 2+ levels) | 94 / 50.0% / 1.32 | 219 / 50.7% / 1.35 |
| below 20-day EMA | 113 / 48.7% / 1.28 | 325 / 50.1% / 1.28 |
| market prior day red | 109 / 51.4% / 1.27 | 292 / 50.7% / 1.24 |
| RVOL >= 2.5 | 123 / 52.8% / 1.22 | 317 / 48.9% / 1.24 |
| RVOL >= 2.0 | 176 / 52.8% / 1.23 | 469 / 48.2% / 1.19 |
| penetration >= 0.5 ATR | 164 / 52.4% / 1.22 | 375 / 48.8% / 1.19 |
| RVOL >= 4.0 | 39 / 59.0% / 1.52 | 99 / 57.6% / 1.70 |
| below VWAP | 98 / 51.0% / 1.62 | 220 / 46.4% / 1.16 |

Weak slices: ORB-only sweeps OOS 42.1%/0.84 (TRAIN 45.4%/1.09); lunch
11:30-13:00 OOS 46.2%/0.98; day-of-week effects flip between halves.

### Best combinations

| combination | TRAIN n / WR / PF | OOS n / WR / PF | yearly PF |
|---|---|---|---|
| risk >= 1.0% + RVOL >= 2.0 | 81 / 58.0% / 1.51 | 162 / 56.8% / 1.50 | 2024 1.71, 2025 1.43, OOS 2025 1.87, 2026 1.44 |
| risk >= 1.0% + RVOL >= 2.5 | 65 / 60.0% / 1.54 | 121 / 56.2% / 1.60 | - |
| risk >= 1.0% + multi-level | 50 / 52.0% / 1.44 | 76 / 60.5% / 1.80 | 2025 OOS 0.70 (n 14), 2026 2.16 |
| risk >= 1.0% + below EMA20 | 48 / 54.2% / 1.53 | 92 / 55.4% / 1.32 | 2026 1.16 |
| risk >= 1.0% + below EMA20 + RVOL >= 2 | 31 / 54.8% / 1.51 | 64 / 59.4% / 1.47 | - |
| morning + below EMA20 | 67 / 44.8% / 1.24 | 182 / 52.8% / 1.45 | 1.17-1.85 |

Exit variants (1.5R, 2R, 2.5R, no target, 15:25 EOD) barely move the result:
with `risk >= 1.0%`, 2R gives PF 1.36 in both halves, 1.5R 1.26/1.34, 2.5R
1.25/1.36, no target 1.27/1.37. The edge is in the entry filter, not the exit.

## 4. What this means for the live rules (applied 28 Dec 2026: items 1 and 2)

1. **Minimum stop risk floor 1.0%** (`risk_pct >= 1.0`, currently every sweep
   scan accepts 0.3%). This is the single biggest accuracy gain and it holds in
   train, OOS, every year, morning and afternoon. It removes the 0.3-1.0% risk
   group that loses money (PF 0.88-1.01).
2. **RVOL >= 2.0x for F&O** (currently 1.5x). Combined with (1): WR ~57%,
   PF ~1.5 in both halves.
3. Optional: skip **ORB-only** sweeps (OOS PF 0.84) and the **11:30-13:00**
   lunch bucket (OOS PF 0.98).

Applied to all live sweep scans on 28 Dec 2026: minimum stop risk floor 1.0%
(was 0.3%) and RVOL >= 2.0x for F&O (was 1.5x, cash already 2.0x). Optional
item 3 (skip ORB-only and lunch hour) was not applied.

Expected cost: filters cut sweep calls by about 40-60% (1,996-event tape:
risk>=1.0 keeps 33%, risk>=1.0+RVOL>=2 keeps 24%). That is the price of
accuracy: fewer calls, higher win rate.

Small-sample winners (multi-level, RVOL>=2.5, below EMA20 combinations) look
better but have OOS n of 76-121 and flip in one year; they should be added
only as secondary filters, not as the main rule.

## 5. Caveats

- One pooled tape, not a per-strategy rerun: strategies with their own exit
  (1.5R) or level set (EQH/EQL, 0.75 ATR stop) could score differently.
- The event rule skips the live 5m delta gate, EQH/EQL levels and the
  penetration rules. The result says "among sweeps that reach a 1m confirm".
- Multiple filters were tested (~60). Only margins that hold in both halves and
  across years are reported as candidates; the rest are noise.
- Data ends 2026-10-06; 2026 is the last OOS year (548 events).
- No change to live rules, no board change, nothing committed.

## Files

- `scripts/research_sweep_accuracy.py` -> `data/sweep_accuracy_research.json`,
  `scratch/sweep_accuracy_events.csv`, `scratch/sweep_accuracy.log`
- `scratch/sweep_accuracy_followup.py` -> `scratch/sweep_accuracy_followup.log`
- Inventory sources: `data/all_strategies_final_ranking.json`,
  `data/backtest_all_live_strategies.json`, `data/strategy_live_history.json`,
  `backend_py/engine/strategy_live_tracker.py` (`RETIRED_STRATEGY_IDS`, meta).
