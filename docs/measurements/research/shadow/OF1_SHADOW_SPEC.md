# OF1_SHADOW_SPEC — Shock-Flow Continuation (pre-registration)

**Written:** 2026-10-05 · **Status:** PRE-REGISTERED BEFORE ANY RUN — no instance of this
mechanism has been executed on any data, historical or fresh, at the time of writing.
**Data audit this rests on:** [`research/ORDER_FLOW_DATA_AUDIT.md`](../ORDER_FLOW_DATA_AUDIT.md)

> **Hypothesis (literature-led, not data-mined):** on NSE cash equities, an abnormal
> 5-minute price/volume event, confirmed by the next 1-minute price reaction AND by
> proxy order-flow imbalance in the same direction, predicts a directional move that can
> be captured over a 5–30 minute horizon in high-liquidity names.
>
> Literature basis (declared, not searched): NSE order-imbalance predictability is
> strongest in the first ~5 minutes and fades toward ~30 minutes, and is stronger in
> high-liquidity regimes (ScienceDirect S1544612320316779). Horizon and liquidity
> conditioning come from there; every numeric threshold below is fixed a priori and
> NONE may be gridded.

## 0. What this mechanism is allowed to touch

- **Fields (all possessed, per audit):** tick tape `{t, s, p, q, v, bq, sq}` only.
  Derived: 1m/5m bars, traded value, **proxy delta** (tick-rule + book-counter basis,
  validated 98.75% vs legacy replay), cumDelta, book-pressure level `bq/(bq+sq)`.
- **Forbidden:** any bid/ask price, any spread, any historical aggressor flag, any
  `bq/sq`-as-executed-volume reading, any candle-pattern batch, any locked-session data.
- `bq`/`sq` = whole-book **pending** quantity totals (audit §2). Proxy delta must be
  labelled "proxy delta (tick-rule + book-counter)" everywhere it appears.
- OR1 is untouched: this spec adds a cell; it changes no OR1 parameter, target, filter
  or direction. OR1 remains SHADOW/PROVISIONAL at 2/40.

## 1. Universe and eligibility

- **Exchange/segment:** NSE cash equities only. No futures/options/ETF/SME/T2T.
- **Session:** normal NSE trading days, 09:15–15:00 IST. Holidays never count.
- **Symbol eligibility:** PIT-eligible (`research/pit_universe.py`) ∩ present in the
  day's tick tape.
- **Liquidity floor (single fixed value, a priori):** the symbol's traded value during
  the 60-minute baseline window (Σ p·q from the tape) must be ≥ **₹5,00,00,000 (₹5 Cr)**.
  Rationale: the cited evidence is strongest in high-liquidity names; this is the ONE
  conditioning variable and it is not searched.
- **Session eligibility (for counting toward the checkpoint):** the day's tape must span
  ≥ 09:15 and ≤ 15:00 with no gap > 5 minutes, and ≥ **150** PIT-eligible symbols must
  appear. Otherwise the session is marked `INELIGIBLE-OF1` in status — reported, never
  silently skipped, never counted.

## 2. The rule (all parameters frozen)

Evaluated at each completed **5m bar** `[T, T+5m)`; all times are bar-start IST.

**Layer 1 — 5m information shock.** A bar qualifies when ALL hold:
- 5m return `|close/close_prev − 1| ≥ 1.0%`
- 5m volume `≥ 4 × median(5m volume of the preceding 12 completed 5m bars)` —
  the full 60-minute baseline must be present
- **eligible T window: 10:15 ≤ T ≤ 14:15.** 10:15 is the earliest bar with a complete
  60-minute baseline from 09:15; 14:15 guarantees entry + 30-minute hold ends before 15:00.
- shock direction = sign of the 5m return (long if up, short if down).

**Layer 2 — 1m structure confirmation.** The next completed 1m bar `[T+5m, T+6m)`:
- closes in the shock direction: `sign(close − open) == shock direction`
- has non-zero volume.

**Layer 3 — order-flow confirmation.** On that same 1m bar (proxy delta, frozen
`classify()` logic: bidask-rule if prices ever exist, else exchange-qty Δbq vs Δsq,
else tick rule; weight = `q` else 1):
- `sign(delta) == shock direction`
- `|delta| ≥ 0.5 × bar volume` (classified flow must support at least half the bar).

