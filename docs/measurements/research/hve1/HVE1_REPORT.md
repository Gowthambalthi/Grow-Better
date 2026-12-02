# HVE-1 — High-Volatility Price/Volume Expansion Continuation
## Single mechanism · single bounded backtest · development segment only

**VERDICT: FAIL — CLOSE HVE-1.**

One run only. No HVE-1A, no alternate ROC/volume/ATR thresholds, no alternate target, no alternate
time window, no tuning. The locked segment (2026-09-24 … 2026-09-30) was **never read**.

---

## 1. Hypothesis (frozen)

From SC Census 1: high causal volatility + price/range expansion + abnormal volume + multi-scale ROC
confirmation + **not already at a very recent extreme** ⇒ **short-horizon CONTINUATION** (directional,
not a fade).

Frozen choices (no tuning):
- Entry window **09:30–10:30** (no entries before/after).
- Volatility: causal 1m ATR% in the **census Q5** upper quintile. Boundary **read** (not recomputed)
  from [../sc_census1/results.json](../sc_census1/results.json): `fixed_quantiles.atr1_pct[3]` =
  **16.2939 bp**.
- Range expansion: `range ≥ 1.5 × median range of prior 20` bars.
- Volume expansion: `volume ≥ 2.0 × median volume of prior 20` bars.
- ROC(1)/ROC(3)/ROC(5) all same-signed as the trade direction.
- Location: close in upper 25% (long) / lower 25% (short) of the signal bar range.
- Anti-chase: reject long within 0.10% of the **prior** 20-bar high; short within 0.10% of the prior
  20-bar low (prior excludes the signal candle).
- Entry = next 1m open. Stop = signal candle low/high. Reject stop > 1.0%. Target 1.0R.
- Time stop 10 bars (exit at 10th close). Stop-first when both touched. Gap-through at bar open.
- 5-bar cooldown per symbol. Costs: 7 bp primary (3/10 sensitivity). Tick-tape days not used.

Universe: PIT screen frozen for the scalp work — trailing-5-session turnover ≥ ₹25 Cr, price ≥ ₹100,
≥16/20 nonzero-volume bars; ETF/index/SME/T2T excluded. Dev sessions (12):
2026-09-07 … 2026-09-23.

## 2. Preflight (stop-distance distribution)

Run **before** the full backtest, on all HVE-1 signals:

| | |
|---|---|
| Signals (raw) | 1,920 |
| Median stop distance | **39.90 bp** |
| Threshold | 25 bp |
| Kill | **False** (39.9 ≥ 25 → proceed) |
| Eligible symbol-bars in window | 317,013 |
| Fire rate (raw signals / eligible bars) | **0.61%** (below the 2% state-like flag) |

Preflight passes; the mechanism is an event, not a state.

## 3. Result — full HVE-1 (stage E)

| Metric | Value |
|---|---:|
| Trades | **1,539** |
| Unique symbols | **504** |
| Sessions | **12** |
| Long / Short | **890 / 649** |
| Win rate | **42.4%** |
| Gross PF | **0.833** |
| Net PF (7 bp) | **0.833** |
| Gross expectancy | **−3.10 bp** |
| Net expectancy (7 bp) | **−10.10 bp** |
| Net expectancy (3 bp) | −6.10 bp |
| Net expectancy (10 bp) | −13.10 bp |
| Gross expectancy (R) | −0.061 R |
| Net expectancy (R) | −0.271 R |
| Average win / loss | +34.1 / −34.3 bp |
| Max drawdown | −15,839 bp (cumulative) |
| Positive-session % | **0.0% (0/12)** |
| Top-10 gross concentration | −0.193 (negative ⇒ not concentration-driven) |
| Top-symbol net share | −0.013 |
| MAE / MFE | 0.792 R / 0.784 R |
| Avg holding | 5.86 bars |
| Reach 0.50 / 0.75 / 1.00 / 1.50 R | 36.5% / 33.9% / **33.2%** / 0.2% |
| Exit mix | 511 target / 578 stop / 450 time |
| NIFTY beta (session mean net vs NIFTY bp) | −0.023 |
| NIFTY-beta residual expectancy | **−10.42 bp** |
| Up-day / down-day net expectancy | −10.43 / −9.52 bp |
| Session-clustered bootstrap 95% CI | **[−12.66, −7.35] bp** |

**HVE-1 is negative even before costs (−3.10 bp gross) and loses ~10 bp net across every session
(0/12 positive).** The confidence interval lies entirely below zero.

### Results by session

| Session | Trades | Win | Gross bp | Net bp | NIFTY (bp) |
|---|---:|---:|---:|---:|---:|
| 2026-09-07 | 13 | 0.46 | +0.14 | −6.86 | −43.5 |
| 2026-09-08 | 120 | 0.49 | +1.72 | −5.28 | −45.5 |
| 2026-09-09 | 141 | 0.41 | −6.69 | −13.69 | −38.5 |
| 2026-09-10 | 121 | 0.36 | −6.54 | −13.54 | +13.3 |
| 2026-09-11 | 150 | 0.35 | −10.05 | −17.05 | +54.9 |
| 2026-09-15 | 154 | 0.43 | −0.86 | −7.86 | −194.1 |
| 2026-09-16 | 204 | 0.50 | +3.76 | −3.24 | +6.9 |
| 2026-09-17 | 127 | 0.39 | −5.74 | −12.74 | +32.5 |
| 2026-09-18 | 118 | 0.47 | +0.03 | −6.97 | +5.0 |
| 2026-09-21 | 127 | 0.40 | −5.23 | −12.23 | +36.0 |
| 2026-09-22 | 136 | 0.43 | −4.05 | −11.05 | −53.3 |
| 2026-09-23 | 128 | 0.40 | −3.34 | −10.34 | +40.5 |

