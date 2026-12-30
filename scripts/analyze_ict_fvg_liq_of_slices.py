"""Feature slices of the FVG + liquidity sweep + order flow backtest.

Discovery uses TRAIN only (date < 2025-10-01). Each slice that looks good on
train is then measured on OOS, with the caveat that many slices were tried.
"""
import pickle
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from backtest_ict_fvg_liq_of import stats, TRAIN_CUTOFF  # noqa: E402

d = pickle.load(open(ROOT / "scratch/ict_fvg_liq_of_trades.pkl", "rb"))
trades = d["trades"]
days_all, tr_days, oo_days = d["days_all"], d["train_days"], d["oos_days"]
tr = [t for t in trades if t["date"] < TRAIN_CUTOFF]
oo = [t for t in trades if t["date"] >= TRAIN_CUTOFF]


def show(name, recs, rr="net_e2"):
    a = stats(recs, days_all, rr)
    b = stats([t for t in recs if t["date"] < TRAIN_CUTOFF], tr_days, rr)
    c = stats([t for t in recs if t["date"] >= TRAIN_CUTOFF], oo_days, rr)
    print(f"{name:38s} n={a['n']:5d} ({a['calls_per_day']:4.2f}/d) WR={a['wr']:5.2f} PF={a['pf']:5.2f} "
          f"noTop5={a['no_top5_pf']:5.2f} | TR n={b['n']:4d} PF={b['pf']:5.2f} | OOS n={c['n']:4d} PF={c['pf']:5.2f}")


print("TOTAL raw:", len(trades), "train:", len(tr), "oos:", len(oo))
show("ALL_RAW", trades)
for side, nm in ((1, "LONG"), (-1, "SHORT")):
    show(f"SIDE_{nm}", [t for t in trades if t["side"] == side])
print("\n-- side x time --")
for side, nm in ((1, "LONG"), (-1, "SHORT")):
    for key, label in (("morning", "MORNING"), ("h1011", "10-11"), ("vwap", "VWAP")):
        show(f"{nm}+{label}", [t for t in trades if t["side"] == side and t[key] == 1])
print("\n-- gap_atr bins (all / LONG / SHORT) --")
for lo, hi in ((0.15, 0.30), (0.30, 0.50), (0.50, 0.80), (0.80, 99)):
    sub = [t for t in trades if lo <= t["gap_atr"] < hi]
    show(f"gap_atr {lo}-{hi}", sub)
    for side, nm in ((1, "LONG"), (-1, "SHORT")):
        s2 = [t for t in sub if t["side"] == side]
        if len(s2) >= 30:
            show(f"  gap_atr {lo}-{hi} {nm}", s2)
print("\n-- sweep wick bins --")
for lo, hi in ((0.40, 0.50), (0.50, 0.65), (0.65, 99)):
    show(f"wick {lo}-{hi}", [t for t in trades if lo <= t["sw_wick"] < hi])
print("\n-- day return bins (trigger bar) --")
for lo, hi in ((-99, -2), (-2, 0), (0, 2), (2, 99)):
    show(f"day_ret {lo}..{hi}", [t for t in trades if lo <= t["day_ret"] < hi])
print("\n-- gap_pct bins --")
for lo, hi in ((-99, -1), (-1, 0), (0, 1), (1, 99)):
    show(f"gap_pct {lo}..{hi}", [t for t in trades if lo <= t["gap_pct"] < hi])
print("\n-- delta slices --")
for label, fn in (
    ("d_sweep aligned with side >= 15", lambda t: (t["d_sweep"] * -t["side"]) >= 15),
    ("d_sweep aligned <= -15", lambda t: (t["d_sweep"] * -t["side"]) <= -15),
    ("d_trig aligned >= 15", lambda t: (t["d_trig"] * t["side"]) >= 15),
    ("d_trig aligned <= -15", lambda t: (t["d_trig"] * t["side"]) <= -15),
):
    show(label, [t for t in trades if fn(t)])
print("\n-- levels --")
lv = defaultdict(list)
for t in trades:
    lv[t["levels"]].append(t)
for k, v in sorted(lv.items(), key=lambda kv: -len(kv[1]))[:8]:
    show(f"levels={k}", v)
print("\n-- risk pct bins --")
for lo, hi in ((0.25, 0.6), (0.6, 1.0), (1.0, 1.6), (1.6, 3.0)):
    show(f"risk% {lo}-{hi}", [t for t in trades if lo <= t["risk_pct"] < hi])
print("\n-- exit explanation / target 1.5R vs 2R already in main; check fixed small target --")
# MFE check is not stored; test 1.5R on slices that work at 2R only
print("\n-- train-strong slices, then OOS --")
tests = [
    ("SHORT+gap0.3-0.5", lambda t: t["side"] == -1 and 0.30 <= t["gap_atr"] < 0.50),
    ("LONG+wick>=0.5", lambda t: t["side"] == 1 and t["sw_wick"] >= 0.50),
    ("SHORT+day_ret<0", lambda t: t["side"] == -1 and t["day_ret"] < 0),
    ("LONG+day_ret>0", lambda t: t["side"] == 1 and t["day_ret"] > 0),
    ("SHORT+gap_pct<0", lambda t: t["side"] == -1 and t["gap_pct"] < 0),
    ("LONG+gap_pct<0", lambda t: t["side"] == 1 and t["gap_pct"] < 0),
]
for nm, fn in tests:
    show(nm, [t for t in trades if fn(t)])
