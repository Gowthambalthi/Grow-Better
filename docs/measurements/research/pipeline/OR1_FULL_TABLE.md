# OR1 — FULL RESULT TABLE AND THE LOGIC USED

Generated 2026-10-05T16:26:39 · OR1 frozen sha256 `d3941c1798407a35…` · cost **7 bp** round trip

---

## 1. The logic (exact, from `research/shadow/or1_frozen.py`)

```
OR_START = 09:15   OR_END = 09:45   # opening range window
OR_QUARTILE = 0.25 # close in the top/bottom 25% of that range
ONESHOT = 0.60     # opening volume >= 60% one-sided
RANGE_MULT = 0.35  # OR range >= 0.35 x trailing median daily range
EXIT_TIME = 15:00  NO_ENTRY_AFTER = 14:50
```
Decision tree, in order — any failure means NO TRADE:

1. `len(or_bars) >= 20`, else skip.
2. `frac = (OR_close - OR_low) / OR_range`; `frac >= 0.75` -> **LONG**; `<= 0.25` -> **SHORT**; else skip.
3. `sv = sum(vol on up bars) - sum(vol on down bars)` over the OR; require `sv/vol >= +0.60` for a LONG and `<= -0.60` for a SHORT (60% one-sided volume).
4. `OR_range / OR_open * 100 >= 0.35 * trailing_median_daily_range`, else skip (day too quiet).
5. On clock-aligned **5m** frames, first frame whose close is beyond the OR extreme = **breakout**.
6. If any later 5m close falls back inside the OR -> **NO TRADE** (the failed-break rejection).
7. **Trigger**: a later 5m frame makes a new extreme beyond the breakout bar, with `n_after >= 2`.
8. `entry_min = 09:15 + 5*(trigger_b+1)`; skip if `> 14:50`. Fill = **next 1m bar open**.
9. `target = entry +/- OR_range`; `stop = OR midpoint = (OR_high + OR_low)/2`.
10. Exit scan: **stop assumed first** if one bar could hit both, else target, else **15:00 close** (`time`).
11. `gross_bp = direction * (exit - entry)/entry * 1e4`; **net = gross - 7**.
12. One signal per symbol per session.

## 2. Fresh (unseen) sessions — RECORDED, count toward 40

| session | cover | OR1 signals | wins | net exp bp | PF | top-symbol share | verdict |
|---|--:|--:|--:|--:|--:|--:|:--:|
| 2026-10-01 | 566/582 | 1 | 1 | **138.99** | inf | 1.00 | POS |
| 2026-10-05 | 565/578 | 6 | 4 | **65.66** | 3.97 | 0.34 | POS |

## 3. Fresh trades — every signal

| session | symbol | side | entry | exit | reason | gross bp | net bp |
|---|---|:--:|--:|--:|---|--:|--:|
| 2026-10-01 | AWFIS | **SELL** | 12:10 | 13:41 | target | 145.99 | **138.99** |
| 2026-10-05 | ARVSMART | **SELL** | 10:10 | 15:00 | time | -43.18 | **-50.18** |
| 2026-10-05 | NEOGEN | **SELL** | 10:10 | 12:48 | target | 230.70 | **223.70** |
| 2026-10-05 | SAMHI | **SELL** | 10:20 | 15:00 | time | 106.22 | **99.22** |
| 2026-10-05 | GAIL | **SELL** | 10:25 | 11:49 | target | 167.26 | **160.26** |
| 2026-10-05 | SOLARA | **SELL** | 10:30 | 15:00 | time | 50.60 | **43.60** |
| 2026-10-05 | GICRE | **SELL** | 10:35 | 15:00 | time | -75.66 | **-82.66** |
| | | | | | **TOTAL 7 trades / 5 wins** | | **76.13** |

## 4. PAST sessions — calibration / locked, CANNOT confirm

| session | trades | net exp bp | pos |
|---|--:|--:|:--:|
| 2026-09-07 | 0 | — | n |
| 2026-09-08 | 5 | 5.48 | Y |
| 2026-09-09 | 6 | -25.98 | n |
| 2026-09-10 | 1 | 36.41 | Y |
| 2026-09-11 | 0 | — | n |
| 2026-09-15 | 11 | 95.62 | Y |
| 2026-09-16 | 3 | -36.29 | n |
| 2026-09-17 | 4 | 35.37 | Y |
| 2026-09-18 | 7 | 95.75 | Y |
| 2026-09-21 | 10 | -24.53 | n |
| 2026-09-22 | 5 | -1.27 | n |
| 2026-09-23 | 5 | -69.38 | n |
| 2026-09-24 | 2 | 87.45 | Y |
| 2026-09-25 | 3 | -74.88 | n |
| 2026-09-28 | 7 | 23.15 | Y |
| 2026-09-29 | 3 | -81.29 | n |
| 2026-09-30 | 6 | 17.75 | Y |
| **pooled** | **78** | **13.32** | **8 / 15 sessions** |
| **session mean** | | **5.56** | |

