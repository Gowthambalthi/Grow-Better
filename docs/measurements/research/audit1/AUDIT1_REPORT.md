# DATA / CALCULATION INTEGRITY AUDIT 1
## Independent audit of the SC Batch 1 data pipeline and backtest calculations

**FINAL CLASSIFICATION: A — DATA PIPELINE VERIFIED.**
No material retrieval or calculation error was found. The negative SC Batch 1 results are accepted as
likely genuine under this dataset and execution model. SC01–SC20 are **not** rerun.

This audit was implemented **independently** of the strategy engine (separate loops for every
feature, execution walk and metric). The engine was imported only to supply the object under test
and the engine-side values to compare against. No strategy was modified, no parameter changed, no
locked session opened, no optimization performed.

Artifacts: [data_audit.json](data_audit.json) · [calc_audit.json](calc_audit.json) · [exec_audit.json](exec_audit.json)
· [audit_data.py](audit_data.py) · [audit_calc.py](audit_calc.py) · [audit_exec.py](audit_exec.py)

---

## 1. Raw data coverage (development sessions)

Master symbol list (union over the 12 dev sessions) = **1,028** symbols.

| Session | Symbols present | Missing vs master | Bars | Bars/sym (med/min) | Dup | Missing 1m | Zero-vol | Stale | Malformed | Coverage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-09-07 | 1028 | 0 | 352,569 | 360/109 | 0 | 29,948 | 369 | 31,569 | **9** | 100.0% |
| 2026-09-08 | 1028 | 0 | 350,121 | 360/83 | 0 | 32,358 | 361 | 33,599 | 0 | 100.0% |
| 2026-09-09 | 1028 | 0 | 350,138 | 360/103 | 0 | 32,348 | 361 | 31,766 | 0 | 100.0% |
| 2026-09-10 | 1028 | 0 | 347,820 | 360/77 | 0 | 34,679 | 361 | 34,005 | 0 | 100.0% |
| 2026-09-11 | 1028 | 0 | 350,595 | 360/128 | 0 | 31,948 | 361 | 30,185 | 0 | 100.0% |
| 2026-09-15 | 1028 | 0 | 355,533 | 360/155 | 0 | 27,013 | 361 | 29,173 | 0 | 100.0% |
| 2026-09-16 | 1028 | 0 | 352,739 | 360/114 | 0 | 29,789 | 361 | 26,148 | 0 | 100.0% |
| 2026-09-17 | 1028 | 0 | 342,171 | 360/76 | 0 | 40,293 | 361 | 31,026 | 0 | 100.0% |
| 2026-09-18 | 1028 | 0 | 344,288 | 360/70 | 0 | 38,183 | 361 | 31,612 | 0 | 100.0% |
| 2026-09-21 | 1028 | 0 | 345,719 | 360/85 | 0 | 36,793 | 361 | 32,506 | 0 | 100.0% |
| 2026-09-22 | 1028 | 0 | 348,262 | 360/74 | 0 | 34,220 | 361 | 30,343 | 0 | 100.0% |
| 2026-09-23 | 1028 | 0 | 347,332 | 360/68 | 0 | 35,144 | 361 | 32,107 | 0 | 100.0% |
| **Total** | 12,336 sym-days | **0** | **4,187,287** | — | **0** | 402,716 | 4,340 | 374,039 | **9** | **100%** |

OHLC validity (`high ≥ max(open,close,low)`, `low ≤ min(...)`, `volume ≥ 0`) was checked on every bar.
**All but 9 bars are valid**, and those 9 are all in **one symbol-day: HEG 2026-09-07**, which contains
negative volumes (−188…−4625) and one bar with `low = 0`. Negative-volume bars are caught by the
engine's stale filter (`v ≤ 0`). This is a single-symbol data glitch and does not affect the batch.

**Structural missingness (important context, not an error):** ~33.5k 1m bars/session are absent from
the expected grid, and ~31k bars/session (~9%) are stale/zero-range. The engine operates on the
compacted per-symbol bar array (index-based rolling windows). Because the SC Batch 1 entry window and
10-bar holding end by ≈14:56, this compaction only lengthens the wall-clock span of trailing windows;
it does not leak future data.

## 2. Timestamp / session audit

- **Timezone/session:** first bars are 09:15 for 11,985 of 12,336 symbol-days (remainder 09:16–09:20).
  Last bars are 15:29 for 9,938 and 15:14 for 2,364 symbol-days (a fixed ~197-symbol subset per
  session, consistent across all 12 days).
- **Cross-session contamination: 0 bars. Duplicate timestamps: 0.**
- **10 random symbol-session pairs** manually inspected (ADSL, ADANIPOWER, ABREL, AIAENG, ABDL, ACC,
  ACE, ABB, AMBUJACEM, AARTIIND) — all OHLC relationships valid; the one flat bar (ABDL 11:35,
  o=h=l=c) is correctly classified stale.

