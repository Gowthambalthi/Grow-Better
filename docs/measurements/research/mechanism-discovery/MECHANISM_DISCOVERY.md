# New Research Cycle — Mechanism Discovery (pre-implementation)

**Scope:** NORMAL NSE STOCKS ONLY. No futures, no options, no index products, no production
changes, no live trading. This document is a **discovery study only** — no strategy is implemented
and no historical performance has been measured.

**Status of prior work:** OF05 / OF05b are CLOSED as `NO_EDGE_FOUND within the pre-registered OF05
feature library / model families / horizons / execution assumptions`. That is not a statement that
normal stocks have no edge. This cycle starts from **new market mechanisms**, not from the
OF04/OF05 mechanism and not by extending the OF05 feature library.

---

## 0. What we must NOT repeat

| prior chain | mechanism | why we are not continuing it |
|---|---|---|
| OF01/OF03 | "huge move" reversal gate stack | fixed rule stack, bar-feature composition |
| OF04 | `distLo20/distHi20` reversal predicate | bar-level indicator predicate, no event causality |
| OF05/OF05b | supervised ML on 22 causal bar features | generic function-fit over indicator vectors; no market mechanism |

This cycle requires an explicit **MARKET STATE → SETUP → TRIGGER → ENTRY → EXIT** chain defined
**before** any measurement.

> **Amendments applied (see `TEST_REPORT.md`):** the new scalp mechanism was renamed **S2 → AR1**
> (name collision) and is **DIAGNOSTIC ONLY**; I1 was tested exactly once with a **point-in-time**
> liquidity/range filter (the universe snapshot date introduces look-ahead); no thresholds,
> filters, costs or horizons were changed after seeing results.

---

## 1. Available data (verified, not assumed)

**1-minute OHLCV — `data/ohlcv_1m/*.json`** (1028 files; `["YYYY-MM-DD HH:MM", o,h,l,c,v]`)
- Dense panel: **22 sessions** (2026-08-31 … 2026-09-30), ~240k rows/day across ≈990 symbols
  (≈240+ bars/symbol/session). Other 123 sessions carry ~200 rows/day (1–2 long-history symbols)
  and are **not** a usable panel.
- Usable for intraday (5–60 m) mechanisms. **Not** usable for scalping (too coarse).

**Tick tape — `data/orderflow/ticks-YYYY-MM-DD.jsonl` (4 days: 2026-09-28/29/30, 10-01)**
- Fields per tick: `t` (ms epoch), `s` (symbol), `p` (**last traded price**), `q` (trade size),
  `v` (cumulative day volume), `bq` (**best bid SIZE**), `sq` (**best ask SIZE**).
- Session 03:45–10:00 UTC = **09:15–15:30 IST**. One day: 938 symbols / 3.62M ticks.
- Density: median **2,672 ticks/symbol/day (~0.12/s)**; p90 7,786; liquid head (POLICYBZR, TCS,
  INFY, BSE…) ~20k–25k ticks/day (~0.9–1.1/s). `bq`/`sq` present on **100%** of ticks.
- **There are NO bid/ask PRICES anywhere.** `bq`/`sq` are *sizes only*. We therefore cannot
  measure the spread; we can only measure top-of-book **size imbalance** and its dynamics.
- Aggressor side is not a tick field; it exists only in replay as `bar.delta` (tick-rule basis).

**Replay — `data/orderflow/replay-YYYY-MM-DD.jsonl` (same 4 days)**
- Tick-synced derived state (1m bar o/h/l/c/vol/delta/trades, VWAP/POC/VAH/VAL, cam pivots,
  momentum z-scores, footprint, "gate" checks). This is the OF01/OF03 mechanism's own feature
  state — using it would be continuing the old mechanism, so this cycle treats it as **reference
  only**, not as a feature source.

