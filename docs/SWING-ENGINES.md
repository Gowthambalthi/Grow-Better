# Every swing engine in this tree

As of **2026-10-31** the product is swing-only: `strategy-core/engines.js` exports a filtered
`ENGINES` and every scalping/intraday engine is out. This page lists every swing strategy that
exists here, whether it is registered, and what it measured — including the ones that lost.

The rule for arming in this repo: **≥30 trades AND netPF ≥1.5 at the 12.5 bps round trip**
(`MIN_TRADES_FOR_SAMPLE`, `MIN_NET_PF`). Nothing here clears it, so nothing here is armed.

## 1. Registered swing engines — the product

The names are the **sources' own titles**, kept verbatim. The short keys are internal
identifiers the harness, the artifact and the scan file under; they are not names.

| # | name (as given) | source | key | setup | file | trades | win% | netR | netPF | armed |
| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- |
| 1 | **Institutional Swing Breakout — Engine 1 [True Breakout Validated]** | `strategies/mine/engine1_swing_breakout_v6.pine` | `CODEX` | `TB01` | `strategies/mine/institutionalSwingBreakout.js` | 98 | 29.6 | −12.55 | **0.77** | no |
| 2 | **GB Ultra Strict Swing v2 — Engine 2 Classic Breakout** | `strategies/mine/strict_gb_swing_v6.pine` | `SWING` | `SW01` | `strategies/mine/gbUltraStrictSwing.js` | 22 | 31.8 | +2.47 | **1.19** | no |
| 3 | **Swing Pullback in Trend (swing_v2.py · swing-point stop)** | `swing_v2.py` / `run_swing_50_swing.py` | `SWPT` | `SP01` | `strategies/ai/swingPullbackInTrend.js` | 2,783 | 35.1 | −9.81 | **0.99** | no |

## Where the files live

Two folders, one per author — the operator's engines and the AI's:

```
strategies/mine/                  # MY STRATEGY — everything from the Pine files
  engine1_swing_breakout_v6.pine    # the source, verbatim
  institutionalSwingBreakout.js     # port → CODEX / TB01
  strict_gb_swing_v6.pine           # the second source, verbatim
  gbUltraStrictSwing.js             # port of its Engine 2 → SWING / SW01
  README.md
strategies/ai/                    # THE AI'S STRATEGY — Swing Pullback in Trend
  swing_v2.py                       # original implementation (ATR stop)
  run_swing_50_swing.py             # same entry, swing-point stop
  swingPullbackInTrend.js           # port → SWPT / SP01
  README.md
```

Measured by `backtest/dailySwing.js` on **925 symbols**, 2023-09-18 → 2026-09-15, cost charged
**once** per round trip at 12.5 bps, targets re-anchored to the fill at each engine's own rule.
Artifact: `data/backtests/daily_swing_results.json`.

### What each one actually is

### On the "8 engines"

Neither Pine has eight. Yours (`engine1_swing_breakout_v6.pine`) is titled *Engine 1* and is a
single strategy. The AI's (`strict_gb_swing_v6.pine`) declares **6 engines** and emits **7
labels**, because Engine 1 splits into `HTF BREAK` and `HTF CHEAT`:

| # | engine (Pine name) | emitted label | ported here? |
| --- | --- | --- | --- |
| 1 | HIGH TIGHT FLAG (HTF & Cheat Pivot) | `HTF BREAK` / `HTF CHEAT` | **no** — `HTF CHEAT` needs `volRatio ≤ 1.2` while strict mode needs `≥ 1.5`, so it can never fire |
| 2 | CLASSIC BREAKOUT | `BREAKOUT` | **yes** → `SWING` / `SW01` |
| 3 | TREND FOLLOW | `TREND` | no — trend is an input to the breakout port, not a separate entry |
| 4 | PULLBACK | `PULLBACK` | no — off by default in the source (`enablePullback = false`) |
| 5 | SUPPORT BOUNCE | `SUPPORT` | no — off by default (`enableSupport = false`) |
| 6 | ACCUMULATION | `ACCUMULATION` | no — off by default (`enableAccumulation = false`) |

So of the AI's six, three are disabled in its own defaults and one is structurally unreachable;
only Engine 2 can actually produce a call, and that is the one measured here.

- **Institutional Swing Breakout (Engine 1)** — 30-session base (≤20% range), first close inside a buy pocket (above the
  base, ≤0.6 ATR beyond it), close location ≥0.75, upper wick ≤20%, volume ≥1.5× average,
  Stage-2 trend, ATR coiling read *before* the breakout session. Entry next session open; stop
  from the swing low **before** the break; T1 +10% books half and moves the stop to breakeven,
  T2 +25% runners out. Ported from `strategies/engine1_swing_breakout_v6.pine`.
