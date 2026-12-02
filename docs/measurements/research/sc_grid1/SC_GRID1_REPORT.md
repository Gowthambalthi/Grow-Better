# SC GRID 1 — 100 PRE-REGISTERED CELLS
## Directional opportunity discovery · development segment only

**GRID VERDICT: GRID FAIL.**

The best observed cell (E5|C3|T5, session t = 0.159) does **not** exceed the 95th percentile of
the max-T null distribution (p95 = 4.172), and only 3 of 91 testable cells are net-positive at 7 bp,
all of them statistically indistinguishable from the corrected null. **No shortlist.** The locked 5
sessions were not opened. Per the pre-registration, Grid 1 is closed.

Prerequisite satisfied: DATA / CALCULATION INTEGRITY AUDIT 1 = **A (verified)** before execution.

---

## 1. Grid and method (frozen)
- **5 events x 4 contexts x 5 time windows = 100 cells.** Both directions aggregated per cell.
- **Universe:** existing PIT screen (trailing-5-session turnover >= Rs 25 Cr, price >= Rs 100,
  >=16/20 nonzero-volume 1m bars; ETF/index/SME/T2T excluded).
- **Events:** E1 breakout continuation; E2 extreme fade; E3 impulse pullback (ROC3 >= ±0.40%, 1-3 bar
  pullback <= 40%, break of pullback extreme); E4 volume-climax reversal (3-bar vol >= 2.5x prior-20
  median & ROC3 >= ±0.50%, close against); E5 VWAP cross (close crosses session VWAP after being
  >= 0.30% on the opposite side within prior 10 bars).
- **Contexts:** C1 none; C2 top-quintile causal 1m ATR (threshold from PRIOR sessions only);
  C3 3-bar volume >= 2.0x prior-20 median; C4 stock-vs-NIFTY 5-bar ROC same sign as the trade and
  |diff| >= 0.30pp.
- **Windows:** T1 09:35-10:00, T2 10:00-11:00, T3 11:00-13:00, T4 13:00-14:15, T5 14:15-14:45.
- **Entry = next 1m open. Exit = close of the 10th 1m bar after entry.** No stop, no target.
- **Cost 7 bp primary; 3 and 10 bp sensitivity; subtracted exactly once.**
- **Causality:** all features known at the completed signal bar; no cross-session state.
- **Eligible symbol-minutes:** 1953395. Testable cells: 91; untestable: 9 (kept, not deleted).

## 2. Full 100-cell table

Sorted by net expectancy at 7 bp. UNTESTABLE = <150 trades or <10 sessions (flagged, not removed).

