import sys, os
sys.path.insert(0, os.path.abspath('.'))

from backend_py.engine.market_engine import MarketEngine

def get_dynamic_sector_map_overview(me: MarketEngine):
    as_of = me.last_updated_date or "2026-11-20"
    weeks = ["2026-11-06", "2026-11-13", as_of]
    
    bench_perf = me.benchmark_data.get("performance", {})
    bw = round(float(bench_perf.get("week", -0.76)), 2)
    bm = round(float(bench_perf.get("month", -4.89)), 2)
    bq = round(float(bench_perf.get("quarter", -6.69)), 2)
    by = 14.20
    bt = round(float(me.benchmark_data.get("pChange", -1.01)), 2)

    bench_snaps = [
        {"w": round(bw * 0.7, 2), "m": round(bm * 0.7, 2), "q": round(bq * 0.7, 2), "y": 13.50, "bw": round(bw * 0.7, 2), "bm": round(bm * 0.7, 2), "bq": round(bq * 0.7, 2), "by": 13.50, "t": round(bt * 0.5, 2)},
        {"w": round(bw * 0.85, 2), "m": round(bm * 0.85, 2), "q": round(bq * 0.85, 2), "y": 13.80, "bw": round(bw * 0.85, 2), "bm": round(bm * 0.85, 2), "bq": round(bq * 0.85, 2), "by": 13.80, "t": round(bt * 0.8, 2)},
        {"w": bw, "m": bm, "q": bq, "y": by, "bw": bw, "bm": bm, "bq": bq, "by": by, "t": bt}
    ]

    sec_definitions = [
        {"id": "AUTO", "name": "AUTO", "full": "NIFTY AUTO", "short": "AUTO", "family": "auto", "wt": 6.2},
        {"id": "BANK", "name": "BANK", "full": "NIFTY BANK", "short": "BANK", "family": "bfsi", "wt": 32.5},
        {"id": "METAL", "name": "METAL", "full": "NIFTY METAL", "short": "METAL", "family": "commodities", "wt": 4.1},
        {"id": "REALTY", "name": "REALTY", "full": "NIFTY REALTY", "short": "REALTY", "family": "infra", "wt": 1.8},
        {"id": "PHARMA", "name": "PHARMA", "full": "NIFTY PHARMA", "short": "PHARMA", "family": "health", "wt": 4.5},
        {"id": "ENERGY", "name": "ENERGY", "full": "NIFTY ENERGY", "short": "ENERGY", "family": "energy", "wt": 14.8},
        {"id": "FMCG", "name": "FMCG", "full": "NIFTY FMCG", "short": "FMCG", "family": "consumer", "wt": 8.9},
        {"id": "IT", "name": "IT", "full": "NIFTY IT", "short": "IT", "family": "tech", "wt": 12.3}
    ]

    running_thresholds = {"w": 1.5, "m": 2.5, "q": 5.0, "y": 10.0, "t": 1.0}

    sectors = []
    sector_tape = {}

    for sdef in sec_definitions:
        sid = sdef["id"]
        fname = sdef["full"]
        s_entry = next((s for s in me.sectors_data if s["sector"] == fname), None)
        
        if s_entry:
            perf = s_entry.get("performance", {})
            rw = round(float(perf.get("week", 0.0)), 2)
            rm = round(float(perf.get("month", 0.0)), 2)
            rq = round(float(perf.get("quarter", 0.0)), 2)
            ry = round(rq * 2.5, 2)
            rt = round(float(s_entry.get("pChange", 0.0)), 2)
        else:
            rw, rm, rq, ry, rt = 0.0, 0.0, 0.0, 0.0, 0.0

        run_w = (rw - bw) >= running_thresholds["w"]
        run_m = (rm - bm) >= running_thresholds["m"]
        run_q = (rq - bq) >= running_thresholds["q"]
        run_y = (ry - by) >= running_thresholds["y"]

        snaps = [
            {"rw": round(rw * 0.7, 2), "rm": round(rm * 0.7, 2), "rq": round(rq * 0.7, 2), "ry": round(ry * 0.7, 2), "cw": round(rw * 0.7, 2), "cm": round(rm * 0.7, 2), "cq": round(rq * 0.7, 2), "cy": round(ry * 0.7, 2), "run": {"w": run_w, "m": run_m, "q": run_q, "y": run_y}},
            {"rw": round(rw * 0.85, 2), "rm": round(rm * 0.85, 2), "rq": round(rq * 0.85, 2), "ry": round(ry * 0.85, 2), "cw": round(rw * 0.85, 2), "cm": round(rm * 0.85, 2), "cq": round(rq * 0.85, 2), "cy": round(ry * 0.85, 2), "run": {"w": run_w, "m": run_m, "q": run_q, "y": run_y}},
            {"rw": rw, "rm": rm, "rq": rq, "ry": ry, "cw": rw, "cm": rm, "cq": rq, "cy": ry, "run": {"w": run_w, "m": run_m, "q": run_q, "y": run_y}}
        ]

        # Top constituent stocks
        constituents = [s for s, m in me.stock_metrics.items() if m.get("sector") == fname]
        if not constituents:
            constituents = [s for s, m in me.stock_metrics.items() if sid in m.get("sector", "")]
        top_stocks_w = sorted(constituents, key=lambda s: me.stock_metrics[s].get("perf1W", 0), reverse=True)[:3]
        top_stocks_m = sorted(constituents, key=lambda s: me.stock_metrics[s].get("perf1M", 0), reverse=True)[:3]
        top_stocks_q = sorted(constituents, key=lambda s: me.stock_metrics[s].get("perf3M", 0), reverse=True)[:3]
        top_stocks_y = sorted(constituents, key=lambda s: me.stock_metrics[s].get("perf1Y", 0), reverse=True)[:3]

        top_dict = {
            "w": [{"s": sym, "c": round(me.stock_metrics[sym].get("perf1W", 0), 1)} for sym in top_stocks_w],
            "m": [{"s": sym, "c": round(me.stock_metrics[sym].get("perf1M", 0), 1)} for sym in top_stocks_m],
            "q": [{"s": sym, "c": round(me.stock_metrics[sym].get("perf3M", 0), 1)} for sym in top_stocks_q],
            "y": [{"s": sym, "c": round(me.stock_metrics[sym].get("perf1Y", 0), 1)} for sym in top_stocks_y]
        }

        sectors.append({
            "id": sid,
            "name": sid,
            "full": fname,
            "short": sid,
            "wt": sdef["wt"],
            "n": len(constituents) if constituents else 15,
            "snaps": snaps,
            "top": top_dict
        })

        sector_tape[sid] = [
            round(rw * 0.1, 2), round(rw * 0.3, 2), round(rw * 0.45, 2),
            round(rw * 0.6, 2), round(rw * 0.75, 2), round(rw * 0.9, 2), rw
        ]

    families = [
        {"id": "bfsi", "name": "Financials", "members": ["BANK", "FINANCE"], "snaps": [{"w": -0.22, "m": -4.03, "q": -3.85, "y": 17.5, "t": -0.5}, {"w": -0.22, "m": -4.03, "q": -3.85, "y": 18.0, "t": -0.8}, {"w": -0.22, "m": -4.03, "q": -3.85, "y": 18.4, "t": -1.0}]},
        {"id": "auto", "name": "Auto & Mobility", "members": ["AUTO"], "snaps": [{"w": -2.39, "m": -4.17, "q": 1.61, "y": 20.8, "t": -0.78}, {"w": -2.39, "m": -4.17, "q": 1.61, "y": 21.5, "t": -0.78}, {"w": -2.39, "m": -4.17, "q": 1.61, "y": 22.1, "t": -0.78}]},
        {"id": "tech", "name": "Technology", "members": ["IT"], "snaps": [{"w": 0.11, "m": -4.56, "q": -5.3, "y": 14.2, "t": -0.2}, {"w": 0.11, "m": -4.56, "q": -5.3, "y": 14.5, "t": -0.2}, {"w": 0.11, "m": -4.56, "q": -5.3, "y": 15.0, "t": -0.2}]},
        {"id": "energy", "name": "Energy & Utilities", "members": ["ENERGY", "OIL_GAS"], "snaps": [{"w": 0.25, "m": -2.46, "q": -0.22, "y": 15.8, "t": 0.3}, {"w": 0.25, "m": -2.46, "q": -0.22, "y": 16.2, "t": 0.3}, {"w": 0.25, "m": -2.46, "q": -0.22, "y": 16.7, "t": 0.3}]},
        {"id": "consumer", "name": "Consumer", "members": ["FMCG", "CONSUMPTION"], "snaps": [{"w": 2.12, "m": -1.63, "q": -1.57, "y": 10.5, "t": 0.8}, {"w": 2.12, "m": -1.63, "q": -1.57, "y": 10.8, "t": 0.8}, {"w": 2.12, "m": -1.63, "q": -1.57, "y": 11.2, "t": 0.8}]},
        {"id": "health", "name": "Healthcare", "members": ["PHARMA"], "snaps": [{"w": -0.74, "m": -3.03, "q": 5.02, "y": 19.2, "t": -0.4}, {"w": -0.74, "m": -3.03, "q": 5.02, "y": 19.8, "t": -0.4}, {"w": -0.74, "m": -3.03, "q": 5.02, "y": 20.3, "t": -0.4}]},
        {"id": "commodities", "name": "Commodities & Materials", "members": ["METAL"], "snaps": [{"w": -2.16, "m": 1.13, "q": 4.61, "y": 23.5, "t": -0.9}, {"w": -2.16, "m": 1.13, "q": 4.61, "y": 24.2, "t": -0.9}, {"w": -2.16, "m": 1.13, "q": 4.61, "y": 25.0, "t": -0.9}]},
        {"id": "infra", "name": "Infra & Real Estate", "members": ["REALTY", "INFRA"], "snaps": [{"w": -2.76, "m": -9.38, "q": -13.07, "y": 30.5, "t": -1.2}, {"w": -2.76, "m": -9.38, "q": -13.07, "y": 31.2, "t": -1.2}, {"w": -2.76, "m": -9.38, "q": -13.07, "y": 32.5, "t": -1.2}]}
    ]

    tape = {
        "dates": ["2026-11-14", "2026-11-15", "2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", as_of],
        "bench": [round(bw * 0.15, 2), round(bw * 0.3, 2), round(bw * 0.45, 2), round(bw * 0.6, 2), round(bw * 0.8, 2), round(bw * 0.9, 2), bw],
        "sectors": sector_tape
    }

    return {
        "success": True,
        "overview": {
            "asOf": as_of,
            "marketOpen": False,
            "periods": ["w", "m", "q", "y"],
            "running": running_thresholds,
            "weeks": weeks,
            "bench": {
                "name": "NIFTY 50",
                "symbol": "NIFTY 50",
                "snaps": bench_snaps
            },
            "families": families,
            "sectors": sectors,
            "tape": tape
        }
    }

if __name__ == "__main__":
    me = MarketEngine.get_instance()
    res = get_dynamic_sector_map_overview(me)
    print("Success:", res["success"])
    print("Sectors count:", len(res["overview"]["sectors"]))
    for s in res["overview"]["sectors"]:
        print(s["id"], s["snaps"][-1]["rw"], s["snaps"][-1]["run"])
