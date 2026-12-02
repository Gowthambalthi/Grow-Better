"""
scripts/trend_strategy_test.py
------------------------------
Trend-following on NIFTY and BANKNIFTY, 2015-2026, daily closes.

Why this family: everything tested so far was long-only (overnight hold, condors,
covered calls) or dollar-neutral premium selling, and all of it needed a rising or
quiet market. Trend following goes SHORT as well, so it is the one candidate that
can make money in the down years that killed the others (2018, 2022, 2025-26).

Rules (signal on today's close, position taken from tomorrow, 1-day lag):
  1. sma200      long when close > 200-DMA, short when below
  2. cross_50_200 long when 50-DMA > 200-DMA, short otherwise
  3. donchian20  long on a 20-day high, short on a 20-day low, hold until flip
  4. tsmom_12m   long if 12-month return > 0, short otherwise (monthly rebalance)
  5. sma200_vt   sma200 scaled to 15% target vol (position size 0.2x-2x)

Costs: 0.03% of notional per unit of position change (futures round trip).

Usage: python scripts/trend_strategy_test.py
"""

from __future__ import annotations

import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import strangle_engine_backtest as bt

COST = 0.0003


def sma(xs, n, i):
    if i < n:
        return None
    return sum(xs[i - n:i]) / n


def signals(closes, kind):
    n = len(closes)
    pos = [0.0] * n
    state = 0.0
    for i in range(n):
        if kind == "sma200":
            s = sma(closes, 200, i)
            state = 0.0 if s is None else (1.0 if closes[i] > s else -1.0)
        elif kind == "cross_50_200":
            a, b = sma(closes, 50, i), sma(closes, 200, i)
            state = 0.0 if (a is None or b is None) else (1.0 if a > b else -1.0)
        elif kind == "donchian20":
            if i < 21:
                state = 0.0
            elif closes[i] >= max(closes[i - 20:i]):
                state = 1.0
            elif closes[i] <= min(closes[i - 20:i]):
                state = -1.0
        elif kind == "tsmom_12m":
            if i < 252:
                state = 0.0
            else:
                state = 1.0 if closes[i] > closes[i - 252] else -1.0
        elif kind == "sma200_vt":
            s = sma(closes, 200, i)
            if s is None or i < 21:
                state = 0.0
            else:
                r = [closes[k] / closes[k - 1] - 1 for k in range(i - 20, i)]
                m = sum(r) / len(r)
                sd = math.sqrt(sum((x - m) ** 2 for x in r) / (len(r) - 1)) * math.sqrt(252)
                lev = min(2.0, 0.15 / sd) if sd > 0 else 1.0
                state = (1.0 if closes[i] > s else -1.0) * lev
        pos[i] = state
    return pos


def simulate(closes, pos):
    rets = []
    for i in range(1, len(closes)):
        r = closes[i] / closes[i - 1] - 1
        p, prev = pos[i - 1], pos[i - 2] if i >= 2 else 0.0
        rets.append(p * r - COST * abs(p - prev))
    return rets


def stats(rets, label):
    n = len(rets)
    mean = sum(rets) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in rets) / (n - 1)) * math.sqrt(252)
    cagr = (math.prod([1 + r for r in rets])) ** (252 / n) - 1
    eq = peak = 1.0
    mdd = 0.0
    for r in rets:
        eq *= 1 + r
        peak = max(peak, eq)
        mdd = min(mdd, eq / peak - 1)
    sharpe = (mean * 252) / sd if sd else 0.0
    return {"label": label, "cagr": cagr * 100, "vol": sd * 100, "sharpe": sharpe,
            "mdd": mdd * 100, "n": n}


def yearly(rets, dates):
    out = {}
    for r, d in zip(rets, dates):
        y = d[:4]
        out[y] = out.get(y, 1.0) * (1 + r)
    return {y: (v - 1) * 100 for y, v in out.items()}


KINDS = ["sma200", "cross_50_200", "donchian20", "tsmom_12m", "sma200_vt"]


def main() -> int:
    all_rows = []
    for sym, tag in (("NIFTY", "^NSEI"), ("BANKNIFTY", "^NSEBANK")):
        rows = bt.load_yf_daily(tag)
        closes = [r["c"] for r in rows]
        dates = [r["date"] for r in rows]
        bh = [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes))]
        s = stats(bh, f"{sym} buy&hold")
        s["sym"] = sym
        s["years"] = yearly(bh, dates[1:])
        all_rows.append(s)
        for kind in KINDS:
            pos = signals(closes, kind)
            rets = simulate(closes, pos)
            s = stats(rets, f"{sym} {kind}")
            s["sym"] = sym
            s["years"] = yearly(rets, dates[1:])
            all_rows.append(s)

    print("=" * 100)
    print("TREND FOLLOWING - long AND short - daily closes 2015-2026")
    print("=" * 100)
    hdr = f"{'Strategy':<26}{'CAGR%':>8}{'Vol%':>7}{'Sharpe':>8}{'MaxDD%':>9}{'2018':>8}{'2020':>8}{'2022':>8}{'2025':>8}{'2026':>8}"
    print(hdr)
    print("-" * len(hdr))
    for s in all_rows:
        y = s["years"]
        print(f"{s['label']:<26}{s['cagr']:>8.1f}{s['vol']:>7.1f}{s['sharpe']:>8.2f}"
              f"{s['mdd']:>9.1f}{y.get('2018',0):>8.1f}{y.get('2020',0):>8.1f}"
              f"{y.get('2022',0):>8.1f}{y.get('2025',0):>8.1f}{y.get('2026',0):>8.1f}")

    best = max(all_rows, key=lambda s: s["sharpe"])
    print(f"\nBest risk-adjusted: {best['label']}  Sharpe {best['sharpe']:.2f}  "
          f"CAGR {best['cagr']:.1f}%  MaxDD {best['mdd']:.1f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
