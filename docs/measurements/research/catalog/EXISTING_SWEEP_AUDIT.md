# EXISTING SWEEP AUDIT (PHASE 0)

READ-ONLY audit of the world-strategy catalogue that already exists. No strategy was run, retested or re-ranked by this step.

## What exists

| item | value |
|---|---|
| catalogued strategies | **34** (18 ranked, 16 retired / not-portable) |
| tape | 995 symbols, 2026-02-27 → 2026-09-25, **142 sessions** |
| cost | 0.10%% round-trip (per `costPct`) |
| ranked rows negative net | **17 of 18** |
| in-house cells already spent | **138** |

## The blocking finding: the harness is gone

The code that produced these numbers is **not in the working tree**, so this audit is a data/provenance audit and the existing rows **cannot be reproduced locally**:

| path | present |
|---|---|
| `gb_scoring_v2/github/strategies` | **NO** |
| `gb_scoring_v2/github/backtest.js` | **NO** |
| `gb_scoring_v2/github/data` | **NO** |

`freebuff/strategy-accounting.js` requires `../gb_scoring_v2/github/strategies`, which no longer exists; only a partial backup (`.freebuff/backup/gb_scoring_v2-2203/`, without `github/`) remains. Consequence: Phase 2 builds the delta in the Python research program, not by resurrecting this harness.

## Ranked rows

| id | trades | meanR | grossR | costR | win |
|---|--:|--:|--:|--:|--:|
| aggShortCircuit | 422811 | -0.561 | -0.141 | 0.420 | 0.29 |
| ai_bearish_momentum | 1421186 | -0.463 | -0.042 | 0.421 | 0.37 |
| ai_mean_reversion | 838006 | -0.294 | +0.078 | 0.373 | 0.42 |
| ai_vwap_momentum | 1331293 | -0.488 | -0.098 | 0.390 | 0.35 |
| bollinger | 903944 | -0.423 | -0.111 | 0.312 | 0.35 |
| ema_rsi | 693722 | -0.569 | -0.160 | 0.410 | 0.33 |
| liqOrb | 11336 | -0.209 | -0.001 | 0.208 | 0.38 |
| liquiditySweep | 88149 | -0.151 | +0.025 | 0.177 | 0.38 |
| nifty50_ict | 58404 | +0.121 | +0.387 | 0.266 | 0.60 |
| nifty_trend | 478831 | -0.704 | -0.277 | 0.427 | 0.06 |
| orb | 9319 | -0.118 | -0.043 | 0.075 | 0.41 |
| smcLuxalgo | 5043 | -0.200 | -0.044 | 0.157 | 0.35 |
| srFib | 1300 | -0.373 | -0.080 | 0.293 | 0.32 |
| supertrend | 2020258 | -0.470 | -0.149 | 0.322 | 0.21 |
| trend_day | 220 | -0.079 | +0.021 | 0.100 | 0.34 |
| trend_day_adr | 707 | -0.044 | +0.056 | 0.100 | 0.41 |
| valueGap | 42314 | -0.204 | +0.057 | 0.261 | 0.37 |
| vwap_reversion | 348782 | -0.212 | +0.073 | 0.286 | 0.39 |

## Retired / not-portable rows

| id | meanR | tape |
|---|--:|---|
| intraday_roc | -0.248 | 995 sym / 142 sess |
| liqObRetest | -0.139 | 995 sym / 142 sess |
| luxSweepBoth | -0.457 | 995 sym / 142 sess |
| luxSweepWick | -0.450 | 995 sym / 142 sess |
| luxSweepWick3 | -0.451 | 995 sym / 142 sess |
| luxSweepWickF | -0.410 | 995 sym / 142 sess |
| srFlow | -0.180 | 45 sym / 142 sess |
| srFlowPlain | -0.176 | 45 sym / 142 sess |
| srZoneFlow | -0.142 | 45 sym / 63 sess |
| sweepReversalOte | -0.355 | 995 sym / 142 sess |
| zarattini_momentum | -0.063 | 995 sym / 142 sess |
| hftbacktest |  |  |
| morning_surge_short |  |  |
| options_lab |  |  |
| orstack |  |  |
| trading_orb |  |  |

## Canonical TESTED set

Phase 1 may only test mechanisms **outside** this set. Full lists in [`tested_set.json`](tested_set.json); per-row detail in [`existing_sweep.csv`](existing_sweep.csv).

- external ids: **34**
- in-house cell ids: **138**

## Reading

Across the catalogue `meanGrossR` sits near zero (or negative) while `meanCostR` is 0.10–0.43. The binding constraint is **cost plus the absence of directional edge in 1-minute OHLCV**, not the entry logic. Re-running the same 31 on the same tape cannot change that, which is why Phase 2 tests only the delta.
