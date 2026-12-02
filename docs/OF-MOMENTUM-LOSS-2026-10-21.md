# The row that said NET + and meant −₹1,722 — 2026-10-21

**The question:** the order-flow strategy row (read as "OF3a") was in loss, but its status pill
said NET **+**. How, and what caused the loss?

**Short answer.** Two independent defects, and neither is about the trades:

1. **The R was divided by the wrong stop.** The engine's breakeven lock overwrites `stopLoss` with
   entry ±15 bps once a call reaches +0.50% MFE. The board divided `netBps` by whatever `stopLoss`
   held at read time, so the winners were measured against 15 bps instead of the ~52 and ~45 bps
   they were entered with (**+4.77R and +3.61R instead of +1.38R and +1.20R**), while every loser
   kept the full structural stop. Winners inflated ~3.5×, losers honest → the sum flipped sign:
   **NET +3.69R next to −₹1,722.23 on the same row.**
2. **The friction model charged 2.5× the real cost.** A flat 15 bps of notional was calibrated
   when sizing was a fixed ₹50,000 notional (where flat ₹40 brokerage is 8 bps). Sizing is now
   risk-based (1R = ₹1,000), so GARUDA's 0.87-pt stop buys 1,149 shares — an **₹182,000** notional
   whose real Groww round trip is **₹111**, not the **₹273** booked.

**And the trades themselves were not the problem:** the day was **GROSS +₹262** before any cost.
The loss is charges — ₹797 on the real basis, ₹1,984 on the flat one.

---

## 1. Which engine actually lost the money

The 7 calls in `data/orderflow/daily_calls_2026-10-21.json` are **all `OF_MOMENTUM`**
("Order Flow Institutional Momentum"). **GB03a/OF03 fired zero calls** that day:

```
engines that wrote this book:
    7  OF_MOMENTUM (6 long, 1 short)
  → GB03a/OF03 calls: 0 · OF_MOMENTUM calls: 7
```

If the row being read says "GB03a", the number under it came from a different engine's book.
`OF_MOMENTUM` is also the **unverified prototype** the code describes as "in live production it is
disarmed so only verified setups (GB01 and GB03a) run", and `.env` carries `GB_OF_MOMENTUM_LIVE=0`.
Its long/short candidate builders (liveMinuteEngine.js ~1798 / ~1905) do not set `engineType`, so
they default to the `OF_MOMENTUM` stamp at row creation **and slip past the arming gate**, which
only refuses candidates that *declare* `engineType === 'OF_MOMENTUM'`. That is a separate defect
and it is **reported, not changed** here — see §6.

## 2. The arithmetic, per call

| symbol | side | outcome | gross ₹ | cost booked | cost real | net booked | net real | R before | R now |
|---|---|---|---|---|---|---|---|---|---|
| AUBANK | BUY | stop | −998 | 277 | 112 | −1,275 | −1,110 | −1.28 | −1.12 |
| BASF | BUY | breakeven | +165 | 272 | 111 | −107 | **+54** | −0.39 | +0.05 |
| GARUDA | BUY | stop | −1,229 | 273 | 111 | −1,502 | −1,340 | −1.50 | −1.34 |
| ARVIND | BUY | breakeven | +239 | 272 | 111 | −34 | **+127** | −0.13 | +0.13 |
| AEGISVOPAK | BUY | stop | −1,102 | 272 | 111 | −1,374 | −1,213 | −1.38 | −1.22 |
| CYIENTDLM | BUY | target | +1,658 | 287 | 115 | +1,370 | +1,542 | **+4.77** | +1.55 |
| GMMPFAUDLR | SELL | target | +1,531 | 332 | 126 | +1,199 | +1,406 | **+3.61** | +1.41 |

The four bold R values are the whole story: the two winners were the two calls whose stop had been
trailed to breakeven, so their risk denominator was 15 bps instead of ~50.

```
GROSS (before any cost)          +262 ₹
friction, flat 15 bps (booked)   -1,984 ₹
friction, real Groww charges     -797 ₹
NET as the board booked it       -1,722 ₹   netR +3.70R   ← the contradiction
NET on the real cost basis       -535 ₹     netR -0.53R
2 target hits · 3 stops · 2 breakeven exits
avg win +1,285 ₹ · avg loss -1,384 ₹ → breakeven win rate 52%; actual 40%
```

