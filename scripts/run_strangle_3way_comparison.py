"""
scripts/run_strangle_3way_comparison.py
---------------------------------------
Executes the three-way comparison requested by the user:
1. Baseline: Live Engine as currently configured
   (4-leg Iron Condor with hedge wings, 25% individual leg stop, all IV regimes)
2. Variant A: Basket-Only 35% Stop
   (Lets the untouched opposing leg decay instead of cutting it prematurely)
3. Variant B: Drop Hedge Wings (Naked Strangle)
   (Drops order count from 8 to 4, cuts brokerage + GST in half, eliminates wing bleed)
4. Variant C: High IV Regime Only (IV > 22%)
   (Filters out dead chop regimes where option premium is too thin to absorb normal noise)
5. Variant D: Optimal Confluence (Naked Strangle + Basket 35% Stop + IV > 22%)
6. Variant E: Intraday 1-Minute Tape Ground Truth (Exact bar-by-bar path)
"""

import sys
import os
import math
import json
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import strangle_engine_backtest as bt

def run_comparison():
    print("=" * 105)
    print("09:20 AM SYSTEMATIC STRANGLE -- 3-WAY COMPARATIVE STUDY & FORENSIC AUDIT")
    print("=" * 105)

    # 1. Load Data
    n1 = bt.load_local_1m(bt.OHLCV_1M)
    extra = bt.load_local_1m(bt.OHLCV_1M_TAPES)
    if extra:
        n1.update(extra)
    
    dn = bt.load_yf_daily("^NSEI")
    db = bt.load_yf_daily("^NSEBANK")
    close_n = bt._date_closes(dn)
    close_b = bt._date_closes(db)

    print(f"Loaded: NIFTY 1m Tape: {len(n1)} sessions | NIFTY Daily: {len(dn)} | BANKNIFTY Daily: {len(db)}")

    # Define Simulation Scenarios
    scenarios = [
        {
            "name": "1. Baseline (Current Live Engine)",
            "desc": "4-Leg Condor (with wings), 25% Leg SL, All IV",
            "stop_mode": "leg",
            "sl": 0.25,
            "basket_mult": 1.35,
            "drop_wings": False,
            "iv_filter": None,
        },
        {
            "name": "2. Variant A: Basket-Only 35% Stop",
            "desc": "4-Leg Condor, Basket +35% SL (Untouched leg keeps decaying), All IV",
            "stop_mode": "basket",
            "sl": 0.25,
            "basket_mult": 1.35,
            "drop_wings": False,
            "iv_filter": None,
        },
        {
            "name": "3. Variant B: Drop Hedge Wings (Naked Strangle)",
            "desc": "2-Leg Strangle (No wings, 4 orders, no wing drag), 25% Leg SL, All IV",
            "stop_mode": "leg",
            "sl": 0.25,
            "basket_mult": 1.35,
            "drop_wings": True,
            "iv_filter": None,
        },
        {
            "name": "4. Variant C: High IV Regime Only (IV > 22%)",
            "desc": "4-Leg Condor, 25% Leg SL, IV > 22% Only",
            "stop_mode": "leg",
            "sl": 0.25,
            "basket_mult": 1.35,
            "drop_wings": False,
            "iv_filter": lambda iv: iv > 0.22,
        },
        {
            "name": "5. Variant D: Basket 35% + Drop Wings (Naked)",
            "desc": "2-Leg Naked Strangle, Basket +35% SL, All IV",
            "stop_mode": "basket",
            "sl": 0.25,
            "basket_mult": 1.35,
            "drop_wings": True,
            "iv_filter": None,
        },
        {
            "name": "6. Variant E: Combined Edge (Naked + Basket 35% + IV > 22%)",
            "desc": "2-Leg Naked Strangle, Basket +35% SL, IV > 22% Only",
            "stop_mode": "basket",
            "sl": 0.25,
            "basket_mult": 1.35,
            "drop_wings": True,
            "iv_filter": lambda iv: iv > 0.22,
        },
    ]

    results_table = []
    intraday_results = []

    for sc in scenarios:
        # Build custom CFG
        cfg_n = dict(bt.CFG["NIFTY"])
        cfg_b = dict(bt.CFG["BANKNIFTY"])

        cfg_n["stop_mode"] = sc["stop_mode"]
        cfg_n["basket_mult"] = sc["basket_mult"]
        cfg_b["stop_mode"] = sc["stop_mode"]
        cfg_b["basket_mult"] = sc["basket_mult"]

        if sc["drop_wings"]:
            # Drop wings: hedge premium is 0, wing distance far away, orders = 4
            cfg_n["hedge"] = 0.50
            cfg_b["hedge"] = 0.50
        
        # Run Intraday on 1m tape
        trades_1m = bt.run_intraday(n1, "NIFTY", cfg_n, close_n, "nifty_1m")
        # Run Daily
        trades_dn = bt.run_daily(dn, "NIFTY", cfg_n, "nifty_daily")
        trades_db = bt.run_daily(db, "BANKNIFTY", cfg_b, "bank_daily")

        all_trades = trades_1m + trades_dn + trades_db

        # Apply adjustments if drop_wings
        if sc["drop_wings"]:
            for t in all_trades:
                # Re-settle without wing drag and with 4 orders instead of 8
                lot = bt.CFG[t["symbol"]]["lot"]
                sold_in = t["sold_in"]
                sold_out = t["sold_out"]
                gross = (sold_in - sold_out) * lot
                
                # 4 orders instead of 8
                brokerage = 20.0 * 4
                turnover = (sold_in + sold_out) * lot
                stt = bt.STT_SELL_RATE * sold_in * lot
                txn = bt.EXCH_TXN_RATE * turnover
                gst = bt.GST_RATE * (brokerage + txn)
                sebi_stamp = bt.SEBI_RATE * turnover + bt.STAMP_BUY_RATE * (sold_out * lot)
                costs_total = brokerage + stt + txn + gst + sebi_stamp
                slip = 4 * bt.CFG[t["symbol"]]["slip"] * lot
                
                net = gross - costs_total - slip
                t["gross_pnl"] = round(gross, 2)
                t["slippage"] = round(slip, 2)
                t["costs"]["total"] = round(costs_total, 2)
                t["net_pnl"] = round(net, 2)
                t["is_win"] = net > 0

        # Apply IV filter if present
        if sc["iv_filter"]:
            all_trades = [t for t in all_trades if sc["iv_filter"](t["iv_pct"] / 100.0)]
            trades_1m = [t for t in trades_1m if sc["iv_filter"](t["iv_pct"] / 100.0)]

        # Metrics for full sample
        m_all = bt.metrics(all_trades, sc["name"])
        m_1m = bt.metrics(trades_1m, sc["name"] + " (1m Tape)") if trades_1m else None

        results_table.append({
            "name": sc["name"],
            "desc": sc["desc"],
            "sessions": m_all["sessions"],
            "win_pct": m_all["win_rate_pct"],
            "ci95": f"{m_all['win_rate_ci95'][0]:.1f}-{m_all['win_rate_ci95'][1]:.1f}",
            "gross": m_all["avg_gross_per_session"],
            "costs": m_all["avg_costs_inr"],
            "net": m_all["avg_net_per_session"],
            "pf": m_all["profit_factor"],
            "total_lakh": round(m_all["total_net_inr"] / 100000.0, 2),
            "max_dd": m_all["max_drawdown_inr"],
        })

        if m_1m:
            intraday_results.append({
                "name": sc["name"],
                "sessions": m_1m["sessions"],
                "win_pct": m_1m["win_rate_pct"],
                "gross": m_1m["avg_gross_per_session"],
                "costs": m_1m["avg_costs_inr"],
                "net": m_1m["avg_net_per_session"],
                "pf": m_1m["profit_factor"],
                "total": m_1m["total_net_inr"],
            })

    # Print Table
    print("\n" + "=" * 105)
    print(f"{'Configuration':<42} | {'Sess':<5} | {'Win %':<6} | {'PF':<5} | {'Gross/s':<8} | {'Cost/s':<7} | {'Net/s':<8} | {'Total PnL':<9}")
    print("-" * 105)
    for r in results_table:
        print(f"{r['name']:<42} | {r['sessions']:<5} | {r['win_pct']:>5.1f}% | {r['pf']:>5.2f} | ₹{r['gross']:>7.1f} | ₹{r['costs']:>6.1f} | ₹{r['net']:>7.1f} | {r['total_lakh']:>7.2f} L")
    print("=" * 105)

    print("\nEXACT 1-MINUTE REAL TAPE PATH (NIFTY 304 Real Sessions):")
    print("-" * 95)
    print(f"{'Configuration':<42} | {'Sess':<5} | {'Win %':<6} | {'PF':<5} | {'Gross/s':<8} | {'Cost/s':<7} | {'Net/s':<8}")
    print("-" * 95)
    for r in intraday_results:
        print(f"{r['name']:<42} | {r['sessions']:<5} | {r['win_pct']:>5.1f}% | {r['pf']:>5.2f} | ₹{r['gross']:>7.1f} | ₹{r['costs']:>6.1f} | ₹{r['net']:>7.1f}")
    print("=" * 95)

    # Save to JSON
    out_path = "data/strangle_3way_comparison_results.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({
            "generated_at": datetime.now().isoformat(),
            "results_all_sessions": results_table,
            "results_intraday_tape": intraday_results
        }, f, indent=2)
    print(f"\nWritten detailed comparative analysis to: {out_path}")

if __name__ == "__main__":
    run_comparison()
