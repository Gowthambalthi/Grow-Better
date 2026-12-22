# INTRADAY STRATEGY SWEEP — LEARNING-ONLY, GATE-COMPLIANT

Generator: `node backtest/intradayStrategies.js`  
Machine output: `data/terminal/intraday_strategy_report.json`  
Authorized sessions: `research\framework\manifests\learning_1m.json` (fingerprint `a9c0889157cd434b`)

> Supersedes `INTRADAY_STRATEGY_REPORT.md`, which is **contaminated by FINAL access**
> and retained only as descriptive exploration.

## What was actually read

| item | value |
|---|---|
| stage | **learning** |
| authorized sessions | **172** (2025-09-16 -> 2026-05-29) |
| manifest fingerprint | `a9c0889157cd434ba8c6f0a7d8370fcea963a42b02dc1b65ea230252a0ff6b0b` |
| within-block split | build 120 / holdout 52 (both LEARNING) |
| symbols scanned | 1028 |
| cost (round trip) | **0.07%** primary; sensitivity 0.03%, 0.07%, 0.1% |
| VALIDATION / FINAL read | **False** |

## Execution model (this is what changed)

- **Positions:** one per symbol at a time (non-overlapping)
- **Cooldown:** 15 one-minute bars after an exit
- **Portfolio:** capital 100 units, max 20 concurrent, notional/position 5
- **Same-bar rule:** stop-first assumed inside each strategy where stop and target can share a bar

## Results (net of 0.07% round trip)

`exp` is **aggregate trade expectancy** (mean per trade), not account P&L. `dayMedPnl%` is the median session-level net P&L (sum of net trade %, 1 unit per trade) and the CI is its session bootstrap — the honest summary when trades share a market day. `acct%`/`acctAll%` are the capital-limited portfolio.

`acct%` uses the displayed capacity; `acctAll%` is the same fixed notional with no position cap (a diagnostic, not a deployable number). A `*` marks capacity-bound runs.

| strategy | trades | win% | exp % | PF | holdPF | dayMedPnl % | sessionCI95 | symSessMean % | dayShr | symShr | acct % | acctAll % | skip% | maxDD % | blocked(open/cool) | pass |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| Bollinger + RSI reversal | 515561 | 54.9 | -0.0373 | 0.824 | 0.889 | -102.3117 | [-136.915, -91.832] | -0.1431 | 0.008 | 0.001 | 1233.074 | -962.573 | 72.9 | -95.234 | 934693/155855 | fail* |
| 50 EMA overextension reversal | 40255 | 56.4 | -0.0379 | 0.853 | 0.884 | -8.6553 | [-12.645, -4.406] | -0.0433 | 0.012 | 0.004 | 13.763 | -76.306 | 14.3 | -96.053 | 9738/369 | fail* |
| Gap fade to VWAP | 28002 | 63.3 | -0.0389 | 0.803 | 0.730 | -0.6358 | [-12.011, -2.162] | -0.1019 | 0.012 | 0.006 | 0.407 | -54.492 | 29.2 | -98.521 | 378073/122481 | fail* |
| Opening-range breakout | 128759 | 44.8 | -0.0481 | 0.894 | 0.904 | -53.5801 | [-61.749, -18.287] | -0.0509 | 0.009 | 0.001 | -32.764 | -309.940 | 95.5 | -95.328 | 278218/31160 | fail* |
| VWAP mean reversion | 366159 | 58.6 | -0.0546 | 0.833 | 0.855 | -91.3687 | [-141.427, -88.610] | -0.1493 | 0.005 | 0.001 | 854.613 | -1000.437 | 81.9 | -96.050 | 2330434/366946 | fail* |
| Prior-day high/low breakout | 257248 | 22.8 | -0.0612 | 0.772 | 0.831 | -110.5186 | [-112.853, -59.362] | -0.1628 | 0.013 | 0.001 | -95.002 | -786.594 | 95.2 | -95.002 | 1855907/378584 | fail* |
| Gap-and-go | 16220 | 36.2 | -0.0650 | 0.850 | 0.946 | -5.1669 | [-9.692, -3.404] | -0.0934 | 0.019 | 0.003 | -27.794 | -52.690 | 55.4 | -94.282 | 94888/16607 | fail* |
| RSI pullback continuation | 947999 | 35.2 | -0.0764 | 0.563 | 0.611 | -437.5778 | [-434.353, -408.146] | -0.5238 | 0 | 0 | -95.005 | -3619.710 | 98.2 | -95.005 | 808534/845938 | fail* |
| Bollinger squeeze breakout | 171306 | 29 | -0.0768 | 0.587 | 0.626 | -79.3925 | [-79.384, -73.477] | -0.1281 | 0 | 0 | -95.001 | -657.732 | 88.5 | -95.050 | 19418/8080 | fail* |

\* capacity-bound: at least one signal was skipped for want of a free slot, so
`acct` is a slot-selection artifact. `acctAll` is the fixed-notional throughput
diagnostic (no capital, no position cap) — compare its SIGN with `exp`; they agree
when capacity is not the story. It is not an account return.

Pass rule (the user's gates): >= 200 non-overlapping trades, positive net expectancy
overall, positive in build AND holdout, holdout PF >= 1.3, and no single day or symbol
producing more than 20%% of gross profit.

### Cost sensitivity (aggregate trade expectancy %, per trade)

| strategy | 0.03% | 0.07% | 0.1% |
|---|---:|---:|---:|
| Bollinger + RSI reversal | 0.0027 | -0.0373 | -0.0673 |
| 50 EMA overextension reversal | 0.0021 | -0.0379 | -0.0679 |
| Gap fade to VWAP | 0.0011 | -0.0389 | -0.0689 |
| Opening-range breakout | -0.0081 | -0.0481 | -0.0781 |
| VWAP mean reversion | -0.0146 | -0.0546 | -0.0846 |
| Prior-day high/low breakout | -0.0212 | -0.0612 | -0.0912 |
| Gap-and-go | -0.0250 | -0.0650 | -0.0950 |
| RSI pullback continuation | -0.0364 | -0.0764 | -0.1064 |
| Bollinger squeeze breakout | -0.0368 | -0.0768 | -0.1068 |

## Honest caveats

1. **7 bp is a placeholder.** Without historical quotes it is an assumption, not a
   measurement; treat it as optimistic until paper/live fills confirm it.
2. **The split is within LEARNING.** It is a stability check, not the framework
   VALIDATION block. A PF >= 1.30 claim belongs to a frozen strategy vs VALIDATION.
3. **Trades are correlated.** Session-clustered statistics (sessMed / CI) are the
   honest summary; raw trade counts overstate evidence.
4. **FINAL is burned.** Any rule changed after seeing September needs a new,
   genuinely unseen final period.
