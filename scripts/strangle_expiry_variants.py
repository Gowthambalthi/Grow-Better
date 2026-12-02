"""
scripts/strangle_expiry_variants.py
-----------------------------------
The expiry/DTE convention is the largest single input in a strangle backtest, so run every
plausible one and see whether the verdict survives.

Conventions tested:
  A  NIFTY Monday weekly,  BANKNIFTY Monday weekly   (current engine default)
  B  NIFTY Tuesday weekly, BANKNIFTY monthly (last Tuesday)   <- NSE from Sep 2025
  C  NIFTY Thursday weekly, BANKNIFTY monthly (last Thursday) <- pre-2025 convention
  D  NIFTY Monday weekly,  BANKNIFTY monthly (last Monday)

For each: November 2026 month-to-date (real 5-minute path) and the full 2015-2026 daily
sample, plus the median 09:20 premium so the "Rs 2 option" artefact is visible.

Also reports the effect of exiting the hedge wing at the moment its short leg stops,
instead of holding it to 15:15 (the "asymmetric wing" objection).

    python scripts/strangle_expiry_variants.py
"""

import json
import os
import sys
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import strangle_engine_backtest as bt

CONVENTIONS = {
    "A  Mon weekly / BN weekly (current)": {
        "NIFTY": dict(weekly=True, expiry_day=0), "BANKNIFTY": dict(weekly=True, expiry_day=0)},
    "B  Tue weekly / BN monthly-Tue": {
        "NIFTY": dict(weekly=True, expiry_day=1), "BANKNIFTY": dict(weekly=False, expiry_day=1)},
    "C  Thu weekly / BN monthly-Thu": {
        "NIFTY": dict(weekly=True, expiry_day=3), "BANKNIFTY": dict(weekly=False, expiry_day=3)},
    "D  Mon weekly / BN monthly-Mon": {
        "NIFTY": dict(weekly=True, expiry_day=0), "BANKNIFTY": dict(weekly=False, expiry_day=0)},
}


def month_trades(n_sess, b_sess, close_n, close_b, month, wing_at_stop=False):
    out = []
    dates = sorted({d for d in list(n_sess) + list(b_sess) if d.startswith(month)})
    for d in dates:
        dt = datetime.strptime(d, "%Y-%m-%d").date()
        for sym, sess, closes in (("NIFTY", n_sess, close_n), ("BANKNIFTY", b_sess, close_b)):
            bars = sess.get(d)
            if not bars or len(bars) < 20:
                continue
            cfg = bt.CFG[sym]
            iv = bt.realized_vol(closes.get(d, [])) if len(closes.get(d, [])) >= 6 else 0.15
            dte = bt.days_to_expiry(dt, cfg["weekly"], cfg.get("expiry_day", 0))
            tr = bt.simulate_intraday(d, bars, sym, iv, dte, cfg, wing_at_stop=wing_at_stop)
            if tr:
                out.append(tr)
    return out