**Universe — `data/universe_filtered.json` → `stocks` (1006 entries)**
- Each entry: `close`, `atrPct`, `avgTurnoverCr`, `avgVol20`, 21-session `intraday` range stats.
- Contains **5 index ETFs** (NIFTYBEES, NIFTYIETF, HDFCNIFTY, NIFTY1, +1) which must be **excluded**.
- Provides an a-priori **liquidity** screen (`avgTurnoverCr`, `avgVol20`) — liquidity screening is
  allowed; **profitability screening is forbidden**.

**Cost / execution**
- Cost source `angelone/charges.js` (Angel One intraday equity card). Round-trip
  ≈12.15 bp @₹50k, ≈8.17 bp @₹1L, ≈6.17 bp @₹2L, ≈5.17 bp @₹4L.
- Primary test cost **7 bp**; sensitivity **3 / 10 bp**. Never lowered to make an edge appear.
- Execution model = **LAST PRICE + per-symbol Corwin–Schultz half-spread estimate**, marked
  **estimated**. Scalp results must separate *measured* vs *estimated* execution; here everything
  is estimated (no quotes).

---

## 2. SCALPING — candidate mechanisms (tick tape, seconds–minutes)

### S1 — Liquidity sweep → failed continuation → reversal
- **MARKET STATE:** quiet liquid stock in a recent micro-range; price at/near the recent 5–15 min
  extreme.
- **SETUP:** a burst of one-sided aggressive ticks pushes price **beyond** that micro-extreme, and
  the top-of-book size on the swept side depletes sharply (sweep = resting liquidity consumed).
- **TRIGGER:** within a short window the sweep **fails to extend** (no new extreme) and the swept
  side's size **rebuilds** while signed flow flips against the burst.
- **ENTRY:** market, in the reversal direction, on the flow flip.
- **EXIT:** target = swept level / range mid; stop = beyond the sweep extreme; time stop.
- **Different from OF04/OF05:** OF04 tested a bar-level extreme *predicate*; this is a tick-level
  **book-size depletion → rebuild** event sequence.
- **Required data:** ticks (`p`, `q`, `bq`, `sq`, `t`) + tick-rule signed flow. 4 days.
- **Execution difficulty:** **HIGH** — entry is a taker immediately after an extreme; spread
  unobserved; expected move must exceed a 7 bp cost.
- **Plausible directional resolution:** stop-run/liquidity-vacuum reversion — moderate evidence,
  but our inability to see book *prices* weakens the "sweep" definition.

### AR1 — Aggressive move → absorption → release (renamed from S2; DIAGNOSTIC ONLY)
- **MARKET STATE:** directional initiative push (consecutive aggressive ticks, one side).
- **SETUP:** price **stops advancing** despite continued aggressive flow, while the resting size on
  the *opposing* side stays large / rebuilds → a passive participant is **absorbing**.
- **TRIGGER:** aggressive flow decays (or flips) and price holds its level (no new extreme on the
  aggressive side).
- **ENTRY:** market **with the absorber**, on the first aggressive tick in the absorber's direction.
- **EXIT:** fixed target = burst origin / 2R; stop = absorption extreme; time stop.
- **Different from OF04/OF05:** hinges entirely on **resting-size persistence** (`bq`/`sq`) — a data
  dimension OF05 never had; no indicator stack.
- **Required data:** ticks (`p`, `q`, `bq`, `sq`, `t`) + tick-rule signed flow. 4 days.
- **Execution difficulty:** **HIGH** (taker), but the entry sits at the *start* of the release move,
  not at the extreme, so the cost-to-expected-move ratio is better than S1.
- **Plausible directional resolution:** absorption/release is a canonical order-flow mechanism;
  resolution direction is the absorber's side.

### S3 — Breakout → immediate failure → reclaim
- **MARKET STATE:** intraday compression (contracting micro-range) on a liquid name.
- **SETUP:** price breaks the compression boundary with a volume burst.
- **TRIGGER:** the break **fails within seconds** (price re-enters the range).
- **ENTRY:** stop-entry on **reclaim** of the broken boundary in the opposite direction.
- **EXIT:** opposite boundary of the range; stop = failure extreme; time stop.
- **Different from OF04/OF05:** OF04 reversed after a *large* bar move; this fades a *small,
  failed* micro-break with a defined reclaim trigger.
