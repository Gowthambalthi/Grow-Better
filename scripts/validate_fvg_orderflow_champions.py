"""Evaluate final filtered FVG and Order-Flow champion rules on saved candidates.

Usage: python -u scripts/validate_fvg_orderflow_champions.py [pickle_path]
Writes data/fvg_orderflow_champions.json
"""
import json
import pickle
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, "scripts")
from backtest_scalping_5m_100stocks import CAP_PER_TRADE, TRAIN_CUTOFF, calc_stats

PKL = sys.argv[1] if len(sys.argv) > 1 else "scratch/fvg_of_candidates_wide.pkl"
OUT = Path("data/fvg_orderflow_champions.json")

D = pickle.load(open(PKL, "rb"))
fvg = D["fvg"]
of = D["of"]
DAYS_ALL, DAYS_TR, DAYS_OOS = D["days_all"], D["days_tr"], D["days_oos"]

# side-adjusted features for FVG (OF fields were already side-adjusted at scan time)
for t in fvg:
    sd = t.get("side", 1)
    t["gap_dir"] = t.get("gap_pct", 0.0) * sd
    t["day_dir"] = t.get("day_ret", 0.0) * sd
    pr = t.get("pos_rng", 0.5)
    t["pos_dir"] = pr if sd == 1 else 1.0 - pr
for t in of:
    t["day_dir"] = t.get("day_ret", 0.0)
    t["gap_dir"] = t.get("gap_pct", 0.0)
    t["pos_dir"] = t.get("pos_rng", 0.5)


def non_overlap(trades):
    out = []
    last_exit = {}
    for t in sorted(trades, key=lambda x: (x["entry_ts"], x["sym"])):
        if t["sym"] in last_exit and t["entry_ts"] < last_exit[t["sym"]]:
            continue
        out.append(t)
        last_exit[t["sym"]] = t["exit_ts"]
    return out


def top_n_per_day(trades, n):
    by_day = defaultdict(list)
    for t in trades:
        by_day[t["date"]].append(t)
    out = []
    for d, arr in by_day.items():
        arr.sort(key=lambda x: -x["score"])
        picked, seen = [], set()
        for t in arr:
            if t["sym"] in seen:
                continue
            picked.append(t)
            seen.add(t["sym"])
            if len(picked) >= n:
                break
        out.extend(picked)
    return out


def _conv(sub, rr):
    return [{"net_pnl": t[f"net{rr}"] * CAP_PER_TRADE, "r": t[f"r{rr}"]} for t in sub]


def stats(trades, rr):
    if not trades:
        return {"n": 0}
    is_t = [t for t in trades if t["date"] < TRAIN_CUTOFF]
    oos = [t for t in trades if t["date"] >= TRAIN_CUTOFF]
    a = calc_stats(_conv(trades, rr), DAYS_ALL)
    tr = calc_stats(_conv(is_t, rr), DAYS_TR)
    os_ = calc_stats(_conv(oos, rr), DAYS_OOS)
    per_day = defaultdict(int)
    for t in trades:
        per_day[t["date"]] += 1
    counts = list(per_day.values())
    active = len(counts)
    yrs = defaultdict(list)
    for t in trades:
        yrs[t["date"][:4]].append(t)
    year_stats = {y: calc_stats(_conv(v, rr), 250) for y, v in sorted(yrs.items())}
    out = {
        "n": a["trades"],
        "calls_per_day": a["calls_per_day"],
        "days_with_trades": active,
        "days_with_trades_pct": round(active / DAYS_ALL * 100, 1),
        "days_ge2_pct_of_all": round(sum(1 for c in counts if c >= 2) / DAYS_ALL * 100, 1),
        "avg_trades_per_active_day": round(a["trades"] / max(active, 1), 2),
        "max_trades_in_day": max(counts) if counts else 0,
        "wr": a["wr"], "wr_ci": a["wr_ci"], "pf": a["pf"],
        "exp_r": a["exp_r"], "exp_r_ci": a["exp_r_ci"],
        "total_pnl": a["total_pnl"], "max_dd": a["max_dd"],
        "train": {"n": tr["trades"], "calls_per_day": tr["calls_per_day"], "wr": tr["wr"],
                  "pf": tr["pf"], "exp_r": tr["exp_r"], "exp_r_ci": tr["exp_r_ci"],
                  "total_pnl": tr["total_pnl"]},
        "oos": {"n": os_["trades"], "calls_per_day": os_["calls_per_day"], "wr": os_["wr"],
                "pf": os_["pf"], "exp_r": os_["exp_r"], "exp_r_ci": os_["exp_r_ci"],
                "total_pnl": os_["total_pnl"]},
        "years": {y: {"n": v["trades"], "pf": v["pf"], "wr": v["wr"], "exp_r": v["exp_r"]}
                  for y, v in year_stats.items()},
    }
    return out


# ---------------------------------------------------------------- rules
def F(cond):
    return lambda t: t["pat"] == "FVG" and cond(t)


