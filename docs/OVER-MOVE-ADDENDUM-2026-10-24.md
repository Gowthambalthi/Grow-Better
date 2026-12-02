# Over-move study — where is there nothing left?

**Research only. Nothing in the running system was changed.**
Date: 2026-10-24 · `docs/measurements/scratch/overmoved_study.js` · 2,963,265 observations, 200 symbols, 1-minute bars, net of 0.082 % round trip (₹1 L).

---

## 1. What was asked

Where should we *not* enter, because the stock has already moved and there is nothing left to take?

The live planner already has five such vetoes in `strategy-core/tradePlanner.js`:

| gate | shipped threshold |
|---|---|
| `maxMove3mPct` | 2.50 % |
| `maxMove5mPct` | 3.50 % |
| `maxVwapDistPct` | 2.50 % |
| `maxRangePosPct` | 95 % of the day's range travelled |
| `minAtrPct` / `maxAtrPct` | 0.60 % / 8.00 % |

None of those five numbers was fitted. They are judgements written down. This measures what is actually left: for every eligible minute in the 1-minute corpus, bucket it by how far the stock has already travelled **in the direction of its own recent move**, then ask what the next 5/15/30 minutes pay if you entered at that bar's close.

Returns are reported **in the direction of the prior move**, net of cost. So a negative number means: you followed the move and it was already over.

---

## 2. The headline

**Every band is negative, and the more you have already moved, the more negative it gets — monotonically, at every horizon, on every one of the three move measures.**

### 3-minute move, same direction (gate: 2.50 %)

| band | n | +5 m | +15 m | +30 m | to close |
|---|---|---|---|---|---|
| 0–0.25 % | 2,552,881 | −0.090 | −0.089 | −0.088 | −0.083 |
| 0.25–0.5 % | 301,789 | −0.108 | −0.108 | −0.104 | −0.105 |
| 0.5–1 % | 89,993 | −0.117 | −0.119 | −0.121 | −0.131 |
| 1–1.5 % | 13,298 | −0.143 | −0.151 | −0.166 | −0.209 |
| 1.5–2.5 % | 4,470 | −0.197 | −0.176 | −0.185 | −0.290 |
| 2.5–4 % | 717 | −0.287 | −0.403 | −0.413 | −0.672 |
| > 4 % | 117 | −0.419 | −0.990 | −1.094 | −1.514 |

The quiet band sits at the cost floor (−0.088 ≈ −0.082 cost, raw ≈ 0). Following a 3-minute move costs you **12× that floor** once it exceeds 4 %.

### 5-minute move, same direction (gate: 3.50 %)

| band | n | +30 m | to close |
|---|---|---|---|
| 0–0.5 % | 2,097,904 | −0.092 | −0.086 |
| 0.5–1 % | 134,430 | −0.107 | −0.108 |
| 1–1.75 % | 28,031 | −0.132 | −0.177 |
| 1.75–2.5 % | 5,055 | −0.151 | −0.187 |
| 2.5–3.5 % | 1,517 | −0.268 | −0.485 |
| 3.5–5 % | 439 | −0.559 | −0.785 |
| > 5 % | 121 | −0.626 | −1.468 |

### Distance from VWAP, same direction (gate: 2.50 %)

| band | n | +30 m | to close |
|---|---|---|---|
| 0–0.5 % | 988,847 | −0.087 | −0.071 |
| 0.5–1 % | 456,480 | −0.087 | −0.052 |
| 1–1.75 % | 205,144 | −0.091 | −0.050 |
| 1.75–2.5 % | 46,775 | −0.112 | −0.069 |
| 2.5–4 % | 16,208 | −0.135 | −0.161 |
| > 4 % | 2,622 | −0.256 | −0.430 |

### Position in the day's range (gate: 95 %) — **flat, the gate earns nothing**

| band | n | +30 m | to close |
|---|---|---|---|
| 0–40 % | 1,404,619 | −0.093 | −0.085 |
| 40–60 % | 540,765 | −0.091 | −0.086 |
| 60–75 % | 396,211 | −0.090 | −0.084 |
| 75–88 % | 344,814 | −0.093 | −0.096 |
| 88–95 % | 171,455 | −0.088 | −0.099 |
| 95–100 % | 105,401 | −0.090 | −0.103 |

Travelling 95 % of the day's range is **no worse** than being anywhere else in it. On the 30-minute horizon the whole six-band table spans **0.005 pp** (−0.088 to −0.093) — an order of magnitude below the 0.082 pp round trip. The widest difference anywhere in the table is on the to-close column, 0–40 % (−0.085) against 95 %+ (−0.103): 0.018 pp, still a fifth of one round trip, and not in a consistent direction across the two horizons.

