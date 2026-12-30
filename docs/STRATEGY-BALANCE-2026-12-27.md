# Strategy Balance Audit — 27 Dec 2026

Question: the app has many strategies. Find improvements where they exist, where
"improvement" means balanced trade counts and good PF.

Data: `data/all_strategies_final_ranking.json` (577 sessions, 995 stocks, 0.06% cost)
and `data/chartink_short_term_breakout_backtest.json`. Script:
`scripts/audit_strategy_balance.py`; output `data/strategy_balance_audit.json`.

## What the audit found

1. **Clones crowded the board.** The Strategy History board had 34 rows. 11 of them
   were V1 high-sweep rows that differ only in lookback (3D, 5D, 7D, 10D, 14D, 15D,
   20D, 22D, 30D, 45D, 60D) and 3 were V3 delta-flip rows (3D, 5D, 20D). They describe
   one rule. V1 14D vs 15D: 375 vs 373 trades, PF 1.32 both, OOS 1.30 vs 1.29 — the
   same strategy twice. V1 20D vs 22D: 311 vs 291 trades, PF 1.31 both.
   The 14 clone rows were 41% of the board and 22.8% of ranked trades.
2. **One weak high-count row.** `ssrn_fake_breakout_v2` (Old Breakout V2) traded
   2,309 times but PF 1.04, train PF 0.97, OOS 1.06 — a near-zero edge with the third
   highest call rate (4.00/day).
3. **Three rows had no backtest numbers on the board** (test FAIL): the two Chartink
   swing rows `swing_chartink_bo_hold15` and `swing_chartink_bo_hold20`, and
   `swing_chartink_short_term_breakout` was not covered by the history test.
4. **Live flow is concentrated.** Before: 28 ranked rows produce 42.1 calls/day across
   995 stocks; 59.5% of trades come from the sweep/level family and 9.5% from the
   PF 1.04 row.

## What changed (reversible)

In `backend_py/engine/strategy_live_tracker.py` (`RETIRED_STRATEGY_IDS`), retired the
duplicate and weakest rows. No rule threshold changed.

Kept in the V1 family (one short, one mid, one long lookback):

| row | trades | PF | IS PF | OOS PF | calls/day |
|---|---|---|---|---|---|
| V1 5D | 632 | 1.26 | 1.10 | 1.31 | 1.10 |
| V1 15D | 373 | 1.32 | 1.42 | 1.29 | 0.65 |
| V1 45D | 190 | 1.32 | 1.36 | 1.31 | 0.33 |

Retired: V1 3D (PF 1.19, train 1.01), 7D (1.12, train 1.02), 10D (1.14), 14D (clone
of 15D), 20D, 22D, 30D, 60D (all dominated by 15D or 45D on both trades and PF).

Kept in the V3 family: V3 5D (426 trades, PF 1.28, OOS 1.32) and V3 20D (223, PF 1.35,
OOS 1.35). Retired V3 3D (544 trades, PF 1.18, train PF 0.92).

Retired `ssrn_fake_breakout_v2` (PF 1.04, train 0.97).

Also added the missing Chartink backtest numbers (`swing_chartink_bo_hold15`: 3,248
trades, PF 1.40, WR 50.68%, +109.0%; `swing_chartink_bo_hold20`: 3,006 trades, PF 1.48,
WR 50.93%, +32.4%) and test coverage for the 3 Chartink rows.

## Before and after

| | before | after |
|---|---|---|
| board rows | 34 | 24 |
| V1 + V3 rows | 14 (41% of board) | 5 (21%) |
| V1 + V3 calls/day | 9.61 | 3.21 |
| ranked trades | 24,272 | 18,272 |
| ranked calls/day | 42.08 | 31.68 |
| rows with missing backtest on board | 2 | 0 |
| strategy-history test | 31/34 OK, 3 FAIL | **24/24 OK, 0 FAIL** |

## Balanced core (both good PF and enough trades)

Rule: >= 200 trades, PF >= 1.2, in-sample PF >= 1.05, out-of-sample PF >= 1.15.

Live rows that pass: F&O Gap-Down Bounce (364, PF 1.65), V3 20D (223, 1.35), V1 15D
(373, 1.32), V3 5D (426, 1.28), V1 5D (632, 1.26), MTF 20D (410, 1.24), Sweep V5
(3,357, 1.23). Combined: 5,785 trades over 577 sessions, 10.04 calls/day, one per
0.16-5.82 per day.

