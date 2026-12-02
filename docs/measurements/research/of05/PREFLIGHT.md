# OF05 — Pre-flight

Frozen before any data is loaded. Answers section 1 items 1–3 of the spec.

## 1. Quote-data status — **NO QUOTE DATA EXISTS**

Searched the entire `data/` tree (including `data/orderflow/`) for depth / bid-ask / quote / order-book
files. **None exist.** The available market-data artifacts are:

| artifact | path | what it holds | prices? |
|---|---|---|---|
| tick tapes | `data/orderflow/ticks-YYYY-MM-DD.jsonl` | `{t,s,p,q,v,bq,sq}` — last traded price `p`, last qty, cumulative volume, best-bid qty, best-ask qty | last traded only |
| replay tapes | `data/orderflow/replay-YYYY-MM-DD.jsonl` | feature-enriched tick/bar stream (momentum/bar objects) | derived from last traded |
| 1-minute corpus | `data/ohlcv_1m/*.json` | OHLCV bars | last traded |

`bq`/`sq` are **quantities**, not prices — they cannot reconstruct a spread. **There is therefore no
executable bid/ask price anywhere in the corpus.**

**Consequence (spec branch "no"):** entry/exit use **last price plus a documented per-symbol
half-spread estimate**. Every OF05 result is marked **"execution model estimated."**

**Half-spread estimator (documented, per symbol, pre-declared):** the **Corwin–Schultz (2012)
high–low spread estimator** applied to the symbol's 1-minute OHLC bars. It is a standard closed-form
estimator that needs only high/low prices and produces an effective proportional spread; per-symbol
half-spread = ½ × the two-day high–low spread estimate. It is computed once per symbol on the
**training fold only** and applied to that symbol's rows (no look-ahead). When the estimator returns
≤ 0 (undefined for that symbol/day) the symbol falls back to a **cross-sectional median half-spread**
and the fallback is counted. The estimator is a proxy; it is not a substitute for real quotes, and
that limitation is carried into the final report.

## 2. Cost model — itemized from `angelone/charges.js`

Source of every component: [angelone/charges.js](../angelone/charges.js) `RATES` /
`calculateTradeCharges` (Angel One published intraday equity rate card, Aug-2026 revision).

Round-trip (buy + sell), intraday equity, as a fraction of trade value `V`:

| component | rule (from `charges.js`) | round-trip bp at V = ₹1,00,000 |
|---|---|---|
| Brokerage | `max(5, min(20, 0.001·V))` per executed order, both legs | 4.00 bp |
| STT | `0.025%` **sell side only** (intraday) | 2.50 bp |
| Exchange txn | `0.00297%` both legs | 0.594 bp |
| SEBI fees | `0.00001%` both legs | 0.002 bp |
| GST | `18%` × (brokerage + exchange + SEBI) | 0.774 bp |
| Stamp duty | `0.003%` **buy side only** (intraday) | 0.300 bp |
| **statutory + brokerage subtotal** | | **≈ 8.17 bp** |
| Spread (one-way half-spread × 2) | Corwin–Schultz estimate | *estimated* |
| Slippage | not separately modelled; folded into the all-in assumption | — |

**Notional sensitivity of the statutory subtotal** (brokerage is the only size-dependent term):

| trade value V | statutory+brokerage subtotal |
|---|---|
| ₹50,000 | ≈ 12.15 bp |
| ₹1,00,000 | ≈ 8.17 bp |
| ₹2,00,000 | ≈ 6.17 bp |
| ₹4,00,000 | ≈ 5.17 bp |

**Frozen cost assumptions (spec):** primary all-in **7 bp**, sensitivity at **3 bp** and **10 bp**.
At 7 bp the model can only be met by positions of roughly **₹1.5–2 lakh+** with a tight spread. The
7 bp primary is therefore **at the optimistic end** for a broad small/mid-cap equity scalp book and
is **not** justified by the fee schedule alone at small notional — it is a frozen assumption, kept
exactly as specified, and every result is reported at 3 / 7 / 10 bp so the cost sensitivity is
visible. **The cost assumption is never lowered to make a result pass.**

## 3. Sample sizes and known limitations

- **Intraday:** 145 sessions (`2026-02-27` … `2026-09-30`) across the 1,028-symbol 1-minute corpus.
  Search = first 116 sessions; **locked holdout = last 29 sessions** (`2026-08-20` … `2026-09-30`).
- **Scalp:** **4 sessions only** (`2026-09-28` … `2026-10-01` tick tapes). Per spec, scalp is
  **DIAGNOSTIC RESEARCH ONLY** — descriptive statistics and "insufficient sessions", no pass/fail
  gates, no validation claim.
- **Universe:** `data/universe_filtered.json` (1,006 symbols) is a snapshot dated **2026-09-30**. It
  is applied **backward** over the whole sample, which is **not** true historical index membership.
  This is a survivorship-style bias; it is recorded, not corrected.
- **Data-density drift:** per-session bar coverage across the corpus thickens over the sample
  (spring sessions are sparse, September sessions dense). Session-level metrics must be read with
  this in mind.
- **Cost uncertainty:** no quote data ⇒ the spread component is an estimate, and slippage is not
  modelled per symbol.
- **Execution model is estimated**, not observed (see §1).

## 4. Production-hash baseline (recorded before any OF05 code runs)

| file | sha256 (first 16) |
|---|---|
| `strategies/orderFlow.js` | `90471e9ae616cd62` |
| `strategy-core/tradePlanner.js` | `7a311fe0bc97b1d7` |
| `backtest/follow.js` | `e4753e0fe896dd02` |
| `research/candidateGate.js` | `c4037412deff0b14` |

These must be identical after the run (spec section 0.1 / 11.8).