---

## 3. The two move conditions compound

| 3-min move \ VWAP dist | 0–1 % | 1–2.5 % | > 2.5 % |
|---|---|---|---|
| 0–1 % | −0.087 (n 1,438,272) | −0.091 (n 244,872) | −0.128 (n 16,611) |
| 1–2.5 % | −0.141 (n 6,947) | −0.202 (n 6,695) | −0.285 (n 1,915) |
| > 2.5 % | −0.498 (n 108) | −0.598 (n 352) | **−0.594 (n 304)** |

Extended on both counts, you are down ~0.6 % before doing anything clever. Both conditions point the same way and they add rather than cancel — which is the only place in this study where a second gate genuinely buys something.

---

## 4. ATR% (gates 0.60 / 8.00)

| band | n | +30 m | to close |
|---|---|---|---|
| 0–0.3 % | 2,740,815 | −0.091 | −0.086 |
| 0.3–0.6 % | 195,042 | −0.102 | −0.109 |
| 0.6–1.2 % | 26,145 | −0.118 | −0.145 |
| 1.2–2.5 % | 1,250 | +0.046 | −0.130 |

The quiet end is **not** the bad end. On drift alone the 0.60 % floor rejects the band that performs best of the four. The gate's stated rationale is different — "too quiet to reach a target", i.e. about *target distance*, not drift — so this does not prove the floor wrong. It does say the floor is not earning its keep on drift, and it rejects 92 % of the universe (2.74 M of 2.96 M observations) on that basis. If the floor stays, it should stay because of a target-reaching measurement, which this is not.

---

## 5. Verdict on the five shipped gates

| gate | verdict | why |
|---|---|---|
| `maxMove3mPct` 2.50 % | **Direction correct, threshold too high** | monotone decay from the very first band; clearly past the cost floor by 1–1.5 % |
| `maxMove5mPct` 3.50 % | **Direction correct, threshold too high** | same shape; −0.559 % by 3.5–5 % |
| `maxVwapDistPct` 2.50 % | **Weakly correct** | real but ~0.15 pp of range across the whole table, vs 1.0 pp for the 3-minute move |
| `maxRangePosPct` 95 % | **Not supported** | flat across 0–100 %; rejects 3.6 % of observations for no measured benefit |
| `minAtrPct` 0.60 % | **Not tested by this** | drift says the quiet band is fine; the gate needs a target-reaching study to justify itself |

Two further points that matter more than the individual verdicts:

**The shipped thresholds almost never fire.** `maxMove3mPct` at 2.50 % rejects 834 of 2,963,265 observations — **0.028 %**. `maxMove5mPct` at 3.50 % rejects 560, **0.019 %**. A gate that fires on two hundredths of a percent of the universe is not protecting anything; the damage it was meant to prevent is happening in the bands below it, at 100× the frequency.

**The measurement is unconditional.** These are ordinary minutes, not entry signals. The planner's gates sit behind a trigger, and a real trigger selects a non-random subset of minutes — so the table bounds the *exhaustion* effect, it does not predict a strategy's return. That is exactly the right question for "where is there nothing left", and it is the wrong question for "should I buy this trigger".

---

## 6. What this does and does not license

**Supported by the data:**
- Extending further in the direction of a move reliably reduces what is left, on every horizon and every measure. The effect is monotone and large — 0.09 % → 1.09 % at 30 minutes.
- The 3-minute move is the strongest of the three measures, ~7× the range of the VWAP measure.
- The range-position gate has no measurable effect and its 105,401 rejected observations are ordinary.

**Not supported, and not claimed:**
- That a specific new threshold is correct. This study says where decay *begins*, not where a trigger's edge is exhausted — that needs the trigger's own selection, which was not measured here.
- That the quiet end is bad. It is the cost floor, i.e. raw zero drift.
- That following a move is profitable anywhere. Every single band is net-negative; the question this answers is only *how much worse*.

---

## 7. If this is ever acted on

The honest next step is not to move a constant. It is to measure the *actual* trigger: replay the live scan over recorded sessions, keep the candidates it would have taken, and bucket those by 3-minute and 5-minute move. That gives the same table on the population the gate actually guards, and it is the only version that can justify a new number.

Until then, the defensible reading is: **the two move gates are the right idea with thresholds that fire on 0.03 % of observations, the VWAP gate is a weak duplicate of them, the range gate is decorative, and the ATR floor is untested by this measurement.**

---

## 8. Reproduce

```bash
node docs/measurements/scratch/overmoved_study.js --symbols=200     # ~2 min, 2.96 M observations
node docs/measurements/scratch/overmoved_study.js --symbols=40      # quick sanity run
```

Artifact: `data/news/overmoved.json`.
