"""
scripts/strangle_condor_hold.py
------------------------------
Tests the "let it dry up" half of the iron-condor plan: sell the two inner strikes
at 09:20 and HOLD TO EXPIRY instead of squaring off at 15:15.

The engine squares everything off at 15:15 the same day. Over 09:20-15:15 a 4-DTE
option only loses ~6 hours out of 4 days of time value, so there is almost no theta
to collect while the wings and the cost stack are paid in full. Holding to expiry is
the only way the decay the plan describes actually arrives.

Entry : daily open on day D (the 09:20 level; daily bars carry no 09:20 print)
Exit  : expiry-day close, i.e. intrinsic value
Stops : "none" (the plan - let them dry up) or "basket" (+35% on combined premium,
        checked on each intermediate close)

Usage: python scripts/strangle_condor_hold.py
"""

from __future__ import annotations

import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import strangle_engine_backtest as bt

OTMS = [0.0075, 0.010, 0.015]
WINGS = [0.025, 0.030]
STOP_MODES = ["none", "basket"]


def load(symbol: str):
    rows = bt.load_yf_daily(symbol)
    return rows, {r["date"]: r["c"] for r in rows}


def run(rows, close_map, symbol, cfg, stop_mode, otm, wing):
    trades = []
    closes: list[float] = []
    seen_expiry: set[str] = set()   # one condor per expiry cycle, not one per day

    for i, r in enumerate(rows):
        d = r["date"]
        closes.append(r["c"])
        if len(closes) < 7:
            continue
        iv = bt.realized_vol(closes[:-1])
        dt = date.fromisoformat(d)
        dte = bt.days_to_expiry(dt, cfg["weekly"], cfg["expiry_day"])
        if dte < 1:
            continue

        S0 = r["o"]
        if S0 <= 0:
            continue
        if (dt + timedelta(days=dte)).isoformat() in seen_expiry:
            continue
        seen_expiry.add((dt + timedelta(days=dte)).isoformat())
        # Value the position to the expiry-day close: full dte + the session itself.
        T0 = (dte + 0.26) / 365.0
        legs = bt._build_legs(S0, symbol, cfg, iv, T0, skew=0.0)
        lot = cfg["lot"]
        sold_in = legs["cE"] + legs["pE"]
        hdg_in = legs["chE"] + legs["phE"]

        exp_date = (dt + timedelta(days=dte)).isoformat()

        # Walk forward to the expiry close (no intermediate stops in "none").
        j = i
        while j + 1 < len(rows) and rows[j + 1]["date"] <= exp_date:
            j += 1
        Sx = rows[j]["c"]
        exit_day = rows[j]["date"]

        stopped_day = None
        c_out = p_out = ch_out = ph_out = None
        if stop_mode == "basket":
            basket_sl = sold_in * cfg.get("basket_mult", 1.35)
            for k in range(i, j + 1):
                row = rows[k]
                rem_dte = max(0.0, (date.fromisoformat(exp_date) - date.fromisoformat(row["date"])).days)
                Tk = (rem_dte + 0.01) / 365.0
                cv = bt.bs_price(row["c"], legs["cK"], Tk, iv, "C")
                pv = bt.bs_price(row["c"], legs["pK"], Tk, iv, "P")
                if cv + pv >= basket_sl:
                    # Exit at MARKET value mid-life, not intrinsic - intrinsic would
                    # understate the loss and flatter the stop.
                    c_out, p_out = cv, pv
                    ch_out = bt.bs_price(row["c"], legs["chK"], Tk, iv, "C")
                    ph_out = bt.bs_price(row["c"], legs["phK"], Tk, iv, "P")
                    Sx, exit_day, stopped_day = row["c"], row["date"], row["date"]
                    break

        if stopped_day is None:
            # Held to expiry: settlement is intrinsic.
            c_out = max(0.0, Sx - legs["cK"])
            p_out = max(0.0, legs["pK"] - Sx)
            ch_out = max(0.0, Sx - legs["chK"])
            ph_out = max(0.0, legs["phK"] - Sx)

        trade = {
            "date": d,
            "symbol": symbol,
            "spot_entry": round(S0, 2),
            "spot_exit": round(Sx, 2),
            "dte": dte,
            "exit_day": exit_day,
            "stopped_day": stopped_day,
            "call_sl_hit": stopped_day is not None,
            "put_sl_hit": stopped_day is not None,
            "path": "hold",
        }
        bt._settle(trade, cfg, sold_in, c_out + p_out, 0.0, hdg_in, ch_out + ph_out)
        trades.append(trade)
    return trades