## 5. Past trades — every row

| session | symbol | side | entry | exit | reason | gross bp | net bp |
|---|---|:--:|--:|--:|---|--:|--:|
| 2026-09-08 | ACI | SELL | 10:10 | 15:00 | time | 237.62 | 230.62 |
| 2026-09-08 | ICICIGI | SELL | 10:05 | 15:00 | time | 10.12 | 3.12 |
| 2026-09-08 | KPRMILL | SELL | 10:10 | 15:00 | time | -11.45 | -18.45 |
| 2026-09-08 | MANINFRA | BUY | 10:00 | 15:00 | time | -160.80 | -167.80 |
| 2026-09-08 | NIACL | SELL | 10:00 | 15:00 | time | -13.06 | -20.06 |
| 2026-09-09 | AJANTPHARM | SELL | 10:00 | 15:00 | time | 7.61 | 0.61 |
| 2026-09-09 | BAJAJHLDNG | BUY | 13:20 | 14:08 | stop | -54.88 | -61.88 |
| 2026-09-09 | HDFCLIFE | SELL | 10:00 | 15:00 | time | 22.20 | 15.20 |
| 2026-09-09 | M&MFIN | SELL | 10:00 | 10:40 | stop | -127.70 | -134.70 |
| 2026-09-09 | NETWEB | SELL | 10:00 | 15:00 | time | 90.89 | 83.89 |
| 2026-09-09 | VINDHYATEL | BUY | 13:20 | 15:00 | time | -52.00 | -59.00 |
| 2026-09-10 | SARDAEN | SELL | 10:10 | 15:00 | time | 43.41 | 36.41 |
| 2026-09-15 | AETHER | SELL | 10:00 | 15:00 | time | -76.72 | -83.72 |
| 2026-09-15 | BAJAJFINSV | SELL | 10:05 | 15:00 | time | 140.53 | 133.53 |
| 2026-09-15 | FMGOETZE | SELL | 11:25 | 15:00 | time | 66.22 | 59.22 |
| 2026-09-15 | INOXINDIA | SELL | 10:05 | 15:00 | time | 464.55 | 457.55 |
| 2026-09-15 | LT | SELL | 10:00 | 15:00 | time | 34.50 | 27.50 |
| 2026-09-15 | LTF | SELL | 10:00 | 12:58 | target | 180.62 | 173.62 |
| 2026-09-15 | LTFOODS | SELL | 10:05 | 15:00 | time | 167.95 | 160.95 |
| 2026-09-15 | MANINFRA | SELL | 10:00 | 14:39 | stop | -141.26 | -148.26 |
| 2026-09-15 | MARINE | SELL | 10:00 | 15:00 | time | 402.74 | 395.74 |
| 2026-09-15 | NAVINFLUOR | SELL | 10:05 | 15:00 | time | 129.20 | 122.20 |
| 2026-09-15 | NOCIL | SELL | 10:00 | 11:41 | stop | -239.55 | -246.55 |
| 2026-09-16 | CRISIL | SELL | 10:10 | 11:05 | stop | -166.39 | -173.39 |
| 2026-09-16 | PREMIERENE | SELL | 10:00 | 15:00 | time | 13.35 | 6.35 |
| 2026-09-16 | TATACAP | SELL | 12:20 | 15:00 | time | 65.18 | 58.18 |
| 2026-09-17 | APLAPOLLO | BUY | 10:20 | 15:00 | time | -0.93 | -7.93 |
| 2026-09-17 | BHEL | BUY | 12:00 | 15:00 | time | 85.95 | 78.95 |
| 2026-09-17 | INDGN | BUY | 10:20 | 13:49 | target | 171.57 | 164.57 |
| 2026-09-17 | VINCOFE | BUY | 10:25 | 15:00 | time | -87.09 | -94.09 |
| 2026-09-18 | GCSL | BUY | 10:23 | 13:28 | target | 238.33 | 231.33 |
| 2026-09-18 | JAMNAAUTO | SELL | 10:00 | 15:00 | time | -44.41 | -51.41 |
| 2026-09-18 | MOBIKWIK | BUY | 10:50 | 15:00 | time | 162.22 | 155.22 |
| 2026-09-18 | MUTHOOTFIN | BUY | 11:00 | 15:00 | time | -10.21 | -17.21 |
| 2026-09-18 | SANSERA | BUY | 11:20 | 15:00 | time | 118.00 | 111.00 |
| 2026-09-18 | SHREECEM | BUY | 10:00 | 10:08 | target | 123.35 | 116.35 |
| 2026-09-18 | UNOMINDA | BUY | 10:00 | 11:47 | target | 131.94 | 124.94 |
| 2026-09-21 | AARTIPHARM | BUY | 10:40 | 15:00 | time | -147.96 | -154.96 |
| 2026-09-21 | ASTRAL | SELL | 10:00 | 15:00 | time | 10.65 | 3.65 |
| 2026-09-21 | GOLDAXIS | SELL | 11:25 | 15:00 | time | 8.69 | 1.69 |
| 2026-09-21 | ICICIGI | BUY | 12:50 | 15:00 | time | 2.65 | -4.35 |
| 2026-09-21 | KARURVYSYA | SELL | 10:00 | 15:00 | time | -69.44 | -76.44 |
| 2026-09-21 | MARICO | BUY | 10:10 | 15:00 | time | 17.58 | 10.58 |
| 2026-09-21 | OFSS | SELL | 10:10 | 15:00 | time | 154.44 | 147.44 |
| 2026-09-21 | PTCIL | SELL | 10:00 | 15:00 | time | 40.19 | 33.19 |
| 2026-09-21 | RADICO | SELL | 10:05 | 11:31 | stop | -154.06 | -161.06 |
| 2026-09-21 | TATACAP | SELL | 10:00 | 15:00 | time | -38.01 | -45.01 |
| 2026-09-22 | ANANDRATHI | SELL | 10:25 | 15:00 | time | -5.04 | -12.04 |
| 2026-09-22 | GOLDAXIS | SELL | 11:05 | 13:21 | target | 43.70 | 36.70 |
| 2026-09-22 | GUJENERGY | SELL | 10:00 | 15:00 | time | 61.44 | 54.44 |
| 2026-09-22 | STLTECH | BUY | 14:25 | 15:00 | time | -90.84 | -97.84 |
| 2026-09-22 | TATACOMM | SELL | 10:50 | 15:00 | time | 19.40 | 12.40 |
| 2026-09-23 | BANKBARODA | BUY | 14:20 | 15:00 | time | -12.23 | -19.23 |
| 2026-09-23 | IRCTC | SELL | 10:00 | 15:00 | time | 1.08 | -5.92 |
| 2026-09-23 | MOTILALOFS | BUY | 10:30 | 15:00 | time | -110.11 | -117.11 |
| 2026-09-23 | PNBHOUSING | BUY | 10:55 | 15:00 | time | -106.41 | -113.41 |
| 2026-09-23 | SYNGENE | BUY | 10:15 | 15:00 | time | -84.24 | -91.24 |
| 2026-09-24 | HOMEFIRST | SELL | 11:10 | 15:00 | time | 137.67 | 130.67 |
| 2026-09-24 | NLCINDIA | SELL | 10:05 | 15:00 | time | 51.22 | 44.22 |
| 2026-09-25 | ACMESOLAR | SELL | 10:00 | 11:02 | stop | -235.42 | -242.42 |
| 2026-09-25 | ELGIEQUIP | SELL | 10:05 | 15:00 | time | 12.44 | 5.44 |
| 2026-09-25 | VENKEYS | SELL | 10:06 | 15:00 | time | 19.34 | 12.34 |
| 2026-09-28 | CONCOR | SELL | 11:00 | 15:00 | time | 40.91 | 33.91 |
| 2026-09-28 | ETERNAL | SELL | 12:10 | 15:00 | time | -0.00 | -7.00 |
| 2026-09-28 | GRASIM | SELL | 10:40 | 15:00 | time | -14.32 | -21.32 |
| 2026-09-28 | JIOFIN | SELL | 13:00 | 15:00 | time | 76.60 | 69.60 |
| 2026-09-28 | NCC | SELL | 10:30 | 15:00 | time | 17.62 | 10.62 |
| 2026-09-28 | PNCINFRA | SELL | 10:30 | 15:00 | time | 21.92 | 14.92 |
| 2026-09-28 | TORNTPHARM | SELL | 10:25 | 15:00 | time | 68.33 | 61.33 |
| 2026-09-29 | AZAD | BUY | 11:25 | 15:00 | time | -109.93 | -116.93 |
| 2026-09-29 | BBTC | SELL | 10:20 | 15:00 | time | 2.93 | -4.07 |
| 2026-09-29 | ICICIGI | SELL | 10:00 | 14:08 | stop | -115.85 | -122.85 |
| 2026-09-30 | DMART | BUY | 10:15 | 14:23 | stop | -127.11 | -134.11 |
| 2026-09-30 | FORTIS | SELL | 14:00 | 15:00 | time | 54.63 | 47.63 |
| 2026-09-30 | ICICIBANK | BUY | 10:00 | 12:46 | target | 142.10 | 135.10 |
| 2026-09-30 | ICICIGI | BUY | 10:10 | 13:21 | target | 189.66 | 182.66 |
| 2026-09-30 | SBILIFE | SELL | 11:30 | 15:00 | time | 27.70 | 20.70 |
| 2026-09-30 | SPLPETRO | BUY | 10:01 | 10:03 | stop | -138.47 | -145.47 |

## 6. Reproducibility

- fresh: `python research/pipeline/export_frontend.py` (reads `journal.jsonl`)
- past : `python research/pipeline/past_check.py --frm=… --to=…` (writes `past_check.json`, never the journal)
- both call the SAME `or1_frozen.evaluate()`; full September reproduces the published calibration (78 vs 79 trades, +13.32 vs +13.03 bp).