| cell | status | trades | sess | syms | gross bp | net3 | **net7** | net10 | win% | posSess% | adj p |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| E4|C4|T4 | UNTE | 5 | 4 | 5 | 161.79 | 158.79 | **154.79** | 151.79 | — | — | — |
| E4|C4|T1 | UNTE | 7 | 6 | 7 | 75.87 | 72.87 | **68.87** | 65.87 | — | — | — |
| E4|C4|T5 | UNTE | 4 | 3 | 4 | 63.81 | 60.81 | **56.81** | 53.81 | — | — | — |
| E4|C4|T2 | UNTE | 13 | 9 | 13 | 62.96 | 59.96 | **55.96** | 52.96 | — | — | — |
| E2|C4|T1 | UNTE | 53 | 11 | 50 | 12.29 | 9.29 | **5.29** | 2.29 | — | — | — |
| E5|C3|T5 | TEST | 410 | 12 | 268 | 11.11 | 8.11 | **4.11** | 1.11 | 39.5 | 41.7 | 1.000 |
| E5|C4|T5 | TEST | 425 | 12 | 254 | 9.29 | 6.29 | **2.29** | -0.71 | 39.8 | 25.0 | 1.000 |
| E3|C3|T5 | TEST | 775 | 12 | 244 | 8.15 | 5.15 | **1.15** | -1.85 | 40.4 | 41.7 | 1.000 |
| E5|C1|T5 | TEST | 756 | 12 | 346 | 5.59 | 2.59 | **-1.41** | -4.41 | 38.0 | 16.7 | 1.000 |
| E4|C2|T1 | TEST | 415 | 10 | 243 | 5.25 | 2.25 | **-1.75** | -4.75 | 49.9 | 20.0 | 1.000 |
| E4|C1|T1 | TEST | 476 | 12 | 266 | 4.73 | 1.73 | **-2.27** | -5.27 | 49.8 | 16.7 | 1.000 |
| E4|C3|T1 | TEST | 476 | 12 | 266 | 4.73 | 1.73 | **-2.27** | -5.27 | 49.8 | 16.7 | 1.000 |
| E5|C2|T5 | TEST | 318 | 10 | 142 | 4.59 | 1.59 | **-2.41** | -5.41 | 41.2 | 20.0 | 1.000 |
| E2|C3|T1 | TEST | 2268 | 12 | 618 | 4.59 | 1.59 | **-2.41** | -5.41 | 44.0 | 25.0 | 1.000 |
| E3|C3|T2 | TEST | 2817 | 12 | 469 | 3.78 | 0.78 | **-3.22** | -6.22 | 40.9 | 33.3 | 1.000 |
| E3|C2|T2 | TEST | 5620 | 10 | 487 | 2.76 | -0.24 | **-4.24** | -7.24 | 42.8 | 20.0 | 1.000 |
| E5|C4|T2 | TEST | 2498 | 12 | 580 | 2.61 | -0.39 | **-4.39** | -7.39 | 41.5 | 25.0 | 1.000 |
| E2|C2|T1 | TEST | 6919 | 10 | 640 | 2.46 | -0.54 | **-4.54** | -7.54 | 44.6 | 30.0 | 1.000 |
| E3|C4|T2 | TEST | 6437 | 12 | 552 | 2.33 | -0.67 | **-4.67** | -7.67 | 42.3 | 16.7 | 1.000 |
| E1|C2|T2 | TEST | 10408 | 10 | 607 | 2.22 | -0.78 | **-4.78** | -7.78 | 40.8 | 20.0 | 1.000 |
| E2|C2|T3 | TEST | 8571 | 10 | 575 | 1.93 | -1.07 | **-5.07** | -8.07 | 45.5 | 0.0 | 1.000 |
| E3|C1|T2 | TEST | 6921 | 12 | 570 | 1.93 | -1.07 | **-5.07** | -8.07 | 41.7 | 16.7 | 1.000 |
| E3|C1|T5 | TEST | 1471 | 12 | 333 | 1.93 | -1.07 | **-5.07** | -8.07 | 39.3 | 25.0 | 1.000 |
| E5|C3|T2 | TEST | 1486 | 12 | 531 | 1.89 | -1.11 | **-5.11** | -8.11 | 39.4 | 16.7 | 1.000 |
| E2|C2|T5 | TEST | 2128 | 10 | 412 | 1.86 | -1.14 | **-5.14** | -8.14 | 45.1 | 10.0 | 1.000 |
| E5|C2|T2 | TEST | 2881 | 10 | 514 | 1.80 | -1.20 | **-5.20** | -8.20 | 43.2 | 10.0 | 1.000 |
| E4|C2|T4 | TEST | 621 | 10 | 247 | 1.68 | -1.32 | **-5.32** | -8.32 | 46.7 | 40.0 | 1.000 |
| E1|C4|T5 | TEST | 3885 | 12 | 590 | 1.62 | -1.38 | **-5.38** | -8.38 | 35.9 | 25.0 | 1.000 |
| E3|C4|T5 | TEST | 1334 | 12 | 314 | 1.62 | -1.38 | **-5.38** | -8.38 | 39.5 | 25.0 | 1.000 |
| E5|C3|T3 | TEST | 2017 | 12 | 559 | 1.54 | -1.46 | **-5.46** | -8.46 | 37.7 | 8.3 | 1.000 |
| E2|C4|T4 | UNTE | 83 | 12 | 71 | 1.51 | -1.49 | **-5.49** | -8.49 | — | — | — |
| E3|C2|T5 | TEST | 1024 | 10 | 244 | 1.49 | -1.51 | **-5.51** | -8.51 | 39.0 | 30.0 | 1.000 |
| E1|C4|T2 | TEST | 13461 | 12 | 683 | 1.33 | -1.67 | **-5.67** | -8.67 | 39.1 | 8.3 | 1.000 |
| E5|C1|T2 | TEST | 4634 | 12 | 643 | 1.24 | -1.76 | **-5.76** | -8.76 | 40.5 | 8.3 | 1.000 |
| E2|C1|T1 | TEST | 10922 | 12 | 693 | 1.19 | -1.81 | **-5.81** | -8.81 | 41.0 | 16.7 | 1.000 |
| E5|C4|T3 | TEST | 2271 | 12 | 548 | 0.82 | -2.18 | **-6.18** | -9.18 | 37.9 | 8.3 | 1.000 |
| E2|C2|T4 | TEST | 4054 | 10 | 465 | 0.72 | -2.28 | **-6.28** | -9.28 | 42.1 | 0.0 | 1.000 |
| E1|C2|T5 | TEST | 2006 | 10 | 395 | 0.70 | -2.30 | **-6.30** | -9.30 | 36.9 | 30.0 | 1.000 |
| E2|C1|T3 | TEST | 48723 | 12 | 703 | 0.67 | -2.33 | **-6.33** | -9.33 | 35.4 | 0.0 | 1.000 |
| E2|C3|T3 | TEST | 19333 | 12 | 702 | 0.47 | -2.53 | **-6.53** | -9.53 | 36.6 | 0.0 | 1.000 |
| E1|C3|T5 | TEST | 6716 | 12 | 683 | 0.38 | -2.62 | **-6.62** | -9.62 | 31.8 | 25.0 | 1.000 |
| E1|C3|T2 | TEST | 12650 | 12 | 698 | 0.31 | -2.69 | **-6.69** | -9.69 | 35.8 | 8.3 | 1.000 |
| E1|C3|T4 | TEST | 16290 | 12 | 698 | 0.30 | -2.70 | **-6.70** | -9.70 | 32.6 | 0.0 | 1.000 |
| E1|C1|T2 | TEST | 31429 | 12 | 703 | 0.30 | -2.70 | **-6.70** | -9.70 | 36.0 | 8.3 | 1.000 |
| E1|C1|T4 | TEST | 34129 | 12 | 700 | 0.19 | -2.81 | **-6.81** | -9.81 | 31.5 | 0.0 | 1.000 |
| E2|C1|T5 | TEST | 13957 | 12 | 696 | 0.16 | -2.84 | **-6.84** | -9.84 | 33.2 | 0.0 | 1.000 |
| E5|C3|T4 | TEST | 870 | 12 | 388 | 0.05 | -2.95 | **-6.95** | -9.95 | 34.1 | 8.3 | 1.000 |
| E2|C1|T4 | TEST | 31962 | 12 | 701 | -0.10 | -3.10 | **-7.10** | -10.10 | 32.1 | 0.0 | 1.000 |
| E2|C3|T4 | TEST | 12893 | 12 | 696 | -0.17 | -3.17 | **-7.17** | -10.17 | 33.1 | 0.0 | 1.000 |
| E2|C1|T2 | TEST | 25879 | 12 | 703 | -0.25 | -3.25 | **-7.25** | -10.25 | 38.5 | 0.0 | 1.000 |
| E5|C1|T3 | TEST | 4080 | 12 | 623 | -0.31 | -3.31 | **-7.31** | -10.31 | 36.2 | 0.0 | 1.000 |
| E4|C1|T4 | TEST | 835 | 12 | 308 | -0.32 | -3.32 | **-7.32** | -10.32 | 44.2 | 16.7 | 1.000 |
| E4|C3|T4 | TEST | 835 | 12 | 308 | -0.32 | -3.32 | **-7.32** | -10.32 | 44.2 | 16.7 | 1.000 |
| E2|C3|T2 | TEST | 8531 | 12 | 694 | -0.34 | -3.34 | **-7.34** | -10.34 | 39.7 | 8.3 | 1.000 |
| E5|C3|T1 | TEST | 516 | 12 | 297 | -0.35 | -3.35 | **-7.35** | -10.35 | 38.2 | 33.3 | 1.000 |
| E1|C1|T1 | TEST | 12999 | 12 | 691 | -0.45 | -3.45 | **-7.45** | -10.45 | 40.9 | 16.7 | 1.000 |
| E2|C3|T5 | TEST | 5717 | 12 | 681 | -0.50 | -3.50 | **-7.50** | -10.50 | 34.5 | 0.0 | 1.000 |
| E1|C1|T5 | TEST | 13736 | 12 | 696 | -0.51 | -3.51 | **-7.51** | -10.51 | 30.7 | 0.0 | 1.000 |
| E1|C4|T4 | TEST | 8590 | 12 | 653 | -0.64 | -3.64 | **-7.64** | -10.64 | 35.1 | 0.0 | 1.000 |
| E1|C3|T3 | TEST | 25975 | 12 | 703 | -0.68 | -3.68 | **-7.68** | -10.68 | 32.2 | 0.0 | 1.000 |
| E5|C1|T4 | TEST | 1673 | 12 | 473 | -0.75 | -3.75 | **-7.75** | -10.75 | 34.6 | 0.0 | 1.000 |
| E5|C2|T3 | TEST | 1791 | 10 | 392 | -0.83 | -3.83 | **-7.83** | -10.83 | 38.7 | 0.0 | 1.000 |
| E1|C3|T1 | TEST | 3315 | 12 | 636 | -0.84 | -3.84 | **-7.84** | -10.84 | 38.9 | 16.7 | 1.000 |
| E1|C2|T4 | TEST | 4136 | 10 | 457 | -0.96 | -3.96 | **-7.96** | -10.96 | 36.7 | 0.0 | 1.000 |
| E4|C1|T2 | TEST | 1175 | 12 | 413 | -1.05 | -4.05 | **-8.05** | -11.05 | 49.1 | 16.7 | 1.000 |
| E4|C3|T2 | TEST | 1175 | 12 | 413 | -1.05 | -4.05 | **-8.05** | -11.05 | 49.1 | 16.7 | 1.000 |
| E1|C1|T3 | TEST | 55545 | 12 | 704 | -1.11 | -4.11 | **-8.11** | -11.11 | 30.9 | 0.0 | 1.000 |
| E5|C4|T4 | TEST | 930 | 12 | 373 | -1.20 | -4.20 | **-8.20** | -11.20 | 34.8 | 16.7 | 1.000 |
| E4|C2|T2 | TEST | 977 | 10 | 360 | -1.20 | -4.20 | **-8.20** | -11.20 | 49.2 | 20.0 | 1.000 |
| E2|C4|T5 | UNTE | 48 | 10 | 44 | -1.21 | -4.21 | **-8.21** | -11.21 | — | — | — |
| E5|C1|T1 | TEST | 3577 | 12 | 636 | -1.27 | -4.27 | **-8.27** | -11.27 | 40.3 | 0.0 | 1.000 |
| E1|C4|T3 | TEST | 17486 | 12 | 689 | -1.27 | -4.27 | **-8.27** | -11.27 | 35.0 | 0.0 | 1.000 |
| E1|C2|T1 | TEST | 7934 | 10 | 637 | -1.28 | -4.28 | **-8.28** | -11.28 | 42.4 | 10.0 | 1.000 |
| E4|C2|T3 | TEST | 1347 | 10 | 391 | -1.31 | -4.31 | **-8.31** | -11.31 | 44.0 | 10.0 | 1.000 |
| E4|C1|T3 | TEST | 1774 | 12 | 467 | -1.34 | -4.34 | **-8.34** | -11.34 | 43.7 | 8.3 | 1.000 |
| E4|C3|T3 | TEST | 1774 | 12 | 467 | -1.34 | -4.34 | **-8.34** | -11.34 | 43.7 | 8.3 | 1.000 |
| E2|C4|T2 | UNTE | 100 | 12 | 87 | -1.54 | -4.54 | **-8.54** | -11.54 | — | — | — |
| E1|C4|T1 | TEST | 7536 | 12 | 672 | -1.61 | -4.61 | **-8.61** | -11.61 | 41.4 | 16.7 | 1.000 |
| E5|C2|T1 | TEST | 2854 | 10 | 578 | -1.84 | -4.84 | **-8.84** | -11.84 | 40.4 | 10.0 | 1.000 |
| E5|C4|T1 | TEST | 1877 | 12 | 548 | -1.90 | -4.90 | **-8.90** | -11.90 | 40.5 | 16.7 | 1.000 |
| E2|C4|T3 | TEST | 155 | 12 | 119 | -2.15 | -5.15 | **-9.15** | -12.15 | 34.8 | 16.7 | 1.000 |
| E2|C2|T2 | TEST | 8928 | 10 | 608 | -2.15 | -5.15 | **-9.15** | -12.15 | 41.6 | 0.0 | 1.000 |
| E1|C2|T3 | TEST | 9069 | 10 | 566 | -2.18 | -5.18 | **-9.18** | -12.18 | 36.2 | 0.0 | 1.000 |
| E3|C3|T3 | TEST | 3579 | 12 | 520 | -2.49 | -5.49 | **-9.49** | -12.49 | 36.3 | 8.3 | 1.000 |
| E3|C1|T4 | TEST | 3257 | 12 | 464 | -2.68 | -5.68 | **-9.68** | -12.68 | 37.2 | 0.0 | 1.000 |
| E3|C1|T1 | TEST | 5732 | 12 | 576 | -2.82 | -5.82 | **-9.82** | -12.82 | 41.8 | 8.3 | 1.000 |
| E3|C3|T4 | TEST | 1736 | 12 | 389 | -2.89 | -5.89 | **-9.89** | -12.89 | 36.3 | 16.7 | 1.000 |
| E3|C4|T1 | TEST | 5367 | 12 | 570 | -3.00 | -6.00 | **-10.00** | -13.00 | 42.0 | 8.3 | 1.000 |
| E3|C4|T4 | TEST | 2905 | 12 | 445 | -3.03 | -6.03 | **-10.03** | -13.03 | 37.3 | 8.3 | 1.000 |
| E3|C2|T1 | TEST | 5180 | 10 | 542 | -3.39 | -6.39 | **-10.39** | -13.39 | 41.5 | 10.0 | 1.000 |
| E5|C2|T4 | TEST | 680 | 10 | 225 | -3.96 | -6.96 | **-10.96** | -13.96 | 34.1 | 0.0 | 1.000 |
| E3|C1|T3 | TEST | 7215 | 12 | 581 | -4.53 | -7.53 | **-11.53** | -14.53 | 35.3 | 0.0 | 1.000 |
| E3|C4|T3 | TEST | 6524 | 12 | 561 | -4.61 | -7.61 | **-11.61** | -14.61 | 35.7 | 0.0 | 1.000 |
| E3|C3|T1 | TEST | 1191 | 12 | 353 | -4.75 | -7.75 | **-11.75** | -14.75 | 39.7 | 33.3 | 1.000 |
| E4|C4|T3 | UNTE | 23 | 9 | 20 | -5.15 | -8.15 | **-12.15** | -15.15 | — | — | — |
| E3|C2|T4 | TEST | 2126 | 10 | 353 | -5.17 | -8.17 | **-12.17** | -15.17 | 38.0 | 0.0 | 1.000 |
| E3|C2|T3 | TEST | 5047 | 10 | 478 | -5.45 | -8.45 | **-12.45** | -15.45 | 35.5 | 0.0 | 1.000 |
| E4|C1|T5 | TEST | 391 | 12 | 220 | -5.78 | -8.78 | **-12.78** | -15.78 | 42.5 | 16.7 | 1.000 |
| E4|C3|T5 | TEST | 391 | 12 | 220 | -5.78 | -8.78 | **-12.78** | -15.78 | 42.5 | 16.7 | 1.000 |
| E4|C2|T5 | TEST | 304 | 10 | 173 | -7.08 | -10.08 | **-14.08** | -17.08 | 43.4 | 20.0 | 1.000 |

