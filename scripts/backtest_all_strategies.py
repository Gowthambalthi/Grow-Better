"""Backtest every swing strategy in the app, and rank them honestly.

The trades come from `python -m lab.swing` (vendor/market-lab): signal at a day's close,
entry at the NEXT day's open, stop set before entry, full delivery cost (0.341%) charged
on every trade, one position per symbol at a time. This script does not re-simulate
anything - it reads the trade log that harness wrote and aggregates it per strategy and
per exit rule, so a number here is the same trade list the backtest produced.

THE SELECTION IS IN-SAMPLE ONLY. Each strategy has seven exit rules; picking the one with
the best number over the whole history and then quoting that number is how a backtest
lies - the winner was chosen by having seen the answer. So the exit is chosen on trades
BEFORE 2024-07-01 and the headline is what that same rule did AFTER it. A strategy whose
held-out number collapses was fitted, not found.

    python -m lab.swing                     (vendor/market-lab, writes data/swing_trades.pkl)
    python scripts/backtest_all_strategies.py

Writes data/swing_backtest_all.json and prints the table.
"""
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
PKL = ROOT / "vendor" / "market-lab" / "data" / "swing_trades.pkl"
OUT = ROOT / "data" / "swing_backtest_all.json"
SPLIT = pd.Timestamp("2024-07-01")   # the held-out half starts here
MIN_N = 100                          # below this a row is noise, not a result


def metrics(t):
    """One row's worth of numbers, net of the delivery cost already inside `net`."""
    if not len(t):
        return None
    net = t["net"].astype(float)
    win = net[net > 0]
    loss = net[net < 0]
    pf = float(win.sum() / abs(loss.sum())) if len(loss) and loss.sum() != 0 else None
    return {
        "trades": int(len(t)),
        "winPct": round(float((net > 0).mean() * 100), 1),
        "netPct": round(float(net.mean()), 2),
        "pf": round(pf, 2) if pf is not None else None,
        "avgR": round(float(t["R"].astype(float).mean()), 3),
        "avgDays": round(float(t["days"].astype(float).mean()), 1),
    }


def yearly(t):
    y = pd.to_datetime(t["d_in"]).dt.year
    g = t.groupby(y)["net"].mean().round(2)
    return {int(k): float(v) for k, v in g.items()}


def main():
    if not PKL.exists():
        sys.exit(f"no trade log at {PKL} - run `python -m lab.swing` in vendor/market-lab first")
    t = pd.read_pickle(PKL)
    t["d_in"] = pd.to_datetime(t["d_in"])
    t["d_out"] = pd.to_datetime(t["d_out"])
    ins_all = t[t["d_in"] < SPLIT]
    oos_all = t[t["d_in"] >= SPLIT]

    rows, combos = [], []
    for strat, g in t.groupby("strat"):
        per_exit = {}
        for exit_rule, h in g.groupby("exit"):
            ism = metrics(h[h["d_in"] < SPLIT]) or {"trades": 0, "netPct": 0, "winPct": 0,
                                                    "pf": None, "avgR": 0, "avgDays": 0}
            oosm = metrics(h[h["d_in"] >= SPLIT])
            per_exit[exit_rule] = {"exit": exit_rule, "inSample": ism,
                                   "outOfSample": oosm, "years": yearly(h)}
            combos.append({"strategy": strat, "exit": exit_rule,
                           "inSample": ism, "outOfSample": oosm})
        # The exit rule is chosen ONLY on trades the strategy could not have been fitted to
        # the held-out half with, and only among rules with enough trades to mean anything.
        eligible = {k: v for k, v in per_exit.items() if v["inSample"]["trades"] >= MIN_N}
        pick = max(eligible.values(), key=lambda v: v["inSample"]["netPct"]) if eligible \
            else max(per_exit.values(), key=lambda v: v["inSample"]["trades"])
        rows.append({
            "strategy": strat,
            "exit": pick["exit"],
            "inSample": pick["inSample"],
            "outOfSample": pick["outOfSample"],
            "years": pick["years"],
            "byExit": per_exit,
        })

    # Ranked by the held-out number: that is the only one the selection did not touch.
    def oos_key(r):
        o = r["outOfSample"]
        return (o["netPct"] if o else -99) if o and o["trades"] >= 30 else -99
    rows.sort(key=oos_key, reverse=True)

    res = {
        "built": pd.Timestamp.now().isoformat(timespec="minutes"),
        "source": str(PKL.relative_to(ROOT)),
        "costPct": 0.341,
        "stocks": int(t["sym"].nunique()),
        "trades": int(len(t)),
        "firstSession": str(t["d_in"].min().date()),
        "lastSession": str(t["d_in"].max().date()),
        "inSampleTrades": int(len(ins_all)),
        "outOfSampleFrom": str(SPLIT.date()),
        "outOfSampleTrades": int(len(oos_all)),
        "minTradesForSelection": MIN_N,
        "selectionRule": "exit chosen on in-sample net%, headline is that exit's out-of-sample net%",
        "strategies": rows,
        "allCombos": combos,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1))

    hdr = (f"{'#':>2} {'strategy':32} {'exit':9} {'IS n':>6} {'IS net%':>7} {'IS PF':>5} "
           f"{'OOS n':>6} {'OOS net%':>8} {'OOS PF':>6}")
    print(f"\n{len(rows)} strategies | {len(t):,} trades | {t['sym'].nunique()} stocks | "
          f"{res['firstSession']} to {res['lastSession']} | cost {res['costPct']}% round trip")
    print(f"exit picked on the in-sample half (before {res['outOfSampleFrom']}), "
          f"ranked by what it did after\n")
    print(hdr)
    print("-" * len(hdr))
    for i, r in enumerate(rows, 1):
        a, o = r["inSample"], r["outOfSample"] or {"trades": 0, "netPct": None, "pf": None}
        print(f"{i:>2} {r['strategy'][:32]:32} {r['exit']:9} {a['trades']:>6,} {a['netPct']:>7.2f} "
              f"{str(a['pf']):>5} {o['trades']:>6,} "
              f"{('%.2f' % o['netPct']) if o['netPct'] is not None else '':>8} "
              f"{str(o['pf']):>6}")
    survive = [r for r in rows if (r["outOfSample"] or {}).get("netPct", 0) > 0]
    print(f"\n{len(survive)} of {len(rows)} strategies still make money after the split.")
    print(f"written: {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