- **GB Ultra Strict Swing v2 (Engine 2)** — prior thrust ≥28% over 61 sessions, ≤18% base over 30, first break in the
  pocket, ADX(14) ≥20, RSI 55–80, bullish EMA ribbon, weekly close above a rising 20-week EMA,
  no bull-trap signature. Ported from `strategies/strict_gb_swing_v6.pine`, with its
  **cheat-pivot branch removed** — it required `volRatio ≤ 1.2` while strict mode required
  `≥ 1.5`, so it could never fire.
- **Swing-Point Pullback (swing_v2.py)** — close above the 50-SMA while within 2% of the 20-SMA (long; mirrored for
  short), stop at the last **confirmed** swing inside 20 sessions, 2R/3R targets, 30-session
  hold. Ported from `run_swing_50_swing.py`, with its **pivot-confirmation lookahead removed**.

## 2. The three that were measured, not shipped, and why

| claim | what the replay says |
| --- | --- |
| SWPT's source reported **PF 1.67** with swing stops vs **1.03** with ATR stops | The 1.67 counted pivots whose confirmation bar had not printed. With confirmation required: **PF 0.94**, and the ATR stop is **1.04** — the swing stop *lost*. (`scratch/verify_swing_lookahead.py`) |
| The other AI's **1.87 PF** justified the HTF / "cheat pivot" branch | It rests on **18 trades** — under this repo's 30-trade floor — and the shipped thresholds (28% thrust / 18% base) are *looser* than the measured ones (30% / 15%). |
| The handoff's **62.5% WR / PF 2.6** on 1,031 symbols | Not reproducible from the scripts in this tree; the 50-symbol run yields 56.4% / 1.67, and that figure is the lookahead one. |

## 3. Legacy swing names — still in the code, not in the product

`common/market/liveStrategyEngine.js` carries its own nine-strategy list, separate from the
registry. All nine are `enabled: false`. Three of them are swing:

| name | id | tier | status |
| --- | --- | --- | --- |
| 20-day Donchian breakout | `DONCHIAN_SWING` | SWING | disabled, never measured against the toll |
| 20/50 EMA golden cross | `GOLDEN_CROSS_SWING` | SWING | disabled, never measured |
| ATR Supertrend | `SUPERTREND_SWING` | SWING | disabled, never measured |

They are labels with no engine behind them: `liveEnabled()` answers for the registry, not for
this list, so they cannot emit, and `common/market/sessionTiming.js` still names them in its
`bestStrategies` field — but nothing in the tree reads that field, so the advice never reaches a
page. They are recorded here rather than deleted because a reader deserves to know what they
are, and because deleting a list nothing consumes buys no safety.

## 4. Source strategies (not code in this repo's runtime)

- `strategies/strict_gb_swing_v6.pine` — the other AI's 6-engine Pine. Four of its six engines
  (Breakout, Trend, Pullback, Support, Accumulation) scored into a single `math.max`, so
  "≥8" was satisfied by one permissive engine rather than by agreement. Ported as SWING's
  breakout arm only.
- `strategies/engine1_swing_breakout_v6.pine` — ported as CODEX.
- `swing_v2.py` — SMA50/SMA20 pullback with a **2.0 ATR** stop, 2R target, 20-session hold,
  41.56 bps cost. This is the "1.03" arm of the comparison.
- `run_swing_50_swing.py` — the same entry with swing-point stops. Ported (corrected) as SWPT.
- `scripts/scan_weekly_top_swing_calls.py` + `data/top_weekly_swing_calls.json` — the other AI's
  weekly basket, served by `/api/terminal/swing` only as a labelled `PYTHON_BASKET` fallback
  when no scan exists.

## 5. Deleted (intraday, removed permanently 2026-10-31)

`FVG/FG01`, `ORDERFLOW/OF03`, `GB06/EMA01`, `KEYIDEA/KI01`, `GROW_SCALPING/GS15,GS01,GS05`,
`SWEEP_FVG`, plus the `roc/` and `liquiditySweep` families.

**The files are gone.** `strategies/` now holds only `mine/`, `ai/` and the README. The keys do
not resolve through `BY_KEY`, they are not in `ALL_ENGINES`, and the catalogue cannot see them.
`Server.js` no longer loads an intraday engine: the tick-capture path is statically disabled, the
live minute engine is a no-op tombstone, and the routes that served those features answer
**410 Gone** with a pointer to `/api/terminal/swing`.

The measured evidence that refuted them stays in
[BACKTEST-ALL-ENGINES-2026-10-31.md](BACKTEST-ALL-ENGINES-2026-10-31.md) — GB06 alone lost
−20,822R at a 0.10% round trip over 52,403 trades — because deleting the number is how a failed
idea gets proposed again. Their measured records are in
[docs/BACKTEST-ALL-ENGINES-2026-10-31.md](BACKTEST-ALL-ENGINES-2026-10-31.md).

## Regenerating these numbers

```
node backtest/dailySwing.js            # all three swing engines, full universe, multi-session holds
node scripts/reportBacktests.js        # per-engine + pooled, both harnesses
node scripts/swingScan.js              # what qualifies on the newest data → data/terminal/swing_scan.json
```