The 15:14 truncation lies entirely **after** the latest possible SC Batch 1 exit (~14:56) and is
therefore immaterial; the midday missing minutes compact trailing windows only.

## 3. OHLCV recomputation (independent vs engine)

Independent implementations (plain loops) compared to the engine across **400 random symbol-sessions**
(136,879 values per feature):

| Feature | Values | Mismatches | Mismatch % | Max abs diff | Median abs diff |
|---|---:|---:|---:|---:|---:|
| ROC(1) | 136,879 | **0** | 0.0000% | 0.0 | 0.0 |
| ROC(3) | 136,879 | **0** | 0.0000% | 0.0 | 0.0 |
| ROC(5) | 136,879 | **0** | 0.0000% | 0.0 | 0.0 |
| ATR(14) | 136,879 | **0** | 0.0000% | 0.0 | 0.0 |
| rolling high(20) | 136,879 | **0** | 0.0000% | 0.0 | 0.0 |
| rolling low(20) | 136,879 | **0** | 0.0000% | 0.0 | 0.0 |
| rolling volume median(20) | 136,879 | **0** | 0.0000% | 0.0 | 0.0 |
| VWAP (session) | 136,879 | **0** | 0.0000% | 0.0 | 0.0 |

Exact bit-for-bit agreement. *(Definitional note: the engine's "ATR(14)" is the mean of the last 14
bar ranges — a mean-range ATR, not Wilder's true-range ATR. This is a frozen definitional choice,
applied consistently, and the independent audit reproduces it exactly.)*

## 4. 5-minute aggregation audit

Independent 5m bars (open=first, high=max, low=min, close=last, volume=sum) were aggregated and the
engine's causal 5m features compared: **`five_roc` and `five_rng`: 0 mismatches over 136,879 values
each (max abs diff 0.0).**

## 5. PIT universe audit

Independently reconstructed from scratch: daily turnover = Σ(close×volume)/1e7; dense = ≥10,000 rows;
eligible = trailing **5** dense sessions prior to the session, mean turnover ≥ ₹25 Cr, min 5 sessions.

| Session | Engine | Independent | Set match |
|---|---:|---:|---|
| 2026-09-07 | 48 | 48 | ✅ |
| 2026-09-08 | 544 | 544 | ✅ |
| 2026-09-09 | 542 | 542 | ✅ |
| 2026-09-10 | 543 | 543 | ✅ |
| 2026-09-11 | 549 | 549 | ✅ |
| 2026-09-15 | 552 | 552 | ✅ |
| 2026-09-16 | 551 | 551 | ✅ |
| 2026-09-17 | 545 | 545 | ✅ |
| 2026-09-18 | 530 | 530 | ✅ |
| 2026-09-21 | 557 | 557 | ✅ |
| 2026-09-22 | 552 | 552 | ✅ |
| 2026-09-23 | 556 | 556 | ✅ |

Exact membership match on all 12 sessions. No future turnover/volume/price enters eligibility; the
trailing window and symbol inclusion/exclusion are correct. (Price ≥ ₹100 and the 16/20 nonzero-vol
screen are applied per bar at signal time, not in the universe layer.)

## 6. Signal replay audit

- **Setup/trigger independent reconstruction:** SC01 was independently reimplemented (ROC3, 3-bar
  volume, distance from 20-bar low, exhaustion-candle test, 15-bar ROC) and compared to the engine
  over **25 random symbol-sessions**: **0 mismatches**.
- **Entry/stop/target/exit/P&L reconstruction:** **2,220 signals** sampled across **6 plans**
  (SC01, SC04, SC07, SC16, SC17, SC18 — extension fade, impulse pullback, failed breakout) were
  independently walked from raw bars: **0 mismatches**.

## 7. Entry audit

- Engine advance: trigger confirmed on completed bar `t`; `entry_i = t + 1`; `entry = open[t+1]`.
- **Entry price matched the raw next-bar open in every sampled trade (0 mismatches).** No same-bar
  price enters the decision.
- Gap-through situations were separately modelled (§8).

## 8. Stop / target audit

- Independent stop distance, 1R, target price, high/low hit logic and time-stop logic reproduced the
  engine for **all 2,220 sampled trades (0 mismatches** in reason/hold/gross/MFE/MAE).
- **Stop-first convention verified** by synthetic test: when target and stop are both inside one bar,
  the engine returns `stop`.
- **Gap-through deviation (documented, immaterial):** the engine fills a gap-through at the **stop
  level**, whereas the SC Batch 1 spec says a gap-through uses the **bar open**. A synthetic case
  (bar opens at 97, stop at 99) confirms the engine exits at 99.0, not 97.0. An independent gap-aware
  re-simulation of all 2,220 sampled trades gives a mean of **−6.636 bp vs the engine's model**, a
  difference of only **+0.063 bp** on average. The omission is therefore immaterial — and it biases
  **in favour of** the strategies, which nonetheless lose; it cannot explain the failures.

## 9. Cost / P&L audit

