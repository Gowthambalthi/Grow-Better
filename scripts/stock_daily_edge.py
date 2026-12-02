"""
scripts/stock_daily_edge.py
--------------------------
Cross-sectional test of the only truly "daily" idea left: does a stock's overnight
gap, or its 09:15-09:19 move, predict the rest of its session?

This is the stock-level version of the index test, but with ~1,000 names x 300
sessions instead of one index x 304 sessions, so the sample is thousands of
independent stock-days rather than a few hundred.

Per stock-day:
    gap   = 09:15 open vs previous session close
    open  = 09:19 close vs 09:15 open        (first five minutes)
    fwd   = 15:15 close vs 09:20 open        (what a 09:20 trader could capture)

Reports mean forward return, win rate and t-stat per bucket, plus the net after
intraday equity costs (0.05% and 0.10% round trip).

Usage: python scripts/stock_daily_edge.py [max_files]
"""

from __future__ import annotations

import glob
import json
import math
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRS = [os.path.join(ROOT, "data", "ohlcv_1m_full"), os.path.join(ROOT, "data", "ohlcv_1m_tapes")]
COSTS = [0.05, 0.10]
GAP_BUCKETS = [(-99, -2.0), (-2.0, -1.0), (-1.0, -0.5), (-0.5, -0.2), (-0.2, 0.2),
               (0.2, 0.5), (0.5, 1.0), (1.0, 2.0), (2.0, 99)]
OPEN_BUCKETS = [(-99, -1.0), (-1.0, -0.5), (-0.5, -0.2), (-0.2, -0.05), (-0.05, 0.05),
                (0.05, 0.2), (0.2, 0.5), (0.5, 1.0), (1.0, 99)]


def days_of(candles):
    out = {}
    for c in candles:
        out.setdefault(str(c[0])[:10], []).append(c)
    for d in out:
        out[d].sort(key=lambda x: str(x[0]))
    return out


def session_row(bars, prev_close):
    o15 = c19 = o20 = c15 = None
    for b in bars:
        t = str(b[0])[11:16]
        if o15 is None and t >= "09:15":
            o15 = float(b[1])
        if t < "09:20":
            c19 = float(b[4])
        if o20 is None and t >= "09:20":
            o20 = float(b[1])
        if t <= "15:15":
            c15 = float(b[4])
    if not all([o15, c19, o20, c15]) or not prev_close:
        return None
    return ((o15 - prev_close) / prev_close * 100.0,
            (c19 - o15) / o15 * 100.0,
            (c15 - o20) / o20 * 100.0)


def stat(xs):
    n = len(xs)
    if n < 3:
        return None
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    return {"n": n, "mean": m, "t": m / (sd / math.sqrt(n)) if sd else 0.0,
            "win": 100 * sum(1 for x in xs if x > 0) / n}


def main() -> int:
    max_files = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    files = []
    for d in DIRS:
        files.extend(sorted(glob.glob(os.path.join(d, "*.json"))))
    files = files[:max_files]

    rows = []
    for i, path in enumerate(files):
        try:
            with open(path, encoding="utf-8") as f:
                candles = json.load(f).get("candles", [])
        except Exception:
            continue
        if len(candles) < 200:
            continue
        days = days_of(candles)
        prev = None
        for d in sorted(days):
            r = session_row(days[d], prev)
            if r:
                rows.append(r)
            prev = float(days[d][-1][4])
        if (i + 1) % 100 == 0:
            print(f"  ...{i+1} files, {len(rows)} stock-days", flush=True)

    print("=" * 90)
    print("STOCK-LEVEL DAILY EDGE - 09:20 entry, 15:15 exit")
    print("=" * 90)
    print(f"files {len(files)}  stock-days {len(rows)}")

    base = stat([r[2] for r in rows])
    print(f"BASELINE forward return: {base['mean']:+.3f}%  up {base['win']:.1f}%  t {base['t']:.2f}")

    for label, idx, buckets in (("BY OVERNIGHT GAP", 0, GAP_BUCKETS),
                                ("BY 09:15-09:19 MOVE", 1, OPEN_BUCKETS)):
        print(f"\n=== {label} ===")
        hdr = f"{'bucket %':>16}{'n':>8}{'mean fwd%':>11}{'up%':>7}{'t':>7}{'net@0.05':>10}{'net@0.10':>10}"
        print(hdr)
        print("-" * len(hdr))
        for lo, hi in buckets:
            sel = [r[2] for r in rows if lo <= r[idx] < hi]
            s = stat(sel)
            if not s:
                continue
            print(f"{f'{lo:+.2f}..{hi:+.2f}':>16}{s['n']:>8}{s['mean']:>11.3f}{s['win']:>7.1f}"
                  f"{s['t']:>7.2f}{s['mean']-COSTS[0]:>10.3f}{s['mean']-COSTS[1]:>10.3f}")

    print("\n=== TRADEABLE RULES ===")
    hdr = f"{'rule':<34}{'n':>8}{'mean%':>10}{'up%':>7}{'t':>7}"
    print(hdr)
    print("-" * len(hdr))
    rules = [
        ("gap-up > 1% -> long at 09:20", lambda r: r[0] > 1.0, 1),
        ("gap-up > 1% -> short (fade)", lambda r: r[0] > 1.0, -1),
        ("gap-down < -1% -> long (dip)", lambda r: r[0] < -1.0, 1),
        ("gap-down < -1% -> short (follow)", lambda r: r[0] < -1.0, -1),
        ("open +0.5% -> long", lambda r: r[1] > 0.5, 1),
        ("open -0.5% -> long (fade)", lambda r: r[1] < -0.5, 1),
        ("gap>1% and open>0.2% -> long", lambda r: r[0] > 1.0 and r[1] > 0.2, 1),
        ("gap>1% and open>0.2% -> short", lambda r: r[0] > 1.0 and r[1] > 0.2, -1),
    ]
    for label, pred, side in rules:
        sel = [side * r[2] for r in rows if pred(r)]
        s = stat(sel)
        if not s:
            continue
        flag = "EDGE" if abs(s["t"]) > 2.0 else "noise"
        print(f"{label:<34}{s['n']:>8}{s['mean']:>10.3f}{s['win']:>7.1f}{s['t']:>7.2f}  {flag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