RULES = {
    # FVG with filters (short side of morning bearish FVG retest)
    "FVG_SHORT_MORN_RVOL1.3_DELTA10": F(lambda t: (
        t["side"] == -1 and t["morning"] == 1 and t["rvol_disp"] >= 1.3
        and t["delta_trig"] >= 10)),
    "FVG_SHORT_MORN_RVOL1.3_DELTA10_BOS": F(lambda t: (
        t["side"] == -1 and t["morning"] == 1 and t["rvol_disp"] >= 1.3
        and t["delta_trig"] >= 10 and t["bos"] == 1)),
    "FVG_SHORT_MORN_RVOL1.0_DELTA5": F(lambda t: (
        t["side"] == -1 and t["morning"] == 1 and t["rvol_disp"] >= 1.0
        and t["delta_trig"] >= 5)),
    "FVG_SHORT_MORN_RVOL1.2_DELTA10": F(lambda t: (
        t["side"] == -1 and t["morning"] == 1 and t["rvol_disp"] >= 1.2
        and t["delta_trig"] >= 10)),
    # FVG long momentum (narrow day band - kept to expose it, not a champion)
    "FVG_LONG_MOMENTUM_DAY2-3": F(lambda t: (
        t["side"] == 1 and t["trend"] == 1 and 2.0 <= t["day_dir"] < 3.0
        and t["pos_dir"] >= 0.7 and t["atr_pct"] < 1.1)),
    # Order flow: absorption long in the morning
    "OF_ABSORPTION_LONG_MORN_RVOL1.5": lambda t: (
        t["pat"] == "ABSORPTION" and t["side"] == 1 and t["morning"] == 1
        and t["rvol"] >= 1.5),
    "OF_ABSORPTION_LONG_MORN_RVOL1.3": lambda t: (
        t["pat"] == "ABSORPTION" and t["side"] == 1 and t["morning"] == 1
        and t["rvol"] >= 1.3),
    "OF_ABSORPTION_LONG_MORN_RVOL1.5_HIGHPOS": lambda t: (
        t["pat"] == "ABSORPTION" and t["side"] == 1 and t["morning"] == 1
        and t["rvol"] >= 1.5 and t["pos_dir"] >= 0.7),
    "OF_ABSORPTION_BOTH_MORN_RVOL1.5": lambda t: (
        t["pat"] == "ABSORPTION" and t["morning"] == 1 and t["rvol"] >= 1.5),
    # Order flow: delta burst short in morning after a 2-3% down day move
    "OF_DELTA_BURST_SHORT_MORN_DAY2-3": lambda t: (
        t["pat"] == "DELTA_BURST" and t["side"] == -1 and t["morning"] == 1
        and 2.0 <= t["day_dir"] < 3.0),
    "OF_DELTA_BURST_SHORT_MORN_DAY1-3_RVOL1": lambda t: (
        t["pat"] == "DELTA_BURST" and t["side"] == -1 and t["morning"] == 1
        and 1.0 <= t["day_dir"] < 3.0 and t["rvol"] >= 1.0),
}

RESULTS = {}
print(f"pickle: {PKL} | days all/train/oos: {DAYS_ALL}/{DAYS_TR}/{DAYS_OOS}")
print(f"FVG candidates {len(fvg)} | OF candidates {len(of)}")
for name, fn in RULES.items():
    raw = [t for t in fvg + of if fn(t)]
    trs = non_overlap(raw)
    RESULTS[name] = {"rr2.0": stats(trs, 2.0), "rr1.5": stats(trs, 1.5)}
    # top-N-per-day versions (guarantee >1 trade/day when enough signals)
    for n in (2, 3):
        top = top_n_per_day(trs, n)
        RESULTS[name][f"top{n}_rr2.0"] = stats(top, 2.0)
        RESULTS[name][f"top{n}_rr1.5"] = stats(top, 1.5)
    s = RESULTS[name]["rr2.0"]
    print(f"\n== {name} ==")
    for key in ("rr2.0", "rr1.5", "top2_rr2.0", "top3_rr2.0"):
        if key not in RESULTS[name]:
            continue
        x = RESULTS[name][key]
        if x.get("n", 0) == 0:
            continue
        print(f"  {key:12s} n={x['n']:5d} ({x['calls_per_day']:4.2f}/d, days>=2 {x['days_ge2_pct_of_all']:4.1f}% of all days) "
              f"WR={x['wr']:5.1f}% PF={x['pf']:4.2f} E={x['exp_r']:+.3f} CI[{x['exp_r_ci'][0]:+.3f},{x['exp_r_ci'][1]:+.3f}]"
              f" | TR n={x['train']['n']:4d} pf={x['train']['pf']:4.2f} E={x['train']['exp_r']:+.3f}"
              f" | OOS n={x['oos']['n']:4d} pf={x['oos']['pf']:4.2f} E={x['oos']['exp_r']:+.3f}")
    yrs = s.get("years", {})
    if yrs:
        print("  years:", " | ".join(f"{y} n={v['n']} pf={v['pf']:.2f} E={v['exp_r']:+.3f}" for y, v in yrs.items()))

OUT.write_text(json.dumps({
    "pickle": PKL,
    "days_all": DAYS_ALL, "days_train": DAYS_TR, "days_oos": DAYS_OOS,
    "train_cutoff": TRAIN_CUTOFF,
    "cost_round_trip_pct": 0.06,
    "exit_resolution": "1-minute bars, stop first, target 1.5R/2.0R, EOD 15:10",
    "orderflow_proxy": "1m close-position delta, shrunk 0.5",
    "results": RESULTS,
}, indent=2), encoding="utf-8")
print(f"\nWritten {OUT}")
