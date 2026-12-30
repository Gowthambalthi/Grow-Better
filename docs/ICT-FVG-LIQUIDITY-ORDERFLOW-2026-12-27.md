# ICT test — FVG + liquidity + order flow — 27 Dec 2026

Request: find new ICT strategies built from FVG + liquidity and/or + order flow,
use SSRN research, backtest them.

Result: **40 variants tested on NSE F&O stocks. None passes the bar.**
No strategy was added to the app.

## SSRN basis

| paper | what it says | what we tested |
|---|---|---|
| Barot (2026), SSRN 7148099 "Fair Value Gaps Work — Until You Try to Trade Them" | FVG reacts as a level, but FVG alone has no tradeable edge after costs | FVG must come with a second condition: a liquidity sweep or a level breakout |
| Chaudhari (2026), SSRN 7542098 (NSE F&O, tick order book) | order flow imbalance mean-reverts at 10-60s, strongest 10:00-11:00 IST | fade aggressive flow into the swept level (exhaustion delta) + 10:00-11:00 window |
| Cont, Kukanov, Stoikov (2014), SSRN 1712822 | order flow imbalance drives short-horizon price change | follow aligned delta on the breakout and on the trigger bar |

## Data and method

- 205 F&O stocks from `data/fno_underlyings.json`; 160 have full 1-minute data
  for all 577 sessions (`data/ohlcv_1m_full`).
- Signals on 15-minute bars, exits on 1-minute bars (stop first on ambiguous bars),
  forced exit 15:25 IST, cost 0.06% round trip (NSE MIS).
- Train: date < 2025-10-01 (328 days). Out-of-sample: date >= 2025-10-01 (249 days).
- Order flow is a proxy from 1-minute OHLCV: close-position delta, 0.5 shrink,
  delta_pct in [-50, +50]. There is no exchange bid/ask tape in the repo.
- Every variant is reported. No variant was picked on OOS.

## Test 1 — liquidity sweep fade + FVG (`scripts/backtest_ict_fvg_liq_of.py`)

Rules: a 15m bar wicks through PDH/PDL, 3-day high/low or the 09:15-09:30 ORB
high/low and closes back inside (wick >= 40%). Within the next 3 bars a 15m FVG
forms in the reversal direction (>= 0.15 ATR). Within the next 8 bars price
retests the gap and closes back past the gap mid. Entry next 15m open; stop =
far edge of the gap + 0.3 ATR (also a wide stop beyond the sweep wick);
targets 1.5R and 2.0R.

26 variants: base, 2 levels, MSS, RVOL on sweep/displacement/trigger, exhaustion
delta, trigger delta, VWAP, morning, 10:00-11:00, and combinations.

Selected rows (full table in `data/ict_fvg_liq_of_results.json`):

| variant | trades | /day | WR | PF | train PF | OOS PF |
|---|---|---|---|---|---|---|
| Base sweep+FVG, 2R | 2,755 | 4.77 | 39.8% | 0.83 | 0.86 | 0.82 |
| Base, 1.5R | 2,755 | 4.77 | 41.9% | 0.80 | 0.85 | 0.79 |
| Base, wide stop | 2,755 | 4.77 | 44.2% | 0.81 | 0.82 | 0.81 |
| + RVOL on sweep | 536 | 0.93 | 42.2% | 0.92 | 0.89 | 0.92 |
| + exhaustion delta | 247 | 0.43 | 38.9% | 0.72 | 0.96 | 0.65 |
| + trigger delta | 772 | 1.34 | 40.9% | 0.88 | 0.68 | 0.95 |
| + VWAP | 2,407 | 4.17 | 40.6% | 0.85 | 0.90 | 0.83 |
| + morning | 1,194 | 2.07 | 40.8% | 0.82 | 0.87 | 0.81 |
| + 10:00-11:00 (SSRN) | 513 | 0.89 | 39.0% | 0.75 | 0.59 | 0.80 |
| Best: RVOL sweep + trigger delta | 147 | 0.25 | 44.9% | 1.18 | **0.57** | 1.43 |

