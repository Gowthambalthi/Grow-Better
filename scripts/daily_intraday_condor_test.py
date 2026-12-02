"""
scripts/daily_intraday_condor_test.py
-------------------------------------
The true "daily" strategy: sell the condor at 09:20 every day and buy it back at
15:15 the same day. No overnight risk, no holding to expiry. Priced at real India
VIX (not an assumed IV), so the premium you collect is what the market actually
quoted.

This is the honest test of "why not trade every day" - it is the only way to get a
trade every single session, and it is what the live 09:20 engine effectively does.

    entry  09:20 open
    sell   +/-0.75% call and put, priced at VIX
    buy    wings a further 3.0% out
    exit   15:15 close, priced at the remaining tenor
    stop   none (hold the day) or basket +35%

Usage: python scripts/daily_intraday_condor_test.py
"""

from __future__ import annotations

import math
import os
import sys
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import strangle_engine_backtest as bt
import vix_condor_test as vc

OTM = 0.0075
WING = 0.030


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
    sessions = bt.load_local_1m(bt.OHLCV_1M)
    extra = bt.load_local_1m(bt.OHLCV_1M_TAPES)
    if extra:
        sessions.update(extra)

    cfg = dict(bt.CFG["NIFTY"], otm=OTM, hedge=WING)

    print("=" * 94)
    print("DAILY STRATEGY: SELL AT 09:20, BUY BACK AT 15:15 - SAME DAY")
    print("=" * 94)
    print(f"tape: {len(sessions)} sessions "
          f"({min(sessions)} -> {max(sessions)})  |  priced at real India VIX")

    for mode, label in (("none", "hold the day (no stop)"), ("basket", "basket +35% stop")):
        c = dict(cfg, stop_mode=mode, basket_mult=1.35)
        trades = []
        for d in sorted(sessions):
            if d not in vix:
                continue
            bars = sessions[d]
            if len(bars) < 20:
                continue
            dt = date.fromisoformat(d)
            dte = bt.days_to_expiry(dt, True, 0)
            tr = bt.simulate_intraday(d, bars, "NIFTY", vix[d] / 100.0, dte, c)
            if tr:
                trades.append(tr)
        s = stat([t["net_pnl"] for t in trades])
        if not s:
            continue
        print(f"\n--- {label} ---")
        print(f"trades {s['n']}  net/session Rs {s['mean']:,.0f}  win {s['win']:.1f}%  "
              f"t {s['t']:.2f}  total Rs {s['total']:,.0f}")
        # per year
        years = {}
        for t in trades:
            y = t["date"][:4]
            years.setdefault(y, []).append(t["net_pnl"])
        print(f"  {'year':<8}{'trades':>7}{'total':>12}{'per trade':>11}")
        for y in sorted(years):
            v = years[y]
            print(f"  {y:<8}{len(v):>7}{sum(v):>12,.0f}{sum(v)/len(v):>11,.0f}")
        monthly = s["mean"] * 21
        print(f"  ~monthly equivalent (21 sessions): Rs {monthly:,.0f}")
        print(f"  ~yearly equivalent (250 sessions): Rs {s['mean']*250:,.0f}")

    print("\nNote: this incurs the full 8-order cost stack every single session.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
