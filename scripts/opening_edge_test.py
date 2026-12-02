"""
scripts/opening_edge_test.py
----------------------------
Is there a directional edge at 09:20? Tests whether the 09:15-09:19 opening move
(and the overnight gap) predict the 09:20 -> 15:15 move.

This is the alternative to the theta-selling strangle: instead of selling premium
and hoping the index sits still, trade the direction the open implies.

For every session the tape carries:
    G  = 09:15 open vs previous session close      (overnight gap, %)
    M  = 09:19 close vs 09:15 open                 (opening move, %)
    R  = 15:15 close vs 09:20 open                 (rest-of-day move, %)

Then: conditional mean/median of R inside each bucket of M (and of G), with a
t-statistic. A real follow edge means R rises with M; a real fade edge means R
falls as M rises. Anything inside +/-0.05% is noise.

Costs: index futures round trip is ~0.02-0.03% of notional; the table reports
gross and net at 0.03% so an edge has to clear that to count.

Data: data/ohlcv_1m_full/NIFTY.json (298 sessions) + data/ohlcv_1m_tapes/NIFTY.json,
plus data/institutional/index_minute_history.json for the other indices.

Usage: python scripts/opening_edge_test.py
"""

from __future__ import annotations

import json
import math
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCAL_1M = os.path.join(ROOT, "data", "ohlcv_1m_full", "NIFTY.json")
EXTRA_1M = os.path.join(ROOT, "data", "ohlcv_1m_tapes", "NIFTY.json")
API_1M = os.path.join(ROOT, "data", "institutional", "index_minute_history.json")

COST_PCT = 0.03          # index futures, round trip
BUCKETS = [(-9.0, -0.50), (-0.50, -0.20), (-0.20, -0.05), (-0.05, 0.05),
           (0.05, 0.20), (0.20, 0.50), (0.50, 9.0)]


def _bars(candles):
    out = []
    for c in candles:
        ts = str(c[0])
        out.append({"t": ts[11:16], "o": float(c[1]), "h": float(c[2]),
                    "l": float(c[3]), "c": float(c[4])})
    out.sort(key=lambda b: b["t"])
    return out


def load_local(path):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        blob = json.load(f)
    candles = blob.get("candles", []) if isinstance(blob, dict) else blob
    sessions = {}
    for c in candles:
        sessions.setdefault(str(c[0])[:10], []).append(c)
    return {d: _bars(v) for d, v in sessions.items()}


def load_api():
    if not os.path.exists(API_1M):
        return {}
    with open(API_1M, encoding="utf-8") as f:
        blob = json.load(f).get("data", {})
    out = {}
    for name, obj in blob.items():
        rows = obj.get("rows") or obj.get("candles") or []
        sessions = {}
        for c in rows:
            sessions.setdefault(str(c[0])[:10], []).append(c)
        out[name] = {d: _bars(v) for d, v in sessions.items() if len(v) >= 20}
    return out


def session_stats(bars, prev_close):
    """Return (gap%, opening move%, rest-of-day%) for one session, or None."""
    o0915 = None
    c0919 = None
    o0920 = None
    c1515 = None
    for b in bars:
        if o0915 is None and b["t"] >= "09:15":
            o0915 = b["o"]
        if b["t"] < "09:20":
            c0919 = b["c"]
        if o0920 is None and b["t"] >= "09:20":
            o0920 = b["o"]
        if b["t"] <= "15:15":
            c1515 = b["c"]
    if not all([o0915, c0919, o0920, c1515]):
        return None
    m = (c0919 - o0915) / o0915 * 100.0
    r = (c1515 - o0920) / o0920 * 100.0
    g = ((o0915 - prev_close) / prev_close * 100.0) if prev_close else None
    return g, m, r


def build(sessions):
    rows = []
    prev = None
    for d in sorted(sessions):
        s = session_stats(sessions[d], prev)
        if s:
            g, m, r = s
            if g is not None:
                rows.append({"day": d, "gap": g, "open": m, "rest": r})
        closes = [b["c"] for b in sessions[d]]
        if closes:
            prev = closes[-1]
    return rows


