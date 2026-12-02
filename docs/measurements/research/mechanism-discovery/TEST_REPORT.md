# New Research Cycle — One-Shot Historical Test Report

**Scope:** NORMAL NSE STOCKS ONLY. No futures, no options, no production changes, no live trading.
This is **one** historical test of the two frozen mechanisms from
[MECHANISM_DISCOVERY.md](MECHANISM_DISCOVERY.md). No thresholds, filters, costs or horizons were
changed after seeing any result (`DISCOVER → FREEZE → TEST`).

**Amendments applied**
1. New scalp mechanism renamed **S2 → AR1** ("aggressive move → absorption → release"), definition
   unchanged, **DIAGNOSTIC ONLY**.
2. I1 tested exactly once on the frozen definition; **no new entries after 14:50**, existing
   positions use the frozen 15:00 exit.
3. Sample/density audit performed and the universe filter made **point-in-time** (no look-ahead).
4. Cross-sectional dependence reported via session-level analysis (no per-trade independence claim).

Artifacts: [`audit.json`](audit.json) · [`i1_results.json`](i1_results.json) ·
[`ar1_results.json`](ar1_results.json) · scripts [`audit_sample.py`](audit_sample.py),
[`run_i1.py`](run_i1.py), [`run_ar1.py`](run_ar1.py).

---

## 1. Sample / density audit (amendment #3)

| question | finding |
|---|---|
| why only 22 dense sessions | row density is 99.4% concentrated in 22 sessions. Out of **145 dates** in the 1m corpus, **22** carry ≥10k rows/session (2026-08-31 … 2026-09-30) and **123** carry only ~200–6k rows |
| which sessions excluded | the **123 sparse sessions** (2026-02-27 … 2026-08-28). They contain only **18–21 symbols each** |
| symbols per dense session | **ramps**: 174 on 2026-08-31 → **1028** for 2026-09-01…09-25 → 1007 on 09-28/29 → 854 on 09-30 |
| are exclusions biased | **yes.** Across all sparse days only **21 distinct symbols** appear; the top-3 (POLICYBZR, MRF, GKENERGY) are **22.7%** of sparse rows. Sparse sessions are both **symbol-biased** (a handful of long-history names) and **date-biased** (Feb–Aug only). Excluding them is correct, but it discards **all history before 2026-08-31** |
| date used for `avgTurnoverCr` | universe snapshot `generatedAt = 2026-09-30T13:48:43Z` — i.e. **at/after every test session** |
| does it contain future information | **YES — look-ahead.** Using the 09-30 snapshot to filter symbols on an 08-31 or 09-07 session leaks future liquidity |

**Resolution (required by the brief, not a tune):** the ₹25 Cr threshold is **unchanged**, but the
input is computed **point-in-time** — trailing mean daily turnover and trailing median daily range
over **prior dense sessions only** (up to 20, minimum 5). Sessions **2026-08-31…09-04** are skipped
because <5 prior dense sessions exist. This leaves **17 usable sessions**, each with ~550–590
symbols passing the point-in-time liquidity screen.

---

## 2. I1 — Opening-range imbalance → continuation (FROZEN, single test)

Frozen definition used verbatim; cost 7 bp primary, 3/10 bp sensitivity; execution **estimated**
(last price + modelled half-spread; no quote prices exist); STOP assumed first when a 1m bar could
hit both stop and target; one signal per symbol per session.

### Headline (all trades, OOF-style over the usable sessions)

| metric | value |
|---|---|
| trades | **79** |
| win rate | **55.7%** |
| **gross** expectancy | **+20.03 bp** |
| gross PF | **1.58** |
| **net expectancy @7 bp** | **+13.03 bp** |
| **net PF @7 bp** | **1.34** |
| net expectancy @3 bp / @10 bp | +17.03 / **+10.03 bp** |
| net PF @3 bp / @10 bp | 1.47 / **1.26** |
| mean hold | 223.6 min |
| exit reasons | time 61, stop 10, target 8 |
| distinct symbols | 73 |
| max single-symbol share of P&L | **6.9%** |

### Cross-sectional dependence — session-level analysis (amendment #4)

- **positive sessions: 8 / 15 = 53.3%**
- mean session return **+5.65 bp**, median **+5.48 bp**
- **worst session: 2026-09-29, −81.29 bp** · **best session: 2026-09-18, +95.75 bp**
- **session-block bootstrap 95% CI: [−22.75, +34.24] bp** — **crosses zero**

Per-session detail:

| session | trades | net exp bp | net PF | win |
|---|---|---|---|---|
| 2026-09-08 | 5 | +5.48 | 1.13 | 0.40 |
| 2026-09-09 | 6 | −25.98 | 0.39 | 0.50 |
| 2026-09-10 | 1 | +36.41 | ∞ | 1.00 |
| 2026-09-15 | 11 | **+95.62** | 3.20 | 0.73 |
| 2026-09-16 | 3 | −36.29 | 0.37 | 0.67 |
| 2026-09-17 | 4 | +35.37 | 2.39 | 0.50 |
| 2026-09-18 | 7 | **+95.75** | 10.77 | 0.71 |
| 2026-09-21 | 11 | −23.14 | 0.44 | 0.45 |
| 2026-09-22 | 5 | −1.27 | 0.94 | 0.60 |
| 2026-09-23 | 5 | −69.38 | 0.00 | 0.00 |
| 2026-09-24 | 2 | +87.45 | ∞ | 1.00 |
| 2026-09-25 | 3 | −74.88 | 0.07 | 0.67 |
| 2026-09-28 | 7 | +23.15 | 6.72 | 0.71 |
| 2026-09-29 | 3 | −81.29 | 0.00 | 0.00 |
| 2026-09-30 | 6 | +17.75 | 1.38 | 0.67 |