The best row (PF 1.18) has 147 trades, train PF 0.57, no-top-5 PF 0.94 — it is
not robust. Longs lose on every filter (base LONG PF 0.71); shorts are the
less-bad side (0.93).

Slices (`scripts/analyze_ict_fvg_liq_of_slices.py`, raw trades):
none of the 40+ slices is positive in both halves with PF >= 1.2. The only
slice above 1.1 is PDH-only sweep (PF 1.00, train 2.22, OOS 0.79) — train
only. SHORT with small gap (0.15-0.30 ATR): PF 1.06, train 0.95, OOS 1.10.

## Test 2 — level breakout + FVG continuation (`scripts/backtest_ict_fvg_breakout_of.py`)

Opposite premise: 15m close above PDH/3-day high/ORB high (or below the lows),
then an FVG in the breakout direction, retest entry, stop at the gap edge
+/- 0.3 ATR. 14 variants.

| variant | trades | /day | WR | PF | train PF | OOS PF |
|---|---|---|---|---|---|---|
| Base breakout+FVG | 9,616 | 16.67 | 41.0% | 0.88 | 0.89 | 0.88 |
| + RVOL on trigger | 1,142 | 1.98 | 44.1% | 1.05 | 1.06 | 1.05 |
| + trigger delta | 2,573 | 4.46 | 39.9% | 0.85 | 0.82 | 0.86 |
| + VWAP | 9,073 | 15.72 | 41.4% | 0.89 | 0.90 | 0.89 |
| + morning | 4,849 | 8.40 | 40.6% | 0.90 | 0.97 | 0.87 |
| + 10:00-11:00 | 2,782 | 4.82 | 40.5% | 0.90 | 1.01 | 0.86 |

Best row is +RVOL on trigger: PF 1.05 in both halves — below the 1.2 bar and
near zero after costs.

## Verdict

- FVG + liquidity sweep + order flow does not work on NSE F&O 15m in this
  577-session sample, in either direction (fade or continuation).
- This matches Barot (2026): FVG plus simple filters is roughly a coin flip.
- Prior repo tests already reached the same end for ICT 2022 (PDH sweep + MSS
  + FVG), Judas swing, Silver Bullet, OTE, NWOG fade, BPR, IFVG, CISD, SMT
  (`data/backtest_ict_honest_full_universe.json`,
  `data/backtest_ict_advanced_full_universe.json`,
  `data/backtest_6_ict_combos.json`, `data/backtest_ict2022_fvg_plus_proven.json`).
- What is missing for a fair order-flow test: real bid/ask tape (order flow
  imbalance at best bid/offer, the input in SSRN 7542098 and 1712822). The
  close-position delta proxy is weak; a tape-based test needs tick data that
  this repo does not have for 577 sessions.
- No app change. Nothing added to Strategy History. Nothing committed.

## Files

- `scripts/backtest_ict_fvg_liq_of.py` -> `data/ict_fvg_liq_of_results.json`
- `scripts/backtest_ict_fvg_breakout_of.py` -> `data/ict_fvg_breakout_of_results.json`
- `scripts/analyze_ict_fvg_liq_of_slices.py` (reads `scratch/ict_fvg_liq_of_trades.pkl`)

---

## Round 2 — more ICT angles (same day)

Asked to backtest more. Two new scripts, 67 more variants. Same data
(160 F&O stocks with full 1m data, 577-578 sessions, 0.06% cost, train before
2025-10-01, OOS after). Still **none passes** the bar (n >= 150, PF >= 1.2,
train PF >= 1.05, OOS PF >= 1.15).

### 2A. 5-minute and 15-minute sweep + FVG grid (`scripts/backtest_ict_round2_levels.py`)

New pieces on top of round 1:
- 5-minute signals (round 1 was 15m only), 24-bar retest window on 5m.
- 20-day high/low sweep (turtle soup level), beside PDH/PDL, 3-day, ORB.
- CVD divergence: price makes a new session extreme but session cumulative
  delta does not confirm it (absorption).
- time buckets: open 09:30-10:30, upper morning 10:30-11:30, lunch 11:30-13:30,
  afternoon 13:30-14:30.
