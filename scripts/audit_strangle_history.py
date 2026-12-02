"""
scripts/audit_strangle_history.py
---------------------------------
Read-only audit of data/options/strangle_history.json against real index OHLC.

A recorded session is IMPOSSIBLE if the index traded through a sold strike by more
than a few points yet the row still reports that leg as having "decayed" to a
fraction of its premium - a short option cannot be worth less than intrinsic.

This never edits strangle_history.json. It writes data/strangle_history_audit.json
and prints a verdict per session:

    python scripts/audit_strangle_history.py
"""

import json
import os
import sys
from datetime import date, datetime

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

CACHE = "data/strangle_bt_cache"
HISTORY = "data/options/strangle_history.json"
OUT = "data/strangle_history_audit.json"
TOL = 5.0          # points of tolerance before a breach counts


def load_daily(tag):
    path = os.path.join(CACHE, f"{tag}.json")
    if not os.path.exists(path):
        return {}
    rows = json.load(open(path, encoding="utf-8"))["rows"]
    return {r["ts"][:10]: r for r in rows}


def strikes_of(text):
    """'25350 CE / 24800 PE' -> (25350, 24800)"""
    try:
        ce = int(str(text).split(" CE")[0])
        pe = int(str(text).split("/ ")[1].split(" PE")[0])
        return ce, pe
    except Exception:
        return None


def audit_session(row, n_day, b_day):
    out = {"date": row.get("date"), "recorded_pnl": row.get("combinedPnl"), "issues": []}
    if not n_day and not b_day:
        # A session cannot be authenticated if the index never traded that day (holiday,
        # or a row that was written without a market session behind it).
        out["verdict"] = "NO_MARKET_DATA"
        out["issues"].append("recorded session has no NIFTY or BANKNIFTY bar on that date")
        return out
    for key, day, label in (("niftyStrikes", n_day, "NIFTY"), ("bankNiftyStrikes", b_day, "BANKNIFTY")):
        st = strikes_of(row.get(key))
        if not st or not day:
            continue
        ce, pe = st
        legs = row.get("niftyLegs" if label == "NIFTY" else "bankNiftyLegs") or []
        call_leg = next((l for l in legs if l.get("type") == "SELL_CALL"), {})
        put_leg = next((l for l in legs if l.get("type") == "SELL_PUT"), {})

        if day["h"] - ce > TOL:
            intrinsic = day["h"] - ce
            exit_prem = float(call_leg.get("exitPrem") or 0)
            if exit_prem < intrinsic:
                out["issues"].append(
                    f"{label} call {ce} finished {intrinsic:.0f} pts in-the-money "
                    f"(day high {day['h']:.0f}) but the sell leg was booked as exited at {exit_prem:.0f}")
        if pe - day["l"] > TOL:
            intrinsic = pe - day["l"]
            exit_prem = float(put_leg.get("exitPrem") or 0)
            if exit_prem < intrinsic:
                out["issues"].append(
                    f"{label} put {pe} finished {intrinsic:.0f} pts in-the-money "
                    f"(day low {day['l']:.0f}) but the sell leg was booked as exited at {exit_prem:.0f}")

        # A stopped leg must have a 25% stop consistent with its own entry price
        for leg, nm in ((call_leg, "call"), (put_leg, "put")):
            if leg.get("slHit"):
                entry = float(leg.get("entryPrem") or 0)
                sl = float(leg.get("stopLoss") or 0)
                if entry > 0 and sl > 0 and abs(sl / entry - 1.25) > 0.02:
                    out["issues"].append(f"{label} {nm} marked slHit but stopLoss {sl} is not 1.25x entry {entry}")
            elif leg.get("stopLoss") and leg.get("exitPrem"):
                entry = float(leg.get("entryPrem") or 0)
                sl = float(leg.get("stopLoss") or 0)
                exitp = float(leg.get("exitPrem") or 0)
                if entry > 0 and sl > 0 and abs(exitp - sl) < 0.05 and exitp > entry:
                    out["issues"].append(
                        f"{label} {nm} exited exactly at its stop price ({exitp}) but is booked as not stopped")
    out["verdict"] = "IMPOSSIBLE" if out["issues"] else "consistent"
    return out


def main():
    if not os.path.exists(HISTORY):
        print("no history file")
        return 1
    history = json.load(open(HISTORY, encoding="utf-8"))
    n_day, b_day = load_daily("NSEI_1d"), load_daily("NSEBANK_1d")
    if not n_day:
        print("run scripts/fetch_strangle_bt_data.py first (no cached daily bars)")
        return 1

    results = [audit_session(r, n_day.get(r["date"]), b_day.get(r["date"])) for r in history]
    bad = [r for r in results if r["verdict"] == "IMPOSSIBLE"]

    print(f"{'date':12s} {'recorded':>10s}  verdict")
    print("-" * 80)
    for r in results:
        print(f"{r['date']:12s} {r['recorded_pnl']:>10.1f}  {r['verdict']}")
        for i in r["issues"]:
            print(f"{'':12s} {'':>10s}    ! {i}")

    real = [r for r in results if r["verdict"] == "consistent"]
    if real:
        avg = sum(r["recorded_pnl"] for r in real) / len(real)
        wins = sum(1 for r in real if r["recorded_pnl"] > 0)
        print(f"\nconsistent rows: {len(real)}, wins {wins}, avg {avg:+.1f}/session")
    nodata = [r for r in results if r["verdict"] == "NO_MARKET_DATA"]
    if nodata:
        print(f"rows with no market session behind them: {len(nodata)} "
              f"({', '.join(r['date'] for r in nodata)})")
    if bad:
        avg_bad = sum(r["recorded_pnl"] for r in bad) / len(bad)
        print(f"impossible rows: {len(bad)}, claimed avg {avg_bad:+.1f}/session "
              f"totalling {sum(r['recorded_pnl'] for r in bad):+.0f}")

    json.dump({"generatedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
               "sessions": results,
               "summary": {"total": len(results), "impossible": len(bad),
                           "claimed_total_all": round(sum(r["recorded_pnl"] for r in results), 2),
                           "claimed_total_impossible": round(sum(r["recorded_pnl"] for r in bad), 2)}},
              open(OUT, "w", encoding="utf-8"), indent=2)
    print(f"\nwritten: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
