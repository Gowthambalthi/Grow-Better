# Method

_2026-11-03 · exactly what was measured, and what was not_


## Data

- **15m** — 15-minute · 1066 symbols · 2026-03-27 09:15 .. 2026-10-01 15:15
- **1h** — 1-hour (built from 15m) · 1066 symbols · 2026-03-27 09:15 .. 2026-10-01 15:15
- **4h** — 4-hour (built from 15m) · 1066 symbols · 2026-03-27 09:15 .. 2026-10-01 13:15
- **1d** — 1-day · 923 symbols · 2023-09-18 .. 2026-09-15

1h and 4h are aggregated from the 15-minute file by grouping 4 and 16 consecutive bars from each session open. data/ohlcv_1h exists but covers only 2026-08-07 .. 2026-09-15, so it was not used.

## Execution

- entry: next bar open after the signal bar closes (no look-ahead)
- stop: entry − 1.5 × ATR(14); target: +2R
- ties: stop fills before target inside the same bar
- hold cap: 15m 100 bars, 1h 26, 4h 8, 1d 20
- cost: 30 bps round trip intraday, 41.56 bps daily, charged in R

## Not measured

- liquidity or slippage beyond the flat bps charge
- short side (these are long breakouts only)
- intraday fills inside a 15-minute bar (the stop/target order inside one bar is assumed)