**Untestable cells (9):** E2|C4|T1 (53/11), E2|C4|T2 (100/12), E2|C4|T4 (83/12), E2|C4|T5 (48/10), E4|C4|T1 (7/6), E4|C4|T2 (13/9), E4|C4|T3 (23/9), E4|C4|T4 (5/4), E4|C4|T5 (4/3).
All 9 are E2/E4 x C4 combinations where the relative-strength context is too rare to reach the power floor.

## 3. Best cell (E5|C3|T5)

| Metric | Value |
|---|---:|
| Trades | 410 |
| Sessions | 12 |
| Symbols | 268 |
| Gross mean return | 11.11 |
| Gross median return | -0.55 |
| Net mean @3 bp | 8.11 |
| Net mean @7 bp | 4.11 |
| Net mean @10 bp | 1.11 |
| Win rate % | 39.5% |
| Positive-session % | 41.7% |
| Max drawdown (bp) | -554.3 |
| Top-10 gross contribution | 0.937 |
| Top-symbol net contribution | 0.168 |
| Long / Short trades | 239 |
| Short trades | 171 |
| Long net7 / Short net7 | 8.21 |
| Short net7 | -1.63 |
| NIFTY beta | 0.091 |
| Beta-residual expectancy | 2.32 |
| Matched-random net7 | -8.49 |
| Matched-random differential | 12.59 |
| Mean trailing 10-bar sigma (bp) | 12.69 |
| Mean gross / sigma | 1.367 |
| Session-level t | 0.159 |
| Max-T adjusted p | 1.000 |

