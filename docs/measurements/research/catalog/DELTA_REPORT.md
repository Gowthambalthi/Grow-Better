# DELTA SWEEP — REPORT

**VERDICT: DELTA FAIL — no cell survives the family-wide max-T. Shortlist empty.**

One frozen batch of **15 previously untested** mechanisms (see [DELTA_PREREGISTRATION.md](DELTA_PREREGISTRATION.md)),
on the 12 dev sessions. Normal NSE cash equities only; the locked five `2026-09-24 … 2026-09-30`
**were not read**. Cost 7 bp primary (3/10 sensitivity). No threshold, window, direction or exit was
changed after the run.

Artifacts: [results.json](results.json) · [cell_registry.jsonl](cell_registry.jsonl) ·
[maxT_null.json](maxT_null.json) · [session_returns.json](session_returns.json) ·
[delta_engine.py](delta_engine.py) · [run.log](run.log)

## Why a delta at all

The world-strategy catalogue already exists and every row is negative net at 0.10% round-trip
(see [EXISTING_SWEEP_AUDIT.md](EXISTING_SWEEP_AUDIT.md)); its harness is no longer in the tree, so it
cannot be re-run. Rather than repeat it, this batch tests only mechanisms with **no prior test** —
[WORLD_STRATEGY_CATALOG.md](WORLD_STRATEGY_CATALOG.md) proves the delta is 15 and nothing else.

## Results (15 cells, all testable)

| Cell | Fam | Trades | Sess | Gross bp | **Net7** | Net10 | Win% | Session t | Beta | Resid | adj p |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| CPR_fade | D3 | 5,453 | 12 | +16.22 | **+9.22** | +6.22 | 52 | +0.637 | 0.29 | +11.5 | 0.966 |
| MACD_cross | D1 | 5,946 | 12 | +10.87 | **+3.87** | +0.87 | 50 | +0.252 | −0.02 | +1.8 | 0.999 |
| ADX_trend | D1 | 5,924 | 12 | +7.18 | +0.18 | −2.82 | 46 | −0.053 | 0.10 | +1.3 | 1.000 |
| ENGULF_revert | D4 | 5,415 | 12 | +6.57 | −0.43 | −3.43 | 47 | −0.093 | 0.16 | +1.9 | 1.000 |
| STOCH_revert | D1 | 5,947 | 12 | +6.20 | −0.80 | −3.80 | 47 | −0.480 | 0.16 | −1.9 | 1.000 |
| DONCHIAN_break | D2 | 5,948 | 12 | +3.14 | −3.86 | −6.86 | 46 | −1.131 | −0.11 | −5.1 | 1.000 |
| OPENDRIVE_mom | D5 | 2,919 | 11 | +1.07 | −5.93 | −8.93 | 45 | −1.289 | −0.24 | −10.6 | 1.000 |
| POC_revert | D3 | 5,558 | 12 | −0.76 | −7.76 | −10.76 | 45 | −3.443 | 0.05 | −7.3 | 1.000 |
| VWAP_band_break | D2 | 4,585 | 12 | −0.93 | −7.93 | −10.93 | 42 | −2.177 | −0.08 | −8.2 | 1.000 |
| INSIDE_break | D4 | 5,948 | 12 | −3.05 | −10.05 | −13.05 | 44 | −3.018 | −0.04 | −11.1 | 1.000 |
| MTF_align | D5 | 5,948 | 12 | −5.13 | −12.13 | −15.13 | 45 | −1.856 | −0.09 | −11.6 | 1.000 |
| KELTNER_break | D2 | 5,945 | 12 | −6.46 | −13.46 | −16.46 | 43 | −1.375 | −0.16 | −13.5 | 1.000 |
| PIVOT_break | D3 | 3,070 | 12 | −7.96 | −14.96 | −17.96 | 39 | −2.212 | −0.16 | −17.8 | 1.000 |
| LATEDAY_revert | D5 | 244 | 12 | −12.92 | −19.92 | −22.92 | 45 | −3.249 | 0.01 | −20.0 | 1.000 |
| RSI2_revert | D1 | 5,949 | 12 | −18.14 | −25.14 | −28.14 | 43 | −2.397 | 0.42 | −20.5 | 1.000 |

## Max-T (family-wide)

| Statistic | Value |
|---|--:|
| B | 5,000 |
| Null max-t p50 | 1.569 |
| Null max-t p90 | 2.510 |
| **Null max-t p95 (FWER threshold)** | **2.838** |
| Best observed session t | **0.637** (cell CPR_fade) |
| Verdict | **DELTA FAIL** |
| Shortlist | **empty** |

The best observed session t (0.637) is below even the **null median** (1.569): after accounting for
searching 15 cells, nothing is separable from noise. No cell has adjusted p < 0.10.

## Reading

- **7 of 15 are gross-positive; only 3 are net-positive at 7 bp, 2 at 10 bp.** The gross/net gap is the
  cost wall again: e.g. CPR_fade earns +16.2 bp gross and keeps +9.2 bp at 7 bp, but its per-session
  variance is large enough that the session t is 0.64.
- **CPR_fade (Camarilla H3/L3 fade) is the top row and the only one that also survives the beta test**
  (residual +11.5 bp, beta 0.29). It is a **lead, not a finding** — adjusted p 0.966, one cell of
  fifteen, on the sessions that found it.
- **MACD_cross** is the only other net10-positive cell (+0.87 bp) — indistinguishable from zero.
- The classic breakout/trend families (Keltner, Pivot, Donchian, MTF alignment) and RSI(2) reversion
  are the worst rows, consistent with the earlier program: **1-minute OHLCV has no directional edge to
  pay a 7 bp round trip.**
- Four cells have a positive beta-residual (CPR_fade, ENGULF_revert, MACD_cross, ADX_trend), but every
  session t is within ±0.64 of zero, so none is more than a descriptive trace.

## Process — the gates did their job

Both required pre-run gates passed, and the signal unit test **caught a real bug before the run**:
the new engine compared a minute-of-day (`585`) against a bar index, so several cells silently scanned
an empty range. `test_delta_signals.py` failed, the fix routed the threshold through
`levels.bar_index_at_or_after()`, and the tests then passed. That is the third occurrence of this bug
class in the program and the first one caught by a **test** rather than a manual check.

```
python research/lib/test_levels.py            -> SELFTEST: ALL PASS (11 tests)      exit 0
python research/catalog/test_delta_signals.py -> DELTA SELFTEST: ALL PASS (8 tests) exit 0
python research/catalog/verdict_selftest.py   -> SELFTEST: ALL PASS                  exit 0
   (known NULL -> FAIL best_t 1.079 < p95 3.122; known EDGE -> PASS best_t 4.037, adj 0.002)
```

## Limitations

- **Small sample by construction**: 12 dev sessions. The delta screen can only detect a large effect;
  a FAIL is "nothing large here", not "these mechanisms are worthless".
- The existing 31-row catalogue **cannot be reproduced locally** (its harness is absent) — the audit is
  data-only.
- The descriptive beta-residual was added to `delta_engine.py` after the first pass (the engine now
  emits the field the pre-registration declared); **cell definitions were untouched** and the verdict
  is byte-identical (best_t 0.637, p95 2.838).
- Order-flow and event mechanisms (families 9, 12) remain untested and are **not** claimed — they need
  the tick / order-book capture that does not exist yet.

## Verdict

**DELTA FAIL.** No cell clears the family-wide threshold; shortlist empty. The one lead (CPR_fade) may
be pre-registered on **fresh sessions only**; "improving" it on these sessions would be fitting noise.
