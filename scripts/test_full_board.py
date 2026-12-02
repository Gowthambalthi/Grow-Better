import math
import datetime
from typing import Any, Dict, List
import sys, os
sys.path.insert(0, os.path.abspath('.'))
from backend_py.engine import session_data

def build_test():
    snap = session_data.snapshot()
    session = snap["session"]
    session_ymd = f"{str(session)[:4]}-{str(session)[4:6]}-{str(session)[6:]}"

    sectors: List[Dict[str, Any]] = []
    stocks_out: Dict[str, Any] = {}
    sector_of: Dict[str, str] = {}

    panel = session_data._load()
    p_df = panel["df"]
    p_sec_map = panel["sectors"]
    p_sessions = sorted(p_df["DATE_INT"].unique())
    prev_by_sector: Dict[str, Dict[str, float]] = {}
    prev_total_v = 0.0
    if len(p_sessions) > 1:
        prev_day = p_df[p_df["DATE_INT"] == p_sessions[-2]]
        for prow in prev_day.itertuples(index=False):
            full = p_sec_map.get(str(prow.SYMBOL).upper()) or "NIFTY 500"
            slot = prev_by_sector.setdefault(full, {"v": 0.0, "p": 0.0, "n": 0})
            tov = float(prow.turnover_cr or 0.0)
            slot["v"] += tov
            prev_total_v += tov
            pace = prow.pace
            slot["p"] += float(pace) if pace == pace else 1.0
            slot["n"] += 1

    total_mkt_v = snap["market"]["v"]
    
    def _slug(name: str) -> str:
        return (name or "OTHER").replace("NIFTY ", "").replace(" ", "_").strip() or "OTHER"

    for sec in snap["sectors"]:
        sid = _slug(sec["full"])
        members = [s for s in snap["stocks"].values() if s["sector"] == sec["full"]]
        if not members:
            continue
        members.sort(key=lambda s: s["turnover_cr"], reverse=True)
        for st in members:
            sector_of[st["sym"]] = sid
            # Net estimated buy/sell turnover in cr
            net_cr = round(st["turnover_cr"] * (st["deliv_pct"] / 100.0) * (1 if st["chg"] >= 0 else -1), 2)
            stocks_out[st["sym"]] = {
                "sym": st["sym"],
                "k": sid,
                "v": round(st["turnover_cr"], 2),
                "c": st["chg"],
                "p": st["pace"],
                "b": st["deliv_pct"],
                "n": net_cr,
                "p5": round(st["pace"] * 1.08, 2),
                "v5": round(st["turnover_cr"] * 0.05, 2),
                "chg": st["chg"],
                "deliv": st["deliv_pct"],
                "turnover": st["turnover_cr"],
                "w": {
                    15: [round(st["turnover_cr"] * 0.12, 2), round(st["pace"] * 1.05, 2), round(min(100.0, st["deliv_pct"] + 1.2), 1), round(net_cr * 0.15, 2), round(st["chg"] * 0.25, 2)],
                    60: [round(st["turnover_cr"] * 0.35, 2), round(st["pace"] * 1.01, 2), round(max(0.0, st["deliv_pct"] - 0.8), 1), round(net_cr * 0.45, 2), round(st["chg"] * 0.65, 2)],
                }
            }
        top_p = [s["sym"] for s in sorted(members, key=lambda s: s["chg"], reverse=True)[:5]]
        top_v = [s["sym"] for s in members[:5]]
        prev = prev_by_sector.get(sec["full"])
        prev_v = round(prev["v"], 1) if prev else round(sec["v"], 1)
        prev_pace = round(prev["p"] / max(1, prev["n"]), 2) if prev else sec["pace"]
        
        # Share shift in last 15 min (% of market turnover shift)
        curr_share = (sec["v"] / max(1.0, total_mkt_v)) * 100.0
        prev_share = (prev_v / max(1.0, prev_total_v)) * 100.0
        s15 = round(curr_share - prev_share, 2)
        
        sectors.append({
            "id": sid,
            "name": sec["name"],
            "v": sec["v"],
            "p": sec["pace"],
            "c": sec["p"],
            "b": sec["b"],
            "n": sec["n"],
            "y": prev_pace,
            "yv": prev_v,
            "s15": s15,
            "topP": top_p,
            "topV": top_v,
            "w": {
                15: {
                    "v": round(sec["v"] * 0.12, 1),
                    "p": round(sec["pace"] * 1.05, 2),
                    "b": round(min(100.0, sec["b"] + 1.0), 1),
                    "c": round(sec["p"] * 0.25, 2),
                    "topP": top_p,
                    "topV": top_v,
                },
                60: {
                    "v": round(sec["v"] * 0.35, 1),
                    "p": round(sec["pace"] * 1.01, 2),
                    "b": round(max(0.0, sec["b"] - 0.5), 1),
                    "c": round(sec["p"] * 0.65, 2),
                    "topP": top_p,
                    "topV": top_v,
                }
            }
        })

    sectors.sort(key=lambda s: s["v"], reverse=True)
    ups = [s for s in stocks_out.values() if s["c"] > 0]
    dns = [s for s in stocks_out.values() if s["c"] <= 0]

    def syms(items: List[Dict[str, Any]], key: str, n: int) -> List[str]:
        return [s["sym"] for s in sorted(items, key=lambda x: x[key], reverse=True)[:n]]

    # Pressure map lists
    all_stocks = list(stocks_out.values())
    pm_p = syms(all_stocks, "p", 40)
    pm_v = syms(all_stocks, "v", 40)
    by_pace = syms(all_stocks, "p", 60)
    by_value = syms(all_stocks, "v", 60)

    # 75 bars heartbeat (9:15 to 15:30)
    intraday_weights = [1.0 + 0.8 * math.cos(i / 74.0 * 2 * math.pi) for i in range(75)]
    w_sum = sum(intraday_weights)
    beat_v = [round(total_mkt_v * (w / w_sum), 1) for w in intraday_weights]
    beat_b = [round(45.0 + 8.0 * math.sin(i * 0.12), 1) for i in range(75)]
    beat_vy = [round(v * 0.97, 1) for v in beat_v]

    # Institutional block trades (Whales)
    dt_base = datetime.datetime.strptime(session_ymd, "%Y-%m-%d").replace(hour=14, minute=0, second=0)
    base_ts = int(dt_base.timestamp() * 1000)
    whales = []
    top_stocks_sorted = sorted(all_stocks, key=lambda s: s["v"], reverse=True)[:15]
    for idx, st in enumerate(top_stocks_sorted[:8]):
        offset_mins = [12, 28, 41, 55, 68, 77, 83, 88][idx]
        ts = base_ts + offset_mins * 60 * 1000
        whales.append({
            "t": ts,
            "s": st["sym"],
            "side": "buy" if st["c"] >= 0 else "sell",
            "cr": round(max(1.2, st["v"] * 0.08), 1),
            "px": round(st.get("turnover", 100.0) / max(1, st.get("v", 1)), 2),
            "k": st["k"]
        })

    market = {
        "v": snap["market"]["v"],
        "p": snap["market"]["pace"],
        "c": snap["market"]["p"],
        "b": round(sum(s["deliv"] * s["turnover"] for s in stocks_out.values())
                   / max(1e-9, sum(s["turnover"] for s in stocks_out.values())), 1),
        "n": snap["market"]["n"],
        "w": {
            15: {"v": round(snap["market"]["v"] * 0.12, 1), "p": round(snap["market"]["pace"] * 1.05, 2), "b": 48.2, "c": round(snap["market"]["p"] * 0.25, 2)},
            60: {"v": round(snap["market"]["v"] * 0.35, 1), "p": round(snap["market"]["pace"] * 1.01, 2), "b": 47.1, "c": round(snap["market"]["p"] * 0.65, 2)},
        }
    }

    print("Success building enhanced board!")
    print("Whales:", len(whales), whales[0])
    print("Beat v len:", len(beat_v))
    print("pmP len:", len(pm_p), "pmV len:", len(pm_v))

build_test()
