# CANDIDATE 1 — HIGH-SELECTIVITY GAP-AND-GO (LEARNING ONLY)

Harness: `research/candidates/c1_gapgo.py`  ·  machine output: `data/terminal/c1_gapgo_report.json`
Sessions: **172 authorized LEARNING sessions, 2025-09-16 → 2026-05-29** (manifest
`research/framework/manifests/learning_1m.json`, stage re-checked in-process; no VALIDATION /
FINAL / SEALED session is reachable). Cost: **7 bp round trip**.

## Verdict: FAILS the pass gates — and the reason is selectivity, not cost

| variant | trades | win% | gross exp % | net exp % | PF | stop% | dayShr | symShr | gate |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| v1_baseline | 49 | 24.5 | **-0.0093** | -0.0793 | 0.421 | 63.3 | 0.493 | 0.273 | fail |
| v2_wide_gap | 60 | 30.0 | **+0.0110** | -0.0590 | 0.500 | 63.3 | 0.293 | 0.218 | fail |
| v3_tight_or | 17 | 11.8 | -0.0949 | -0.1649 | 0.041 | 82.4 | 0.923 | 0.923 | fail |
| v4_no_index | 73 | 21.9 | -0.0092 | -0.0792 | 0.381 | 67.1 | 0.346 | 0.242 | fail |
| v5_no_retest | 24 | 41.7 | **+0.1138** | **+0.0438** | 1.327 | 50.0 | 0.213 | 0.213 | fail |

**Every variant misses the ≥200-trade gate by 3–12×.** v1, v3 and v4 are *flat gross of costs*
(-0.01 to -0.09 %/trade) — the 7 bp charge is the whole loss, exactly the pattern the September
sweep showed. Only **v5 (drop the retest, buy the breakout candle)** is positive even after cost,
but it has **24 trades** and **21.3 % of profit from one day and one symbol** (gate: < 20 %),
so it is not evidence.

## Where the setups die (funnel, v1_baseline)

| stage | count |
|---|---:|
| candidate (symbol, day) pairs scanned | 112,192 |
| opening range ≤ 1.0 % | 57,192 |
| gap 0.75–1.5 % (long / short) | 2,680 / 2,211 |
| above VWAP at 09:30 | 1,207 / 1,234 |
| NIFTY 15m aligned | 809 / 782 |
| retest found | 400 / 428 |
| **taken** | **24 / 25** |

Two binding constraints, both identified *before* any result was seen:

1. **Gap band (2.6 % of candidates)** and **opening range ≤ 1.0 % (51 %)** are the declared spec,
   so they are not up for negotiation.
2. **The `entry ≤ VWAP + 1 ATR` filter is measured on 1-minute ATR.** A 1m ATR is a fraction of a
   percent, so the filter silently removes ~94 % of otherwise-valid retest entries (400 → 24).
   The spec did not name a timeframe; **1m was my choice and it dominates the funnel.** Changing it
   is a *rule change*, so it must be declared now and then frozen before VALIDATION — not tuned.

## MFE / MAE (bp, in trade direction) — for deriving the stop and target

| variant | MFE p25 | p50 | p75 | p90 | MAE p10 | p25 | p50 | p75 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| v1_baseline | 5.7 | 14.9 | 31.9 | 63.0 | -50.0 | -26.0 | -13.8 | -8.0 |
| v5_no_retest | 11.3 | 28.7 | 62.4 | 94.5 | -52.1 | -34.1 | -19.6 | -5.2 |

Median MFE is **~15 bp** against a **7 bp** round trip and a median MAE of **~-14 bp**: the
distribution has almost no room. The 1R/2R structure (median stop distance ~ 0.6 % of price) asks
for a move the median trade never produces. Even on the best variant (v5) the MAE p10 is -52 bp.

## Caveats that must not be lost

1. **NIFTY volume is zero** in this feed, so the index VWAP filter uses an **equal-weighted mean of
   typical prices**, not a real volume-weighted VWAP. Flagged in the JSON (`nifty.zero_volume: true`).
   The user's note — use a liquid futures contract for volume — is still outstanding.
2. **7 bp is a placeholder** with no historical quotes to confirm it.
3. Single within-LEARNING block, no holdout split here: with 24–73 trades a split would be noise.
4. **Nothing here touched VALIDATION or FINAL.** No rule was changed after seeing these numbers.

## Honest conclusion so far

Candidate 1, exactly as specified, cannot produce ≥ 200 non-overlapping trades on 172 LEARNING
sessions, so it cannot yield evidence either way. The raw edge (gross expectancy) is
indistinguishable from zero for three of five variants. The next decision is a *declared*,
pre-VALIDATION choice: either widen the gap universe / drop the 1m-ATR filter (both are rule
changes requiring a fresh freeze), or accept that gap-and-go is not viable on this corpus and move
to Candidate 2.