- **Required data:** ticks (`p`, `q`, `t`) + prior range state. 4 days.
- **Execution difficulty:** **MEDIUM** — reclaim entry is off the extreme, still taker.
- **Plausible directional resolution:** false-break fade is well documented; least novel of S1–S3.

### S4 — Short-term order-book imbalance → directional continuation
- **MARKET STATE:** sustained top-of-book **size** imbalance (`bq` vs `sq`) beyond a per-symbol
  percentile.
- **SETUP:** imbalance persists across several ticks; price is stable or already drifting that way.
- **TRIGGER:** an aggressive print **in the heavy direction** fails to move price against the
  imbalance (i.e., no absorption) → continuation.
- **ENTRY:** with the imbalance direction.
- **EXIT:** imbalance decay (imbalance returns to median) or time stop.
- **Different from OF04/OF05:** purely a *book-state* variable, causally prior to price; OF05 had
  no book features.
- **Required data:** ticks (`bq`, `sq`, `p`, `q`). 4 days.
- **Execution difficulty:** **HIGH** — much of the apparent edge may live inside the unobservable
  spread; size data may be exchange-reconstructed, not true queue depth.
- **Plausible directional resolution:** short-horizon imbalance is predictive in lit books; here it
  is the weakest link because we cannot verify data fidelity.

### S5 — Volatility expansion → structured pullback → continuation
- **MARKET STATE:** realized-vol / range expansion with directional displacement (1m bars).
- **SETUP:** after the expansion, a **shallow** pullback that holds beyond the displacement origin
  (higher low / lower high) on **declining** volume and flow.
- **TRIGGER:** resumption — a tick beyond the expansion leg extreme, or a 1m close back in the
  trend direction after the pullback.
- **ENTRY:** on resumption.
- **EXIT:** range-based target + trailing stop; time stop.
- **Different from OF04/OF05:** explicit **continuation** (both prior chains were reversal- or
  generic-fit-centric).
- **Required data:** 1m OHLCV (extendable to the 22-session panel) + ticks only for trigger timing.
- **Execution difficulty:** **MEDIUM**.
- **Plausible directional resolution:** intraday momentum continuation — moderate.

---

## 3. INTRADAY — candidate mechanisms (1m bars, 22 dense sessions)

### I1 — Opening-range imbalance → continuation
- **MARKET STATE:** the 09:15–09:45 IST opening range (OR) is established.
- **SETUP:** the opening drive is **one-sided** — OR close sits in the top/bottom quartile of the
  OR, and opening aggressive volume is ≥60% one-sided.
- **TRIGGER:** price closes **outside** the OR in the imbalance direction, then holds a shallow
  pullback that does **not** close back inside the OR, then makes a new 5m extreme.
- **ENTRY:** next 1m bar open.
- **EXIT:** measured move = 1.0 × OR range; stop = OR mid; hard time exit 15:00 IST.
- **Different from OF04/OF05:** a **time-of-day / auction-structure** mechanism; neither prior
  chain had any session-structure or opening-range variable.
- **Required data:** 1m OHLCV + OR definition. **22 sessions**, ~990 symbols.
- **Execution difficulty:** **LOW–MEDIUM** (5m holds, not tick-timing).
- **Plausible directional resolution:** opening momentum/continuation is a classic intraday
  phenomenon; ample non-overlapping observations (≤1 signal/symbol/session).

### I2 — Opening breakout → failed breakout → reclaim (OR fade)  — **CLOSED / RETIRED**
- **MARKET STATE:** OR established; an early break of the OR occurs.
- **SETUP:** the break **fails** — price re-enters the OR within a few bars, retracing the break.
- **TRIGGER:** reclaim of the OR boundary from inside.
- **ENTRY:** next 1m bar open, fading the failed side.
- **EXIT:** OR mid / opposite OR boundary; time stop by 13:00 IST.
- **Different from OF04/OF05:** explicit failure-of-breakout structure rather than a "huge move".
- **Required data:** 1m OHLCV.
- **Execution difficulty:** **LOW–MEDIUM**.
- **Plausible directional resolution:** false-break fade — moderate.