def main() -> int:
    print("=" * 104)
    print("09:20 IRON CONDOR HELD TO EXPIRY - 'let it dry up'")
    print("=" * 104)

    dn, close_n = load("^NSEI")
    db, close_b = load("^NSEBANK")
    print(f"NIFTY daily {len(dn)} sessions | BANKNIFTY daily {len(db)} sessions\n")

    print(f"{'Idx':<10}{'Stop':<8}{'OTM%':>6}{'Wing%':>7}{'Trades':>8}{'Win%':>7}"
          f"{'Gross':>10}{'Costs':>9}{'Net':>9}{'PF':>6}")
    print("-" * 80)

    results = []
    best = None
    for sym, rows, cfg in (("NIFTY", dn, bt.CFG["NIFTY"]), ("BANKNIFTY", db, bt.CFG["BANKNIFTY"])):
        for stop_mode in STOP_MODES:
            for otm in OTMS:
                for wing in WINGS:
                    c = dict(cfg, otm=otm, hedge=wing, stop_mode=stop_mode)
                    tr = run(rows, None, sym, c, stop_mode, otm, wing)
                    if not tr:
                        continue
                    m = bt.metrics(tr, sym)
                    print(f"{sym:<10}{stop_mode:<8}{otm*100:>6.2f}{wing*100:>7.1f}{m['sessions']:>8}"
                          f"{m['win_rate_pct']:>7.2f}{m['avg_gross_per_session']:>10.0f}"
                          f"{-m['avg_costs_inr']:>9.0f}{m['avg_net_per_session']:>9.0f}{m['profit_factor']:>6}")
                    results.append((m["avg_net_per_session"], sym, stop_mode, otm, wing,
                                    m["profit_factor"], m["sessions"]))
                    if best is None or m["avg_net_per_session"] > best[0]:
                        best = (m["avg_net_per_session"], sym, stop_mode, otm, wing, m["profit_factor"])
    if best:
        print(f"\nBEST: {best[1]} stop={best[2]} otm={best[3]*100:.2f}% wing={best[4]*100:.1f}% "
              f"-> {best[0]:.0f}/trade, PF {best[5]}")
        pos = [r for r in results if r[0] > 0]
        print(f"Profitable combinations: {len(pos)} of {len(results)}")

    # The sign of this result depends entirely on how rich the premium is, so sweep it.
    print("\nIV ASSUMPTION SWEEP (NIFTY, stop=basket, otm=1.00%, wing=3.0%)")
    print(f"{'IV x realised':<15}{'Trades':>8}{'Win%':>8}{'Gross':>10}{'Net':>9}{'PF':>7}")
    print("-" * 57)
    for mult in (0.90, 1.00, 1.15, 1.30, 1.45):
        bt.IV_MULT = mult
        c = dict(bt.CFG["NIFTY"], otm=0.010, hedge=0.030, stop_mode="basket")
        tr = run(dn, close_n, "NIFTY", c, "basket", 0.010, 0.030)
        m = bt.metrics(tr, "ivsweep")
        print(f"{mult:<15.2f}{m['sessions']:>8}{m['win_rate_pct']:>8.2f}"
              f"{m['avg_gross_per_session']:>10.0f}{m['avg_net_per_session']:>9.0f}{m['profit_factor']:>7}")
    bt.IV_MULT = 1.15
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