No session is net-positive; only 4 of 12 are even gross-positive, and all 4 are erased by cost.

## 4. Diagnostic decomposition (same frozen hypothesis, not trials)

Direction is selected by candle location in all stages; each stage adds one condition.

| Stage | Trades | Win | Gross PF | Net PF | Gross exp | Net exp (7bp) | Net exp (3bp) | Net exp (10bp) | PosSess | Syms | Reach 1.0R |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A: volatility only | 17,684 | 0.392 | 0.916 | 0.916 | −0.84 | −7.84 | −3.84 | −10.84 | 0/12 | 687 | 0.431 |
| B: + range expansion | 6,402 | 0.450 | 0.948 | 0.948 | −0.90 | −7.90 | −3.90 | −10.90 | 0/12 | 644 | 0.374 |
| C: + volume expansion | 4,322 | 0.443 | 0.919 | 0.919 | −1.47 | −8.47 | −4.47 | −11.47 | 0/12 | 616 | 0.361 |
| D: + ROC direction | 3,404 | 0.440 | 0.907 | 0.907 | −1.72 | −8.72 | −4.72 | −11.72 | 0/12 | 593 | 0.358 |
| **E: full HVE-1** | **1,539** | 0.424 | **0.833** | 0.833 | **−3.10** | **−10.10** | −6.10 | −13.10 | **0/12** | 504 | 0.332 |

**Every refinement makes gross expectancy worse, monotonically.** Adding range expansion, volume
expansion, ROC confirmation and the anti-chase filter each removes trades but leaves the survivors
*more* negative. This is the signature of **continuation being the wrong direction**: bars that have
already expanded upward tend to give back the move over the next 10 minutes, and each filter selects
more of exactly those bars. The excellent win-rate mechanics (42–50% with symmetric ±34 bp
win/loss and 33% 1.0R reach) cannot cover a move that is negative on average.

## 5. Why the census "large movement" did not convert

The census measured **two-sided available movement** (ForwardRange10). HVE-1 tested whether that
movement is **directionally continuable** from an expansion bar. It is not: the resolved direction
outcome is −3.10 bp gross, and the mechanism's own stop/target geometry (mean stop ≈40 bp, target
1.0R) means a near-symmetric coin with a −3 bp drift reliably loses the 7 bp cost. Consistent with
the census finding that near-20-bar extremes (the anti-chase zone) carry *less* forward range and
that there is no unconditional directional asymmetry — here the continuation signal is slightly
adverse rather than merely neutral.

## 6. Leakage / integrity

| Check | Result |
|---|---|
| Features available at decision timestamp | Yes — vol/range/volume/ROC/ATR/prior high-low all at completed bar t; entry at t+1 open |
| No future volume / high-low / ATR | Yes — prior-20 medians and prior high/low exclude bar t and after |
| No cross-session state | Yes — per-session `build()`; no state carried across sessions |
| PIT universe only | Yes — prior-session turnover, session price, per-bar nz20 |
| Locked segment never read | **True** (dev = first 12 usable; locked 5 untouched) |
| Reproducible | Yes — deterministic; a second execution produced identical trade set (1,539) and identical statistics (content hash excluding timestamp stable) |
| Entry-shift leakage test | Entry delayed one bar → **−9.91 bp** vs −10.10 bp. The 0.19 bp "improvement" is immaterial, non-positive, and does not indicate leakage; both variants lose ~10 bp. |

Independent recomputation of a sampled trade from raw bars reproduced the engine exactly
(ANTELOPUS 2026-09-07: entry 945.45, stop 939.00, gross **+20.625 bp**, reason `time`).

## 7. Verdict (gate by gate, stage E)

| Gate | Required | Actual | Pass |
|---|---|---|---|
| Trades | ≥ 150 | 1,539 | ✅ |
| Sessions | ≥ 10 | 12 | ✅ |
| Unique symbols | ≥ 60 | 504 | ✅ |
| Net expectancy @7 bp | > 0 | −10.10 bp | ❌ |
| Net expectancy @10 bp | > 0 | −13.10 bp | ❌ |
| Net PF @7 bp | ≥ 1.15 | 0.833 | ❌ |
| Positive sessions | ≥ 55% | 0% (0/12) | ❌ |
| NIFTY-beta residual exp | > 0 | −10.42 bp | ❌ |
| Concentration | acceptable | top-10 −0.19, top-sym −0.013 | ✅ |
| Leakage | none | none | ✅ |

**Verdict: FAIL** (net expectancy ≤ 0 at 7 bp AND net PF < 1.05 AND positive-session rate fails).

## 8. Disposition

**HVE-1 is CLOSED.** It is a failed mechanism — continuing long after high-volatility price/volume
expansion (and short after the mirror) is **negative before costs** on this panel and worsens as the
hypothesis is sharpened. No retuning, no variant, no reopening. The locked segment remains sealed.

The next research step is a **genuinely different mechanism**, not a modification of HVE-1. The
census's strongest remaining observation — that expansion bars are followed by *large two-sided*
movement — is better matched to a **fade/reversion** or a **volatility (non-directional) framing**
than to the continuation tested here; that is a distinct hypothesis to be specified separately, not
tuned from this result.

*Artifacts:* [results.json](results.json) · [trades.jsonl](trades.jsonl) · [registry.jsonl](registry.jsonl)
(1 trial) · [hve1_engine.py](hve1_engine.py) · [run.log](run.log).
