"""
scripts/strangle_day_mtm.py
---------------------------
Reconstructs the 09:20 strangle's running mark-to-market for ONE session, bar by bar,
so an intraday print you remember (e.g. "+3000 on Friday") can be checked against what
the position actually did before square-off.

Entry strikes and premiums come from data/options/strangle_history.json when that session
is recorded there; otherwise the engine prices them. Each leg's implied vol is solved from
its own entry premium, so the MTM path matches the premiums you were actually filled at.
The 25% stop is latched exactly like the live tracker (once hit, the leg is flat).

    python scripts/strangle_day_mtm.py 2026-11-13
"""

import json
import os
import sys
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import strangle_engine_backtest as bt

HISTORY = "data/options/strangle_history.json"


def implied_vol(S, K, T, price, kind):
    lo, hi = 0.01, 3.0
    for _ in range(90):
        mid = (lo + hi) / 2
        if bt.bs_price(S, K, T, mid, kind) < price:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def recorded_session(date_str):
    if not os.path.exists(HISTORY):
        return None
    for h in json.load(open(HISTORY, encoding="utf-8")):
        if h.get("date") == date_str:
            return h
    return None


def legs_for(sym, tr_row, bars, cfg, date_str):
    """Return [(label, kind, strike, entry_prem, is_sold, iv)] for the 4 legs."""
    dt = datetime.strptime(date_str, "%Y-%m-%d").date()
    dte = bt.days_to_expiry(dt, cfg["weekly"], cfg.get("expiry_day", bt.EXPIRY_WEEKDAY))
    ebar = next((b for b in bars if b["t"] >= bt.ENTRY_CUTOFF), bars[0])
    S0 = ebar["o"] or ebar["c"]
    T0 = bt.tenor(dte, bt._minutes(ebar["t"]))

    if tr_row:
        row = tr_row.get("niftyLegs" if sym == "NIFTY" else "bankNiftyLegs") or []
        out = []
        for leg in row:
            K = float(leg.get("strike") or 0)
            prem = float(leg.get("entryPrem") or 0)
            if not K or not prem:
                return None
            kind = "C" if "CALL" in str(leg.get("type")) else "P"
            sold = str(leg.get("type")).startswith("SELL")
            iv = implied_vol(S0, K, T0, prem, kind)
            out.append((leg.get("legNumber"), kind, K, prem, sold, iv))
        return out, S0, dte
    return None, S0, dte


def main():
    date_str = sys.argv[1] if len(sys.argv) > 1 else datetime.now().strftime("%Y-%m-%d")
    rec = recorded_session(date_str)
    n_sess = bt.load_yf_intraday("^NSEI")
    b_sess = bt.load_yf_intraday("^NSEBANK")

    series = {}
    for sym, sess, cfg in (("NIFTY", n_sess, bt.CFG["NIFTY"]), ("BANKNIFTY", b_sess, bt.CFG["BANKNIFTY"])):
        bars = sess.get(date_str)
        if not bars:
            print(f"{sym}: no intraday tape for {date_str}")
            continue
        legs, S0, dte = legs_for(sym, rec, bars, cfg, date_str)
        if not legs:
            print(f"{sym}: no recorded legs, skipping")
            continue

        lot = cfg["lot"]
        entry_idx = max(0, next(i for i, b in enumerate(bars) if b["t"] >= bt.ENTRY_CUTOFF))
        stopped = {"C": None, "P": None}
        path = []
        for i in range(entry_idx, len(bars)):
            b = bars[i]
            T = bt.tenor(dte, bt._minutes(b["t"]))
            S = b["c"]
            mtm = 0.0
            for (lab, kind, K, prem, sold, iv) in legs:
                px = bt.bs_price(S, K, T, iv, kind)
                if sold:
                    sl = prem * 1.25
                    if stopped[kind] is not None:
                        px = stopped[kind]
                    elif px >= sl:
                        stopped[kind] = sl
                        px = sl
                    mtm += (prem - px) * lot
                else:
                    mtm += (px - prem) * lot
            path.append((b["t"], S, mtm, bool(stopped["C"]), bool(stopped["P"])))
        series[sym] = path
        peak = max(p[2] for p in path)
        trough = min(p[2] for p in path)
        peak_t = [p[0] for p in path if p[2] == peak][0]
        print(f"{sym}: entry spot {S0:.1f} | MTM peak {peak:+.0f} at {peak_t} | "
              f"worst {trough:+.0f} | close {path[-1][2]:+.0f}")

    if "NIFTY" in series and "BANKNIFTY" in series:
        n = {t: (m, c, p) for t, s, m, c, p in series["NIFTY"]}
        b = {t: (m, c, p) for t, s, m, c, p in series["BANKNIFTY"]}
        common = sorted(set(n) & set(b))
        print(f"\n{'time':6s} {'NIFTY':>9s} {'BANKNIFTY':>10s} {'COMBINED':>10s}  stops")
        print("-" * 52)
        best = (-1e9, None)
        for t in common:
            comb = n[t][0] + b[t][0]
            if comb > best[0]:
                best = (comb, t)
            if t[3:5] in ("00", "15", "30", "45") or t == common[-1]:
                stops = ("C" if n[t][1] else "-") + ("P" if n[t][2] else "-") + " / " + \
                        ("C" if b[t][1] else "-") + ("P" if b[t][2] else "-")
                print(f"{t:6s} {n[t][0]:+9.0f} {b[t][0]:+10.0f} {comb:+10.0f}  {stops}")
        print("-" * 52)
        print(f"peak combined MTM: {best[0]:+.0f} at {best[1]}   final: {n[common[-1]][0] + b[common[-1]][0]:+.0f}")


if __name__ == "__main__":
    main()
