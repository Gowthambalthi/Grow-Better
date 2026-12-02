# Live record audit — 2026-10-29

**Why this exists.** The operator's complaint is that live performs worse than the record and worse
than the backtest, and the request is to work on the setups. Before touching a single condition
there is one thing that has to be true first: **the live record has to be the truth about what
happened.** Three of the numbers the strategies are judged on did not survive being checked.

Two reusable instruments came out of it:

| tool | answers |
|---|---|
| `scripts/liveCallStudy.js` | what 221 closed live calls actually paid, every outcome recomputed from prices |
| `scripts/liveCallTruth.js` | what the **tape** says about each call — which level printed first, and whether the recorded exit price was ever printed at all |

Run them:

```
node scripts/liveCallStudy.js --json=data/terminal/live-call-study-2026-10-29.json
node scripts/liveCallTruth.js --dates=2026-10-13 --json=data/terminal/live-truth-1013.json
```

---

## 1. `netBps` is a per-share number, not a return

`netBps = (points × shares − costs) / notional × 1e4` where the SWEEP_FVG path records with
`shares = 1`. The statutory minimum cost is then charged against a ₹200 notional:

```
BELRISE 2026-10-26  entry 199.67 exit 199.40  gross +0.27 pts = +13.5 bps  →  netBps −2353.9
```

The trade was **up 13.5 bps gross** and is stored as −2353.9 bps. `netInr1Lot` (−47) is right; the
bps conversion divides it by a one-share book. Any ranking that reads `netBps` — including the
engine table in `strategy-core/engines.js` — is ranking that artifact.

`liveCallStudy.js` therefore ignores the stored field and computes:

```
grossBps = side × (exit − entry) ÷ entry × 1e4        netBps = grossBps − 12.5
```

**Action:** treat `netBps` in the SWEEP_FVG book as unreliable; use gross − measured toll.

## 2. The stop that was risked is not the stop in the file

`stopLoss` is **overwritten in place** when breakeven arms or the trail steps out. On exit the record
therefore holds a *profit* level, and anything reading it divides P&L by the wrong denominator:

```
MFSL 2026-10-13 SHORT  entry 1330.30  riskPts 5.99  (true stop 1336.29)
                       stored stopLoss 1328.30  ← BELOW entry, a profit lock
```

Scored against the stored stop the 9.2-point win is **+4.60R**; scored against the risk actually
taken it is **+1.54R**. The same trap caught this audit's own first draft, and it invented a
"≥2R wins 70% of the time" bucket that vanished once the denominator was right (see §4).

`entryStopLoss` has frozen the original since 2026-10-26 and covers every closed call from that date;
records from 10-13 to 10-21 predate it and must be reconstructed from `riskPts` and the side.

**Fixed:** `logTradeAuditIfGb01` (`strategies/orderflow/liveMinuteEngine.js`) now divides by the
frozen `entryStopLoss`, not by the trailed level.

## 3. The audit trail priced the trade at 5 bps, not 12.5

```
costR = 0.0005 * entry / riskPts      →  5 bps per side
```

The toll this account actually pays measures **12.5 bps round trip**. Every `cost_r` row in the
forward audit therefore understated the cost by 2.5× — and `cost_r` is exactly the number that
decides whether a sub-1R edge survives. Now `MEASURED_ROUND_TRIP_BPS = 12.5`, one constant, named.

---

## 4. What the live record says once it is computed honestly

221 closed calls with a price-verified exit, toll 12.5 bps:

| engine | n | win% | gross bps | **net bps** | PF |
|---|---|---|---|---|---|
| OF_MOMENTUM | 41 | 58.5 | +17.49 | **+4.99** | 1.24 |
| KEYIDEA | 5 | 40.0 | +12.99 | **+0.49** | 1.01 |
| FVG (GB01) | 7 | 42.9 | +0.39 | −12.11 | 0.53 |
| GROW_SCALPING | 91 | 31.9 | +1.05 | −11.45 | 0.46 |
| UNKNOWN (unlabelled) | 39 | 30.8 | −11.09 | −23.59 | 0.43 |
| SWEEP_FVG | 38 | 31.6 | −15.78 | −28.28 | 0.42 |

