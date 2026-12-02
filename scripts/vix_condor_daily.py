"""
scripts/vix_condor_daily.py
--------------------------
Same weekly condor as vix_condor_test.py, but entered EVERY trading day instead of
once per expiry cycle. Each entry sells that week's expiry and is held to settlement.

This answers "why not do it daily": daily entry means 4-5 overlapping positions on
the same expiry (Mon, Tue, Wed, Thu, Fri all settle on the same Monday), so profit
scales with the number of open positions — but so does margin and drawdown. The
honest comparison is profit per rupee of capital, not absolute rupees.

Prints per-trade economics overall and split by entry weekday, plus the peak number
of concurrent open positions and the capital that implies.

Usage: python scripts/vix_condor_daily.py
"""

from __future__ import annotations

import math
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import strangle_engine_backtest as bt
import vix_condor_test as vc

OTM = 0.0075
WING = 0.030
MARGIN_PER_LOT = 92500.0
CAPITAL_PER_LOT = 350000.0
WD = ["Mon", "Tue", "Wed", "Thu", "Fri"]


def run_daily(rows, vix):
    cfg = bt.CFG["NIFTY"]
    lot, step = cfg["lot"], cfg["step"]
    closes = [r["c"] for r in rows]
    out = []
    for i, r in enumerate(rows):
        d = r["date"]
        if i < 25 or d not in vix:
            continue
        dt = date.fromisoformat(d)
        dte = bt.days_to_expiry(dt, True, 0)
        if dte < 1:
            continue
        exp = (dt + timedelta(days=dte)).isoformat()
        j = i
        while j + 1 < len(rows) and rows[j + 1]["date"] <= exp:
            j += 1
        if j <= i:
            continue

        iv = vix[d] / 100.0
        S0, Sx = r["o"], rows[j]["c"]
        T0 = (dte + 0.26) / 365.0

        cK = bt._ceil_step(S0 * (1 + OTM), step)
        pK = bt._floor_step(S0 * (1 - OTM), step)
        chK = bt._ceil_step(S0 * (1 + OTM + WING), step)
        phK = bt._floor_step(S0 * (1 - OTM - WING), step)

        cE = max(cfg["prem_floor"], bt.bs_price(S0, cK, T0, iv, "C"))
        pE = max(cfg["prem_floor"], bt.bs_price(S0, pK, T0, iv, "P"))
        hIn = bt.bs_price(S0, chK, T0, iv, "C") + bt.bs_price(S0, phK, T0, iv, "P")
        cOut, pOut = max(0.0, Sx - cK), max(0.0, pK - Sx)
        hOut = max(0.0, Sx - chK) + max(0.0, phK - Sx)

        costs = bt._costs(cE + pE, cOut + pOut, hIn, hOut, lot)["total"]
        gross = ((cE + pE) - (cOut + pOut)) * lot + (hOut - hIn) * lot
        net = gross - costs - 8 * cfg["slip"] * lot
        out.append({"date": d, "exp": exp, "net": net, "wd": dt.weekday(),
                    "dte": dte, "credit": (cE + pE - hIn) * lot})
    return out


def stat(xs):
    n = len(xs)
    if n < 2:
        return None
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    return {"n": n, "mean": m, "t": m / (sd / math.sqrt(n)) if sd else 0.0,
            "win": 100 * sum(1 for x in xs if x > 0) / n, "total": sum(xs)}


def main() -> int:
    vix = vc.load_vix()
    rows = bt.load_yf_daily("^NSEI")
    trades = run_daily(rows, vix)

    print("=" * 92)
    print("CONDOR ENTERED EVERY DAY vs ONCE PER WEEK (priced at real India VIX)")
    print("=" * 92)

    weekly = vc.run(rows, vix, OTM)
    print(f"\nweekly entry : {len(weekly)} trades, Rs {sum(t['net'] for t in weekly)/len(weekly):,.0f}/trade, "
          f"total Rs {sum(t['net'] for t in weekly):,.0f}")
    s = stat([t["net"] for t in trades])
    print(f"daily entry  : {s['n']} trades, Rs {s['mean']:,.0f}/trade, "
          f"total Rs {s['total']:,.0f}, win {s['win']:.1f}%, t {s['t']:.2f}")

    # capital: how many positions are open at once
    peak = 0
    for t in trades:
        n = sum(1 for x in trades if x["date"] <= t["date"] and x["exp"] >= t["date"])
        peak = max(peak, n)
    print(f"\npeak concurrent positions: {peak}")
    print(f"margin needed (1 lot): Rs {peak*MARGIN_PER_LOT:,.0f}")
    print(f"capital with drawdown buffer: Rs {peak*CAPITAL_PER_LOT:,.0f}")

    print(f"\n{'entry day':<10}{'n':>6}{'net/trade':>11}{'win%':>7}{'t':>7}{'total':>11}{'credit':>10}")
    print("-" * 62)
    for wd in range(5):
        sel = [t for t in trades if t["wd"] == wd]
        if not sel:
            continue
        s = stat([t["net"] for t in sel])
        print(f"{WD[wd]:<10}{s['n']:>6}{s['mean']:>11,.0f}{s['win']:>7.1f}"
              f"{s['t']:>7.2f}{s['total']:>11,.0f}"
              f"{sum(t['credit'] for t in sel)/len(sel):>10,.0f}")

    print(f"\n{'days to expiry':<16}{'n':>6}{'net/trade':>11}{'win%':>7}{'total':>11}")
    print("-" * 45)
    for dte in sorted({t["dte"] for t in trades}):
        sel = [t for t in trades if t["dte"] == dte]
        s = stat([t["net"] for t in sel])
        if not s:
            print(f"{dte:<16}{len(sel):>6}{'-':>11}{'-':>7}{'-':>11}")
            continue
        print(f"{dte:<16}{s['n']:>6}{s['mean']:>11,.0f}{s['win']:>7.1f}{s['total']:>11,.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
