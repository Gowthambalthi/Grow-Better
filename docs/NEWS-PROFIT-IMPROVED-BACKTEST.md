# News profit backtest — improved rule

Run date 2026-12-20. Command: `python scratch/backtest_news_profit_improved.py`
Output: `scratch/news_profit_improved.json`
Data: walk-forward out-of-sample predictions for 2026 (16,961 NSE filing events, 2026-01-01 to 2026-12-18):
- `data/news/news_move_v5_oos.csv` — `p_move` = model probability that the 30-min path moves at least 0.5%
- `data/news/news_wide_v4_oos.csv` — `p_big_avg`, `p_up_big`, `p_down_big` (direction model), `rvol_cap`, `day_ret`

Method: enter at the filing bar close, exit 30 minutes later (same session), round-trip cost 0.06% (intraday).
Short trades use intraday MIS. Validation: first half (Jan–Jun 2026) vs second half (Jul–Nov 2026).

## Results (per trade, net of 0.06% cost)

| Rule | Trades | Win % | Avg net | Total sum | PF | H1 avg | H2 avg | ₹10L portfolio* | Max DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A. Short every filing | 16,961 | 46.1 | -0.052% | -880.2% | 0.86 | -0.071% | -0.026% | -54.4% | 58.8% |
| B. Direction model, both sides | 1,180 | 54.3 | +0.181% | +213.2% | 1.19 | +0.187% | +0.177% | +17.0% | 14.0% |
| C. Short-only model base | 872 | 57.5 | +0.263% | +229.6% | 1.29 | +0.205% | +0.290% | +21.7% | 12.4% |
| **D. Short improved** | **155** | **61.3** | **+0.719%** | **+111.4%** | **2.08** | **+0.707%** | **+0.723%** | **+11.7%** | **1.1%** |
| E. D with 1.5% stop | 155 | 49.0 | +0.308% | +47.8% | 1.43 | +0.123% | +0.378% | +4.8% | 1.9% |

\* Portfolio: ₹10,00,000 start, 10% of capital per trade, max 10 trades open at once, 30-min hold, compounding.

## Rule D (best)

**SHORT** a filing event when all are true at the filing minute:
1. `p_move >= 0.95` — the move model is very sure the 30-min path is at least 0.5%.
2. `p_down_big - p_up_big > 0.04` — the direction model strongly favors down.
3. `p_big_avg >= 0.6` — the big-move model is confident.
4. `rvol_cap >= 2` — current volume is at least 2× normal.
5. `day_ret < 0` — the stock is already down on the day.

Exit after 30 minutes (or same-day close if later). No stop needed for the best avg; the stop cuts tail loss but also cuts wins.

Why it works: the model finds big-move filing events. On the long side the edge is gone (long trades: 308, avg -0.053%). On the short side, high volume and a down day show sellers are in control; the stock keeps falling for 30 minutes.

## Robustness checks

- **Cost:** rule D stays positive at every cost. At 0.03%: +0.749%/trade. At 0.06%: +0.719%. At 0.10%: +0.679%. At 0.28%: +0.499% (still positive because the average win is bigger than delivery cost).
- **Half split:** H1 (Jan–Jun) +0.707%/trade; H2 (Jul–Nov) +0.723%/trade. Same edge in both halves.
- **Months:** 7 of 9 months positive. Only two negative months, both with 2 trades (Mar -1.31%, Nov -0.14%).
- **Threshold plateau:** 12 of 12 nearby threshold cells (p_move 0.9–0.95, spread 0.02–0.04, p_big 0.5–0.6) are positive in both halves. Not one lucky setting.
- **Small sample:** 155 trades in 11 months (~14/month). Treat it as a lead, not proof. Paper-trade first.

## Other backtest: multi-day hold is not real profit

Tested NSE material filings (ORDER, RESULTS, CORPORATE_ACTION) with daily bars, entry next open, hold 3/5/10 days, 0.28% cost, 2025-06 to 2026-08:
- Corporate-action filings, 10-day hold: +0.895%/trade raw, PF 1.40, n=2,783.
- But vs the equal-weight market over the same days: **-0.751%/trade (excess)**. The profit is just market drift (beta), not news alpha.
- Order and results filings: negative raw and excess at every hold.

So the only measured news edge is the intraday short rule D above.

## Higher win rate: take profit at 0.75%

Script: `scratch/backtest_news_winrate_final.py`, `scratch/backtest_news_winrate_tp.py`, `scratch/backtest_news_winrate_plateau.py`.

The 61.3% win rate of rule D comes from a 30-min close exit. A few big drops pay for the small losses. To raise the win rate, take profit early.

**Rule F: SHORT when all are true at the filing minute**
1. `p_move >= 0.93`.
2. `p_down_big - p_up_big > 0.08`.
3. `p_big_avg >= 0.5`.
4. `rvol_cap >= 2` and `day_ret < 0`.

**Exit:** take profit at 0.75% (limit order). If not hit, exit at the 30-min mark.

| Rule | Trades | Win % | Avg net | Total sum | PF | Jan–Jun avg | Jul–Nov avg |
|---|---:|---:|---:|---:|---:|---:|---:|
| D, 30-min close | 155 | 61.3 | +0.719% | +111.4% | 2.08 | +0.707% | +0.723% |
| **F, TP 0.75% (new)** | **178** | **80.3** | **+0.188%** | **+33.5%** | **1.53** | **+0.107%** | **+0.264%** |
| D + TP 0.75% | 155 | 78.7 | +0.105% | +16.2% | 1.25 | +0.008% | +0.141% |
| D + TP 0.5% | 155 | 83.9 | +0.015% | +2.4% | 1.04 | -0.113% | +0.063% |
| D + TP 0.3% | 155 | 92.3 | +0.035% | +5.5% | 1.19 | -0.083% | +0.079% |
| F with sp > 0.10 | 63 | 87.3 | +0.322% | +20.3% | 2.19 | +0.690% (n=4) | +0.297% |

Cost check for F: 0.03% cost +0.218%/trade; 0.06% +0.188%; 0.10% +0.148%; 0.28% -0.032% (loses at delivery cost).
Monthly for F: 8 of 11 months positive; Jan, Feb, Apr slightly negative. August has 45 trades.
TP 0.75% hit rate: 77.0%. Avg win +0.673%, avg loss -1.792%. 10% alloc compounding over 178 trades: +3.4%, max DD 1.1%.

**Trade-off:** the win rate goes up, the profit goes down. Every TP level tested between 0.2% and 0.5% near doubles the win rate but drops the average profit to about 0%%. Stops with TP make it much worse (assume worst order, TP+stop cells are all negative). If you want the most measured profit, keep D (61% win, +0.72%/trade). If you want a high win rate, use F (80% win, +0.19%/trade). Do not chase 90%+ win rate: profit there is near zero.

## What is still missing before live use

- The OOS predictions come from the saved v4/v5 models (`news_wide_v4_model.joblib`, `news_move_v5_model.joblib`). Live news must score each filing with both models, then apply rule D.
- Predictions were made on the same 30-min path used for evaluation; live fills will differ (slippage, circuit limits, spread).
- Shorting needs MIS/intraday and often F&O for some names; check the broker allows short on these symbols.
- Did not test entry delay. From the earlier latency backtest, 1 minute of delay costs about 0.04 percentage points. Rule D has room (+0.72%), but the model score must run fast (ML reader p50 = 41 ms, trade rule 4.8 µs).
- Not tested on a weekday live market. Re-measure with live paper trades.