### I3 — Displacement → pullback → continuation
- **MARKET STATE:** a strong **displacement** leg (body ≥ k × ATR) during the first 2 hours.
- **SETUP:** a 30–50% retracement that does **not** breach the displacement origin.
- **TRIGGER:** first close back in the displacement direction after the hold (higher low / lower
  high, contraction on the pullback).
- **ENTRY:** next 1m bar open.
- **EXIT:** ATR-multiple target + trailing stop; time stop.
- **Different from OF04/OF05:** trend continuation with a defined pullback structure; orthogonal.
- **Required data:** 1m OHLCV.
- **Execution difficulty:** **LOW–MEDIUM**.
- **Plausible directional resolution:** momentum continuation — moderate; risk is definitional
  fuzziness ("pullback" is the easiest place to accidentally tune).

### I4 — VWAP displacement → failure / reclaim
- **MARKET STATE:** price extended far from session **VWAP** (±k intraday σ).
- **SETUP:** extension stalls (momentum decel) or, in trend, VWAP is first-touched after a leg.
- **TRIGGER:** VWAP reclaim / touch-and-hold close.
- **ENTRY:** next 1m bar open.
- **EXIT:** reversion target (VWAP ± ATR) or continuation target; stop beyond the extension extreme.
- **Different from OF04/OF05:** VWAP appeared in prior chains only as a *location filter*; here it
  is the primary causal reference price.
- **Required data:** 1m OHLCV (session VWAP).
- **Execution difficulty:** **LOW–MEDIUM**.
- **Plausible directional resolution:** VWAP mean-reversion / reclamation — moderate; slightly less
  "new" because VWAP logic already lived in the old stack.

### I5 — Liquidity sweep → structural reversal (session level)
- **MARKET STATE:** a defined intraday structure level (prior-day high/low, OR extreme, day
  high/low) is approached.
- **SETUP:** a 1m bar **pierces and closes back inside** the level (wick-through sweep) with a
  volume spike.
- **TRIGGER:** the next bar confirms (closes away from the level).
- **ENTRY:** next 1m bar open, against the sweep.
- **EXIT:** opposite structural level / ATR target; stop beyond the sweep extreme.
- **Different from OF04/OF05:** the **level sweep is the trigger**, not a filter on a bar move.
- **Required data:** 1m OHLCV + prior-day levels.
- **Execution difficulty:** **LOW**.
- **Plausible directional resolution:** level sweep/reclaim — moderate; closest in spirit to OF04.

### I6 — Trend initiation → first pullback → continuation
- Overlaps I3 (same continuation family). Not carried forward separately; recorded for completeness.

---

## 4. Ranking — RESEARCH JUSTIFICATION ONLY (not backtest PF)

Scores are qualitative, argued from causal clarity, data adequacy, execution realism, novelty vs
OF04/OF05, and count of **independent** observations.

### Scalping

| rank | mech | causal clarity | data adequacy (4 days) | execution realism | novelty | independent obs | overall |
|---|---|---|---|---|---|---|---|
| **1** | **AR1 absorption→release** | high | medium | medium (entry at release start) | **high (book size)** | low–medium | **select** |
| 2 | S1 sweep→failed continuation | high | medium | low (post-extreme taker) | high | low–medium | runner-up |
| 3 | S3 false break→reclaim | medium | medium | medium | medium | medium | — |
| 4 | S5 vol expansion→pullback | medium | high (via 1m) | medium | medium | medium | better as intraday |
| 5 | S4 imbalance→continuation | medium | low (fidelity unknown) | low (spread-hidden) | high | low | riskiest |

**Why AR1 first:** it is the only mechanism whose causal variable is a data dimension that
genuinely did not exist in OF04/OF05 (**resting bid/ask size persistence**), it is an explicit
event sequence rather than an indicator stack, and its entry occurs at the **onset** of the
resolution move (better cost-to-move ratio than fading an extreme). S1 is the strongest runner-up;
S4 is deferred because book-size fidelity is unverifiable without quote prices.

