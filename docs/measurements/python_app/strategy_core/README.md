# python_app/strategy_core/ — the Python mirror of strategy-core

## MAIN CODE

| file | what it is |
|---|---|
| `engines.py` | **the engine registry, ported line-for-line from `strategy-core/engines.js`** — same list, same order, same facts, so the Python server names the same engines and setups the harness named. If the two ever disagree the ledger would classify a different set of setups than the one that was measured. |
| `live_core.py` | **THE LIVE COMPOSER for the 3-core-strategy board.** Scope rule enforced here and nowhere else: three strategies only — FVG Short (FG01/FG02), OF03 exhaustion reversal, and the OF01 order-flow long. It reads the board scan, the strategy ledger (measured net PF / net R) and real Angel One quotes. |
| `trade_planner.py` | python port of the level planner |
| `strategy_ledger.py` | the measured ledger, mirrored |
| `history_tracker.py` | outcome history |
| `three_winning_strategies.py` | a 3-tier portfolio declaration (3 swing, 3 intraday, 3 scalping) |

<!-- dir-doc dir=python_app/strategy_core files=7 strategies=3 mirrors=1 -->

## How many strategies, and how much each gives

**In this directory: 3 strategies, all mirrors of JavaScript engines — nothing here is an independent measurement.**

| strategy | how much it gives | evidence |
|---|---|---|
| FVG Short (FG01/FG02) | the `valueGap` row's numbers: -0.110R net, PF 0.817 — NO_EDGE | `data/strategy_rank_100.json` |
| OF03 exhaustion reversal | engine 3's setups, no separate row | `strategies/orderFlow.js` |
| OF01 order-flow long | the live detector's readings, no separate row | `strategies/orderflow/liveDetector.js` |

**Read `three_winning_strategies.py` carefully: its `netPF` values (2.48, and similar) are declared constants written into the file, not measurements.** The tiers it describes are labelled "Net-Positive" in the same way the JavaScript board's `publishedWinRate` strings are — as declarations made before the strategies traded. Nothing recomputes them; the measured numbers for these families are all negative (see the three rows above).

- the JavaScript originals: [strategy-core/README.md](../../strategy-core/README.md)
- the measured rows: [docs/strategies/README.md](../../docs/strategies/README.md)
