"""
scripts/strangle_month_report.py
--------------------------------
Day-by-day performance of the 09:20 Systematic Strangle (Theta Harvester) for one month,
NIFTY 50 and BANKNIFTY side by side, using the real intraday path (5-minute bars) rather
than daily approximations.

    python scripts/strangle_month_report.py            # current month (IST)
    python scripts/strangle_month_report.py 2026-11    # explicit month

Each session is simulated with the live engine's own rules:
  SELL call +1.0% OTM / put -1.0% OTM (BANKNIFTY 1.2%), BUY 2.5%/2.8% wings,
  25% premium stop per sold leg, square-off 15:15, lot 25 / 15.
Costs: Rs 20/order x 8, STT 0.1% on sell premium, NSE txn, GST, SEBI, stamp, slippage.

Writes data/strangle_month_report.json.
"""

import json
import os
import sys
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import strangle_engine_backtest as bt

HISTORY = "data/options/strangle_history.json"
AUDIT = "data/strangle_history_audit.json"
OUT = "data/strangle_month_report.json"


def load_recorded():
    rows = {}
    if os.path.exists(HISTORY):
        for h in json.load(open(HISTORY, encoding="utf-8")):
            rows[h.get("date")] = h
    verdicts = {}
    if os.path.exists(AUDIT):
        for s in json.load(open(AUDIT, encoding="utf-8")).get("sessions", []):
            verdicts[s["date"]] = s["verdict"]
    return rows, verdicts