## 3. Why the "breakeven" exits were not breakeven

BASF and ARVIND both reached +0.50% MFE, so the lock moved their stops to `entry + 15 bps` — a
level chosen to "cover all taxes & brokerage" under the **flat 15 bps** model. On the real charges
the round trip costs ~6 bps at these notionals, so the same exits are **+₹54 and +₹127**, not
−₹107 and −₹34. The lock was priced for the wrong cost model; it is now priced for the right one.

## 4. What was fixed

* **`strategies/orderflow/liveMinuteEngine.js`**
  * `growwCostInr(buyNotional, sellNotional)` — the charges the header already names (₹20/side
    brokerage, STT 0.025% sell, NSE 0.00297% both, SEBI ₹10/cr, 18% GST on brokerage+exchange,
    0.003% stamp on the buy), computed on the trade's **own** notionals.
  * `netBpsAfterCosts()` and `netInrAfterCosts()` both read that one function, so
    `netInr = netBps/10000 × entry × shares` holds exactly (pinned by test).
  * The breakeven lock records **`entryStopLoss`** before it overwrites `stopLoss`, so the stop a
    call was entered with survives the trailing.
* **`common/market/callBookHistory.js`** — `entryRiskBps(call)`: the ONE entry-risk helper, trusting
  `riskBps` (stamped at creation) → `entryStopLoss` → `stopLoss`, in that order.
* **`Server.js`** — `riskBpsOf()` now reads that helper. **`common/market/liveStrategyEngine.js`** —
  `rMultiple()` uses the entry stop (its own ledger had the same defect).
* **`strategies/orderflow/liveMinuteEngine.js` `rowOf()`** — carries `riskBps`, `riskPts` and
  `entryStopLoss` on every row, so a reader never has to infer the unit from a mutable field.
* **`docs/measurements/scratch/gb03a_loss_autopsy.js`** — reproduces this table for any session:
  `node docs/measurements/scratch/gb03a_loss_autopsy.js 2026-10-21`.
* **`test/costAndRiskBasis.test.js`** — 9 tests: the charge is the named basis at a hand-computed
  ₹50,000 notional; a ₹1.8L notional pays ~6 bps (not 15); the two metrics agree in ₹ and bps; a
  breakeven scratch is decided by cost, not by its label; `entryRiskBps` prefers the stamped risk
  over a trailed stop; `rowOf` carries it; `rMultiple` uses it.

Result on the same book: the status pill goes from **NET +3.69R** to **NET −1.72R** (booked bps,
corrected denominator) and **−0.53R** once the corrected cost model applies. The rupee column and
the status column now agree, and both say the day lost money.

## 5. The honest read of the day

11 trades of this kind is not a sample. What the book does say:

* the entries were **gross positive** (+₹262 over 7 closed calls) — this was not a bad-direction
  day, it was a **cost-shaped** loss on 15-bps-scale moves;
* **40% of decided calls hit target where 52% was needed** — the geometry (≈55 bps stop, ≈78 bps
  target, 15 bps of friction) needs better than a coin flip and the day did not deliver it;
* two of five non-target exits were **scratch-outs that still paid charges**, and both were gross
  winners — the breakeven lock is doing its job but its floor was mispriced.

## 6. Open, and not changed here

**`OF_MOMENTUM` is trading while its arming flag is 0.** `GB_OF_MOMENTUM_LIVE=0` in `.env`, yet 7
calls were written today. The long/short momentum candidates do not stamp `engineType`, so the
admission gate (`c.engineType !== 'OF_MOMENTUM' && c.strategyId !== 'OF_MOMENTUM'`) passes them
through untouched, and the row is later labelled `OF_MOMENTUM` by the `s.engineType || 'OF_MOMENTUM'`
default. Fixing it changes what trades tomorrow, so it is flagged rather than flipped — say the word
and the gate is a two-line change plus a test.

## 7. Reproducing

```bash
node docs/measurements/scratch/gb03a_loss_autopsy.js 2026-10-21
node --test test/costAndRiskBasis.test.js
node --test test/depthOrientation.test.js test/liveOutcomeTruth.test.js test/dayRollover.test.js test/callBookDurability.test.js
```