The best cell is **gross +11.11 bp / net +4.11 bp at 7 bp**, but it is a **concentration artifact**:
gross median is **-0.55 bp**, win rate 39.5%, **top-10 trades contribute 94% of gross profit**, the top
symbol is 16.8% of net, and its **session-level t is only 0.159** (adjusted p = 1.0). It is reported as
selected-by-rank only and is not shortlisted.

Only three testable cells are net-positive at 7 bp: **E3|C3|T5, E5|C3|T5, E5|C4|T5**. Only E5|C3|T5 is also net-positive at 10 bp.
None survives the max-T family correction.

## 4. Max-T null distribution

B = 5000 bootstrap replications; per replication the SAME session resample and the SAME +-1 sign flip
are applied to every cell (cross-cell dependence preserved); each cell recentred under the null first.

| Statistic | Value |
|---|---:|
| Observed best session t | 0.159 (E5|C3|T5) |
| Null max-t mean | 2.503 |
| Null max-t p50 | 2.336 |
| Null max-t p90 | 3.585 |
| **Null max-t p95 (family-wise threshold)** | **4.172** |
| Null max-t p99 | 5.754 |

The best observed t (0.159) is far below the null max-t median (2.336), i.e. it is indistinguishable from
noise once the whole 100-cell search is accounted for. **No cell meets adjusted p < 0.10.**

