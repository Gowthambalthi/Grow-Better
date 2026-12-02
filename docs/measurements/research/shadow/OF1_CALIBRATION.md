# OF-1 HISTORICAL CALIBRATION — DEVELOPMENT / CALIBRATION ONLY

> **This is NOT evidence.** These four tapes are calibration data under the standing discipline. Nothing here counts toward the 40-session shadow checkpoint, and OF-1 must NOT be tuned from these results. The frozen spec (`OF1_SHADOW_SPEC.md`) is unchanged.

**Data honesty:** deltas are *proxy delta (tick-rule + book-counter)*, never executed buy/sell volume; `bq`/`sq` are whole-book pending totals; no historical bid/ask prices exist (see `research/ORDER_FLOW_DATA_AUDIT.md`).

## 1. Tape guard (completeness) per session

| session | guard | rows | tape span IST | max gap | tape syms | eligible seen |
|---|---|---|---|---|---|---|
| 2026-09-28 | STREAM_GAP (8 min) | 3623040 | 556..930 min | 8.35 min | 938 | 543 |
| 2026-09-29 | OK | 4466164 | 556..931 min | 0.5 min | 967 | 551 |
| 2026-09-30 | STREAM_GAP (67 min) | 5522980 | 556..947 min | 66.8 min | 1404 | 566 |
| 2026-10-01 | LATE_START (09:22 IST) | 2522534 | 563..901 min | 31.68 min | 1145 | 546 |

## 2. Detector funnel (5m shocks -> confirmations -> signals)

| session | eligible bars | baseline ok | ret>=1% | vol>=4x | value>=Rs5cr | 1m confirm | proxy-delta | suppressed (1/sym) | signals |
|---|---|---|---|---|---|---|---|---|---|
| 2026-09-28 | 17829 | 14112 | 68 | 26 | 1 | 0 | 0 | 0 | 0 |
| 2026-09-29 | 20057 | 14330 | 82 | 26 | 0 | 0 | 0 | 0 | 0 |
| 2026-09-30 | 17965 | 2534 | 13 | 3 | 0 | 0 | 0 | 0 | 0 |
| 2026-10-01 | 8078 | 725 | 6 | 2 | 0 | 0 | 0 | 0 | 0 |
| **total** | 63929 | 31701 | 169 | 57 | 1 | 0 | 0 | 0 | 0 |

## 3. Signals

- total signals: **0** across 4 sessions
## 4. Returns (descriptive, not proof)

| metric | value |
|---|---|
| all trade metrics | n/a — no trades (0 signals) |

No returns to summarize: the detector emitted 0 signals across the four calibration tapes — see the funnel and the diagnosis below.

## 5. Event timeline audit (every signal)

| session | symbol | side | shock (IST) | confirm | offset | confirm after shock? | entry (IST) | exit30 bar | gross30 | net30 | delta ratio |
|---|---|---|---|---|---|---|---|---|---|---|---|

## 6. Sanity audit

### 2026-09-28
- PASS **no duplicate symbol/session signals** 0 signals / 0 unique symbols
- PASS **confirmation bar AFTER completed 5m shock bar (all signals)** offsets=[]
- PASS **shock minutes inside frozen window 10:15..14:15** range=[None, None]
- PASS **entry minutes inside 10:21..14:21 (T+6m rule)** range=[None, None]
- PASS **every emitted signal has vol_ratio >= 4 and delta_ratio >= 0.5** 
- PASS **no 14:59 fallback exits (30-min exits all resolvable)** fallbacks=0
- WARN signals exist to audit NO SIGNALS this session (record LOW SIGNAL FREQUENCY if the funnel shows candidates dying at the thresholds)

### 2026-09-29
- PASS **no duplicate symbol/session signals** 0 signals / 0 unique symbols
- PASS **confirmation bar AFTER completed 5m shock bar (all signals)** offsets=[]
- PASS **shock minutes inside frozen window 10:15..14:15** range=[None, None]
- PASS **entry minutes inside 10:21..14:21 (T+6m rule)** range=[None, None]
- PASS **every emitted signal has vol_ratio >= 4 and delta_ratio >= 0.5** 
- PASS **no 14:59 fallback exits (30-min exits all resolvable)** fallbacks=0
- WARN signals exist to audit NO SIGNALS this session (record LOW SIGNAL FREQUENCY if the funnel shows candidates dying at the thresholds)

### 2026-09-30
- PASS **no duplicate symbol/session signals** 0 signals / 0 unique symbols
- PASS **confirmation bar AFTER completed 5m shock bar (all signals)** offsets=[]
- PASS **shock minutes inside frozen window 10:15..14:15** range=[None, None]
- PASS **entry minutes inside 10:21..14:21 (T+6m rule)** range=[None, None]
- PASS **every emitted signal has vol_ratio >= 4 and delta_ratio >= 0.5** 
- PASS **no 14:59 fallback exits (30-min exits all resolvable)** fallbacks=0
- WARN signals exist to audit NO SIGNALS this session (record LOW SIGNAL FREQUENCY if the funnel shows candidates dying at the thresholds)