def describe(vals):
    n = len(vals)
    if n == 0:
        return None
    mean = sum(vals) / n
    sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / (n - 1)) if n > 1 else 0.0
    t = mean / (sd / math.sqrt(n)) if sd > 0 else 0.0
    srt = sorted(vals)
    med = srt[n // 2] if n % 2 else (srt[n // 2 - 1] + srt[n // 2]) / 2
    up = 100.0 * sum(1 for v in vals if v > 0) / n
    return {"n": n, "mean": mean, "med": med, "up": up, "t": t,
            "net": mean - COST_PCT}


def table(rows, key, title):
    print(f"\n=== {title} ===")
    hdr = f"{'bucket':>14}{'n':>6}{'mean R%':>10}{'median%':>10}{'up%':>7}{'t':>7}{'net%':>8}"
    print(hdr)
    print("-" * len(hdr))
    for lo, hi in BUCKETS:
        sel = [r["rest"] for r in rows if lo <= r[key] < hi]
        s = describe(sel)
        if not s:
            continue
        print(f"{f'{lo:+.2f}..{hi:+.2f}':>14}{s['n']:>6}{s['mean']:>10.3f}{s['med']:>10.3f}"
              f"{s['up']:>7.1f}{s['t']:>7.2f}{s['net']:>8.3f}")


def trade_test(rows, key, thr, side, label):
    """Follow (side=+1) or fade (side=-1) when the signal exceeds `thr`."""
    hits = [side * r["rest"] for r in rows if side * r[key] > thr]
    s = describe(hits)
    if not s:
        print(f"{label:<34} (no sessions)")
        return
    verdict = "edge" if s["t"] > 2.0 else ("edge" if s["t"] < -2.0 else "noise")
    print(f"{label:<34}{s['n']:>6}{s['mean']:>10.3f}{s['up']:>7.1f}{s['t']:>7.2f}"
          f"{s['net']:>8.3f}  {verdict}")


def main() -> int:
    nifty = load_local(LOCAL_1M)
    nifty.update(load_local(EXTRA_1M))
    print("=" * 92)
    print("DOES THE 09:20 OPEN PREDICT THE REST OF THE DAY?")
    print("=" * 92)
    print(f"NIFTY 1-minute tape: {len(nifty)} sessions "
          f"({min(nifty) if nifty else '-'} -> {max(nifty) if nifty else '-'})")
    print(f"Cost assumption: {COST_PCT}% round trip (index futures)")

    rows = build(nifty)
    print(f"usable sessions: {len(rows)}\n")

    all_rest = [r["rest"] for r in rows]
    base = describe(all_rest)
    print(f"BASELINE 09:20->15:15: mean {base['mean']:+.3f}%  median {base['med']:+.3f}%  "
          f"up {base['up']:.1f}%  t {base['t']:.2f}")

    table(rows, "open", "REST-OF-DAY BY 09:15-09:19 MOVE")
    table(rows, "gap", "REST-OF-DAY BY OVERNIGHT GAP")

    print("\n=== TRADEABLE RULES (signal -> position at 09:20, exit 15:15) ===")
    h = f"{'rule':<34}{'n':>6}{'mean%':>10}{'up%':>7}{'t':>7}{'net%':>8}"
    print(h)
    print("-" * len(h))
    for thr in (0.05, 0.12, 0.20, 0.35):
        trade_test(rows, "open", thr, +1, f"follow open move > {thr:.2f}%")
        trade_test(rows, "open", thr, -1, f"fade open move < -{thr:.2f}%")
    for thr in (0.10, 0.30, 0.60):
        trade_test(rows, "gap", thr, +1, f"gap-up > {thr:.2f}% -> long")
        trade_test(rows, "gap", thr, -1, f"gap-down < -{thr:.2f}% -> long")

    # Cross-check on the other indices (22 sessions only - weak sample).
    api = load_api()
    if api:
        print("\n=== CROSS-CHECK, other indices (short API window) ===")
        print(f"{'index':<14}{'sess':>6}{'follow |M|>0.12':>18}{'t':>7}")
        print("-" * 45)
        for name, sess in api.items():
            r2 = build(sess)
            if len(r2) < 5:
                continue
            hits = [math.copysign(1, x["open"]) * x["rest"] for x in r2 if abs(x["open"]) > 0.12]
            s = describe(hits)
            if s:
                print(f"{name:<14}{len(r2):>6}{s['mean']:>18.3f}{s['t']:>7.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
