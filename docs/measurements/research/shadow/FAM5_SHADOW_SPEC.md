# FAM5 — SHADOW VALIDATION SPEC (FROZEN)

**Cells:** `GAP_fade` · `PDL_fail` · `LATE_break` · `VWAP_snapback` · `LUNCH_break`

**Provenance:** the only five cells with positive trade-weighted net expectancy in **FAMILY BATCH 1**
(`research/fam_batch1/`, verdict **FAMILY FAIL**, shortlist empty). Family-wide max-T over 20 testable
cells gave observed best session t = **0.807** vs null p95 **3.233** → nothing is distinguishable from
noise. These five are therefore **leads, not findings**, and are frozen here for **shadow-only recording
on FRESH sessions**. No cell is modified, tuned, or "improved" — improving any of them is a new trial
needing new data.

**Status:** NOT historically validated. Shadow collection only. No orders. No live capital.

---

## 1. Frozen definitions (must never be edited)

Implemented in [`fam5_frozen.py`](fam5_frozen.py); sha256 **`6cd362d361d40da1f4131680ffe621883c65ee6def311683feb41a6f2a856e74`**
recorded in every shadow journal row. The engine delegates all time-window and level-touch logic to the
unit-tested shared module [`research/lib/levels.py`](../lib/levels.py) — see §7.

| Cell | Fam | Frozen signal rule | Direction | Frozen exit |
|---|--:|---|---|---|
| **GAP_fade** | 1 | prior-close gap `≥ +0.75%` or `≤ −0.75%`; first bar **index ≥ 1** whose close crosses back through the **session open** | fade (gap-up → SHORT, gap-down → LONG) | close of the **60th** 1m bar after entry |
| **PDL_fail** | 2 | first bar whose **low < prior-day low** and **close ≥ prior-day low** (wick below, close back inside) | LONG | close of the **60th** bar after entry |
| **LATE_break** | 2 | running high/low over **09:15–14:00**; first close beyond either edge **after 14:00** | direction of the break | close of the **60th** bar after entry |
| **VWAP_snapback** | 3 | 3-bar volume `≥ 2.5 ×` median of the prior 20 bars **and** `|close − session VWAP| ≥ 1.0%` | fade the stretch (above → SHORT, below → LONG) | close of the **60th** bar after entry |
| **LUNCH_break** | 11 | running high/low over **11:30–13:00**; first close beyond either edge **after 13:00** | direction of the break | **session close** |

Common frozen elements (identical to FAMILY BATCH 1):

- Entry = **next 1m bar open** after the completed signal bar; one signal per cell per symbol-session.
- Eligibility gate `ok(i)` = bar is not stale **and** has ≥16/20 nonzero-volume bars.
- PIT universe: trailing-5-session turnover ≥ ₹25 Cr, price ≥ ₹100, ≥16/20 nonzero bars, index/ETF excluded.
- Cost **7 bp** primary; **3 / 10 bp** sensitivity. Signalled exits are part of the frozen definition.

**No FAM5-A/B/C. No window, threshold, direction or exit change after any daily result.**

---

## 2. The estimand (read this before reading any result)

The statistical unit is the **trading session**, and the primary estimand is the **equal-weight mean of
per-session net expectancy in bp** — *not* the trade-weighted mean.

This distinction matters here. The five cells' **trade-weighted** net7 (+6.83 / +3.68 / +5.36 / +2.12 /
+5.15 bp) are **larger than their equal-weight session means**, because the high-activity days happen to
be the profitable ones:

| Cell | Trades | Net7 (trade-weighted) | **Session-mean net7 (estimand)** | Positive sessions | Session t |
|---|--:|--:|--:|--:|--:|
| GAP_fade | 1,016 | +6.83 | **+1.56** | 4/12 | 0.251 |
| PDL_fail | 2,060 | +3.68 | **−1.16** | 6/12 | −0.175 |
| LATE_break | 1,019 | +5.36 | **−7.14** | 4/12 | −0.808 |
| VWAP_snapback | 3,406 | +2.12 | **−1.89** | 4/12 | −0.261 |
| LUNCH_break | 5,140 | +5.15 | **+3.28** | 5/12 | 0.717 |

