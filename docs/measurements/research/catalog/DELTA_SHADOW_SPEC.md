# DELTA SHADOW SPEC — NO SURVIVORS (EMPTY)

**Status: nothing frozen for shadow collection.**

The delta sweep resolved to **DELTA FAIL** with a **shortlist of `[]`**
(see [DELTA_REPORT.md](DELTA_REPORT.md), [results.json](results.json)). No cell cleared the
family-wide max-T (best observed session t **0.637** vs null p95 **2.838**), so there is **no cell to
freeze, no shadow journal, and no FAM5-style recording**.

Per the standing rule, this is the correct and final outcome for this batch: a FAIL with an empty
shortlist closes it. The 12 dev sessions are spent for a decision.

## What would have gone here (the frozen rule, ready for a future survivor)

Had a cell survived, it would have been frozen exactly as FAM5 was, and only these would apply:

- **One journal, one completeness check.** Recorded forward in the OR1/FAM5 journal;
  `≥90% of that session's PIT-eligible symbols reaching 15:00` decides whether a session counts.
- **Estimand = equal-weight mean of per-session net expectancy (bp)** — not the trade-weighted mean.
- **Evaluation:** Holm across the frozen survivors at family α = 0.10 (primary); family-wide max-T as
  the secondary control; **binding** beta-residual > 0 and aggregate net @10 bp > 0 for a PASS.
- **Fresh sessions only.** No evaluation on the 12 dev sessions, the locked five, or `2026-10-01`.
- **"Polish" is a new pre-registered trial on new data** — never tuned on the data that found it.

## The one lead, recorded for the record

`CPR_fade` (Camarilla H3/L3 fade) is the delta's top row: gross **+16.22 bp**, net7 **+9.22 bp**,
net10 **+6.22 bp**, beta 0.29, beta-residual **+11.5 bp**, win 52%. It is **not** frozen because its
session t is **0.637** (adjusted p 0.966) — one cell of fifteen on the sessions that found it, i.e.
indistinguishable from search noise. If it is ever pursued, it must be **re-derived on fresh sessions
as a single pre-registered trial**, not tuned on these.

## Blocked

Forward recording of any future survivor needs the daily pipeline (1m ingest, token refresh,
staleness alert, holiday calendar, one journal), which is **still unbuilt**. Without it, a survivor
would collect **0 sessions**.
