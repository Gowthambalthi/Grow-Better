# LRD-1 — LIQUIDITY-REGIME DIRECTIONAL RESPONSE
## One pre-registered mechanism · development segment only

**OVERALL: FAIL — CLOSE LRD-1.**
One group (lower-liquidity reversal LONG) is economically positive but **severely underpowered** →
INCONCLUSIVE; the other three groups fail net expectancy at 7 bp. No LRD-1A/B/C, no threshold
changes, no exit changes. Locked sessions (2026-09-24 … 2026-09-30) **never read**.

Artifacts: [results.json](results.json) · [trades.jsonl](trades.jsonl) · [registry.jsonl](registry.jsonl) ·
[lrd1_engine.py](lrd1_engine.py) · [run.log](run.log)

---

## 1. Design (frozen)

- **Universe:** existing PIT screen (trailing-5-session turnover ≥ ₹25 Cr, price ≥ ₹100, ≥16/20
  nonzero-volume 1m bars); ETF/index/SME/T2T excluded.
- **Liquidity classes** from **prior** 5-session average turnover among eligible names:
  **LIQUID = upper quintile**, **LOWER-LIQUIDITY = lower two quintiles** (middle two excluded).
  Class sizes per session: LIQUID ≈ 105–110, LOWER ≈ 209–220, MID ≈ 209–220.
- **Time:** 09:30–11:00 only.
- **5m = context, 1m = trigger.**
- **Exit (identical for all groups):** close of the 10th 1m bar after entry. No stop, no target, no
  per-strategy exit tuning.
- **Cost:** 7 bp round trip primary; 3 / 10 bp sensitivity.

**Regime rules**
- *LIQUID continuation:* completed 5m bar with |ROC(5m)| ≥ 0.50% **and** 5m range ≥ 1.3× median of
  the previous 10 completed 5m ranges **and** 5m volume ≥ 1.5× median of previous 10; then a 1–3 bar
  1m pullback retracing ≤ 50% of the impulse range; trigger = a completed 1m candle closing in the
  impulse direction **and** beyond the prior 1m high/low. Entry = next 1m open.
- *LOWER-LIQUIDITY reversal:* completed 5m bar with |ROC(5m)| ≥ 0.75% **and** 5m range ≥ 1.5× median
  of previous 10; then on 1m price fails to continue (pokes beyond the impulse extreme and closes back
  inside); trigger = next completed 1m candle breaking the rejection candle the opposite way. Entry =
  next 1m open.

*Execution note: one open position per symbol per group; a new signal is skipped while a 10-bar
holding is open. `nz20` for the per-bar screen is computed on bars [t−19, t] inclusive.*

## 2. Required four-group comparison (dev, 12 sessions)

### 1. Liquid continuation LONG

| Metric | Value |
|---|---:|
| Trades | 95 |
| Sessions | 12 |
| Symbols | 62 |
| Win rate | 33% |
| **Gross expectancy** | **−11.49 bp** |
| **Net expectancy @7 bp** | **−18.49 bp** |
| Net @3 / @10 bp | −14.49 / −21.49 bp |
| Net PF | 0.49 |
| Positive sessions | 2/12 (17%) |
| MAE / MFE | 55.8 / 47.7 bp |
| NIFTY beta | 0.253 |
| Beta-residual expectancy | **−24.21 bp** |
| Top-10 gross share / top-symbol net share | −1.17 / 0.134 |
| Reach 5/10/15/20/25/30 bp | 88% / 75% / 63% / 58% / 52% / 46% |
| **Matched-random control net** | **+0.20 bp** |

Worse than random. FAIL.

### 2. Liquid continuation SHORT

| Metric | Value |
|---|---:|
| Trades | 45 |
| Sessions | 12 |
| Symbols | 34 |
| Win rate | 38% |
| Gross expectancy | **+3.53 bp** |
| **Net expectancy @7 bp** | **−3.47 bp** |
| Net @3 / @10 bp | +0.53 / −6.47 bp |
| Net PF | 0.82 |
| Positive sessions | 5/12 (42%) |
| MAE / MFE | 35.4 / 37.3 bp |
| NIFTY beta | 0.070 |
| Beta-residual expectancy | +0.45 bp |
| Top-10 / top-symbol | 4.54 / 0.137 |
| Reach 5/10/15/20/25/30 bp | 84% / 67% / 62% / 58% / 49% / 44% |
| **Matched-random control net** | **−5.76 bp** |

Gross-positive but the 7 bp cost erases it; beats the control yet still net-negative. FAIL.