### Intraday

| rank | mech | causal clarity | data adequacy (22 sessions) | execution realism | novelty | independent obs | overall |
|---|---|---|---|---|---|---|---|
| **1** | **I1 OR imbalance→continuation** | high | high | high | **high (session structure)** | high | **select** |
| 2 | I5 sweep→structural reversal | high | high | high | medium | high | runner-up |
| 3 | I2 false break→reclaim | high | high | medium | medium | high | **CLOSED / not pursued** |
| 4 | I3 displacement→pullback | medium | high | high | high | medium | definitional risk |
| 5 | I4 VWAP displacement | medium | high | medium | low | medium | overlaps old stack |

**Why I1 first:** it introduces a genuinely new causal axis (time-of-day / opening auction
imbalance), has the best data support (22 usable sessions, ~990 symbols, ≤1 signal per
symbol-session → non-overlapping by construction), and the **lowest execution difficulty**, so a
result will be driven by the mechanism rather than by cost modelling. I5 is the runner-up.

---

## 5. SELECTED FOR FIRST HISTORICAL INVESTIGATION

Exactly **one scalp** and **one intraday** mechanism are selected and frozen below.

- **SCALP:** **AR1 — Aggressive move → absorption → release** (renamed from S2; DIAGNOSTIC ONLY)
- **INTRADAY:** **I1 — Opening-range imbalance → continuation**

Definitions are frozen **now**, before any performance measurement. Changing any frozen parameter
after seeing results invalidates the experiment and the mechanism must be rejected, not adjusted.

---

## 6. FROZEN DEFINITION — AR1 (scalp, absorption → release, renamed from S2)

**Symbol set (a priori, liquidity only):** the `stocks` list minus index ETFs; restricted to the
**top 200 by `avgTurnoverCr`**. No performance-based selection.

**Session window:** 09:30–14:45 IST (skip the opening auction and the closing auction).

**Primitives**
- **Signed aggressive volume per tick** via the tick rule: `sign(p_t − p_{t−1}) × q_t`;
  a zero price change carries the previous sign.
- **Tick clock:** every tick carries `t` (ms). All windows are wall-clock, not tick-count.
- **Book-size imbalance (diagnostic only):** `(bq − sq) / (bq + sq)`.

**MARKET STATE (burst):** exists at time `T` if, within the trailing **20 s**, the absolute net
signed volume is `≥ 3×` the symbol's **trailing 30-minute median** of 20 s net signed volume, and
the price range over those 20 s is `≥ 0.10%`.
Direction of the burst `D = sign(net signed volume)`.

**SETUP (absorption):** after a burst of direction `D`:
- price makes **no new extreme in direction `D`** for **≥ 15 s**, **and**
- the resting size on the **opposing** side (the side being absorbed: `bq` if `D = −1`, `sq` if
  `D = +1`) stays `≥` its trailing 30-minute median, **and**
- aggressive flow decays: net signed volume over the latest 10 s is `< 30%` of the burst's 20 s
  net absolute volume.

**TRIGGER (release):** on the first tick where the signed aggressive volume flips to `−D` **and**
price moves `≥ 1 tick` beyond the absorption micro-range in that direction.

**ENTRY:** market order, taker, at that tick's price plus modelled half-spread; **direction `−D`**
(trade with the absorber). One position per symbol at a time.

**EXIT (first to occur):**
- **Target:** the pre-burst extreme (burst origin).
- **Stop:** the absorption micro-range extreme, tightened to a maximum risk of **1.5 × ATR(1m)**.
- **Time stop:** **120 s** after entry.

**Dedup / independence:** one entry per symbol per **120 s** cooldown; a burst occurring while a
position is open is ignored. Overlapping bursts are a single event.

**Data window:** all 4 available tick days. Results are **provisional** on this sample.

---

## 7. FROZEN DEFINITION — I1 (intraday, opening-range imbalance → continuation)