## 5. Event / context / window breakdown (testable cells, trade-weighted net7)

| Event | cells | trades | weighted net7 (bp) | net-positive cells |
|---|---:|---:|---:|---:|
| E1 | 20 | 297295 | -7.31 | 0 |
| E2 | 16 | 210940 | -6.66 | 0 |
| E3 | 20 | 76258 | -8.59 | 1 |
| E4 | 15 | 12966 | -7.74 | 0 |
| E5 | 20 | 36544 | -6.50 | 2 |

| Context | cells | trades | weighted net7 (bp) | net-positive cells |
|---|---:|---:|---:|---:|
| C1 | 25 | 323248 | -7.19 | 0 |
| C2 | 25 | 95338 | -7.33 | 0 |
| C3 | 25 | 133736 | -6.95 | 2 |
| C4 | 16 | 81681 | -7.57 | 1 |

| Window | cells | trades | weighted net7 (bp) | net-positive cells |
|---|---:|---:|---:|---:|
| T1 | 18 | 79554 | -7.66 | 0 |
| T2 | 18 | 147907 | -6.35 | 0 |
| T3 | 19 | 222276 | -7.75 | 0 |
| T4 | 18 | 128522 | -7.30 | 0 |
| T5 | 18 | 55744 | -6.52 | 3 |

