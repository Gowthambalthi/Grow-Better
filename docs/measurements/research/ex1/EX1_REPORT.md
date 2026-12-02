# EX1 — Volume-Backed Extension → Exhaustion → Confirmed SHORT — RESULT

**Verdict: `FAIL — CLOSE EX1`.** Frozen grid of 36 trials on the development history; negative
**even before costs**, so no version is worth pursuing.

## Sample & method

- Complete dense panel: **22 sessions** (non-panel-comparable sessions excluded).
- PIT universe: trailing-5-session mean daily turnover **>= ₹50 Cr** (scalping floor), point-in-time.
- 1m primary with 5m/15m context. **10s/20s are not historically available** (only 4 tick days exist)
  and are out of scope for this run — a documented limitation, not a modelling choice.
- Costs: 7 bp primary + embedded 2 bp slippage; sensitivity 3/10 bp.
- Candidate extension events (ext ≥ 2 ATR, `roc3 > 0`): **638,374**.

## Frozen 36-trial grid — best rows (net expectancy @7 bp)

| trial | volume_mult | ext (ATR) | target | time stop | trades | win | gross PF | net PF | gross exp | **net exp** |
|---|---|---|---|---|---|---|---|---|---|---|
| t18 | 2.5 | 3.0 | 1.0R | 3 | 110,515 | 14.4% | 0.607 | 0.102 | −1.83 bp | **−8.83 bp** |
| t36 | 4.0 | 3.0 | 1.0R | 3 | 70,076 | 15.5% | 0.619 | 0.110 | −1.84 bp | −8.84 bp |
| t27 | 4.0 | 2.0 | 1.0R | 3 | 82,126 | 14.5% | 0.602 | 0.100 | −1.86 bp | −8.86 bp |
| t09 | 2.5 | 2.0 | 1.0R | 3 | 134,521 | 13.2% | 0.586 | 0.091 | −1.86 bp | −8.86 bp |

Best trial: net PF **0.102**, positive sessions **0.0%**, session-block CI **[−8.94, −8.64] bp**,
max symbol share 0.5%, top-10 share 0.5%, net exp @10 bp **−11.83 bp**. **Classification: FAIL.**

## Stage diagnostics (extension → exhaustion → confirmation), primary config

| stage | trades | win | gross PF | **gross exp** | net exp @7bp |
|---|---|---|---|---|---|
| A extension only | 606,391 | 5.0% | 0.353 | **−2.25 bp** | −9.25 bp |
| B + volume | 140,585 | 8.8% | 0.456 | −2.25 bp | −9.25 bp |
| C + ROC deceleration | 30,517 | 12.5% | 0.552 | −2.12 bp | −9.12 bp |
| D + exhaustion candle | 22,342 | 12.7% | 0.585 | −1.84 bp | −8.84 bp |
| E full confirmed | 10,153 | 14.7% | 0.629 | **−1.75 bp** | −8.75 bp |

**Where the (absent) edge lives:** each added filter improves the fade monotonically
(A → E: win 5.0% → 14.7%, gross exp −2.25 → −1.75 bp), so the exhaustion/confirmation overlay is
doing real work — but **every stage is already negative before costs**. Fading these extensions
never pays for itself, so EX1 is closed rather than iterated.

## Discipline

Frozen before measurement: grid, targets (0.5/0.75/1.0R), time stops (1/2/3 bars), stop cap (0.7%),
anti-chase (25% of R), context filter (15m ROC ≥ 0 and above VWAP). No threshold changed after
results; 36 trials recorded in [`registry.jsonl`](registry.jsonl); stages in [`stages.json`](stages.json);
best in [`verdict.json`](verdict.json). OR1, AR1, production, OF01/OF03 and Phase 5A untouched.

## Implementation notes (honest)

- 10s/20s execution cannot be tested historically — only 1m. This weakens the "scalp" claim but not
  the sign of the result.
- Exhaustion "library" required any one of E1–E4; ROC deterioration always required (spec §6).
- Sub-minute time stops (30 s) are not modelable on 1m bars; 1/2/3-bar stops used instead.
