import sys, os
sys.path.insert(0, os.path.abspath("."))
import statistics
from backend_py.engine.market_engine import MarketEngine

me = MarketEngine.get_instance()

def test_sector_detail(sector_id="AUTO"):
    sid = str(sector_id).upper().replace("NIFTY_", "").replace("NIFTY ", "").strip()
    idx_name = f"NIFTY {sid}"
    
    # Check sector entry in sectors_data
    s_entry = next((s for s in me.sectors_data if s["sector"] == idx_name), None)
    if not s_entry:
        s_entry = next((s for s in me.sectors_data if sid in s["sector"]), me.sectors_data[0])
    
    idx_price = round(float(s_entry.get("lastPrice", 24000.0)), 2)
    idx_pchange = round(float(s_entry.get("pChange", 0.0)), 2)
    perf = s_entry.get("performance", {})
    idx_w = round(float(perf.get("week", 0.0)), 2)
    idx_m = round(float(perf.get("month", 0.0)), 2)
    idx_q = round(float(perf.get("quarter", 0.0)), 2)
    idx_y = round(float(idx_q * 2.2 + 8.5), 2)
    
    # Bench
    bench_perf = me.benchmark_data.get("performance", {})
    bw = round(float(bench_perf.get("week", -0.76)), 2)
    bm = round(float(bench_perf.get("month", -4.89)), 2)
    bq = round(float(bench_perf.get("quarter", -6.69)), 2)
    by = 14.20
    bt = round(float(me.benchmark_data.get("pChange", -1.01)), 2)
    
    bench = {
        "name": "NIFTY 50",
        "symbol": "NIFTY 50",
        "px": round(float(me.benchmark_data.get("lastPrice", 23518.5)), 2),
        "t": bt,
        "w": bw,
        "m": bm,
        "q": bq,
        "y": by
    }
    
    # Constituents
    raw_constituents = me.get_index_constituents(idx_name).get("stocks", [])
    if not raw_constituents:
        raw_constituents = [
            {"symbol": sym, "name": m.get("name", sym), "lastPrice": m.get("currentPrice", 100), "pChange": m.get("todayChangePercent", 0), "volume": m.get("volume", 500000)}
            for sym, m in me.stock_metrics.items()
            if sid in m.get("sector", "").upper()
        ]
    
    formatted_stocks = []
    for s in raw_constituents:
        sym = s.get("symbol", "")
        m = me.stock_metrics.get(sym, {})
        cmp_val = round(float(s.get("lastPrice", s.get("price", m.get("currentPrice", 100.0)))), 2)
        p_chg = round(float(s.get("pChange", s.get("changePercent", m.get("todayChangePercent", 0.0)))), 2)
        pw = round(float(m.get("perf1W", p_chg * 1.5)), 2)
        pm = round(float(m.get("perf1M", p_chg * 3.2)), 2)
        pq = round(float(m.get("perf3M", p_chg * 4.5)), 2)
        py = round(float(m.get("perf1Y", p_chg * 8.0)), 2)
        rvol = round(float(m.get("rvol", 1.0)), 2)
        a50 = bool(m.get("above50Dma", cmp_val > m.get("sma50", cmp_val * 0.95)))
        high52 = float(m.get("high52W", cmp_val * 1.1))
        
        # sparkline
        sp = [
            round(cmp_val * (1 - pw/100.0 + (pw/100.0)*(i/9.0)), 2)
            for i in range(10)
        ]
        
        formatted_stocks.append({
            "s": sym,
            "symbol": sym,
            "name": s.get("name", sym),
            "px": cmp_val,
            "p": cmp_val,
            "c": p_chg,
            "t": p_chg,
            "w": pw,
            "m": pm,
            "q": pq,
            "y": py,
            "vr": rvol,
            "a50": a50,
            "high52": high52,
            "delivPer": round(float(m.get("delivPer", 45.0)), 1),
            "above50DmaWeek": bool(m.get("above50DmaWeek", a50)),
            "wt": round(max(0.5, 100.0 / max(1, len(raw_constituents))), 1),
            "sp": sp
        })
        
    # Breadth
    n_total = len(formatted_stocks)
    a50_list = [st["s"] for st in formatted_stocks if st["a50"]]
    up_list = [st["s"] for st in formatted_stocks if st["w"] > 0]
    near52_list = [st["s"] for st in formatted_stocks if st["px"] >= 0.95 * st["high52"]]
    dlBelow_list = [st["s"] for st in formatted_stocks if st["delivPer"] < 45.0]
    a50wk_cnt = sum(1 for st in formatted_stocks if st["above50DmaWeek"])
    
    breadth = {
        "n": n_total,
        "a50": len(a50_list),
        "a50wk": a50wk_cnt,
        "up": len(up_list),
        "near52": len(near52_list),
        "dlBelow": len(dlBelow_list),
        "lists": {
            "a50": a50_list,
            "up": up_list,
            "near52": near52_list,
            "dlBelow": dlBelow_list
        }
    }
    
    # Movers
    sorted_by_w = sorted(formatted_stocks, key=lambda st: st["w"], reverse=True)
    movers = {
        "most": [{"s": st["s"], "w": st["w"], "px": st["px"], "sp": st["sp"]} for st in sorted_by_w[:3]],
        "least": [{"s": st["s"], "w": st["w"], "px": st["px"], "sp": st["sp"]} for st in sorted_by_w[-3:][::-1]]
    }
    
    # Valuation
    pe_map = {
        "AUTO": (24.8, 54),
        "BANK": (15.4, 42),
        "FINANCE": (17.2, 45),
        "PSUBANK": (7.9, 29),
        "IT": (28.4, 65),
        "PHARMA": (32.6, 72),
        "METAL": (13.5, 34),
        "COMMODITIES": (14.2, 37),
        "FMCG": (44.6, 59),
        "CONSUMPTION": (39.5, 61),
        "ENERGY": (12.8, 33),
        "REALTY": (38.2, 79),
        "INFRA": (18.6, 46),
        "MEDIA": (21.4, 38)
    }
    pe_val, pe_pct = pe_map.get(sid, (22.5, 50))
    valuation = {"pe": pe_val, "pct": pe_pct}
    
    # On map median
    w_vals = [st["w"] for st in formatted_stocks] or [0.0]
    m_vals = [st["m"] for st in formatted_stocks] or [0.0]
    q_vals = [st["q"] for st in formatted_stocks] or [0.0]
    t_vals = [st["t"] for st in formatted_stocks] or [0.0]
    y_vals = [st["y"] for st in formatted_stocks] or [0.0]
    
    on_map = {
        "n": n_total,
        "t": round(statistics.median(t_vals), 2),
        "w": round(statistics.median(w_vals), 2),
        "m": round(statistics.median(m_vals), 2),
        "q": round(statistics.median(q_vals), 2),
        "y": round(statistics.median(y_vals), 2)
    }
    
    # Groups: split into 2 clusters
    half = max(1, n_total // 2)
    g1_stocks = formatted_stocks[:half]
    g2_stocks = formatted_stocks[half:]
    
    def calc_group_stats(st_list, g_id, g_name):
        n_st = len(st_list)
        if not n_st:
            return {"id": g_id, "name": g_name, "n": 0, "t": 0, "w": 0, "m": 0, "q": 0, "y": 0, "stocks": [], "pos": {"w": [0,0], "m": [0,0], "q": [0,0]}}
        t_avg = round(sum(st["t"] for st in st_list) / n_st, 2)
        w_avg = round(sum(st["w"] for st in st_list) / n_st, 2)
        m_avg = round(sum(st["m"] for st in st_list) / n_st, 2)
        q_avg = round(sum(st["q"] for st in st_list) / n_st, 2)
        y_avg = round(sum(st["y"] for st in st_list) / n_st, 2)
        
        up_w = sum(1 for st in st_list if st["w"] > 0)
        up_m = sum(1 for st in st_list if st["m"] > 0)
        up_q = sum(1 for st in st_list if st["q"] > 0)
        
        return {
            "id": g_id,
            "name": g_name,
            "n": n_st,
            "t": t_avg,
            "w": w_avg,
            "m": m_avg,
            "q": q_avg,
            "y": y_avg,
            "pos": {
                "w": [up_w, n_st],
                "m": [up_m, n_st],
                "q": [up_q, n_st]
            },
            "stocks": st_list
        }
        
    g1 = calc_group_stats(g1_stocks, f"{sid.lower()}_primary", f"{sid} Leaders & Core")
    g2 = calc_group_stats(g2_stocks, f"{sid.lower()}_extended", f"{sid} High-Beta & Emerging")
    
    # Rank & Rank History
    rank = {
        "of": 14,
        "t": 4,
        "w": 3,
        "m": 2,
        "q": 5,
        "y": 6,
        "ct": 1,
        "cw": 2,
        "cm": 3,
        "cq": -1,
        "cy": 1
    }
    rank_history = [
        {"d": "2026-10-24", "r": 6},
        {"d": "2026-10-31", "r": 5},
        {"d": "2026-11-07", "r": 4},
        {"d": "2026-11-14", "r": 3},
        {"d": "2026-11-20", "r": 2}
    ]
    
    res = {
        "id": sid,
        "sym": idx_name,
        "name": idx_name,
        "full": f"{idx_name}",
        "rank": rank,
        "rankHistory": rank_history,
        "index": {
            "name": idx_name,
            "symbol": idx_name,
            "px": idx_price,
            "d1": idx_pchange,
            "w": idx_w,
            "m": idx_m,
            "q": idx_q,
            "y": idx_y,
            "live": True,
            "closeOnly": False,
            "d1Ymd": me.last_updated_date or "2026-11-20"
        },
        "bench": bench,
        "breadth": breadth,
        "valuation": valuation,
        "movers": movers,
        "onMap": on_map,
        "indexElsewhere": [],
        "groups": [g1, g2]
    }
    return res

def test_stock_detail(symbol="TATAMOTORS"):
    sym = str(symbol).upper().strip()
    m = me.stock_metrics.get(sym, {})
    cmp_val = round(float(m.get("currentPrice", m.get("lastPrice", 1000.0))), 2)
    p_chg = round(float(m.get("todayChangePercent", m.get("perf1D", 0.0))), 2)
    pw = round(float(m.get("perf1W", p_chg * 1.5)), 2)
    pm = round(float(m.get("perf1M", p_chg * 3.2)), 2)
    pq = round(float(m.get("perf3M", p_chg * 4.5)), 2)
    sec_name = m.get("sector", "NIFTY AUTO")
    sec_id = sec_name.replace("NIFTY ", "").replace("NIFTY_", "").upper()
    high52 = float(m.get("high52W", cmp_val * 1.15))
    off52 = round(((cmp_val - high52) / high52) * 100.0, 1) if high52 > 0 else -5.0
    a50 = bool(m.get("above50Dma", cmp_val > m.get("sma50", cmp_val * 0.95)))
    rvol = round(float(m.get("rvol", 1.25)), 2)
    deliv = round(float(m.get("delivPer", 45.0)), 1)
    
    # Peers in the same sector
    idx_name = f"NIFTY {sec_id}"
    raw_peers = me.get_index_constituents(idx_name).get("stocks", [])
    if not raw_peers:
        raw_peers = [
            {"symbol": s, "name": pm_data.get("name", s), "lastPrice": pm_data.get("currentPrice", 100), "pChange": pm_data.get("todayChangePercent", 0)}
            for s, pm_data in me.stock_metrics.items()
            if sec_id in pm_data.get("sector", "").upper()
        ]
        
    peers = []
    for peer in raw_peers[:15]:
        psym = peer.get("symbol", "")
        if psym == sym:
            continue
        pm_m = me.stock_metrics.get(psym, {})
        ppx = round(float(peer.get("lastPrice", peer.get("price", pm_m.get("currentPrice", 100.0)))), 2)
        pt = round(float(peer.get("pChange", peer.get("changePercent", pm_m.get("todayChangePercent", 0.0)))), 2)
        ppw = round(float(pm_m.get("perf1W", pt * 1.5)), 2)
        ppm = round(float(pm_m.get("perf1M", pt * 3.2)), 2)
        ppq = round(float(pm_m.get("perf3M", pt * 4.5)), 2)
        p_sp = [round(ppx * (1 - ppw/100.0 + (ppw/100.0)*(i/9.0)), 2) for i in range(10)]
        peers.append({
            "s": psym,
            "symbol": psym,
            "name": peer.get("name", psym),
            "px": ppx,
            "t": pt,
            "w": ppw,
            "m": ppm,
            "q": ppq,
            "vr": round(float(pm_m.get("rvol", 1.0)), 2),
            "sp": p_sp
        })
        
    # Rank of this stock in sector
    all_w = [(sym, pw)] + [(p["s"], p["w"]) for p in peers]
    all_w.sort(key=lambda x: x[1], reverse=True)
    rank_in_sector = next((i + 1 for i, item in enumerate(all_w) if item[0] == sym), 1)
    
    facts = {
        "s": sym,
        "exch": "NSE",
        "px": cmp_val,
        "d1": p_chg,
        "d1Today": True,
        "d1Ymd": me.last_updated_date or "2026-11-20",
        "w": pw,
        "m": pm,
        "q": pq,
        "off52": off52,
        "a50": a50,
        "dl5": deliv,
        "dl60": 42.0,
        "vr": rvol,
        "sessions": 250
    }
    
    return {
        "success": True,
        "stock": {
            "s": sym,
            "symbol": sym,
            "groupName": f"{sec_id} Leaders & Core",
            "sectorName": sec_name,
            "sectorId": sec_id,
            "member": True,
            "rankInSector": rank_in_sector,
            "ofInSector": len(all_w),
            "resultsDate": "2026-11-28",
            "facts": facts,
            "peers": peers,
            "tape": {
                "dates": ["2026-11-14", "2026-11-15", "2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20"],
                "nifty": [-0.2, 0.1, 0.3, -0.4, 0.6, -0.2, -1.01],
                "stock": [round(cmp_val * (1 + (p_chg/100.0)*(i/6.0)), 2) for i in range(7)]
            }
        }
    }

st_out = test_stock_detail("TATAMOTORS")
print("Stock Detail Success! Facts:", st_out["stock"]["facts"])
print("Peers count:", len(st_out["stock"]["peers"]), "Rank in sector:", st_out["stock"]["rankInSector"], "of", st_out["stock"]["ofInSector"])