GROW is **41% of all closed calls** and pays −11.45 bps each: the single largest drain in the book,
and it is already disarmed in the registry. SWEEP_FVG is the next.

Reward available at entry (target distance), and the R:R bucket with the original risk:

```
target bps     n    win%   gross      net          R:R         n    win%   gross      net
0–50          17    23.5   −21.14   −33.64         0.5–1      25    28.0   −27.14   −39.64
50–100       146    39.7    +4.26    −8.24         1–1.5      35    37.1    +1.85   −10.65
100–200       39    33.3   −14.22   −26.72         1.5–2     144    38.2    +2.32   −10.18
200–400       19    36.8    +7.39    −5.11         ≥2         14    35.7   +11.42    −1.08
```

**No bucket clears the toll.** The pattern is not "take the good bucket" — it is that the whole live
book sits at a gross expectancy of roughly 0 to +2 bps, against a 12.5 bps cost. More conditions
cannot fix that; the setups have to get to a gross expectancy several times the toll before the
toll stops deciding the outcome.

## 5. Some recorded exits were never printed — 10-13 replayed against the tape

20 calls replayed over that day's own tick file:

```
TARGET_FIRST  6      STOP_FIRST  2      NEITHER  12
recorded WON 13  →  target printed first 6, stop crossed first 0, undecidable 7
recorded exit price never printed in the window: 5 of 20 (25%)
```

```
PVRINOX LONG  entry 1395.00  target 1404.49  recorded exit 1407.40  TARGET_HIT
              tape for 12:16:11–12:41:37: 862 prints, max 1399.20  ← never above +30 bps
```

The recorded +89 bps win sits **above the session's own maximum** for that symbol. This is a price
fidelity question, not a fill question, and it is the one thing here that can make live look better
than it is: an exit price that no trade printed cannot be trusted as evidence for anything.

Two caveats, stated rather than buried: the capture for 10-13 starts at **10:10:57**, so calls
before that are unverifiable; and 12 of 20 windows contained neither level, which means either the
sweep missed the print or the capture is thin for those names.

## 6. Changes made on the strength of this

| change | file | why |
|---|---|---|
| `costR` priced at the measured **12.5 bps** round trip, one named constant | `strategies/orderflow/liveMinuteEngine.js` | was `0.0005` (5 bps): every `cost_r` row understated the toll by 2.5× |
| `r_multiple` divides by the frozen `entryStopLoss` | same | was dividing by the trailed level, inflating wins (MFSL: +4.60R vs the true +1.54R) |
| elapsed-time exits measured on the engine's own clock, and never on a call from another session | same | `Date.now() − bar time` made a replay of any older tape see every position as days old and flatten it on the first tick; a call restored after a restart was "stagnant" before it could be monitored |
| candidate sweeps judged against the pool that existed **before** each bar; `confirmed` label added | `strategies/orderflow/liquiditySweep.js` | the single pool was anchored to the newest bar, so a sweep stopped being detected the moment the *next* bar arrived — exactly when its confirmation is knowable |

The arm-cutoff test offset moved from `+20` to `+5` minutes past the cutoff, because the cutoff moved
to 15:10 and `+20` landed exactly on the 15:30 bell, where settling open calls is the correct
behaviour rather than the bug the test was written to catch.

## 7. What to do with this

1. **Do not rank or tune off `netBps` or off the stored `stopLoss`.** Use `liveCallStudy.js` for
   outcomes and `liveCallTruth.js` before crediting any exit.
2. **Fix the price source before adding any setup.** A recorded exit that no tick printed makes
   every downstream number — PF, win rate, "does it pay" — unfalsifiable.
3. **Keep the disarmed engines disarmed.** GROW (PF 0.46 over 91 live calls) and SWEEP_FVG (PF 0.42
   over 38) are the measured drains; neither has a gross expectancy that could survive the toll
   whatever the exit rule.
4. **Only OF_MOMENTUM is net-positive on live data** (+4.99 bps, PF 1.24, n=41) and its geometry is
   the reason: a 45 bps risk against a 68 bps target puts the toll at 0.28R per trade, against 0.83R
   for a 15 bps stop. If any engine earns more live weight, it is that one — and only after (2).
