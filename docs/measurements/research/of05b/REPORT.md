# OF05b — Autonomous ML/DL Edge Search (dense-panel split) — FINAL REPORT

**Verdict: `NO_EDGE_FOUND`. The holdout was never opened. No finalist was selected.**

Date: 2026-10-05 · Seed 20261004 · Spec sha256 `9c7e38f7436ea6e045a296d58ab513c41d2ab0e06e248705ae1289e609ded8b7`

---

## What OF05b is

OF05b is a **re-run of the frozen OF05 specification** with exactly one change: the data split.

OF05 discovered that the 1m corpus is **not** a uniform 145-session panel. Row density is
99.4% concentrated in **22 dense September sessions** (2026-08-31 … 2026-09-30, ~240k rows/day
across ~990 symbols); the other 123 sessions carry ~200 rows/day (1–2 long-history symbols).
OF05's frozen "last 29 of 145 sessions" holdout therefore swallowed all 22 dense sessions and
left only 27,913 search rows vs 5,232,508 holdout rows — the inverse of the intended 80/20.

OF05b fixes only that: it restricts to the **dense 22-session panel** and splits it
chronologically **17 search sessions (2026-08-31 … 2026-09-23) / 5 holdout sessions
(2026-09-24 … 2026-09-30)**. Every other frozen parameter (features, labels, horizons, cost,
gates, budget, early-stop, seed) is unchanged and untouched.

| | OF05 | OF05b |
|---|---|---|
| search rows | 27,913 | **4,006,903** |
| holdout rows | 5,232,508 | **1,223,945** |
| search sessions | 123 (sparse) | **17 (dense)** |
| holdout sessions | 29 (all dense) | **5 (dense)** |

Neither spec, nor any other frozen parameter, was changed during the search.

---

## Data & integrity

- **Search dataset:** `research/of05b/data/dataset.npz` — 4,006,903 rows, 17 sessions, ~990 symbols.
- **Holdout dataset:** `research/of05b/holdout/data/dataset.npz` — 1,223,945 rows,
  sha256 `08b89d6325ce2c7f79c8f03c2da24762bf5d254d536fff7e24f1cd6a830dd388`.
- **Holdout access log** (`research/of05b/holdout/access.log`) contains **only the `BUILD_WRITE`
  event**. There is no `READ`. **The holdout was never opened.**
- **Leakage / sanity tests (§7) — ALL PASS:** `label_shuffle_pass`, `time_shift_pass`,
  `feature_audit_pass`, `cross_session_reset_pass`, `reproducibility_pass` all `true`
  (`research/of05b/leakage_results.json`). Real-horizon net −6.94 bp; label-shuffled −9.84 bp;
  time-shifted −6.82 bp.
- **Frozen production hashes re-verified unchanged after the run:**

  | file | sha256[0:16] | expected |
  |---|---|---|
  | `strategies/orderFlow.js` | `90471e9ae616cd62` | `90471e9ae616cd62` ✅ |
  | `strategy-core/tradePlanner.js` | `7a311fe0bc97b1d7` | `7a311fe0bc97b1d7` ✅ |
  | `backtest/follow.js` | `e4753e0fe896dd02` | `e4753e0fe896dd02` ✅ |
  | `research/candidateGate.js` | `c4037412deff0b14` | `c4037412deff0b14` ✅ |

---

## Mandatory baselines (OOF, cost 7 bp)

| baseline | 5 m | 15 m | 30 m |
|---|---|---|---|
| no-trade | 0.000 bp | 0.000 bp | 0.000 bp |
| OF04 predicate proxy (distLo20/distHi20) | −7.055 bp | −7.052 bp | −7.076 bp |
| 3-feature logistic | −6.928 bp | −6.883 bp | −6.723 bp |

The trivial no-trade baseline (0.000 bp) is the benchmark any model must beat. Every mandatory
baseline is negative at 7 bp.

---

## Search — actual results (300-trial global budget; halted by the frozen early-stop)

- Registry `research/of05b/registry.jsonl` (append-only): **100 rows, 95 unique trial ids**,
  max id 100. (5 duplicated ids are an artifact of two search processes briefly running
  concurrently in an earlier session; they are byte-identical re-evaluations.)
- **81 valid OOF trials**, **19 errored** trials (10 × `l2_logistic/regression`,
  9 × `ridge/classification` — estimator/task mismatches from the sampler; they consumed budget
  but produced no result).
- **Trials with net > 0 at 7 bp: `0`.**

### Frozen early-stop rule fired at trial 100

> if best out-of-fold net expectancy for a horizon is ≤ 0 at 7bp after 100 trials, stop that horizon

```
EARLY-STOP horizon 5m  at trial 100: best OOF net = -2.5666 bp <= 0
EARLY-STOP horizon 15m at trial 100: best OOF net = -6.2101 bp <= 0
EARLY-STOP horizon 30m at trial 100: best OOF net = -4.9417 bp <= 0
all horizons early-stopped (best OOF net <= 0 at 7bp); halting search
```

All three horizons stopped → the search halted at **trial 100**, not 300. This is the frozen
rule, applied exactly as written.

### Best model per horizon (OOF, primary cost 7 bp)

*`gross` in the registry is the unsigned mean gross; the directional (signed) edge is
`net_expectancy_bp + 7`.*

