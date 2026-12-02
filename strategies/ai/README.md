# AI — the other model's swing strategy

These files came in under the name **"Swing Pullback in Trend"**: an SMA50/SMA20 trend pullback
with a swing-point stop. That is the only AI strategy in the product; the Pine-derived engines are
in `strategies/mine/`.

| file | what it is |
| --- | --- |
| `swing_v2.py` | The original implementation — 2.0 ATR stop, 2R target, 20-session hold, 41.56 bps cost. |
| `run_swing_50_swing.py` | The same entry with the **swing-point** stop (20-bar window, 10-bar lookback). |
| `swingPullbackInTrend.js` | The port → registry key `SWPT`, setup `SP01`. |

## The claim, and what it measures

The scripts report **56.4% WR / PF 1.67 / +74,700 bps / 404 trades**, against **PF 1.03** for the
same rules with an ATR stop. That comparison is why the swing stop was proposed.

**The 1.67 is a lookahead.** `find_swings()` marks bar *i* a pivot using bars up to *i+10*, and the
entry then reads pivots from `idx < i` — including pivots whose confirmation bar had not printed
yet. Re-running the same script with confirmation required gives:

| variant | trades | win% | net | PF |
| --- | ---: | ---: | ---: | ---: |
| as shipped | 404 | 56.4 | +74,700 bps | **1.67** |
| swing confirmed before use | 287 | 41.5 | −6,447 bps | **0.94** |
| ATR stop (the "worse" arm) | 597 | 42.2 | +9,868 bps | **1.04** |

With honest confirmation the swing stop is **worse** than the ATR stop, and target hits collapse
from 163 to 58.

## Measured here (backtest/dailySwing.js, 925 symbols, 12.5 bps)

**2,783 trades · 35.1% win · net −9.81R · netPF 0.99** — break-even, not the +239R that a
mismatched-target harness implied. Registered `enabled: false`.

## Running the originals

```
python strategies/ai/run_swing_50_swing.py     # 50 symbols, ~12 s — reproduces 56.4% / 1.67 (lookahead)
python strategies/ai/swing_v2.py               # full 1,031-symbol local set (slow)
```

Both read `data/ohlcv_1m_full/` and `data/oct_2026_daily/` from the project root, so run them from
the repo root, not from this folder.