On the estimand, **only two of the five are even positive**, and none is remotely significant. The
trade-weighted positives are concentration artefacts of the 12 dev sessions. This is recorded *before*
any fresh data so it cannot be rationalised away later.

---

## 3. Evaluation rule (pre-declared)

Evaluated **once**, on fresh complete sessions, at the terminal checkpoint only. No peeking, no
mid-session evaluation.

1. **Primary test — Holm across the five.** Per-cell two-sided session-level t-test on equal-weight
   session net7. Holm–Bonferroni across the 5 cells at family α = 0.10. (Holm is used here because the
   cell set is fixed and small; the reviewer's rule.)
2. **Secondary multiple-testing control — family-wide max-T.** Same B = 5,000 shared session resample +
   shared sign flip + per-cell recentring as FAMILY BATCH 1. Record observed best t against null p95.
3. **Beta-residual condition (binding for PASS).** Regress session net7 on the NIFTY session return
   (bp); a PASS requires beta-adjusted residual expectancy **> 0**. Rationale: `LATE_break`'s +5.36
   trade-weighted is fully explained by market drift (residual **−9.37 bp**), and anything held to the
   close is a directional bet on the day.
4. **Cost robustness.** A PASS also requires **aggregate net @10 bp > 0**.

**Verdict:**

- **PASS** — at least one cell clears Holm p < 0.10 **and** beta-residual > 0 **and** net@10 bp > 0.
- **FAIL** — no cell clears Holm and no cell's equal-weight session mean exceeds the minimum
  detectable effect at the checkpoint (see §4).
- **INCONCLUSIVE → CLOSE** — otherwise. **Do not extend.** An underpowered null is a closed result,
  not a reason to collect more.

---

## 4. Terminal checkpoint and power (pre-declared; this is the honest part)

Single terminal checkpoint at **40 fresh complete sessions**, mirroring the OR1 FIRST checkpoint.

Power at n = 40 (80% power, α = 0.05 two-sided) detects ≈ `2.8·σ/√40 ≈ 0.44·σ`. With per-cell session
σ ≈ 16–31 bp that is a **minimum detectable effect of ≈ +7 to +14 bp** per session. Required n to detect
each cell's *observed* session mean at 80% power:

| Cell | σ (bp) | Observed session mean | n for 80% power |
|---|--:|--:|--:|
| GAP_fade | 21.5 | +1.56 | ≈ 1,497 |
| LATE_break | 30.6 | −7.14 | ≈ 144 |
| LUNCH_break | 15.9 | +3.28 | ≈ 183 |
| PDL_fail | 23.1 | −1.16 | ≈ 3,092 |
| VWAP_snapback | 25.1 | −1.89 | ≈ 1,383 |

**Consequence, stated in advance:** at 40 sessions the shadow can only confirm a large effect (≈ +8 bp
or better per session). If the true effects are of the size suggested by the dev sessions, the expected
outcome is **INCONCLUSIVE → CLOSE**, and that is a legitimate final answer — *not* a licence to extend.
No extension beyond 40 without a new, separately pre-registered trial.

---

## 5. Completeness and freshness (frozen)

A session is recorded **only if**:

- at least **90% of THAT session's point-in-time eligible symbols** have complete 1m bars reaching
  **15:00** and ≥ 200 bars each (same rule as OR1; denominator = PIT eligible, **not** the whole panel);
- the corpus is no more than **one trading day behind**; otherwise print
  `DATA STALE — SHADOW VALIDATION NOT CURRENT` and record nothing.

Point-in-time universe via [`pit_universe.py`](pit_universe.py); each journal row stores
`universe_version` (hash of the eligible set + prior-session basis) and `universe_size`.

---

## 6. 2026-10-01 — NOT genuinely unseen for these cells (checked)

`2026-10-01` is **user-ineligible** and **must not be counted** for FAM5:

- it is dense by raw rows (103,446), but only **293 of the ~484 eligible symbols** are present and
  reaching 15:00 → **293 < ceil(0.90 × 484) = 436** → it fails the §5 completeness rule;
- the partial 1m candles are retained (additive) but the day stays **backfillable-pending** and is not
  dev, not locked, and not an evaluation session.

Therefore the dev panel remains the 12 sessions (`…2026-09-23`) and the locked five
(`2026-09-24 … 2026-09-30`) stay sealed. The dense set has grown to 23 dates; the `present ≥ 0.9 ×
eligible` guard plus the hard locked-window assert is what keeps the locked five out.

---

## 7. Shared helper module (the real fix for the recurring bug class)

The minute-of-day-vs-bar-index bug appeared in **three** separate studies (`first_touch`,
`first_close_beyond`). Each was caught by a manual sanity check — i.e. by luck. It cannot recur in FAM5:

- [`research/lib/levels.py`](../lib/levels.py) — single source of truth for `window_indices`,
  `window_range`, `bar_index_at_or_after`, `first_close_beyond`, `first_failed_break`,
  `signed_ret_bp`, `gap_pct`, and `validate_session_minutes()` (raises loudly when handed 0-based
  indices instead of minutes).
- [`research/lib/test_levels.py`](../lib/test_levels.py) — 11 unit tests: known-null, known-edge
  (half-open windows, strict inequality, `start_index`/`start_min` gating), and the index-vs-minute
  regression.

```
$ python research/lib/test_levels.py
SELFTEST: ALL PASS (11 tests)
```

**Process requirement:** any engine in this program must import `levels.py` for time-window and
level-touch work, call `validate_session_minutes()` on its minute array, and re-run the unit tests before
any real run. Verdict / max-T logic must likewise be self-tested on synthetic known-null and known-edge
inputs before it is trusted (see `research/sc_grid1/verdict_selftest.py`).

The frozen FAM5 engine reproduces FAMILY BATCH 1 exactly — a fidelity anchor proving the shared helpers
did not change semantics:

```
$ python research/shadow/fam5_frozen.py --reproduce
cell             trades  expect    gross     net7  match
GAP_fade           1016    1016    13.83     6.83    OK
PDL_fail           2060    2060    10.68     3.68    OK
LATE_break         1019    1019    12.36     5.36    OK
VWAP_snapback      3406    3406     9.12     2.12    OK
LUNCH_break        5140    5140    12.15     5.15    OK
FIDELITY: ALL PASS
```

---

## 8. Pipeline (the actual blocker)

FAM5 records nothing until the daily pipeline runs. Required, in order:

1. determine the latest **completed** NSE session;
2. check freshness; raise `DATA STALE — SHADOW VALIDATION NOT CURRENT` when > 1 trading day behind;
3. **token refresh** for the Angel session — fetching 1m currently 403-throttles; the production
   fetcher's 400-symbol alphabetical cap is repaired at the ingestion layer only by
   [`or1_ingest.js`](or1_ingest.js) (production `scripts/fetchSessionOhlcv.js` is **not** modified);
4. fetch full 1m for the session's **PIT-eligible** universe and merge additively;
5. **validate completeness** (§5);
6. update the point-in-time corpus (trailing baselines from prior sessions only);
7. record **OR1 and FAM5** into the same journal, append the immutable session row, print status.

Other standing blockers: **no NSE holiday calendar** (`holidays.json` is `[]`), and **quote logging**
needs the app server running — without it, execution stays on the estimated model (last price +
Corwin–Schultz half-spread) and must be labelled as such.

Until the pipeline exists, `fam5` shadow sessions = **0 / 40**.

---

## 9. Hard rules

- Shadow only. **No orders**, no live capital.
- Fresh sessions only. The 12 dev sessions and the locked five are **spent**; do not mine them further.
- Nothing is edited after a daily result. A change is a new trial needing new data.
- Frozen production hashes stay untouched: `orderFlow.js`, `tradePlanner.js`, `follow.js`,
  `candidateGate.js`.
- Families 9 (order flow) and 12 (events) remain blocked on data (tick history, event timestamps, OI).
