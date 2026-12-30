"""10-day continuous live forward-test tracker (Start: 2026-12-23) for the Top 10 ranked strategies.

Reads data/strategy_live_history.json, aggregates live performance per strategy for all
dates >= 2026-12-23, compares against the backtest baseline, and saves to
data/forward_test_10d_top10.json.
"""

import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
HIST_PATH = ROOT / "data" / "strategy_live_history.json"
BT_PATH = ROOT / "data" / "backtest_rank_all_active.json"
OUT_PATH = ROOT / "data" / "forward_test_10d_top10.json"

START_DATE = "2026-12-23"
TARGET_DAYS = 10

TOP_10 = [
    {"rank": 1, "id": "intraday_15m_ssrn_delta_flip_pdh", "bt_key": "Sweep_V3_DeltaFlip_2.0R", "label": "Sweep V3 (Delta-Flip)"},
    {"rank": 2, "id": "intraday_15m_ssrn_mtf10_vwap", "bt_key": "S2_MTF_10D_BelowVWAP_2.0R", "label": "S2: MTF 10D (<VWAP)"},
    {"rank": 3, "id": "intraday_mtf_20d_sweep", "bt_key": "Sweep_V1_20D_High_2.0R", "label": "Sweep V1 (20D High)"},
    {"rank": 4, "id": "intraday_gap_go_aligned", "bt_key": "Gap_Go_Aligned_1m", "label": "Gap (Gap & Go Aligned)"},
    {"rank": 5, "id": "intraday_15m_pdh_red_sweep", "bt_key": "Sweep_V2_PDH_Red_2.0R", "label": "Sweep V2 (PDH Red)"},
    {"rank": 6, "id": "intraday_15m_sweep_v9", "bt_key": "Sweep_V9_3D_High_2.0R", "label": "Sweep V9 (3D High)"},
    {"rank": 7, "id": "ssrn_fake_breakout_v2", "bt_key": "Old_Fake_Breakout_V2", "label": "Old Fake Breakout V2"},
    {"rank": 8, "id": "intraday_15m_sweep_v5", "bt_key": "Sweep_V5_Strict70_2.0R", "label": "Sweep V5 (Strict 70%)"},
    {"rank": 9, "id": "intraday_15m_sweep_v6", "bt_key": "Sweep_V6_NF_Strict70_1.5R", "label": "Sweep V6 (NF 1.5R)"},
    {"rank": 10, "id": "intraday_15m_sweep_v8", "bt_key": "Sweep_V8_Conf_PDH_ORB_2.0R", "label": "Sweep V8 (Conf)"},
]
EXCLUDED = [{"rank": 11, "id": "intraday_fno_gapdn_bounce", "bt_key": "FNO_GapDn_Bounce_LONG", "reason": "OOS PF 0.622"}]


def main():
    hist = json.loads(HIST_PATH.read_text(encoding="utf-8")) if HIST_PATH.exists() else {"calls": []}
    bt_raw = json.loads(BT_PATH.read_text(encoding="utf-8")) if BT_PATH.exists() else {"rankings": []}
    bt_map = {r["strategy"]: r for r in bt_raw.get("rankings", [])}

    top_ids = {x["id"] for x in TOP_10}
    calls = [
        c for c in (hist.get("calls") or [])
        if str(c.get("date", "")) >= START_DATE and c.get("strategy_id") in top_ids
    ]
    dates_seen = sorted({str(c.get("date", "")) for c in calls if c.get("date")})
    if START_DATE not in dates_seen:
        dates_seen = [START_DATE] + dates_seen

    by_sid: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for c in calls:
        by_sid[c["strategy_id"]].append(c)

    rows = []
    for item in TOP_10:
        sid = item["id"]
        clist = by_sid.get(sid, [])
        closed = [c for c in clist if str(c.get("status", "")).upper() in ("WIN", "LOSS", "CLOSED", "HIT_TARGET", "HIT_SL", "EOD_EXIT", "EOD_1525", "BREAKEVEN")]
        # Infer outcome from pnl if status uses other labels
        wins = losses = open_n = 0
        gw = gl = net_pnl = 0.0
        for c in clist:
            pnl = c.get("pnl")
            if pnl is None:
                pnl = c.get("net_pnl")
            st = str(c.get("status", "")).upper()
            if st in ("OPEN", "PENDING", "ACTIVE", "TRACKING", "") and pnl is None:
                open_n += 1
                continue
            pv = float(pnl or 0.0)
            net_pnl += pv
            if pv > 0:
                wins += 1
                gw += pv
            elif pv < 0:
                losses += 1
                gl += abs(pv)
            else:
                open_n += 1
        decided = wins + losses
        wr = round(wins / decided * 100.0, 2) if decided > 0 else 0.0
        pf = round(gw / gl, 3) if gl > 0 else (99.0 if gw > 0 else 0.0)
        bt = bt_map.get(item["bt_key"], {})
        rows.append({
            "rank": item["rank"],
            "strategy_id": sid,
            "label": item["label"],
            "bt_is_pf": (bt.get("IS") or {}).get("pf", 0.0),
            "bt_oos_pf": (bt.get("OOS") or {}).get("pf", 0.0),
            "bt_oos_wr": (bt.get("OOS") or {}).get("wr", 0.0),
            "live_total": len(clist),
            "live_wins": wins,
            "live_losses": losses,
            "live_open": open_n,
            "live_wr_pct": wr,
            "live_pf": pf,
            "live_net_pnl": round(net_pnl, 2),
        })

    payload = {
        "start_date": START_DATE,
        "target_days": TARGET_DAYS,
        "days_tracked": len(dates_seen),
        "dates": dates_seen,
        "excluded": EXCLUDED,
        "strategies": rows,
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(f"=== 10-DAY FORWARD TEST (DAY {len(dates_seen)}/{TARGET_DAYS} | Start {START_DATE}) ===")
    print(f"{'Rk':>2} {'Strategy':<24} {'BT IS/OOS':>11} | {'Calls':>5} {'W/L/O':>9} {'WR%':>6} {'PF':>6} {'Net PnL':>9}")
    for r in rows:
        wlo = f"{r['live_wins']}/{r['live_losses']}/{r['live_open']}"
        bt_s = f"{r['bt_is_pf']:.2f}/{r['bt_oos_pf']:.2f}"
        print(f"{r['rank']:>2} {r['label']:<24} {bt_s:>11} | {r['live_total']:>5} {wlo:>9} {r['live_wr_pct']:>5.1f}% {r['live_pf']:>6.2f} {r['live_net_pnl']:>+9.2f}")
    print(f"\nExcluded: #11 {EXCLUDED[0]['id']} ({EXCLUDED[0]['reason']})")
    print(f"Saved baseline to {OUT_PATH}")


if __name__ == "__main__":
    main()