| horizon | best trial | model | trades | win | gross PF | net PF @7bp | **net exp @7bp** | signed edge | CI95 | pos-session frac |
|---|---|---|---|---|---|---|---|---|---|---|
| 5 m | t61 | ridge / regression | 4,153 | 43.7% | 1.051 | 0.921 | **−2.567 bp** | +4.433 bp | [−5.88, +0.49] | 0.23 |
| 15 m | t74 | ridge / regression | 43,520 | 43.3% | 1.085 | 0.804 | **−6.210 bp** | +0.790 bp | [−9.20, −2.57] | 0.15 |
| 30 m | t23 | ridge / regression | 216,832 | 45.4% | 1.087 | 0.834 | **−4.942 bp** | +2.058 bp | [−10.27, +2.48] | 0.08 |

Mean net expectancy by family (valid trials):

| family | n | mean net exp@7bp | best net exp@7bp |
|---|---|---|---|
| ridge | 9 | −3.933 bp | −2.567 bp |
| lightgbm | 21 | −6.359 bp | −5.263 bp |
| xgboost | 23 | −6.568 bp | −5.485 bp |
| mlp | 13 | −6.684 bp | −5.377 bp |
| l2_logistic | 15 | −7.352 bp | −6.957 bp |

Best *unsigned* gross roots (edge before cost, magnitudes only): t74 15m +2.311 bp,
t98 30m +2.291 bp, t42 15m +2.287 bp, t83 5m (lightgbm) +2.142 bp.

### Baseline comparison

The best OOF model (5 m, t61, −2.567 bp) **beats the 3-feature logistic baseline (−6.928 bp) by
~4.4 bp**, but it is still **net-negative**, its 95% CI crosses zero, only 23% of sessions are
positive, and it trades only 4,153 times. It therefore fails gate 1 and gate 4, and cannot be a
finalist.

---

## Gate evaluation (finalist selection — OOF only)

No trial clears the mandatory entry gates, so no finalist was carried to the holdout.

| gate | requirement | result |
|---|---|---|
| **g1** | net > 0 at 7 bp **AND** > 0 at 10 bp | **FAIL** — 0 of 100 trials; best is −2.567 bp @7bp (−5.567 bp @10bp) |
| g2 | session-block bootstrap CI lower bound > 0 | **FAIL** — best 5m CI [−5.88, +0.49] |
| g4 | ≥60% sessions net-positive and ≤30% PnL from one symbol/day | **FAIL** — best pos-session frac 0.23 |
| g5 | beats baselines beyond bootstrap noise | partially beats logreg3, but not net-positive |
| g3 / g6 / g7 | deflated Sharpe / capacity / holdout gates 1,2,4 | not reached — no candidate survived g1 |

**Because gate 1 failed on out-of-fold data, the frozen protocol forbids opening the holdout.
It remains sealed (`access.log` = BUILD_WRITE only).**

### Cost sensitivity (frozen: 3 / 7 / 10 bp)

Even at the optimistic 3 bp floor, only the 5 m ridge edge (+4.433 bp) would be net-positive
(+1.433 bp). At the primary 7 bp every horizon is negative, and at 10 bp all are worse. Realistic
round-trip cost from `angelone/charges.js` is ≈12.15 bp @₹50k, ≈8.17 bp @₹1L, ≈6.17 bp @₹2L,
≈5.17 bp @₹4L, so the primary 7 bp is already generous at small notional.

---

## Why there is no edge (consistent, multi-family)

Across 81 valid trials spanning ridge / lightgbm / xgboost / mlp / logistic, regression and
classification, and three horizons, the **signed directional edge tops out at ~4.4 bp at 5 m**
and is **≤2.1 bp at 15/30 m**, with confidence intervals that include zero and low
session-positivity. The mandatory cost of 7 bp therefore exceeds any gross signal the frozen
feature set and label definition can extract. This is the same conclusion OF05 reached, now on a
**correct, dense-panel 80/20 split** — so the OF05 negative is confirmed rather than being an
artifact of the degenerate split.

---

## Execution-model caveats (unchanged, stated up front in the spec)

- **No bid/ask quote data exists** in `data/`. Tick tape keys are `{t,s,p,q,v,bq,sq}` — `p` is
  last traded price; `bq`/`sq` are quantities, not prices. Execution is modelled as
  **LAST PRICE + per-symbol Corwin–Schultz half-spread estimate**.
- Statutory + brokerage cost from `angelone/charges.js` (Angel One intraday equity card,
  Aug-2026). Spread estimate is derived, not observed.
- All results are therefore "execution model estimated", not quote-accurate fills.

## Harness notes (engineering, not spec)

- Metric aggregation in `of05lib.metrics_from_net` was vectorised (identical values, verified by
  equivalence test) — reduced the slowest trial from ~365 s to ~45 s. No frozen parameter touched.
- 19/100 trials hit estimator/task pairing errors; the sampler should exclude
  `(l2_logistic|ridge|mlp-linear, classification/regression)` mismatches in future specs.

## What was NOT done (per instructions)

- Did **not** tune toward PF 1.6 or 73% win rate.
- Did **not** add features or filters after seeing results.
- Did **not** change costs, horizons, or the 300-trial budget.
- Did **not** open the holdout early (or at all).
- Did **not** modify OF04, OF01/OF03, Phase 5A, or production code.

## Verdict

**`NO_EDGE_FOUND`** for OF05b. Frozen production behaviour is untouched. Live testing is not
warranted on this basis and remains gated as agreed.
