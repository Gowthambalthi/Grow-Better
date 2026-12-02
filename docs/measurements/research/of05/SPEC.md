# OF05 — Autonomous ML/DL Edge Search (FINAL SPEC — FROZEN)

**Status: FROZEN.** Machine-readable frozen parameters: [spec.json](spec.json).
**Frozen hash (sha256 of spec.json):** `44397a50218eee6a66196fd6ddbb36741af91103e3cbcc38308367e5036f10e7`
(recorded in [spec.sha256](spec.sha256)). Nothing in this spec may change after the first trial.

**Question being answered:** Do the existing causal features contain enough extra information to
separate profitable directional situations from noise, after full realistic costs?

**Default output: `NO_EDGE_FOUND`.** A mechanism is reported only if every gate in section 8 passes.

---

## 0. Hard rules
1. Read-only research. Do not touch production, OF01/OF03, Phase 5A, server.js, or any live-signal
   path. Verify the four frozen hashes before and after the run (orderFlow.js, tradePlanner.js,
   follow.js, candidateGate.js).
2. Do not modify existing research files. All new code goes in `research/of05/`.
   *(Note: the failed OF04 research chain was relocated to `research/_archive/of04/` per user
   instruction before OF05 began; that is an archive move, not a research modification.)*
3. The trial budget, horizons, costs, and gates are frozen in this spec file before any data is
   loaded. Nothing in this spec may be changed after the first trial.
4. No "one more try", no rescue attempts, no post-hoc filters.

## 1. Pre-flight (before any modeling)
1. **Check whether bid/ask quote data exists. Write down the result.**
   - If yes: entry is at the opposite side of the quote (buy at ask, sell at bid).
   - If no: use last price plus a documented per-symbol half-spread estimate, and mark every result
     "execution model estimated" in the final report.
2. Itemize the cost model: STT, exchange charges, stamp duty, GST, brokerage, spread, slippage.
   Primary all-in = 7 bp, sensitivity at 3 and 10 bp. Record the source of each component.
3. Record the known limitations in the report: universe snapshot dated 2026-09-30 applied backward
   (not true historical membership), and the sample sizes per track.

→ Result: **NO quote data exists** (see [PREFLIGHT.md](PREFLIGHT.md)). Execution model is
"LAST PRICE + PER-SYMBOL HALF-SPREAD ESTIMATE"; every OF05 result is marked
*"execution model estimated."*

## 2. Target definition (fixed)
- Label: net return in bps after full cost, entering at the next tradable price after the signal,
  exiting at a fixed horizon H.
- Horizons (fixed): scalp {10s, 30s, 60s}, intraday {5m, 15m, 30m}.
- Two tasks per horizon: (a) direction classification (up / down / no-trade, by net-of-cost sign)
  and (b) net-return regression.
- Magnitude-only models are rejected. The model must predict direction after cost.

## 3. Features (fixed library, no runtime feature search)
Causal features only (every input timestamp ≤ signal time):
- Distance to rolling high/low at multiple lookbacks, normalized by recent range or ATR.
- Returns over disjoint windows (never nested ones such as ROC20 ⊃ ROC10).
- Realized volatility, tick rate, turnover/volume imbalance, spread proxy.
- Time of day, session-relative position, day-so-far range position.
- Existing order-flow outputs (read only, never modified).

All normalization statistics are fit on training folds only.

## 4. Data splits
- Chronological only. No random shuffling.
- **Locked holdout:** the last 20% of intraday sessions (29 of 145).
  - Create `holdout/session_ids.json` and move the holdout data to a separate directory with
    restricted permissions, a stored hash manifest, and an access log.
  - The search process and data loader must have no read access to it: no labels, no returns, no
    feature distributions, no examples.
  - Only the final evaluation step may open it, exactly once.
- Remaining data: nested walk-forward. Outer folds for evaluation, inner folds for hyperparameters.
- Purge training rows whose label window overlaps the test window, and embargo at least H after each
  boundary.
- **Scalp status:** only 4 sessions exist. Scalp is **diagnostic research only**. Report descriptive
  statistics and "insufficient sessions." Do not report scalp pass/fail gates, and no scalp model may
  be called validated or ready for unseen deployment until enough additional unseen scalp sessions
  exist.

## 5. Model families (fixed list)
1. Baselines (mandatory): no-trade, the OF04 predicate alone, logistic regression on 3 features.
2. Linear: L2 logistic / ridge.
3. Trees: LightGBM or XGBoost with shallow depth caps.
4. Small nets: MLP (≤ 2 hidden layers), optionally 1D-CNN or GRU on the last K ticks/bars.

