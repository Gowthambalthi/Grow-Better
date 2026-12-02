# FAMILY BATCH 1 — families 1, 2, 3, 11
## Opening/gap · Levels · VWAP · Time-of-day / India-specific

**VERDICT: FAMILY FAIL — no cell survives the family-wide max-T correction. Shortlist empty.**

One frozen batch of pre-declared cells on the 12 dev sessions. Normal NSE cash equities only; locked
sessions `2026-09-24 … 2026-09-30` **not read**. Cost 7 bp primary (3/10 sensitivity). No threshold,
exit or direction changed after the run.

Artifacts: [results.json](results.json) · [cell_registry.jsonl](cell_registry.jsonl) ·
[maxT_null.json](maxT_null.json) · [family_summary.json](family_summary.json) ·
[fam_engine.py](fam_engine.py) · [run.log](run.log)

## Frozen design

- PIT universe: trailing-5-session turnover ≥ ₹25 Cr, price ≥ ₹100, ≥16/20 nonzero 1m bars; ETF/index excluded.
- Entry = next 1m open after the completed signal bar. One signal per cell per symbol-session.
- **Exit:** families 1/2/3 = close of the **60th** 1m bar after entry (signal requires 60 bars to remain);
  family 11 (late-session) = **session close**. Horizons are part of each cell's frozen definition.
- Session-level inference; family-wide **max-T** across all testable cells (B = 5,000, shared session
  resample + shared sign flip, per-cell recentring).
- Testable = ≥150 trades and ≥10 sessions.

## Results (21 cells; 20 testable, 1 untestable)

| Cell | Fam | Trades | Sess | Syms | Gross bp | **Net7** | Net10 | Win% | adj p |
|---|---:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| GAP_fade | 1 | 1,016 | 12 | 506 | +13.83 | **+6.83** | +3.83 | 51 | 1.000 |
| LATE_break | 2 | 1,019 | 12 | 527 | +12.36 | **+5.36** | +2.36 | 48 | 1.000 |
| LUNCH_break | 11 | 5,140 | 12 | 698 | +12.15 | **+5.15** | +2.15 | 47 | 0.965 |
| PDL_fail | 2 | 2,060 | 12 | 634 | +10.68 | **+3.68** | +0.68 | 47 | 1.000 |
| VWAP_snapback | 3 | 3,406 | 12 | 654 | +9.12 | +2.12 | −0.88 | 51 | 1.000 |
| OR5_break | 1 | 5,589 | 12 | 700 | +8.43 | +1.43 | −1.57 | 47 | 0.949 |
| OR15_break | 1 | 5,359 | 12 | 697 | +6.40 | −0.60 | −3.60 | 45 | 1.000 |
| VWAP_reclaim | 3 | 5,280 | 12 | 702 | +4.81 | −2.19 | −5.19 | 42 | 1.000 |
| VWAP_band_fade | 3 | 5,255 | 12 | 698 | +4.38 | −2.62 | −5.62 | 47 | 1.000 |
| F1H_break | 1 | 4,234 | 12 | 689 | +4.30 | −2.70 | −5.70 | 45 | 1.000 |
| OR30_break | 1 | 4,911 | 12 | 695 | +3.69 | −3.31 | −6.31 | 45 | 1.000 |
| LASTHR_mom | 11 | 5,964 | 12 | 704 | +1.75 | −5.25 | −8.25 | 43 | 1.000 |
| PDH_fail | 2 | 1,640 | 12 | 599 | +1.20 | −5.80 | −8.80 | 51 | 1.000 |
| CLOSE_drift | 11 | 5,963 | 12 | 703 | −0.00 | −7.00 | −10.00 | 41 | 1.000 |
| MIS_window | 11 | 5,964 | 12 | 704 | −2.53 | −9.53 | −12.53 | 38 | 1.000 |
| VWAP_loss | 3 | 5,264 | 12 | 701 | −4.83 | −11.83 | −14.83 | 47 | 1.000 |
| PDH_break | 2 | 2,017 | 12 | 623 | −5.02 | −12.02 | −15.02 | 39 | 1.000 |
| ROUND_break | 2 | 2,017 | 12 | 522 | −7.62 | −14.62 | −17.62 | 43 | 1.000 |
| PDL_break | 2 | 2,486 | 12 | 646 | −12.27 | −19.27 | −22.27 | 41 | 1.000 |
| GAP_go | 1 | 567 | 12 | 367 | −21.37 | −28.37 | −31.37 | 36 | 1.000 |
| OR15_fail | 1 | 0 | — | — | — | — | — | — | UNTESTABLE |