**Symbol set (a priori, liquidity only):** `stocks` minus index ETFs with
`avgTurnoverCr ≥ 25` (executability floor).

**Opening range (OR):** 09:15–09:45 IST (six 5m bars) → `OR_high`, `OR_low`, `OR_range = OR_high − OR_low`.

**MARKET STATE / SETUP (opening imbalance), evaluated at 09:45:**
- `frac = (OR_close − OR_low) / OR_range`.
  **Long context:** `frac ≥ 0.75`. **Short context:** `frac ≤ 0.25`.
- Opening aggression: the sum of 1m bar volume × sign(bar close − bar open) over 09:15–09:45 is
  **≥ 60% one-sided** in the context direction.
- Materiality: `OR_range ≥ 0.35 × (20-session median daily range)` for that symbol
  (the median-range value is taken from the universe snapshot, not fitted).

**TRIGGER (continuation):**
1. A 5m bar **closes outside** the OR in the context direction (long: above `OR_high`).
2. Then a pullback that **does not close back inside** the OR (long: every subsequent 5m close
   stays `> OR_high`).
3. Then a new 5m extreme beyond the breakout bar's extreme.

**ENTRY:** next 1m bar **open** after condition (3).

**EXIT (first to occur):**
- **Target:** measured move = entry `± 1.0 × OR_range`.
- **Stop:** the **OR midpoint**.
- **Hard time exit:** 15:00 IST close at market.

**Dedup / independence:** at most **one** signal per symbol per session (the first that satisfies
all conditions). No pyramiding; one position at a time per symbol. Overlapping candidate signals
collapse to the first.

**Data window:** the **22 dense sessions** (2026-08-31 … 2026-09-30). This is the primary sample.

---

## 8. Measurement plan (to be applied AFTER freezing, not now)

For each mechanism, over the **full available historical data**:
- **Costs:** 7 bp primary; 3 bp and 10 bp sensitivity; source `angelone/charges.js`.
- **Execution:** LAST price + Corwin–Schultz half-spread estimate, explicitly **estimated**;
  scalp reports measured-vs-estimated separation (here: all estimated).
- **Handling:** one position at a time per symbol, entry cooldown, overlapping events collapsed.
- **Reporting:** basis points **and** R; net PF; net expectancy; win rate; trade count;
  independent-observation count; **session-level** distribution; **symbol concentration**;
  **hour-of-day concentration**; **tail dependence** (share of gross profit from the top 5 / top 10
  trades); **max drawdown**; average holding time.

## 9. Pass / fail gate (frozen in advance)

A mechanism becomes a **candidate** only if **all** hold on the full sample at 7 bp **and** still
positive at 10 bp:
1. net expectancy > 0 after realistic cost (and > 0 at 10 bp);
2. positive expectancy with PF materially above 1 (reported, not targeted);
3. robust across **sessions** (majority of sessions positive, no single session carrying the result);
4. **not tail-dependent** — top-10 trades < 40% of gross profit;
5. **not symbol-dependent** — no single symbol > 15% of gross profit and ≥ 20 distinct symbols;
6. still positive after deduplication / one-position-at-a-time accounting;
7. **sufficient independent observations** — ≥ 200 for intraday, ≥ 150 for scalp (scalp marked
   provisional given only 4 tape days);
8. no post-hoc tuning — definition unchanged from §6/§7.

Failure on any item ⇒ the mechanism is **rejected**. Rejected mechanisms are preserved, not edited.

**Historical PASS does not authorise live validation.** Only after a mechanism clears the full
historical gate may it move to an unseen validation sample, under a separately pre-registered plan.

---

## 10. Explicit non-actions

- No strategy implemented in this step; no backtest run.
- OF05/OF05b not re-run, not tuned, not extended; no OF05c.
- OF04, OF01/OF03, Phase 5A, production: untouched.
- No futures, no automatic orders, no live trading.
- No PF-1.6 / 73%-win targeting; no DISCOVER→TEST→MODIFY loops — only DISCOVER→FREEZE→TEST.
