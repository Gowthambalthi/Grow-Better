# OF05 — Final Report

**Output: `NO_EDGE_FOUND`.**

Frozen spec: [SPEC.md](SPEC.md) (`44397a50…f10e7`). All parameters, costs, horizons and gates were
frozen before any data was loaded and were not changed.

---

## 1. What ran, in order (SPEC §11)

| step | status | result |
|---|---|---|
| 1. hashes + `research/of05/` + freeze spec | ✅ | `90471e9ae616cd62` / `7a311fe0bc97b1d7` / `e4753e0fe896dd02` / `c4037412deff0b14` |
| 2. pre-flight (quotes, cost, limitations) | ✅ | no quote data; cost itemized; limitations recorded ([PREFLIGHT.md](PREFLIGHT.md)) |
| 3. holdout manifest + isolation | ✅ | 29 of 145 sessions, `2026-08-20`…`2026-09-30` |
| 4. loader / labels / purged walk-forward | ✅ | `build_dataset.py`, `of05lib.py` |
| 4b. §7 leakage tests | ✅ | **ALL PASS** (see §3) |
| 5. baselines | ✅ | see §2 |
| 6. search, global budget | ✅ | **100 trials**, halted by the early-stop rule |
| 7. registry | ✅ | `registry.jsonl` (append-only, 100 rows) |
| 8. finalist | ✅ | **none** — no trial passed gate 1 |
| 9. holdout | **NOT OPENED** | no finalist qualified; `holdout/access.log` has no READ entry |
| 10. report | ✅ | this file |

## 2. Baselines (out-of-fold, search set, cost 7 bp)

| baseline | 5 m | 15 m | 30 m |
|---|---|---|---|
| no-trade | 0.000 bp | 0.000 bp | 0.000 bp |
| OF04 predicate (proxy: `distLo20`/`distHi20`) | −7.94 bp · PF 0.44 · win 32.8% | −9.68 bp · PF 0.56 · win 36.5% | −12.43 bp · PF 0.58 · win 37.8% |
| logistic on 3 features | −5.94 bp · PF 0.53 · win 37.5% | −3.66 bp · PF 0.79 · win 45.4% | **+0.30 bp** · PF 1.01 · win 50.5% |

## 3. §7 leakage / sanity tests — **ALL PASS**

| test | result |
|---|---|
| label shuffle within session | PASS — shuffled net −0.77 bp (no skill) |
| time shift (+1 bar) | PASS — −8.15 bp vs aligned −8.37 bp (within noise) |
| feature audit (causal probe) | PASS — earlier rows unchanged when a future bar is mutated |
| cross-session reset | PASS — fresh-session rows are NaN |
| reproducibility | PASS — identical predictions for a fixed seed |

## 4. Search — 100 trials (early-stop), global budget 300

Every trial evaluated on the outer folds at 7 bp; the append-only registry holds all 100 rows
(`registry.jsonl`). **No trial reached positive net expectancy**, so the early-stop rule fired at
trial 100 for every horizon and the search halted (SPEC §6).

**Best out-of-fold net expectancy per horizon (7 bp):**

| horizon | best OOF net expectancy | best net PF | positive-net trials |
|---|---|---|---|
| 5 m | **−6.03 bp** | < 1 | 0 |
| 15 m | **−4.70 bp** | < 1 | 0 |
| 30 m | **−2.96 bp** | < 1 | 0 |

Representative rows (full registry): trial 25 `l2_logistic 30m` −3.38 bp PF 0.86 win 47.9%;
trial 50 `xgboost 15m` −9.34 bp PF 0.58 win 39.8%; trial 75 `lightgbm 30m` −6.66 bp PF 0.75 win 44.8%.

**Gate 1 (net expectancy > 0 at 7 bp) fails for every horizon ⇒ no finalist ⇒ holdout not opened.**

## 5. Scalp diagnostic (spec §4)

Scalp has only **4 sessions** (`2026-09-28`…`2026-10-01`). Per spec it is **diagnostic research
only**: no pass/fail gates, no validation claim. Report: **insufficient sessions.**

## 6. Critical limitation — the frozen session split is degenerate on this corpus

This dominates the result and must be stated plainly.

The 1-minute corpus is **not** a uniform 145-session panel. Its row density is **99.4% concentrated
in 22 sessions** (`2026-08-31`…`2026-09-30`, ≈ 240k rows/day across ~990 symbols); the other 123
sessions carry ≈ 200 rows/day each (≈ 1–2 long-history symbols).

Because the frozen holdout is the **last 29 sessions** (`2026-08-20`…`2026-09-30`), it swallowed all
22 dense sessions:

| split | sessions | rows |
|---|---|---|
| search | 116 | **27,913** |
| holdout (locked) | 29 | **5,232,508** |

So the search trained on ~0.5% of the data, and the "holdout" is 99.5% of it — the inverse of the
spec's assumed ~80/20. The baseline and search numbers above are therefore **dominated by
insufficient effective search data**, and the negative result is not a clean test of the ML
hypothesis.

**Consequence:** a valid OF05 test needs a split appropriate to the corpus (e.g. a chronological
80/20 split *of the dense panel*). Because the spec forbids changing parameters after the first
trial, that must be a **new pre-registered spec** (SPEC §13), not a change to this one.

## 7. Verdict

- **`NO_EDGE_FOUND`** — 100 trials, early-stopped, zero positive-net configurations; gates not passed.
- Holdout **not opened**; nothing promoted; no live path touched.
- Production hashes unchanged; OF04, OF01/OF03 and Phase 5A untouched.