## Family breakdown (trade-weighted net7)

| Family | Cells | Trades | Weighted net7 | Cells positive |
|---|--:|--:|--:|--:|
| 1 Opening/gap | 6 | 21,676 | **−1.48 bp** | 2 |
| 2 Levels | 6 | 11,239 | **−8.73 bp** | 2 |
| 3 VWAP | 4 | 19,205 | **−4.18 bp** | 1 |
| 11 Time-of-day/India | 4 | 23,031 | **−4.49 bp** | 1 |

## Max-T (family-wide)

| Statistic | Value |
|---|--:|
| B | 5,000 |
| Null max-t p50 | 1.713 |
| Null max-t p90 | 2.833 |
| **Null max-t p95 (FWER threshold)** | **3.233** |
| Best observed session t | **0.807** (cell OR5_break) |
| Verdict | **FAMILY FAIL** |
| Shortlist | **empty** |

The best observed session t (0.807) is below even the null median (1.71) — i.e. after accounting for
searching 20 cells, nothing is distinguishable from noise. No cell has adjusted p < 0.10.

## Reading — and the chance-screening warning you raised

Five cells show **positive net expectancy of +2 to +7 bp** with 1,000–5,000 trades across all 12
sessions: **GAP_fade (+6.83)**, **LATE_break (+5.36)**, **LUNCH_break (+5.15)**, **PDL_fail (+3.68)**,
**VWAP_snapback (+2.12)**. Their gross means (+9 to +14 bp) exceed the 7 bp cost.

**This is exactly the "4–8 look positive by chance" outcome.** With ~20 cells, the expected number of
spurious positives is about 1–2; observing 5 at these effect sizes is not evidence of edge, and none
survives the max-T correction. They are **leads to re-test on fresh sessions**, not findings.

Notes:
- **Gap-fade and the two far-from-open levels (LATE, LUNCH) are the least-bad families**, consistent
  with the cost-wall argument (moves are large relative to 7 bp). But the whole family 2 set is
  negative overall (−8.73 bp).
- **PDH cross-check (corrected):** `PDH_break` nets **−12.02 bp**, i.e. about **−5 bp gross** — so
  fading an accepted break would earn roughly **+5 bp gross ≈ −2 bp net**. The fade of an accepted
  break was never run as its own cell, so "neither side works" is loose: the fade-of-accepted-break
  nets about −2 bp, i.e. still short of the cost. The census lead does not convert either way.
- **GAP_go (−28.37)** is the worst cell: gap continuation is strongly adverse on this panel (mirror of
  gap-fade being positive).
- Family 11's MIS/close-drift cells are negative (−7 to −12.5), so the forced-exit story did not
  produce a usable drift here.

## Verdict

**FAMILY FAIL.** Nothing clears the family-wide threshold; shortlist empty. The 12 dev sessions are
spent for a decision. Per the standing rule, the positive cells (GAP_fade, LATE_break, LUNCH_break,
PDL_fail, VWAP_snapback) may be **pre-registered on fresh sessions only** — each is one trial, and
"improving" any of them is a new trial needing new data. Families 9 (order flow) and 12 (events)
remain blocked on data (tick history, event timestamps, OI).