Every event, every context and every window is **negative** in trade-weighted net expectancy
(-6.3 to -8.6 bp). The 3 positive cells are isolated and do not cluster into any family.

## 6. Grid-level verdict

**GRID FAIL.**

- The best observed cell does **not** beat the 95th-percentile null maximum statistic (0.159 < 4.172).
- No testable cell is economically meaningful after cost: only 3 of 91 are net-positive at 7 bp, only
  one at 10 bp, and all are concentration-driven and statistically null.
- Therefore no cell qualifies for the shortlist (max-T adjusted p < 0.10 is required; none is).

## 7. Shortlist

**Empty.** No cell satisfies adjusted p < 0.10 plus the economic/robustness conditions. The locked 5
sessions remain sealed; they are reserved for a future explicit validation step and were not opened.

## 8. Integrity audit

- 100 cells registered before execution; **91 testable, 9 untestable** (untestable kept, not deleted).
- No thresholds, exits, windows or combinations changed after the run; no unregistered cells added.
- Every feature is causal at the completed signal bar; entry is the next 1m open; exit is the close of
  the 10th 1m bar after entry, identical across all cells.
- Cost (7 bp primary, 3/10 sensitivity) subtracted exactly once.
- Session-level aggregation used for inference; overlapping minutes are not treated as independent.
- **Locked-segment access confirmation: the locked sessions (2026-09-24, 2026-09-25, 2026-09-28, 2026-09-29, 2026-09-30) were NOT read.**
- Deterministic: fixed RNG seed for the matched-random control and the max-T bootstrap.

## 9. Final rule

The grid answers its question **NO**: no pre-registered combination of these broad directional
mechanisms contains a repeatable 10-minute directional edge large enough to beat realistic costs.
Per the standing instruction, **Grid 1 is closed. No Grid 2 on the same historical development data.**
Any continuation must move to a fundamentally different axis (longer holding period, event-driven
data, or a lower-friction instrument).
