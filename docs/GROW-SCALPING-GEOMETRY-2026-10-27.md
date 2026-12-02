# GROW Scalping (GS15 / GS05 / GS01) — measured geometry, 2026-10-27

**Result: the specified geometry does not work, and no target/stop/hold inside the
tested range rescues it.** This is the record of the measurement, not a proposal to
trade it.

## What was measured

Spec under test (`strategies/grow/growScalping.js`):

| setup | frame | target | stop | max hold | extra gate |
|---|---|---|---|---|---|
| GS15 | 15m | +0.65% | −0.35% | 15m | RVOL ≥ 1.8x, turnover ≥ ₹5 Cr, body ≥ 60%, EMA9>EMA21, rising VWAP |
| GS05 | 5m | +0.65% | −0.35% | 10m | 5m velocity ≥ 0.80%, pullback to 1m EMA9, turnover ≥ ₹5 Cr |
| GS01 | 1m | +0.65% | −0.35% | 6m | RVOL ≥ 2.5x, ROC3 ≥ 0.35%, body ≥ 65%, turnover ≥ ₹5 Cr |

Common: +0.30% breakeven lock, no overnight hold.

Runs:

- `node scripts/backtestGrowScalping.js --symbols=250 --trailing=1 --gs15Target=0.65 --gs01Target=0.65`
  — 250 symbols, 3,32,64,110 1-minute bars, **66,379 trades**.
- `node docs/measurements/scratch/gs_geometry_study.js 200` — 200 symbols, 2,77,02,325 bars, 52,367
  signals; every target/stop/BE cell simulated on the *same* signals.
- `node docs/measurements/scratch/gs_geometry_study.js 120` — widened grid: targets 0.35→2.50%,
  stops 0.20→1.00%, holds 6/10/15m and 30m.

Cost: 0.10% round trip (5 bps/side) charged in R, fill at the next bar's open,
pessimistic same-bar tie (stop wins), no overnight hold.

## The headline

| cohort | trades | win% | PF @0.05% | expectancy |
|---|---|---|---|---|
| whole family | 66,379 | 20.3% | **0.33** | **−0.354R** |
| GS15 | 5,540 | 24.7% | 0.43 | −0.279R |
| GS01 | 42,942 | 20.5% | 0.32 | −0.363R |
| GS05 | 17,897 | 18.3% | 0.34 | −0.357R |

At **zero** cost the family is still −0.196R per trade, so this is not a fee
problem alone. Resolution mix: TARGET 5.1%, STOP 35.3%, BREAKEVEN 25.4%,
MAX_HOLD 34.2%.

## Why: at a 0.35% stop, cost is 29% of the risk

A 0.35% stop with a 0.10% round trip pays **0.29R of cost on every trade**; the
target is only 1.86R away. Gross you would have to hit the target ~60% of the
time to break even, and it is touched **5.1%** of the time. The geometry is
arithmetically unable to pay for itself before the signal quality question even
starts.

This is exactly the finding from the KEYIDEA study, in a harsher form: cost lives
in the same unit as the edge, and shrinking the stop shrinks the denominator
without shrinking the cost.

## The grid: no cell clears zero

8 targets × 7 stops × 2 breakeven settings × 2 holds = 224 cells per setup.
**Zero** cells have a 95% interval entirely above zero, in any setup.

Best cells all sit at the widest stop tried (1.00%), which is telling: at a 1.00%
stop the cost drops to 0.10R, so the *gross* edge is approximately **zero** and the
ranking is dominated by how much cost the stop dilutes.

| setup | shipped cell (0.65/0.35/+0.30 BE) | best cell found | best cell's CI |
|---|---|---|---|
| GS15 | −0.289R | −0.094R (1.80%/1.00%/BE) | [−0.11, −0.07] |
| GS05 | −0.292R | −0.083R (2.50%/1.00%/BE) | [−0.09, −0.07] |
| GS01 | −0.287R | −0.090R (1.80%/1.00%/BE, 30m) | [−0.10, −0.08] |

The +0.30% breakeven lock is **not** the cause: removing it moves each setup by
about 0.01R (−0.295 vs −0.286 on GS15, −0.310 vs −0.306 on GS05).

## The earlier 12-symbol result did not reproduce

`docs/measurements/scratch/grow_scalping_backtest_results.json` (12 large caps, trailing BE off,
0.55%/0.50%) measured PF 1.21 and +0.076R. On 250 symbols the same family
measures PF 0.33 and −0.354R. Twelve liquid names was a small, favourable sample,
not an edge.

