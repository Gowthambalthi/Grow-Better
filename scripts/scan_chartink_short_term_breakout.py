"""
scripts/scan_chartink_short_term_breakout.py
--------------------------------------------
Complete live scanner & signal generator for the two proven Chartink Short-Term
Breakout swing strategies (969 NSE stocks, 2023-2026, 0.28% delivery friction):

  1. swing_chartink_bo_hold15  (PF 1.399 | WR 50.68% | Avg +1.433% | t = 3.26 vs baseline)
  2. swing_chartink_bo_hold20  (PF 1.480 | WR 50.93% | Avg +1.916% | t = 3.54 vs baseline)

Exact Chartink rules (daily):
  1. Close(t) > Close(t-1)
  2. Max(5, Close ending t) > Max(120, Close ending t-6) * 1.05
  3. Volume(t) > SMA(5, Volume ending t)

Entry: next session open (no tight SL/TP cap — hold 15 or 20 trading sessions).
Outputs: data/chartink_short_term_breakout_live.json
"""

import json
import math
import sys
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
OUT_PATH = ROOT / "data" / "chartink_short_term_breakout_live.json"
DELIVERY_COST = 0.0028  # ~0.28% Zerodha/NSE round-trip delivery friction


def _load_daily_df(sym: str) -> pd.DataFrame | None:
    p = ROOT / "data" / "ohlcv_3y" / f"{sym}.json"
    if not p.exists():
        return None
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        cands = raw.get("candles", []) if isinstance(raw, dict) else raw
        if len(cands) < 130:
            return None
        cols = ["date", "open", "high", "low", "close", "volume"][:len(cands[0])]
        df = pd.DataFrame(cands, columns=cols)
        df["date"] = df["date"].astype(str).str[:10]
        for col in ("open", "high", "low", "close", "volume"):
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df = df.dropna(subset=["close", "volume"]).sort_values("date").reset_index(drop=True)
        return df if len(df) >= 130 else None
    except Exception:
        return None


def main():
    u_raw = json.loads((ROOT / "data" / "universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"].upper() if isinstance(x, dict) else str(x).upper() for x in u_list]

    hits = []
    latest_date = ""
    scanned = 0

    for sym in universe:
        df = _load_daily_df(sym)
        if df is None:
            continue
        scanned += 1
        c = df["close"].to_numpy(dtype=float)
        v = df["volume"].to_numpy(dtype=float)
        d = df["date"].iloc[-1]
        if d > latest_date:
            latest_date = d

        # Exact Chartink clauses on the latest completed session
        i = len(c) - 1
        c_now, c_prev = c[i], c[i - 1]
        if not (c_now > c_prev > 0):
            continue
        hi5 = float(np.max(c[i - 4:i + 1]))
        base120 = float(np.max(c[i - 125:i - 5]))  # 120 closes ending 6 sessions ago
        if base120 <= 0 or hi5 <= base120 * 1.05:
            continue
        sma5_v = float(np.mean(v[i - 4:i + 1]))
        if not (sma5_v > 0 and v[i] > sma5_v):
            continue

        turn20 = float(np.mean(c[max(0, i - 19):i + 1] * v[max(0, i - 19):i + 1]))
        is_liquid = (c_now >= 50.0 and turn20 >= 5e7)
        bo_pct = (hi5 / base120 - 1.0) * 100.0
        vol_ratio = v[i] / sma5_v
        day_chg_pct = (c_now / c_prev - 1.0) * 100.0

        hits.append({
            "symbol": sym,
            "signal_date": d,
            "close": round(c_now, 2),
            "day_chg_pct": round(day_chg_pct, 2),
            "hi5_close": round(hi5, 2),
            "base120_close": round(base120, 2),
            "breakout_pct": round(bo_pct, 2),
            "vol_vs_sma5": round(vol_ratio, 2),
            "avg_turnover_cr": round(turn20 / 1e7, 2),
            "is_liquid": is_liquid,
            "strategies": ["swing_chartink_bo_hold15", "swing_chartink_bo_hold20"],
            "entry_rule": "Next session open (09:15 IST)",
            "exit_rule": "Hold 15d (PF 1.399) or 20d (PF 1.480), no SL/TP cap",
            "delivery_cost_pct": round(DELIVERY_COST * 100, 2),
        })

    # Rank liquid names first by breakout strength * volume ratio
    hits.sort(key=lambda x: (x["is_liquid"], x["breakout_pct"], x["vol_vs_sma5"]), reverse=True)
    top5 = [h for h in hits if h["is_liquid"]][:5]

    payload = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source_folder": "data/ohlcv_3y",
        "latest_signal_date": latest_date,
        "universe_scanned": scanned,
        "total_matches": len(hits),
        "liquid_matches": sum(1 for h in hits if h["is_liquid"]),
        "delivery_friction_pct": round(DELIVERY_COST * 100, 2),
        "strategies": {
            "swing_chartink_bo_hold15": {
                "name": "Chartink Breakout (15D Hold)",
                "hold_sessions": 15,
                "backtest_pf": 1.399,
                "backtest_wr": 50.68,
                "train_pf": 1.456,
                "oos_pf": 1.344,
                "excess_vs_random_pct": 0.673,
                "t_stat": 3.26,
            },
            "swing_chartink_bo_hold20": {
                "name": "Chartink Breakout (20D Hold)",
                "hold_sessions": 20,
                "backtest_pf": 1.480,
                "backtest_wr": 50.93,
                "train_pf": 1.624,
                "oos_pf": 1.350,
                "excess_vs_random_pct": 0.887,
                "t_stat": 3.54,
            },
        },
        "top5_high_conviction": top5,
        "all_matches": hits,
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(f"Scanned {scanned} NSE stocks | Latest date: {latest_date}")
    print(f"Matches: {len(hits)} total ({payload['liquid_matches']} liquid >= ₹50 & ₹5 Cr turnover)")
    print(f"\n=== TOP 5 HIGH-CONVICTION (LIQUID) — 15D & 20D HOLD ===")
    for rank, h in enumerate(top5, 1):
        print(
            f"  #{rank} {h['symbol']:<12} | Close ₹{h['close']:>8.2f} ({h['day_chg_pct']:+5.2f}%) | "
            f"BO +{h['breakout_pct']:5.2f}% vs 120d | Vol {h['vol_vs_sma5']:.2f}x | Turn ₹{h['avg_turnover_cr']:.1f} Cr"
        )
    print(f"\nSaved -> {OUT_PATH}")


if __name__ == "__main__":
    main()