### 3. Lower-liquidity reversal LONG

| Metric | Value |
|---|---:|
| Trades | **19** |
| Sessions | **6** |
| Symbols | 18 |
| Win rate | 74% |
| Gross expectancy | **+45.98 bp** |
| **Net expectancy @7 bp** | **+38.98 bp** |
| Net @3 / @10 bp | +42.98 / +35.98 bp |
| Net PF | 4.70 |
| Positive sessions | 5/6 (83%) |
| MAE / MFE | 30.7 / 80.4 bp |
| NIFTY beta | 0.140 |
| Beta-residual expectancy | **+37.12 bp** |
| Top-10 gross share / top-symbol net share | **1.05 / 0.157** |
| Reach 5/10/15/20/25/30 bp | 89% / 79% / 74% / 74% / 74% / 74% |
| **Matched-random control net** | **+3.03 bp** |

Economically positive and clearly ahead of its control, but **19 trades over 6 sessions / 18 symbols**
— far below any power floor — and concentration exceeds the acceptable range (top-10 trades ≈ 105% of
gross profit; top symbol 15.7% of net). One session (2026-09-09, 2 trades) is −102.9 bp; five others
are positive. **INCONCLUSIVE (underpowered), not promotable.**

### 4. Lower-liquidity reversal SHORT

| Metric | Value |
|---|---:|
| Trades | 69 |
| Sessions | 12 |
| Symbols | 60 |
| Win rate | 42% |
| Gross expectancy | **−12.35 bp** |
| **Net expectancy @7 bp** | **−19.35 bp** |
| Net @3 / @10 bp | −15.35 / −22.35 bp |
| Net PF | 0.44 |
| Positive sessions | 6/12 (50%) |
| MAE / MFE | 55.3 / 44.8 bp |
| NIFTY beta | 0.081 |
| Beta-residual expectancy | −13.65 bp |
| Top-10 / top-symbol | −0.87 / 0.072 |
| Reach 5/10/15/20/25/30 bp | 94% / 83% / 77% / 70% / 68% / 67% |
| **Matched-random control net** | **−9.27 bp** |

Worse than random. FAIL.

### Aggregate

| | Trades | Gross exp | Net exp @7 bp |
|---|---:|---:|---:|
| **All LRD-1** | **228** | **−4.00 bp** | **−11.00 bp** |
| LIQUID continuation (L+S) | 140 | — | −13.66 bp |
| LOWER-LIQUIDITY reversal (L+S) | 88 | — | −6.75 bp |

Matching the census, the *reach* rates are high in every group (44–94% reach 10–30 bp) — movement is
present — but the **directional expectancy is negative in three of four groups**, so the movement is
not captured.

## 3. Interpretation

- **LIQUID continuation fails on both sides** (−18.5 / −3.5 bp net) — consistent with HVE-1: after a
  volatility/volume expansion, continuation is the wrong direction on this panel.
- **LOWER-LIQUIDITY reversal is asymmetric:** the LONG side (fade a down-impulse) is strongly
  positive (+39 bp net, 74% win, 74% reach ≥30 bp) while the SHORT side (fade an up-impulse) is
  strongly negative (−19 bp). This asymmetry is not explained by the exit geometry (identical 10-bar
  time exit) and appears in only 6 sessions, so it is a **hypothesis**, not evidence.
- Group 3's edge is **not a single-symbol artifact** (18 distinct symbols) but it is
  **power-limited and concentrated** (19 trades; top-10 ≈ 105% of gross profit).

## 4. Verdicts (7 bp net, per group)

| Group | Verdict |
|---|---|
| 1. Liquid continuation LONG | **FAIL** |
| 2. Liquid continuation SHORT | **FAIL** |
| 3. Lower-liquidity reversal LONG | **INCONCLUSIVE** (economically positive, severely underpowered, concentration high) |
| 4. Lower-liquidity reversal SHORT | **FAIL** |
| **Overall LRD-1** | **FAIL — CLOSE** |

The mechanism is negative in aggregate (−11.00 bp net) and in three of four pre-registered groups. Per
the pre-registration, LRD-1 is **closed**: no LRD-1A/B/C, no threshold changes, no exit changes, no
retuning. The locked segment remains sealed.

The only forward-looking note (not a variant of LRD-1): the lower-liquidity **down-impulse reversal**
is the single descriptive condition that was both positive and clearly above its matched-random
control. Under the standing rule it cannot be promoted from 19 trades; if pursued, it must be
specified as a **new, separately pre-registered mechanism with its own honest power plan**, not as a
tuning of LRD-1.