## If this family is to be revived, the entry has to change — not the exits

1. **Stop width first.** A scalp whose stop is 0.35% cannot pay 0.10% of cost.
   The stop must be ≥1% (cost ≤0.10R) for the arithmetic to allow a profit at all.
2. **Do not chase.** These signals fire on the bar that already moved (RVOL +
   ROC3 + 65% body), and the harness fills one minute later at the open — buying
   the top of the burst. A limit entry on the pullback (or an entry that requires
   price to reclaim the burst bar's midpoint) is a different trade and has not
   been measured yet.
3. **Expectancy per trade, not win rate.** At a 0.35% stop and 0.65% target the
   win rate looks respectable (20-30%) and still loses; the scorecard that
   matters is netR per trade after cost.

## Entry families: also tested, also nothing

`docs/measurements/scratch/gs_entry_study.js` (120 symbols, 1,87,70,846 bars, 36,339 signals; discovery 27,786 /
holdout 8,553) re-priced four entry families on the same tape — momentum at market, momentum on
0.10/0.20/0.30% pullback limits, fade at market, fade on pullback limits — across 4 stops x 5
targets x 2 breakeven settings (320 cells):

- **Zero cells positive in either period.**
- Best cell: momentum, 0.30% pullback, 1.00% stop, 0.35% target, +0.30% BE → −0.015R discovery,
  −0.026R holdout. Note that the "best" geometry is a tiny target with a stop three times wider.
- At the shipped 0.65%/0.35% geometry: chase −0.292R, 0.10% pullback −0.299R, 0.20% −0.279R,
  0.30% −0.225R; fade −0.265R, and fade-on-pullback gets steadily worse (−0.30, −0.37, −0.51R).

## The signal itself has no edge (this is the finding that ends the search)

`docs/measurements/scratch/gs_signal_information.js` removes the exits entirely and asks the only remaining
question: after a signal, in its own direction, how far does price drift before any stop or
target? Basis points of price, 120 symbols, 36,339 signals.

| cohort | n | +5m | +10m | +15m | +30m | MFE | MAE |
|---|---|---|---|---|---|---|---|
| all | 36,339 | +0.4bp | +0.4bp | **+0.9bp** | +0.2bp | 71bp | 64bp |
| GS15 | 2,850 | +0.2bp | −0.9bp | **−1.4bp** | −2.5bp | 59bp | 56bp |
| GS05 | 9,964 | +0.7bp | +1.7bp | **+2.4bp** | +1.9bp | 87bp | 76bp |
| GS01 | 23,525 | +0.3bp | −0.1bp | **+0.6bp** | −0.2bp | 66bp | 60bp |

Round-trip cost is **10bp**. The best cohort carries 2.4bp of drift — a 4x shortfall — and MFE
and MAE sit within 7bp of each other, which is a coin flip with symmetric excursions rather
than a weak edge.

Conditions, +15m drift with 95% CI (nothing clears 10bp):

| condition | +15m | 95% CI |
|---|---|---|
| side LONG | +2.1bp | [+1.1, +3.1] |
| side SHORT | **−1.9bp** | [−3.1, −0.6] |
| block 09:30-10:00 | −1.6bp | [−3.5, +0.2] |
| block 11:00-12:00 | +3.6bp | [+1.7, +5.5] |
| block 14:30+ | +2.6bp | [+0.4, +4.7] |
| rvol 0-2x | +1.9bp | [+0.2, +3.6] |
| rvol 2-4x | +0.1bp | [−1.2, +1.4] |
| rvol 4x+ | +1.1bp | [−0.2, +2.4] |

The short side is the one condition that is *significantly negative*, so it is the only part of
the family with measurable wrong-way information — but removing it still leaves LONG at +2.1bp
against 10bp of cost.

## Conclusion

Three independent measurements agree: the exit grid (224 cells, none positive), the entry grid
(320 cells, none positive in either period), and the drift test (best conditional expectation
2-4bp against 10bp of cost). **This is a property of the signal, not of the execution.** No
target, stop, hold, breakeven rule, limit order or fade can create an edge that is not in the
signal.

No configuration of this family is recommended for the live book. A viable 0.65% scalp needs a
round trip near 2bp and a drift above it; at Indian intraday cost a target/cost ratio of about
6.5:1 (0.65% against 0.10%) leaves no room, and the measured ratio would need to be ~15:1 for
the target to be reachable at a tradable win rate.
