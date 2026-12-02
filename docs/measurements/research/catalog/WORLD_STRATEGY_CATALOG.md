# WORLD STRATEGY CATALOGUE (PHASE 1)

Everything the program has already tested, plus the **delta** — the most-used mechanisms that have never been tested. Phase 2 may only test the delta.

Sources: [`tested_set.json`](tested_set.json) (Phase 0), [`catalog.json`](catalog.json) (built by [`build_catalog.py`](build_catalog.py)).

## Already tested (34 external + 123 in-house cells)

The external catalogue is audited in [`EXISTING_SWEEP_AUDIT.md`](EXISTING_SWEEP_AUDIT.md): 34 rows, all negative net at 0.10%% round-trip; 28 retired/not-portable; the harness that produced them is no longer in the tree. The 123 in-house cells come from the SC / Family / HVE / LRD / EX / OF studies, all FAIL.

| external id | status | meanR |
|---|---|--:|
| aggShortCircuit | RANKED | -0.561 |
| ai_bearish_momentum | RANKED | -0.463 |
| ai_mean_reversion | RANKED | -0.294 |
| ai_vwap_momentum | RANKED | -0.488 |
| bollinger | RANKED | -0.423 |
| ema_rsi | RANKED | -0.569 |
| liqOrb | RANKED | -0.209 |
| liquiditySweep | RANKED | -0.151 |
| nifty50_ict | RANKED | 0.121 |
| nifty_trend | RANKED | -0.704 |
| orb | RANKED | -0.118 |
| smcLuxalgo | RANKED | -0.2 |
| srFib | RANKED | -0.373 |
| supertrend | RANKED | -0.47 |
| trend_day | RANKED | -0.079 |
| trend_day_adr | RANKED | -0.044 |
| valueGap | RANKED | -0.204 |
| vwap_reversion | RANKED | -0.212 |
| intraday_roc | RETIRED | -0.248 |
| liqObRetest | RETIRED | -0.139 |
| luxSweepBoth | RETIRED | -0.457 |
| luxSweepWick | RETIRED | -0.45 |
| luxSweepWick3 | RETIRED | -0.451 |
| luxSweepWickF | RETIRED | -0.41 |
| srFlow | RETIRED | -0.18 |
| srFlowPlain | RETIRED | -0.176 |
| srZoneFlow | RETIRED | -0.142 |
| sweepReversalOte | RETIRED | -0.355 |
| zarattini_momentum | RETIRED | -0.063 |
| hftbacktest | NOT_PORTABLE |  |
| morning_surge_short | NOT_PORTABLE |  |
| options_lab | NOT_PORTABLE |  |
| orstack | NOT_PORTABLE |  |
| trading_orb | NOT_PORTABLE |  |

## The delta (15 mechanisms, never tested)

| id | family | frozen rule |
|---|---|---|
| **MACD_cross** | D1 indicators | MACD(12,26) crosses its 9-EMA signal line |
| **STOCH_revert** | D1 indicators | Stochastic %K(14) crosses %D(3) from below 20 / above 80 |
| **ADX_trend** | D1 indicators | +DI crosses -DI with ADX(14) above 20 |
| **RSI2_revert** | D1 indicators | Connors RSI(2) below 5 / above 95, hold to close |
| **DONCHIAN_break** | D2 channels | close beyond the prior 20-bar high / low |
| **KELTNER_break** | D2 channels | close beyond EMA20 +/- 2 ATR(14) |
| **VWAP_band_break** | D2 channels | close beyond session VWAP +/- 2 sigma (breakout side) |
| **CPR_fade** | D3 pivots | Camarilla H3 / L3 touch from the prior-day range -> fade |
| **PIVOT_break** | D3 pivots | floor-trader R1 / S1 breakout from prior-day HLC |
| **POC_revert** | D3 pivots | revert a > 0.5% deviation from the developing session POC |
| **INSIDE_break** | D4 candles | inside-bar breakout of the mother bar extreme |
| **ENGULF_revert** | D4 candles | engulfing candle at the session extreme -> fade |
| **OPENDRIVE_mom** | D5 session | opening drive: 09:15-09:30 close in top/bottom 25% on 2x volume |
| **LATEDAY_revert** | D5 session | fade an extreme 14:00->14:30 move, hold to close |
| **MTF_align** | D5 session | 5m and 15m both on the same side of their own VWAP |

## Considered and EXCLUDED as already-tested (0)

| candidate | tested as |
|---|---|

## Integrity

- The build asserts that **no UNTESTED id collides with the tested set**; a collision exits non-zero.
- `orb`, `bollinger`, `supertrend`, `ema_rsi`, `vwap_reversion`, `liquiditySweep`, Fibonacci (via `srZoneFlow`), RSI-as-gate (via `ema_rsi`), `POC`-like profile (never run as a row) are the frequently-cited "most used" names — all already measured, so excluded from the delta.