No transformers, stacking, or ensembles of ensembles.

## 6. Trial budget (global)
- **300 TOTAL trials across everything:** all families, horizons, tracks, and tasks. Not 300 per
  track or per horizon.
- One trial = one (model family, hyperparameter set, horizon, task) configuration evaluated on the
  outer folds. Inner-loop hyperparameter evaluations also increment N.
- Every trial writes one row to an **append-only registry** (config, features, seed, metrics,
  timestamp). N must be auditable from the registry. Deleting or overwriting rows is forbidden.
- Hyperparameters: seeded random search within fixed ranges declared now (see `spec.json`).
- At N = 300, stop immediately.
- Early-stop rule (budget protection, not tuning): if the best out-of-fold net expectancy for a
  horizon is ≤ 0 at 7 bp after 100 trials, stop spending trials on that horizon.

## 7. Sanity and leakage tests (must pass before any result is trusted)
1. **Label shuffle** within session: net expectancy must collapse to about −cost. If not, there is
   leakage.
2. **Time shift:** shift features forward one bar. Performance should drop or vanish. If it improves,
   stop and fix.
3. **Feature audit:** assert every feature uses timestamps ≤ signal time.
4. **Cross-session reset:** indicator state resets at each session start.
5. **Reproducibility:** the same seed reproduces the same metrics.

## 8. Pass gates (all must hold out-of-fold, then on the holdout)
1. Net expectancy > 0 at 7 bp, and still > 0 at 10 bp.
2. Block-bootstrap (by session) 95% CI lower bound > 0.
3. Deflated Sharpe ratio, using the true N from the registry, > 0.95.
4. At least 60% of sessions net-positive, and no more than 30% of PnL from any single symbol or
   single day.
5. Beats the baselines by more than bootstrap noise. If the 3-feature logistic matches the complex
   model, report the simple model.
6. Realistic execution: one position at a time per symbol, horizon-length cooldown, capacity check
   against turnover, and at least 500 independent trades.
7. Holdout evaluation uses gates 1, 2, and 4 with frozen parameters.

## 9. Finalist and holdout procedure
- Select **one** finalist, by out-of-fold results only: the best model that also beats the simple
  baseline.
- Open the holdout once. No retraining, no parameter or feature changes, no second run.
- Interpretation of results:
  - **Holdout fail → reject (`NO_EDGE_FOUND`).** Note in the report that about 29 sessions has
    limited power against a 1–3 bp effect.
  - **Holdout pass on a marginal result → only earns the 10-session then 20-session unseen
    validation, candidate frozen throughout.** It does not earn deployment.

## 10. Interpretation rule
Feature importance and partial dependence may be produced only after the finalist is frozen, and only
to explain it. They must never be used to add or remove features, change thresholds, change
architecture, or rerun the search. Any such change is a new trial counted against the 300.

## 11. Execution order
1. Verify the production hashes. Create `research/of05/` and freeze the spec file (N = 300,
   horizons, costs, gates). ✅
2. Run the pre-flight checks (quote data, cost itemization, limitations). ✅
3. Create the holdout manifest and isolate the holdout data. ✅ (manifest) / ⏳ (data isolation at
   dataset-build time)
4. Build the loader, label generator, and purged walk-forward splitter. Run the section 7 tests on a
   dummy model.
5. Run the baselines and record the numbers.
6. Run the search within the global budget, logging every trial.
7. Pick one finalist. Open the holdout once.
8. Re-verify the production hashes. Write the report.

## 12. Required output
- **If a finalist passes everything:** the frozen model artifact, feature list, a one-page mechanism
  description, trade-level results, the full registry, and the 10/20-unseen-session validation plan.
- **Otherwise:** the trial count, the best out-of-fold result, which gates failed and why, the scalp
  diagnostic summary, and `NO_EDGE_FOUND`. No "close call" suggestions.

## 13. If NO_EDGE_FOUND
Do not iterate on this equity setup. Any follow-up, such as NIFTY futures with lower friction or
longer horizons, must be a new pre-registered spec with its own frozen definition, cost model, and
unseen-session plan.

---

*Expectation to keep in mind: the gross effect found so far is 1–3 bp against about 7 bp of
friction, so `NO_EDGE_FOUND` is the most likely outcome. That would still be a useful result, because
it closes this setup and justifies moving to a different instrument.*