- Gross P&L = `direction × (exit − entry)/entry × 10,000`, recomputed independently for all sampled
  trades — **exactly equal** to the stored `gross_bp` (max diff 0.0).
- Net = `gross − cost`, `cost ∈ {3, 7, 10}` bp applied **once, round-trip**, identically for long and
  short (it is a single subtraction on the signed directional return — no direction-specific handling
  exists or is needed).
- Manual sample (SC01, ANTELOPUS-type walk): entry 100.0, stop 99.0, target 101.0, exit at target →
  gross +100.0 bp; net@7 = +93.0 bp. Verified by the independent walk.

## 10. MFE / MAE audit

Independent MFE/MAE (in R) reproduced the engine for all 2,220 sampled trades (**0 mismatches**),
computed strictly from bars at/after `entry_i` — no leakage into entry or setup.

## 11. Batch result reconciliation

Engine trades regenerated and independently aggregated, compared to
[SC_BATCH1_REPORT.md](../../docs/strategies/research/sc_batch1/SC_BATCH1_REPORT.md) / results.json:

| Plan | Engine trades | Reported trades | Engine net exp | Reported net exp |
|---|---:|---:|---:|---:|
| SC01 | 1157 | 1157 | −6.431 | −6.431 |
| SC04 | 220 | 220 | −4.175 | −4.175 |
| SC07 | 425 | 425 | −5.631 | −5.631 |
| SC16 | 23218 | 23218 | −6.783 | −6.783 |
| SC17 | 24566 | 24566 | −8.113 | −8.113 |
| SC18 | 5033 | 5033 | −7.000 | −7.000 |

**Exact match** on trade count and net expectancy (win rate, gross PF and net PF likewise reproduced).
No unexplained discrepancy. (Note: SC Batch 1 did not persist trade-level records; the audit
regenerated them deterministically from the frozen engine and reconciled to the published aggregates.)

## 12. Missing-data sensitivity

SC01 recomputed under two universes (using the engine signals and independent exit):

| Universe | Trades | Net expectancy @7 bp |
|---|---:|---:|
| All retrieved symbols | 1,157 | −6.431 bp |
| Clean symbol-sessions only (≥340 bars) | 1,063 | −6.369 bp |

Difference **0.06 bp** — missing/incomplete bars cannot materially bias the batch (the ~9%
stale-bar rate is handled by the engine's per-bar stale filter). This is a data-quality diagnostic
only; no strategy was optimized.

## 13. Known-answer tests

Tiny synthetic datasets with exactly known outcomes, run against the engine:

| # | Case | Engine result | Expected | Pass |
|---|---|---|---|---|
| 1 | Guaranteed +1R winner | `target @101` | target | ✅ |
| 2 | Guaranteed −1R loser | `stop @99` | stop | ✅ |
| 3 | Target & stop both in same bar | `stop` | stop-first | ✅ |
| 4 | Gap through stop | exit 99.0 | spec: bar open 97.0 | ❌ (documented deviation) |
| 5 | Time-stop trade | `time`, hold 10 | time, 10 bars | ✅ |
| 6 | Zero-volume / stale bar | stale=True | stale | ✅ |
| 7 | Session boundary | per-date keying | no merge | ✅ |
| 8 | ROC known values | 0.009259 | 109/108−1 | ✅ |
| 9 | ATR known values | 2.0 | 2.0 | ✅ |
| 10 | `trig_ok` close-above | True | True | ✅ |

9/10 pass; case 4 is the gap-through deviation quantified in §8 as immaterial.

## 14. Independent implementation

Every audit figure above was produced by code that does **not** call the engine's computation
helpers — separate ROC/ATR/rolling/VWAP/5m loops, a separate execution walk, separate MFE/MAE and
P&L, and a separate metric aggregation. The engine was imported only to generate the signals under
test and to be the object of the synthetic known-answer cases.

## 15. Final classification

### A — DATA PIPELINE VERIFIED

No material retrieval or calculation error was found. Feature calculations, 5m aggregation, the PIT
universe, entry/stop/target/exit logic, MFE/MAE and cost application all reproduce exactly under an
independent implementation; the batch aggregates reconcile.

**Non-material findings (recorded, not blocking):**
1. Gap-through fills are modelled at the stop/target level rather than the bar open — mean impact
   **+0.06 bp**, biased in the strategies' favour.
2. One symbol-day (HEG 2026-09-07) contains 9 malformed bars (negative volume, a `low = 0`); the
   engine's stale filter removes the negative-volume bars.
3. A fixed ~197-symbol subset per session ends at 15:14 and ~9% of bars are stale; both lie outside
   the SC Batch 1 signal/execution window or are filtered, with a measured sensitivity of 0.06 bp.
4. "ATR(14)" is a mean-range ATR, a frozen definitional choice reproduced exactly.

**Implication:** the negative SC Batch 1 results are accepted as genuine under this dataset and
execution model. SC01–SC20 are **not** rerun; no corrections are required before interpreting the
batch. The locked segment remains sealed.