def main():
    month = sys.argv[1] if len(sys.argv) > 1 else "2026-11"
    n_sess, b_sess = bt.load_yf_intraday("^NSEI"), bt.load_yf_intraday("^NSEBANK")
    daily_n, daily_b = bt.load_yf_daily("^NSEI"), bt.load_yf_daily("^NSEBANK")
    close_n, close_b = bt._date_closes(daily_n), bt._date_closes(daily_b)

    rows = []
    for label, over in CONVENTIONS.items():
        cfg_n = dict(bt.CFG["NIFTY"], **over["NIFTY"])
        cfg_b = dict(bt.CFG["BANKNIFTY"], **over["BANKNIFTY"])

        month_tr = []
        dates = sorted({d for d in list(n_sess) + list(b_sess) if d.startswith(month)})
        for d in dates:
            dt = datetime.strptime(d, "%Y-%m-%d").date()
            for sym, sess, closes, cfg in (("NIFTY", n_sess, close_n, cfg_n),
                                           ("BANKNIFTY", b_sess, close_b, cfg_b)):
                bars = sess.get(d)
                if not bars or len(bars) < 20:
                    continue
                iv = bt.realized_vol(closes.get(d, [])) if len(closes.get(d, [])) >= 6 else 0.15
                dte = bt.days_to_expiry(dt, cfg["weekly"], cfg["expiry_day"])
                t = bt.simulate_intraday(d, bars, sym, iv, dte, cfg)
                if t:
                    month_tr.append(t)

        m = bt.metrics(month_tr, label)
        d_n = bt.run_daily(daily_n, "NIFTY", cfg_n, label)
        d_b = bt.run_daily(daily_b, "BANKNIFTY", cfg_b, label)
        d = bt.metrics(d_n + d_b, label)

        prem_n = sorted(t["call_entry"] + t["put_entry"] for t in month_tr if t["symbol"] == "NIFTY")
        prem_b = sorted(t["call_entry"] + t["put_entry"] for t in month_tr if t["symbol"] == "BANKNIFTY")
        med_n = prem_n[len(prem_n) // 2] if prem_n else 0
        med_b = prem_b[len(prem_b) // 2] if prem_b else 0

        rows.append({
            "conv": label,
            "month_net": m["total_net_inr"], "month_avg": m["avg_net_per_session"],
            "month_wr": m["win_rate_pct"],
            "daily_sess": d["sessions"], "daily_net": d["total_net_inr"],
            "daily_avg": d["avg_net_per_session"], "daily_wr": d["win_rate_pct"],
            "med_prem_nifty": round(med_n, 0), "med_prem_bn": round(med_b, 0),
        })

    print(f"{'Convention':34s} {'Nov net':>10s} {'Nov avg':>8s} {'Nov WR':>7s} "
          f"{'2015-26 sess':>12s} {'2015-26 net':>12s} {'avg':>7s} {'WR':>6s} "
          f"{'medPrem N':>10s} {'BN':>7s}")
    print("-" * 128)
    for r in rows:
        print(f"{r['conv']:34s} {r['month_net']:>+10,.0f} {r['month_avg']:>+8,.0f} {r['month_wr']:>6.1f}% "
              f"{r['daily_sess']:>12,} {r['daily_net']:>+12,.0f} {r['daily_avg']:>+7,.0f} "
              f"{r['daily_wr']:>5.1f}% {r['med_prem_nifty']:>10,.0f} {r['med_prem_bn']:>7,.0f}")

    # ---- wing treatment ----------------------------------------------------
    print("\nHEDGE-WING TREATMENT (engine default convention, November 2026)")
    for flag, name in ((False, "wing held to 15:15 (engine rule)"),
                       (True, "wing exited when its short leg stops")):
        tr = []
        dates = sorted({d for d in list(n_sess) + list(b_sess) if d.startswith(month)})
        for d in dates:
            dt = datetime.strptime(d, "%Y-%m-%d").date()
            for sym, sess, closes in (("NIFTY", n_sess, close_n), ("BANKNIFTY", b_sess, close_b)):
                bars = sess.get(d)
                if not bars or len(bars) < 20:
                    continue
                cfg = bt.CFG[sym]
                iv = bt.realized_vol(closes.get(d, [])) if len(closes.get(d, [])) >= 6 else 0.15
                dte = bt.days_to_expiry(dt, cfg["weekly"], cfg["expiry_day"])
                t = bt.simulate_intraday(d, bars, sym, iv, dte, cfg, wing_at_stop=flag)
                if t:
                    tr.append(t)
        mm = bt.metrics(tr, name)
        print(f"  {name:44s} Nov total {mm['total_net_inr']:>+9,.0f}  avg {mm['avg_net_per_session']:>+7,.0f}  "
              f"WR {mm['win_rate_pct']:>5.1f}%")

    json.dump(rows, open("data/strangle_expiry_variants.json", "w", encoding="utf-8"), indent=2)
    print("\nwritten: data/strangle_expiry_variants.json")


if __name__ == "__main__":
    main()
