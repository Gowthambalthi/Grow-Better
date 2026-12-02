# SC BATCH 1 — 20 FIXED SCALPING MECHANISMS (FROZEN)

Normal NSE cash equities only. No futures/options/ETFs/SME/T2T. No production, OR1, earlier engines
or frozen strategies are modified. No plan is modified after execution; no 21st plan is added.

## Standing rules (frozen for all 20)

1. **Universe (PIT):** trailing **5 prior sessions**, min **5** history; trailing-5-session average
   daily turnover **>= ₹25 Cr**; price **>= ₹100**; **>= 16 of the last 20** 1m bars with nonzero
   volume. Skip stale bars (zero volume or `o=h=l=c`). Dense panel only; sparse sessions excluded.
   Report eligible symbol count per session.
2. **Costs:** 7 bp primary all-in incl. slippage; sensitivity 3 / 10 bp. Zero-cost is never a decision.
3. **Data:** execution on 1m; context from 5m/15m. HTF uses completed bars only. `ROC(n)` = rolling
   n-bar ROC on 1m closes unless stated. Session VWAP from 09:15 on typical price × volume. NIFTY 1m
   is the benchmark. The 4 tick-tape days are **not** used for any decision.
4. **Causality/state:** features available at decision time; baselines use same-session bars only;
   no signal until 20 session bars exist (earliest ~09:35); state resets each session. Gap plans
   (SC14/SC15) may use prior-session close/volume.
5. **Execution:** signal/trigger confirmed on a **completed** bar; "break of X" = completed close
   beyond X; entry = **next 1m bar open**; window **09:35–14:45** except SC14 (09:25–10:15) and
   SC15 (09:30–10:30); one position per symbol per plan; **5-bar cooldown** after exit; stops/targets
   on 1m high/low, **stop assumed first** on a tie; gap-through fills at bar open; **max-risk cap:
   reject stop distance > 1.0% of entry**; record stop distance in ₹, %, bp, R.
6. **Target/stop/time:** primary target **1.0R**; diagnostic reach 0.25/0.50/0.75/1.0/1.5R; stop per
   plan; **time stop 10 bars** (exit at 10th bar close). **Preflight kill:** if the median
   stop distance < **25 bp**, close as **FAIL (PREFLIGHT)** without backtest. Also report signal
   fire rate per symbol-session; > **2%** of eligible symbol-bars = a state, flagged.
7. **Split:** sort usable sessions, first **70% = development**, last **30% = locked**. Boundary
   fixed before any run. **Batch 1 never reads the locked sessions.**
8. **Statistics (dev):** trades · win rate · gross PF · net PF · gross & net expectancy (bp and R) ·
   avg win/loss · max drawdown · positive-session % · unique symbols · top-10-trade share of gross
   profit · top-symbol share of net profit · MAE/MFE in R · holding time · 3/7/10 bp sensitivity ·
   session-clustered bootstrap CI · NIFTY-beta & residual expectancy · NIFTY up/down day · matched-random
   control (same symbol-sessions/direction/stop-geometry; should be ≈ −cost).
9. **Budget:** **N = 20 primary trials** (one per plan). Reach rates and cost sensitivities are not
   trials. Every run logged append-only. No parameter search; no unregistered variants.
10. **Verdicts (dev):** PASS requires ≥150 trades, ≥10 sessions with trades, ≥60 unique symbols,
    net exp > 0 at 7 **and** 10 bp, net PF@7 ≥ 1.15, Holm-adjusted session-clustered one-sided
    p < 0.10, ≥55% sessions net-positive, beta-residual > 0 **and** above matched-random,
    top-10 ≤ 40% gross profit, top symbol ≤ 10% net profit, no leakage failure.
    INCONCLUSIVE = net exp > 0 @7bp and net PF ≥ 1.05 with positive beta-residual and no
    concentration failure, failing PASS only on sample size / session count / significance.
    FAIL = everything else (incl. preflight kills).
11. **Leakage checks:** entry shifted +1 bar must not improve; no feature after decision time; no
    cross-session state; fixed-seed reproducibility.
12. **Stage 2:** shortlist ≤ 3–5 (PASS + power-limited INCONCLUSIVE), ranked by net expectancy,
    robustness, cost sensitivity (not win rate). One run on the locked segment, Holm-corrected.
    <50 locked trades → INCONCLUSIVE → forward shadow. Stage-2 FAIL = CLOSE; PASS = shadow candidate,
    never automatic live trading.
13. **No complexity reward;** report by family: extension fade, failed breakout, impulse pullback,
    compression breakout, gap.

## Plan registry (frozen)

| id | name | family | dir |
|---|---|---|---|
| SC01 | High-Volume Extension → ROC Exhaustion → Rejection | extension fade | SHORT |
| SC02 | Volume Climax → VWAP Snapback | extension fade | SHORT |
| SC03 | VWAP Undercut → Reclaim | extension fade | LONG |
| SC04 | First Pullback After Volume Impulse | impulse pullback | LONG |
| SC05 | High-Volume Compression Breakout | compression breakout | LONG |
| SC06 | Compression Breakout After ATR Contraction | compression breakout | LONG |
| SC07 | Three-Bar Bull Staircase → Micro Pullback | impulse pullback | LONG |
| SC08 | Relative Strength vs NIFTY → Pullback | impulse pullback | LONG |
| SC09 | Relative Weakness vs NIFTY → Pullback | impulse pullback | SHORT |
| SC10 | 5m Displacement → 1m Retracement Entry | impulse pullback | LONG |
| SC11 | 5m Downside Displacement → 1m Rejection | impulse pullback | SHORT |
| SC12 | NR3 Compression → Volume Break | compression breakout | LONG |
| SC13 | NR3 Compression → Volume Break | compression breakout | SHORT |
| SC14 | Gap-and-Go Continuation | gap | LONG |
| SC15 | Gap-Down Reclaim | gap | LONG |
| SC16 | Failed Micro-Range Break → Reclaim | failed breakout | SHORT |
| SC17 | Failed Micro-Range Break → Reclaim | failed breakout | LONG |
| SC18 | ROC Divergence at New High | extension fade | SHORT |
| SC19 | ROC Divergence at New Low | extension fade | LONG |
| SC20 | VWAP Trend Pullback After Volume Expansion | impulse pullback | LONG |

Full setups/triggers/stops are implemented exactly as specified in the user's Batch-1 definition and
encoded in `sc_engine.py`. Any place the implementation must interpret an ambiguous phrase is listed
in the report's *implementation notes*, never silently changed.