def main() -> int:
    month = sys.argv[1] if len(sys.argv) > 1 else datetime.now().strftime("%Y-%m")
    os.makedirs("data", exist_ok=True)

    n_sess = bt.load_yf_intraday("^NSEI")
    b_sess = bt.load_yf_intraday("^NSEBANK")
    daily_n, daily_b = bt.load_yf_daily("^NSEI"), bt.load_yf_daily("^NSEBANK")
    close_n, close_b = bt._date_closes(daily_n), bt._date_closes(daily_b)

    dates = sorted({d for d in list(n_sess) + list(b_sess) if d.startswith(month)})
    if not dates:
        print(f"no intraday sessions cached for {month}")
        return 1

    recorded, verdicts = load_recorded()
    print("=" * 118)
    print(f"09:20 SYSTEMATIC STRANGLE - DAY BY DAY, {month} (real 5-minute path, 1 lot each index)")
    print("=" * 118)

    per_day = []
    for d in dates:
        dt = datetime.strptime(d, "%Y-%m-%d").date()
        row = {"date": d, "weekday": dt.strftime("%a")}

        for sym, sess, closes in (("NIFTY", n_sess, close_n), ("BANKNIFTY", b_sess, close_b)):
            bars = sess.get(d)
            if not bars or len(bars) < 20:
                row[sym] = None
                continue
            cfg = bt.CFG[sym]
            iv = bt.realized_vol(closes.get(d, [])) if len(closes.get(d, [])) >= 6 else 0.15
            dte = bt.days_to_expiry(dt, cfg["weekly"], cfg.get("expiry_day", bt.EXPIRY_WEEKDAY))
            tr = bt.simulate_intraday(d, bars, sym, iv, dte, cfg)
            tr["dte"] = dte
            row[sym] = tr

        combo = (row["NIFTY"]["net_pnl"] if row["NIFTY"] else 0.0) + \
                (row["BANKNIFTY"]["net_pnl"] if row["BANKNIFTY"] else 0.0)
        row["combined_net"] = round(combo, 2)
        row["recorded"] = recorded.get(d, {}).get("combinedPnl")
        row["recorded_verdict"] = verdicts.get(d)
        per_day.append(row)

    # ---- per index detail --------------------------------------------------
    for sym in ("NIFTY", "BANKNIFTY"):
        print(f"\n{sym}")
        print(f"{'Date':11s} {'D':3s} {'Spot 09:20':>10s} {'Sell CE':>8s} {'prem':>6s} "
              f"{'Sell PE':>8s} {'prem':>6s} {'Stops':>5s} {'CE x':>7s} {'PE x':>7s} "
              f"{'Gross':>9s} {'Costs':>7s} {'NET':>9s}")
        print("-" * 118)
        for r in per_day:
            t = r[sym]
            if not t:
                print(f"{r['date']:11s} {r['weekday']:3s} {'no intraday data':>10s}")
                continue
            stops = ("C" if t["call_sl_hit"] else "-") + ("P" if t["put_sl_hit"] else "-")
            ce_x = bt.bs_price(t["spot_exit"], t["call_strike"], bt.tenor(t["dte"], 15 * 60 + 15),
                               t["iv_pct"] / 100, "C") if not t["call_sl_hit"] else t["call_entry"] * 1.25
            pe_x = bt.bs_price(t["spot_exit"], t["put_strike"], bt.tenor(t["dte"], 15 * 60 + 15),
                               t["iv_pct"] / 100, "P") if not t["put_sl_hit"] else t["put_entry"] * 1.25
            print(f"{r['date']:11s} {r['weekday']:3s} {t['spot_entry']:10.1f} "
                  f"{t['call_strike']:8.0f} {t['call_entry']:6.1f} "
                  f"{t['put_strike']:8.0f} {t['put_entry']:6.1f} {stops:>5s} "
                  f"{ce_x:7.1f} {pe_x:7.1f} {t['gross_pnl']:9.0f} "
                  f"{-t['costs']['total'] - t['slippage']:7.0f} {t['net_pnl']:9.0f}")

    # ---- combined ledger ---------------------------------------------------
    print("\nCOMBINED LEDGER")
    print(f"{'Date':11s} {'D':3s} {'NIFTY':>10s} {'BANKNIFTY':>11s} {'COMBINED':>10s} "
          f"{'Recorded':>10s}  note")
    print("-" * 118)
    total_n = total_b = total_c = 0.0
    win_days = 0
    for r in per_day:
        n = r["NIFTY"]["net_pnl"] if r["NIFTY"] else 0.0
        b = r["BANKNIFTY"]["net_pnl"] if r["BANKNIFTY"] else 0.0
        total_n += n
        total_b += b
        total_c += r["combined_net"]
        if r["combined_net"] > 0:
            win_days += 1
        rec = r["recorded"]
        note = ""
        dte = (r["NIFTY"] or r["BANKNIFTY"] or {}).get("dte")
        if dte == 0:
            note = "expiry day (0DTE, premium at floor)"
        elif r["recorded_verdict"] == "IMPOSSIBLE":
            note = "recorded row contradicts the tape"
        elif r["recorded_verdict"] == "NO_MARKET_DATA":
            note = "recorded row has no market session"
        elif rec is not None and note == "":
            note = f"diff {r['combined_net'] - rec:+.0f}"
        rec_s = f"{rec:+.0f}" if rec is not None else "-"
        print(f"{r['date']:11s} {r['weekday']:3s} {n:+10.0f} {b:+11.0f} {r['combined_net']:+10.0f} "
              f"{rec_s:>10s}  {note}")

    print("-" * 118)
    print(f"{'TOTAL':15s} {total_n:+10.0f} {total_b:+11.0f} {total_c:+10.0f}")
    print(f"\nSessions: {len(per_day)}   Win days: {win_days} ({win_days / len(per_day) * 100:.0f}%)   "
          f"Avg/day: {total_c / len(per_day):+.0f}   "
          f"Best: {max(r['combined_net'] for r in per_day):+.0f}   "
          f"Worst: {min(r['combined_net'] for r in per_day):+.0f}")

    # ---- how much of this depends on the vol input? ------------------------
    print("\nSENSITIVITY OF THE MONTH TO THE VOLATILITY INPUT")
    for mult in (0.85, 1.15, 1.45):
        tot = 0.0
        for r in per_day:
            d = r["date"]
            dt = datetime.strptime(d, "%Y-%m-%d").date()
            for sym, sess, closes in (("NIFTY", n_sess, close_n), ("BANKNIFTY", b_sess, close_b)):
                bars = sess.get(d)
                if not bars or len(bars) < 20:
                    continue
                cfg = bt.CFG[sym]
                iv = bt.realized_vol(closes.get(d, []), iv_mult=mult) if len(closes.get(d, [])) >= 6 else 0.15
                tr = bt.simulate_intraday(d, bars, sym, iv,
                                          bt.days_to_expiry(dt, cfg["weekly"], cfg.get("expiry_day", bt.EXPIRY_WEEKDAY)), cfg)
                if tr:
                    tot += tr["net_pnl"]
        print(f"  IV = 20d realised x {mult:<4}  ->  month total {tot:+9.0f}   avg/session {tot / len(per_day):+8.0f}")

    json.dump({
        "month": month,
        "generatedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S IST"),
        "sessions": per_day,
        "totals": {"nifty": round(total_n, 2), "banknifty": round(total_b, 2),
                   "combined": round(total_c, 2), "win_days": win_days, "days": len(per_day)},
    }, open(OUT, "w", encoding="utf-8"), indent=2)
    print(f"\nwritten: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