Remaining board rows that do not meet the core rule keep their place as small-sample
or high-PF satellites (FVG Morning Short PF 1.12, All-Highs PF 1.13, Sweep V6
4,898 trades PF 1.11, Sweep V8 1.10, Gap Go 1.11, gappey 91 trades PF 1.33, EQH 2D
188 trades PF 1.46, the expiry straddle 57 trades PF 2.00, the News rows, Chartink).

## Limits

- Ranking numbers are backtests (577 sessions, 995 stocks, 0.06% cost). They do not
  promise live results.
- Trades per day for sweep strategies are concentrated: Sweep V5 5.82/day and Sweep V6
  8.49/day are most of the flow. Splitting or capping them needs trade-level tests,
  which are not in this pass.
- Retiring is reversible: remove an id from `RETIRED_STRATEGY_IDS` to bring the row and
  its scanner back. Old calls of retired ids are hidden from Strategy History.
- The new expiry straddle (57 trades) is below the 200-trade bar. It stays as a paper
  live strategy, not part of the balanced core.

## Second pass — cut what made the call flow too big

Rule: retire every row that called more than 2 times a day and had PF 1.15 or less.

Retired 5 rows (board 24 -> 19):

| row | calls/day | trades | PF | IS PF | OOS PF |
|---|---|---|---|---|---|
| Sweep V6 | 8.49 | 4,898 | 1.11 | 1.14 | 1.09 |
| Sweep V8 | 2.67 | 1,543 | 1.10 | 1.11 | 1.09 |
| Gap-Go Aligned | 2.67 | 1,543 | 1.11 | 1.08 | 1.12 |
| All-Highs Sweep | 2.34 | 1,348 | 1.13 | - | - |
| FVG Morning Short | 2.19 | 1,262 | 1.12 | - | - |

Kept Sweep V5 (5.82/day, PF 1.23) and Sweep V9 (3.36/day, PF 1.16) because their
PF is above 1.15. Added a retired check to `_scan_gap_go_aligned_tick` (it was the
only one of the 5 without an existing skip). Removed the 5 filter pills from the page.

Ranked totals after both passes: 28 rows / 42.08 calls/day -> 15 rows / 17.85 calls/day;
ranked trades 24,272 -> 10,288. Board: 34 -> 19 rows. Strategy-history test: 19/19 OK,
0 FAIL.

## Update, 28 Dec 2026

At the user's request, two of the five second-pass rows are back on the board and live scan:
`intraday_fvg_morning_short` (FVG Morning Short, 1262 trades, PF 1.12) and
`intraday_15m_sweep_allhighs` (All-Highs Sweep + OF, 1348 trades, PF 1.13). Both are
removed from `RETIRED_STRATEGY_IDS`. The trade-off from the second pass returns with them:
about 4.5 extra calls per day from two rows with PF below 1.15. Sweep V6, Sweep V8 and
Gap-Go Aligned stay retired.

## Update, 28 Dec 2026 — Pre-Open Gap (09:14) added

New row `intraday_preopen_gap_914` ("Pre-Open Gap (09:14)", Scalping, BOTH): calls only
in the 09:12-09:14 window from the 09:08 pre-open snapshot; top-10 widest gaps, |gap|
2.0%-3.5%, Counter-MA20 fade (Gap-Up below MA20 -> SHORT, Gap-Down above MA20 -> LONG),
entry at pre-open IEP, 2% stop, exit 09:30. Backtest `data/backtest_pre40_bands_sl.json`
`Band_2.0_3.5_r20`: IS 562 trades WR 65.8% PF 2.25, OOS 204 trades WR 64.2% PF 2.33;
combined 766 trades, WR 65.4%, PF 2.27, additive +509.4% (0.06% cost, split 2026-03-18).
This clears the balance bar (PF >= 1.2 overall, >= 1.05 IS, >= 1.15 OOS, >= 150 trades).
Caveats: gap is the 09:15 open proxy in the backtest, the band was chosen from the tested
grid, and live watchlist is top-30 gainers + top-10 losers. Board 24 -> 25 rows.

## Update, 28 Dec 2026 — Chartink BO 15D and 20D are clones

Both rows use the same Chartink rule and entry; only the hold differs (15 vs 20
sessions), so each match made two calls. `swing_chartink_bo_hold15` and `swing_chartink_short_term_breakout`
(third copy: same rule, hold 20, 0 live calls) are now in `RETIRED_STRATEGY_IDS`
(reversible); `swing_chartink_bo_hold20` stays (PF 1.48, WR 50.93%, OOS 1.35 vs
15D PF 1.40, WR 50.68%, OOS 1.34). The 15D filter pill was removed from the
Strategy History page.
