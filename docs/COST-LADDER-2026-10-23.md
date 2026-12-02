# Every Strategy at a Real Broker's Cost — 2026-10-23

**Question.** GB01's own ladder showed a configuration that scored 1.12 at 5 bps round trip and
0.98 at 10 bps: positive on the page, losing at a plausible cost. That question had only ever been
asked of one strategy. This asks it of every strategy the board or the docs quote.

**Method.** `docs/measurements/scratch/gb_cost_ladder_all.js`. The same corpus slice, the same fill model, the same
hold rules and the same accounting (`backtest/metrics.js`, cost charged in R off each trade's own
stop geometry) for every row — a cost table is only comparative if nothing else moved. Cost is
re-priced, so each row is the SAME trades at five frictions, not five runs that might differ in
signals.

```bash
node --max-old-space-size=6144 docs/measurements/scratch/gb_cost_ladder_all.js --symbols=40
```

## The full canonical record (100 symbols, 705 sessions, 17.1M bars)

`data/terminal/backtest_results.json`, regenerated 2026-10-23 with 15 bps in the ladder. These are
the three registered engines on the whole corpus.

| strategy | trades | 0 bps | 2 bps | **5 bps** | 10 bps | 15 bps | stops paying at | exp @5 bps |
|---|---|---|---|---|---|---|---|---|
| **GB01** (FG01, v2) | 191 | 1.579 | 1.458 | **1.301** | 1.087 | **0.918** | **between 10 and 15 bps** | +0.227R |
| **GB03a** (OF03) | 25 | 2.613 | 2.335 | **1.997** | 1.577 | 1.271 | survives every level measured | +0.639R |
| **GB06** (EMA01) | 46,975 | 1.028 | **0.905** | **0.752** | 0.558 | 0.415 | **2 bps** | −0.188R |

## Candidate modules on a 40-symbol slice (comparative, not the record)

| strategy | trades | 0 bps | 2 bps | 5 bps | 10 bps | 15 bps | stops paying at | exp @5 bps |
|---|---|---|---|---|---|---|---|---|
| GB01 | 71 | 1.728 | 1.600 | 1.433 | 1.204 | 1.021 | survives this slice | +0.307R |
| GB03a | 9 | 1.293 | 1.118 | 0.908 | 0.654 | 0.473 | 5 bps | −0.064R |
| GB06 | 20,983 | 1.015 | 0.893 | 0.742 | 0.550 | 0.408 | 2 bps | −0.196R |
| GB04* | 9,536 | 1.060 | 0.927 | 0.764 | 0.560 | 0.411 | 2 bps | −0.183R |
| GB07* | 636 | 0.944 | 0.852 | 0.732 | 0.572 | 0.449 | **0 bps — no gross edge** | −0.168R |
| GROW1* | 207 | 0.959 | 0.909 | 0.841 | 0.741 | 0.655 | **0 bps — no gross edge** | −0.116R |

`*` candidate module — measured, not enlisted in `strategy-core/engines.js`.

## What the table says

1. **Only two strategies have an edge at all after cost, and only one of them is dense.** GB01 pays
   to ~12 bps on the full corpus; GB03a pays at every level but on 25 trades in 705 sessions, which
   is an anecdote with a good profit factor. (The 40-symbol slice flips GB03a negative at 5 bps on
   9 trades — the same rule, a different nine trades. That instability is the point of the 25-trade
   caveat, not a contradiction of it.)
2. **GB06 is a cost mirage.** 46,975 trades, gross PF 1.028, and dead at 2 bps. It is the engine
   with the most data and the least edge; its trade count made it look productive. GB04 has the
   same shape (gross 1.060, dead at 2 bps) on a 40-symbol slice.
3. **GB07 and GROW1 have no gross edge.** PF below 1.000 before any cost is charged — this is not a
   friction question and no gate tuning fixes it.
4. **Gross PF is not evidence.** Every row here is decided by the net columns; four of the six have
   a gross PF above 0.94 and only two survive a realistic round trip.

## Pinned in the product, not just this document

The ladder is computed where it belongs rather than quoted:

- `COST_LADDER_PCT` + `costLadderOf()` — `strategy-core/engines.js`, one shape for every reader.
- `backtest/runAll.js` — default cost levels now `0 / 0.02 / 0.05 / 0.10 / 0.15`, and every setup
  record carries its own `costLadder` (a setup must not borrow its engine's friction profile).
- `scripts/buildBoard.js` — the board's live record is re-priced at every level.
- `GET /api/final/board` → `armedStrategies[].costLadder` (and the board's own live record carries
  one per engine under `performance.engines[].window.costLadder`); `GET /api/terminal/strategies`
  → `engines[].rule.costLadder`.
- The strategy row prints it beside the measured PF —
  `net PF 0bps 1.73 · 2bps 1.60 · … — ⚠ breaks at 15bps` — so the break-even cost is read in the
  same glance as the profit factor it qualifies.