Two zero-signal sessions (2026-09-07, 2026-09-11) had no trades. Entry-hour concentration is benign
(10:00 → 59, 11:00 → 9, 12:00 → 5, 13:00 → 3, 14:00 → 3). **Tail dependence is high: the top-10
trades are 57.3% of gross profit.**

### Gate evaluation (frozen `MECHANISM_DISCOVERY.md` §9)

| gate | requirement | result |
|---|---|---|
| 1 | net > 0 at 7 bp **and** 10 bp | **PASS** (+13.03 / +10.03) |
| 2 | PF above 1 | **PASS** (1.34) |
| 3 | robust across sessions | **FAIL** — 53.3% positive, CI [−22.7, +34.2] crosses 0 |
| 4 | not tail-dependent | **FAIL** — top-10 = 57.3% of gross profit (limit 40%) |
| 5 | not symbol-dependent | **PASS** — max symbol 6.9%, 73 symbols |
| 6 | survives dedup / one-position | **PASS** — 1 signal/symbol/session, no overlap |
| 7 | independent observations | **FAIL** — 79 (< 200 required) |
| 8 | no post-hoc tuning | **PASS** — definition unchanged |

> **I1 status: NOT A CANDIDATE.** The point estimate is positive after realistic cost, but the
> mechanism fails session-robustness, tail-dependence, and the independent-observation floor. Its
> expectancy is carried by two strong sessions (2026-09-15/18) and a handful of trades. Per the
> frozen rule, I1 is **rejected as-is and NOT tuned**; any change would be a new, separately
> pre-registered mechanism.

---

## 3. AR1 — Aggressive move → absorption → release (DIAGNOSTIC ONLY)

Status is fixed: **AR1 — DIAGNOSTIC / INSUFFICIENT SESSION HISTORY.** No pass/fail validation
decision is made (only 4 complete tick sessions exist).

Data: complete tick days **2026-09-28 / 29 / 30 and 10-01**. A 5th file
(`ticks-2026-10-05.jsonl`, current day, in progress) was **excluded a-priori**, not for results.
Symbol set: top-200 by `avgTurnoverCr` (snapshot; diagnostic only). Cost 7 bp primary;
execution **estimated**.

### Event funnel (event count vs actual trade count)

| day | symbols | bursts | absorption confirmed | triggers | trades |
|---|---|---|---|---|---|
| 2026-09-28 | 191 | 5,352 | 186 | 10 | 10 |
| 2026-09-29 | 192 | 6,966 | 188 | 10 | 10 |
| 2026-09-30 | 199 | 6,953 | 149 | 6 | 6 |
| 2026-10-01 | 195 | 5,539 | 70 | 1 | 1 |
| **total** | | **24,810** | **593** | **27** | **27** |

### Descriptive results (no decision)

| metric | value |
|---|---|
| trades | **27** |
| win rate (net) | **3.7%** |
| win rate (gross) | **70.4%** |
| gross expectancy | **−1.52 bp** |
| gross PF | **0.55** |
| net expectancy @7 bp | **−8.52 bp** (net PF 0.01) |
| net expectancy @3 bp / @10 bp | −4.52 / −11.52 bp |
| mean hold | 7.7 grid bins (~38 s) |
| exit reasons | target 19, stop 5, time 3 |
| distinct symbols | 20 · max single-symbol share **17.3%** |

### Path behaviour / geometry (the diagnostic finding)

- **mean target distance +2.62 bp** (median 2.09 bp) vs **mean stop distance 16.16 bp**
  (median 14.58 bp) → realised reward-to-risk ≈ **1 : 6 against**.
- The release trigger fires on the first tick move beyond the absorption micro-range, so the
  captured reversion (the pre-burst extreme) is usually only ~2 bp away, while the protective stop
  sits ~16 bp away. Directionally the mechanism "works" (70% of gross outcomes are wins) but the
  payoff geometry makes expectancy **negative before cost**, hence deeply negative after the 7 bp
  charge.
- Overlap/dedup: bursts are frequent (24,810) but only 593 survive absorption and only 27 survive
  the trigger + target-validity rule; a **120 s cooldown** collapses overlapping bursts so they are
  not treated as independent trades.

### Execution assumptions & microstructure evidence

- Execution is **estimated** (last price + modelled half-spread). There is **no bid/ask price data**
  anywhere, so fill quality at these horizons cannot be measured.
- The results are consistent with **bid/ask / microstructure effects dominating at sub-10 bp
  scale**: recovered reversion distances (~2 bp) are smaller than any plausible round-trip cost
  (≥5 bp at ₹4L), so this event structure cannot be evaluated as an edge without genuine quotes.

---

## 4. Non-actions (respected)

- OF04 / OF05 / OF05b: not modified, not re-run, not tuned; no OF05c; no I1b.
- No thresholds, filters, costs, horizons changed after results.
- No optimisation toward PF 1.6 or 73% win rate.
- Production, OF01/OF03, Phase 5A, Server.js: untouched.
- Normal NSE stocks only; no futures; no automatic orders; no live trading.

## 5. Overall outcome

- **AR1 — DIAGNOSTIC / INSUFFICIENT SESSION HISTORY** (descriptive only; not a validated edge).
- **I1 — REJECTED as-is** (positive point estimate, but not session-robust, tail-dependent, and
  below the independent-observation floor). Preserved unmodified; no tuning applied.
- Neither mechanism produces a candidate that clears the frozen historical gate. Both definitions
  and all raw results are preserved for the record.