### 2026-10-01
- PASS **no duplicate symbol/session signals** 0 signals / 0 unique symbols
- PASS **confirmation bar AFTER completed 5m shock bar (all signals)** offsets=[]
- PASS **shock minutes inside frozen window 10:15..14:15** range=[None, None]
- PASS **entry minutes inside 10:21..14:21 (T+6m rule)** range=[None, None]
- PASS **every emitted signal has vol_ratio >= 4 and delta_ratio >= 0.5** 
- PASS **no 14:59 fallback exits (30-min exits all resolvable)** fallbacks=0
- WARN signals exist to audit NO SIGNALS this session (record LOW SIGNAL FREQUENCY if the funnel shows candidates dying at the thresholds)

**Sanity verdict:** all hard sanity checks passed — detector behaves consistently with the frozen spec on real tape

**Calibration classification (per instruction section 10): B — LOW SIGNAL FREQUENCY (do not loosen thresholds)**

## 7. Diagnosis — why the funnel produced 0 signals (descriptive)

Near-miss diagnostics (`--session=<day> --diagnose`) evaluate every 5m bar that passed ret+vol, reporting its baseline value and what L2/L3 WOULD say if the liquidity floor were ignored. This changes no signal; it explains the funnel.

| session | ret+vol candidates | pass Rs5cr floor | L2 if floor ignored | L3 if floor ignored | max baseline |
|---|---|---|---|---|---|
| 2026-09-28 | 26 | 1 | 14 | 1 | 5.89 Cr |
| 2026-09-29 | 26 | 0 | 17 | 0 | 3.705 Cr |
| 2026-09-30 | 3 | 0 | 0 | 0 | 1.86 Cr |
| 2026-10-01 | 2 | 0 | 1 | 0 | 1.556 Cr |

What killed the funnel (two independent gates, never both open at once):

1. **The Rs 5 Cr liquidity floor.** Every candidate except one lived in small/mid caps with 60-minute baselines of 0.1–3.7 Cr. That is exactly the spec's "high-liquidity regimes" conditioning doing its job — 1%/5m+4x-vol shocks concentrate in illiquid names, and the frozen rule refuses them.
2. **The confirmations.** On 09-28 the ONE floor-passing candidate (PAYTM, 5.89 Cr) failed the 1m direction confirmation, while the ONE candidate that would have passed L2+L3 (NEOGEN, delta ratio 0.67) had only 0.41 Cr of baseline and was correctly refused by the floor. On 09-29, 17/26 would pass L2 but **0/17 pass the proxy-delta >= 0.5 confirmation**.

The machinery demonstrably works on real tape (L2 and L3 both fire in the diagnostics; self-tests 19/19), and no signal was manufactured to make the report look busy. Per instruction section 10-B this is recorded as **LOW SIGNAL FREQUENCY — thresholds are NOT loosened**.

## 8. Data-quality findings (tape guard)

- **2026-09-28**: STREAM_GAP (8 min) — gap=8.35 min, stale-timestamp rows=0, span IST 555.5..930.1 min
- **2026-09-29**: OK — gap=0.5 min, stale-timestamp rows=0, span IST 555.6..930.6 min
- **2026-09-30**: STREAM_GAP (67 min) — gap=66.8 min, stale-timestamp rows=7, span IST 555.5..946.6 min
- **2026-10-01**: LATE_START (09:22 IST) — gap=31.68 min, stale-timestamp rows=9, span IST 562.9..901.4 min
- Only **2026-09-29** would pass the forward eligibility rules. 09-28 has an 8-minute capture stall at the open, 09-30 a **66.8-minute hole (10:30→11:36)**, 10-01 starts 09:22 and has a 31.7-minute hole.
- A few rows carry stale timestamps from earlier days inside the file (7 on 09-30, 9 on 10-01). The guard reads the STREAM START (first row), not the global minimum, so stale rows cannot masquerade as the session start.
- **No historical backtest beyond these four tapes is claimed.** No historical bid/ask prices exist; proxy delta stays labelled proxy delta.

## 9. Implementation notes (corrections made during calibration)

1. **Trace instrumentation added to `of1_frozen.py` `detect_session`** (optional `trace=` counters/timelines). Decision logic untouched; the self-test was re-run after the change: **19/19 PASS, exit 0**.
2. **Tape-guard start bug found and fixed** (implementation-only): the guard originally took the global minimum timestamp as the session start, which stale rows from earlier days misreported as a 15:32 start. Fixed to stream-start semantics with a stale-row counter; guards re-run for all four tapes.
3. **No OF-1 threshold, window, exit, or universe parameter was changed.** The frozen spec (`OF1_SHADOW_SPEC.md`) is byte-identical.

*Reproduce:* `python research/shadow/of1_calibration.py --session=<day>` for each tape (add `--diagnose` for section 7), then `--report`.