**Layer 4 — entry, execution, exit.**
- **Entry:** open of the 1m bar starting at `T+6m`. Maximum **1 signal per symbol per
  session** (first qualifying shock only). Both directions allowed.
- **Cost gate:** the ₹5 Cr liquidity floor is the a-priori "move must pay costs" gate.
  Net per trade = signed gross bp − **7 bp**; pre-declared sensitivity at **10 bp**.
  Gross bp = `(exit − entry)/entry × 10⁴` for longs, `(entry − exit)/entry × 10⁴` for shorts.
- **Primary exit (the pre-registered horizon):** close of the 1m bar starting at
  `entry_time + 30 min`; if that start ≥ 15:00, exit at the 14:59→15:00 bar close.
- **Secondary exit (pre-declared, descriptive decomposition only — NOT a second
  strategy):** close of the 1m bar starting at `entry_time + 5 min`. Recorded for
  mechanism understanding (does the edge front-load like the literature says?).
  Only the 30-minute horizon enters the PASS rule.

## 3. Estimand and decision rule (identical structure to OR1)

- **Estimand:** equal-weight **session mean** of per-trade net bp (not trade-weighted —
  the FAM5 lesson: trade-weighted positives were concentration artifacts).
- **Unit of inference:** session. Fresh complete sessions only. No locked data, no
  re-reads of past tapes for evaluation.
- **Checkpoint:** 40 fresh sessions (terminal 80, no extension).
- **PASS requires ALL four, at the 40-session checkpoint:**
  1. session mean net > 0
  2. session-block bootstrap 95% CI lower bound > 0
  3. ≥ 60% of sessions positive
  4. session mean net @10bp > 0
- **FAIL** if any condition fails. FAIL is written to History and never deleted.
- **Multiple testing:** this is ONE pre-registered mechanism = ONE primary test
  (α = 0.05, two-sided). The secondary 5-minute exit and any per-layer diagnostics are
  descriptive and make no claim. Any parameter change after the first fresh session is
  recorded ⇒ the original OF-1 trial is closed as FAILED-BY-AMENDMENT and a changed rule
  is a NEW trial on NEW data.
- **Directional coverage** (BUY vs SELL counts) is reported at every checkpoint — OR1's
  seven-consecutive-SELL lesson is inherited here as a monitoring item, not a filter.

## 4. Recording and status

- Recorded by the daily pipeline (`research/pipeline/`) into the shared journal as cell
  **`OF1`**, with `PROVISIONAL — NOT CONFIRMED` semantics until 40 sessions.
- `status.py --target` shows `OF1 X/40` alongside OR1/FAM5. `INELIGIBLE-OF1` sessions are
  listed separately with reason.
- No Telegram, no orders, no board signal. Shadow only.
- Everything (signals, diagnostics, coverage) is written through `jsonsafe` so no
  non-finite float ever reaches the journal.

## 5. Self-test requirement (must pass BEFORE the first real run)

`research/shadow/of1_frozen.py --selftest` runs on synthetic tapes with known answers:
- **known-null:** random-walk tape, symmetric noise ⇒ detector emits 0 signals OR its
  session-mean net is statistically indistinguishable from 0 across many synthetic days;
- **known-edge:** injected shock + confirmation with deterministic +40 bp drift ⇒
  detector must find the signals, direction must match the injection, and the 30-min
  estimator must recover ≈ the injected edge (within tolerance);
- **adversarial:** same tape with `bq/sq` shuffled ⇒ Layer-3 confirmation must fire less
  (the flow layer is not vacuous); a 0.9% move / 3.9× volume near-miss must NOT fire
  (thresholds are exact, not fuzzy).
- Bug class guard: tests must exercise minute-of-day vs bar-index handling (the three
  historical bugs of this program) — eligible-window assertions are made in IST wall time.

## 6. What happened before this spec existed

Nothing for OF-1. The four recorded tapes (2026-09-28…10-01) and the legacy replay files
are **development-class data** under the standing discipline: if anyone ever runs OF-1 on
them, the output is descriptive calibration only, is labelled as such, and can never
count toward the 40-session checkpoint. The verdict logic itself has only ever been
tested on synthetic known-null/known-edge tapes (§5).