- daily trend alignment (previous close vs 20-day EMA).
- target = opposing session liquidity (PDL for shorts, PDH for longs) instead
  of fixed 2R.

26 variants x 2 timeframes = 52 rows (full table: `data/ict_round2_results.json`).

| 5m variant | trades | PF | train PF | OOS PF |
|---|---|---|---|---|
| Base sweep + FVG, 2R | 4,068 | 0.86 | 0.81 | 0.88 |
| + RVOL on displacement | 994 | 0.98 | 0.92 | 1.00 |
| + RVOL trigger | 545 | 0.88 | 0.77 | 0.91 |
| + exhaustion delta | 460 | 0.93 | 0.88 | 0.95 |
| + open 09:30-10:30 | 1,241 | 0.93 | 0.77 | 1.00 |
| 20-day level | 369 | 0.93 | 1.12 | 0.89 |
| CVD divergence | 1,008 | 0.81 | 0.73 | 0.85 |

| 15m variant | trades | PF | train PF | OOS PF |
|---|---|---|---|---|
| Base sweep + FVG, 2R | 2,801 | 0.83 | 0.88 | 0.81 |
| + opposing-liquidity target | 2,801 | 0.84 | 0.89 | 0.82 |
| + RVOL on displacement | 613 | 0.91 | 1.04 | 0.86 |
| + RVOL + trigger delta | 148 | 1.19 | **0.57** | 1.44 |
| 20-day level | 218 | 0.89 | 1.54 | 0.76 |
| CVD divergence | 805 | 0.69 | 0.62 | 0.72 |
| SHORT only | 1,339 | 0.94 | 1.09 | 0.90 |

### 2B. 1-hour FVG zone + 5-minute liquidity sweep (`scripts/backtest_ict_htf_fvg_sweep.py`)

Multi-timeframe model: a 1-hour FVG (>= 0.25 ATR of 1H bars) that formed in the
last 3 sessions stays as a zone. Inside that zone, a 5m bar sweeps the prior
12-bar (1 hour) high/low against the zone direction and closes back inside
(wick >= 40%). Entry next 5m open, stop sweep wick +/- 0.4 ATR5, target 2R.
11 variants (full table: `data/ict_htf_fvg_sweep_results.json`).

| variant | trades | /day | PF | train PF | OOS PF |
|---|---|---|---|---|---|
| Base 1H FVG + 5m sweep, 2R | 6,282 | 10.87 | 0.81 | 0.86 | 0.79 |
| + RVOL on sweep | 2,384 | 4.12 | 0.83 | 1.01 | 0.78 |
| + sweep delta | 740 | 1.28 | 0.83 | 0.67 | 0.89 |
| + morning 09:30-11:30 | 3,581 | 6.20 | 0.89 | 0.93 | 0.88 |
| + 10:00-11:00 | 2,454 | 4.25 | 0.92 | 0.94 | 0.91 |
| + VWAP + delta | 52 | 0.09 | 1.02 | **0.36** | 1.24 |

### Round 2 verdict

- 67 more variants (52 + 11 + slices). Zero pass. Best value with enough
  trades is PF 0.98 (5m, RVOL on displacement, 994 trades). The few rows above
  PF 1.15 have small samples and fail in-sample.
- Combined with round 1 (40 variants), that is **107 ICT FVG + liquidity +
  order flow variants tested, 0 pass**.
- The pattern is stable across timeframes (5m, 15m), level types (PDH/PDL,
  3-day, 20-day, ORB), entry style (FVG retest, OTE-like liquidity target, HTF
  zone + LTF sweep), and filters (RVOL, delta, CVD divergence, VWAP, time of
  day, daily trend).
- Same limit as round 1: order flow is a close-position proxy, not bid/ask
  tape. A real tape test needs tick data that the repo does not have.
- No app change. Nothing committed.

### Round 2 files

- `scripts/backtest_ict_round2_levels.py` -> `data/ict_round2_results.json`
- `scripts/backtest_ict_htf_fvg_sweep.py` -> `data/ict_htf_fvg_sweep_results.json`
