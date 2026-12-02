# DELTA SWEEP — PRE-REGISTRATION (FROZEN BEFORE THE RUN)

**Purpose.** Test the **15 most-used intraday mechanisms that have never been tested** (see
[`WORLD_STRATEGY_CATALOG.md`](WORLD_STRATEGY_CATALOG.md)) in **one** batch, with a family-wide
multiple-testing control. No mechanism already in [`tested_set.json`](tested_set.json) may appear here;
the catalogue build fails if one does.

**This file is frozen before any result is seen.** No threshold, window, direction or exit may change
after the run. "Improving" a positive is a new trial on new data.

## Data and universe (identical to Family Batch 1)

- Normal NSE **cash equities** only; index/ETF excluded.
- 1-minute bars from `data/ohlcv_1m/`; PIT universe via [`research/shadow/pit_universe.py`](../shadow/pit_universe.py)
  (trailing-5-session turnover ≥ ₹25 Cr, price ≥ ₹100, ≥16/20 nonzero bars). No look-ahead.
- **Dev = the same 12 sessions.** The locked five (`2026-09-24 … 2026-09-30`) are **not read**;
  `2026-10-01` stays excluded (incomplete, 293/484 eligible).
- `ok(i)` = bar not stale and `nz20 ≥ 16`. All time-window / level work via
  [`research/lib/levels.py`](../lib/levels.py); the engine calls `validate_session_minutes`.
- **Entry = next 1m bar open.** One signal per cell per symbol-session. **Exit = close of the 60th bar
  after entry** unless the cell says otherwise. Cost **7 bp** primary (3 / 10 sensitivity).
- Signals only from **09:45 (585)** unless the cell says otherwise; a signal is dropped if fewer than
  60 bars remain.

## The 15 frozen cells

| # | id | family | frozen rule | exit |
|---|---|---|---|---|
| 1 | **MACD_cross** | indicators | EMA12−EMA26 crosses its EMA9 signal; long above, short below | 60th bar |
| 2 | **STOCH_revert** | indicators | %K(14) crosses %D(3) with %K[i−1] < 20 (long) / > 80 (short) | 60th bar |
| 3 | **ADX_trend** | indicators | Wilder +DI crosses −DI with ADX(14) > 20 | 60th bar |
| 4 | **RSI2_revert** | indicators | Wilder RSI(2) < 5 (long) / > 95 (short) | **session close** |
| 5 | **DONCHIAN_break** | channels | close beyond the prior **20-bar** high / low (rolling, excludes current) | 60th bar |
| 6 | **KELTNER_break** | channels | close beyond EMA20 ± 2 × ATR(14); ATR = mean of prior-14 true ranges | 60th bar |
| 7 | **VWAP_band_break** | channels | close beyond session VWAP ± 2σ (volume-weighted σ of typical price) | 60th bar |
| 8 | **CPR_fade** | pivots | prior-day H,L,C; touch Camarilla H3 = C+(H−L)·1.1/4 → short, L3 = C−(H−L)·1.1/4 → long | 60th bar |
| 9 | **PIVOT_break** | pivots | prior-day HLC: P=(H+L+C)/3, R1=2P−L, S1=2P−H; close crossing R1 → long, S1 → short | 60th bar |
| 10 | **POC_revert** | pivots | developing session volume profile (0.05% bins, typical price × volume); first bar after **10:00** with \|close−POC\|/POC ≥ 0.5% → trade **toward** POC | 60th bar |
| 11 | **INSIDE_break** | candles | most recent inside bar (high < prior high, low > prior low); close beyond the mother-bar extreme → breakout | 60th bar |
| 12 | **ENGULF_revert** | candles | bullish engulfing with the low within 0.2% of the session low → **long**; bearish mirror at the session high → **short** (fade the extreme) | 60th bar |
| 13 | **OPENDRIVE_mom** | session | 09:15–09:30 range; close in top 25% → long / bottom 25% → short, **and** opening 5-min volume ≥ 2 × prior-session median 5-min volume | 60th bar |
| 14 | **LATEDAY_revert** | session | at 14:30, fade a 14:00→14:30 return ≥ +1.0% (short) or ≤ −1.0% (long) | **session close** |
| 15 | **MTF_align** | session | clock-aligned 5m and 15m frames; both above their own VWAP → long, both below → short; first after 10:00 | 60th bar |

## Evaluation rule (pre-declared)

1. **Primary: family-wide max-T** over all testable cells (≥150 trades and ≥10 sessions), B = 5,000,
   shared session resample + shared sign flip, per-cell recentring — identical to Family Batch 1.
2. Testable cells only; the observed best session t is compared against the **null p95**.
3. Sensitivity: aggregate net at 3 / 7 / 10 bp; per-cell NIFTY beta and beta-residual (descriptive).
4. Verdict: **PASS** only if the best cell's max-T p-value < 0.10 **and** net7 > 0 **and** net10 > 0;
   otherwise **FAIL**. A shortlist of survivors goes to a frozen shadow spec — none are "improved"
   here.

## Pre-run gates (must pass before the real run)

- `python research/lib/test_levels.py` → ALL PASS.
- A signal-condition unit test on synthetic bars for every delta cell (`test_delta_signals.py`).
- A verdict self-test proving known-null → FAIL and known-edge → PASS (`verdict_selftest.py`).

## Out of scope / blocked

Order-flow and event mechanisms (families 9, 12) need the tick / order-book capture that does not exist
yet. They are **not** part of this delta and are not claimed.
