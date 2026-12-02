"""
scripts/strangle_condor_variants.py
-----------------------------------
Tests the iron-condor plan against the 09:20 engine's current rules.

The plan: at 09:20 sell the two inner strikes (one CE, one PE) that will decay,
buy two outer wings for protection, and let the index sit between them until the
close. Four legs, two sold, two bought. The plan implies NO per-leg stop - you
hold the shorts and let them dry up.

The engine as coded does the same four legs but adds a 25% per-leg stop, which the
main backtest showed fires on 78% of sessions. This grid isolates that decision:

    stop_mode  leg     - 25% per-leg stop (what the live engine does today)
               basket  - only the combined +35% rule on total sold premium
               none    - hold both shorts to the 15:15 square-off (the plan)

    otm        how far out the two SOLD strikes sit
    wing       how far out the two BOUGHT wings sit

Everything else (09:20 entry, 15:15 exit, BS pricing off realised vol, Indian cost
stack, 65/30 lots) is inherited unchanged from strangle_engine_backtest.py.

Usage: python scripts/strangle_condor_variants.py
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import strangle_engine_backtest as bt

STOP_MODES = ["leg", "basket", "none"]
OTMS = [0.0075, 0.010, 0.015]
WINGS = [0.025, 0.030]


def load_data():
    n1 = bt.load_local_1m(bt.OHLCV_1M)
    extra = bt.load_local_1m(bt.OHLCV_1M_TAPES)
    if extra:
        n1.update(extra)
    dn = bt.load_yf_daily("^NSEI")
    db = bt.load_yf_daily("^NSEBANK")
    return n1, dn, db, bt._date_closes(dn), bt._date_closes(db)


def variant(stop_mode: str, otm: float, wing: float, data) -> dict:
    n1, dn, db, close_n, close_b = data
    cfg_n = dict(bt.CFG["NIFTY"], stop_mode=stop_mode, otm=otm, hedge=wing)
    cfg_b = dict(bt.CFG["BANKNIFTY"], stop_mode=stop_mode,
                 otm=round(otm + 0.001, 5), hedge=round(wing + 0.002, 5))

    trades = []
    trades += bt.run_intraday(n1, "NIFTY", cfg_n, close_n, "nifty_1m")
    trades += bt.run_daily(dn, "NIFTY", cfg_n, "nifty_daily")
    trades += bt.run_daily(db, "BANKNIFTY", cfg_b, "bank_daily")

    m = bt.metrics(trades, f"{stop_mode}-{otm}-{wing}")
    intraday = [t for t in trades if t["path"] == "intraday"]
    mi = bt.metrics(intraday, "intraday") if intraday else None
    both = 100.0 * sum(1 for t in trades if t["call_sl_hit"] and t["put_sl_hit"]) / max(1, len(trades))
    return {
        "stop": stop_mode,
        "otm": otm,
        "wing": wing,
        "sessions": m["sessions"],
        "win": m["win_rate_pct"],
        "gross": m["avg_gross_per_session"],
        "costs": m["avg_costs_inr"],
        "net": m["avg_net_per_session"],
        "pf": m["profit_factor"],
        "intraday_net": mi["avg_net_per_session"] if mi else 0.0,
        "both_hit": round(both, 1),
    }


def main() -> int:
    print("=" * 100)
    print("09:20 IRON CONDOR - STOP-REGIME / STRIKE-DISTANCE GRID")
    print("=" * 100)
    data = load_data()
    n1, dn, db, _, _ = data
    print(f"tapes: NIFTY 1m {len(n1)} sessions | NIFTY daily {len(dn)} | BANKNIFTY daily {len(db)}\n")

    rows = []
    for mode in STOP_MODES:
        for otm in OTMS:
            for wing in WINGS:
                r = variant(mode, otm, wing, data)
                rows.append(r)
                print(f"  done {mode:<6} otm={otm*100:.2f}% wing={wing*100:.1f}% "
                      f"-> net {r['net']:>8.2f}  win {r['win']:>5.2f}%  PF {r['pf']}")

    print("\nRESULTS (pooled: NIFTY 1m tape + NIFTY daily 2015-2026 + BANKNIFTY daily)")
    hdr = (f"{'Stop':<7}{'OTM%':>7}{'Wing%':>7}{'Sess':>7}{'Win%':>7}"
           f"{'Gross/s':>10}{'Costs/s':>10}{'Net/s':>10}{'PF':>7}{'1m Net/s':>10}{'BothStop%':>11}")
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        print(f"{r['stop']:<7}{r['otm']*100:>7.2f}{r['wing']*100:>7.1f}{r['sessions']:>7}"
              f"{r['win']:>7.2f}{r['gross']:>10.0f}{-r['costs']:>10.0f}{r['net']:>10.0f}"
              f"{r['pf']:>7}{r['intraday_net']:>10.0f}{r['both_hit']:>11.1f}")

    best = max(rows, key=lambda r: r["net"])
    print(f"\nBEST: stop={best['stop']} otm={best['otm']*100:.2f}% wing={best['wing']*100:.1f}% "
          f"-> {best['net']:.0f}/session, PF {best['pf']}, win {best['win']:.2f}%")
    positive = [r for r in rows if r["net"] > 0]
    print(f"Profitable combinations: {len(positive)} of {len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
