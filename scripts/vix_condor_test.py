"""
scripts/vix_condor_test.py
--------------------------
Tests weekly NIFTY premium selling with REAL implied volatility (India VIX) instead
of an assumed IV, and conditions entry on the VIX / realised-vol ratio - the filter
used by github.com/tberiot04/nifty-aftershock-strangle and by every honest study of
option selling.

Why this matters: every earlier number in this project priced options at
realised_vol x 1.15. That assumption WAS the result. Now the option price comes from
the market's own quote, so the measured edge is the actual volatility risk premium.

Strategy per weekly cycle:
    entry  09:20 (daily open) the session after expiry
    sell   0.75% / 1.00% OTM call and put, priced at VIX
    buy    wings a further 3.0% out (defined risk)
    exit   expiry close, settlement at intrinsic
    filter optional: only trade when VIX / realised20 <= X  (options cheap)
                     or only when VIX / realised20 >= Y      (options rich)

Output: net rupees per cycle by ratio bucket, and by absolute VIX level.
Usage : python scripts/vix_condor_test.py
"""

from __future__ import annotations

import json
import math
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import strangle_engine_backtest as bt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VIX = os.path.join(ROOT, "data", "institutional", "india_vix_daily.json")
OTMS = [0.0075, 0.010]
WING = 0.030


def load_vix():
    with open(VIX, encoding="utf-8") as f:
        rows = json.load(f)["rows"]
    return {r["date"]: r["c"] for r in rows}


def stats(nets):
    n = len(nets)
    if n < 2:
        return None
    m = sum(nets) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in nets) / (n - 1))
    gain = sum(x for x in nets if x > 0)
    loss = -sum(x for x in nets if x < 0)
    return {"n": n, "mean": m, "t": m / (sd / math.sqrt(n)) if sd else 0.0,
            "win": 100 * sum(1 for x in nets if x > 0) / n,
            "pf": gain / loss if loss else float("inf"), "total": sum(nets)}


def cycles(rows):
    seen = set()
    for i, r in enumerate(rows):
        dt = date.fromisoformat(r["date"])
        dte = bt.days_to_expiry(dt, True, 0)
        exp = (dt + timedelta(days=dte)).isoformat()
        if exp in seen or dte < 1:
            continue
        seen.add(exp)
        j = i
        while j + 1 < len(rows) and rows[j + 1]["date"] <= exp:
            j += 1
        yield i, j, dte


def run(rows, vix, otm):
    cfg = bt.CFG["NIFTY"]
    lot, step = cfg["lot"], cfg["step"]
    closes = [r["c"] for r in rows]
    out = []
    for i, j, dte in cycles(rows):
        if i < 25 or rows[i]["date"] not in vix:
            continue
        iv_market = vix[rows[i]["date"]] / 100.0
        rv = bt.realized_vol(closes[max(0, i - 21):i])
        S0, Sx = rows[i]["o"], rows[j]["c"]
        T0 = (dte + 0.26) / 365.0

        cK = bt._ceil_step(S0 * (1 + otm), step)
        pK = bt._floor_step(S0 * (1 - otm), step)
        chK = bt._ceil_step(S0 * (1 + otm + WING), step)
        phK = bt._floor_step(S0 * (1 - otm - WING), step)

        cE = max(cfg["prem_floor"], bt.bs_price(S0, cK, T0, iv_market, "C"))
        pE = max(cfg["prem_floor"], bt.bs_price(S0, pK, T0, iv_market, "P"))
        hIn = bt.bs_price(S0, chK, T0, iv_market, "C") + bt.bs_price(S0, phK, T0, iv_market, "P")

        cOut, pOut = max(0.0, Sx - cK), max(0.0, pK - Sx)
        hOut = max(0.0, Sx - chK) + max(0.0, phK - Sx)

        costs = bt._costs(cE + pE, cOut + pOut, hIn, hOut, lot)["total"]
        gross = ((cE + pE) - (cOut + pOut)) * lot + (hOut - hIn) * lot
        net = gross - costs - 8 * cfg["slip"] * lot
        out.append({"date": rows[i]["date"], "net": net, "iv": iv_market * 100,
                    "rv": rv * 100, "ratio": iv_market / rv if rv > 0 else None})
    return out


def show(label, trades):
    s = stats([t["net"] for t in trades])
    if not s:
        print(f"{label:<26}{'--':>6}")
        return
    print(f"{label:<26}{s['n']:>6}{s['mean']:>10.0f}{s['win']:>7.1f}{s['pf']:>6.2f}"
          f"{s['t']:>7.2f}{s['total']:>12.0f}")


def main() -> int:
    vix = load_vix()
    rows = bt.load_yf_daily("^NSEI")
    print("=" * 96)
    print("WEEKLY NIFTY CONDOR PRICED AT REAL INDIA VIX")
    print("=" * 96)
    print(f"VIX days {len(vix)} | NIFTY days {len(rows)}")

    for otm in OTMS:
        trades = run(rows, vix, otm)
        print(f"\n--- sold strikes {otm*100:.2f}% OTM, wings {WING*100:.1f}% ---")
        hdr = f"{'filter':<26}{'n':>6}{'net/cycle':>10}{'win%':>7}{'PF':>6}{'t':>7}{'total':>12}"
        print(hdr)
        print("-" * len(hdr))
        show("ALL CYCLES", trades)
        buckets = [(0, 0.85), (0.85, 0.95), (0.95, 1.05), (1.05, 1.15), (1.15, 1.30), (1.30, 9)]
        for lo, hi in buckets:
            sel = [t for t in trades if t["ratio"] and lo <= t["ratio"] < hi]
            show(f"VIX/RV {lo:.2f}-{hi if hi<9 else 9:.2f}", sel)
        show("VIX/RV <= 1.00 (cheap)", [t for t in trades if t["ratio"] and t["ratio"] <= 1.0])
        show("VIX/RV >= 1.20 (rich)", [t for t in trades if t["ratio"] and t["ratio"] >= 1.20])
        for lo, hi in [(0, 13), (13, 16), (16, 20), (20, 99)]:
            sel = [t for t in trades if lo <= t["iv"] < hi]
            show(f"VIX {lo}-{hi if hi<99 else '99'}", sel)

    print("\nnet/cycle is rupees per condor after full Indian cost stack and slippage.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
