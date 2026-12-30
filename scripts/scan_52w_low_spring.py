"""
scripts/scan_52w_low_spring.py
------------------------------
Daily live scanner for the verified 52-Week Low Spring (LONG) swing strategies:
  - swing_52w_low_spring_h15_rv15 (Hold 15D, RVOL>=1.5x | 3Y: n=339, WR 51.6%, PF 1.44, IS 1.20 / OOS 1.58)
  - swing_52w_low_spring_h20      (Hold 20D, all vol   | 3Y: n=1145, WR 52.9%, PF 1.42, IS 1.26 / OOS 1.53)

Scans data/universe_filtered.json inside data/ohlcv_3y and writes data/swing_52w_low_spring_live.json.
"""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
import numpy as np

sys.stdout.reconfigure(encoding="utf-8")

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = Path(__file__).resolve().parent.parent
D3Y = ROOT / "data" / "ohlcv_3y"
OUT_PATH = ROOT / "data" / "swing_52w_low_spring_live.json"


def main():
    u_raw = json.loads((ROOT / "data" / "universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]

    latest_date = ""
    h20_matches = []
    h15_rv15_matches = []
    scanned = 0

    for sym in universe:
        fp = D3Y / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            raw = json.loads(fp.read_text(encoding="utf-8"))
            cands = raw.get("candles", raw) if isinstance(raw, dict) else raw
            if len(cands) < 254:
                continue
        except Exception:
            continue
        scanned += 1
        last = cands[-1]
        d_str = str(last[0])[:10]
        if d_str > latest_date:
            latest_date = d_str

        o, h, l, c, v = float(last[1]), float(last[2]), float(last[3]), float(last[4]), float(last[5] or 0.0)
        rng = h - l
        if rng <= 0 or c <= 0 or v <= 0:
            continue

        prior_lows = [float(x[3]) for x in cands[-253:-1]]
        prior_vols = [float(x[5] or 0.0) for x in cands[-21:-1]]
        l252 = min(prior_lows)
        v20 = float(np.mean(prior_vols)) if prior_vols else 0.0
        if v20 <= 0:
            continue
        vr = v / v20
        lo_wick = (min(o, c) - l) / rng
        avg_turn_cr = float(np.mean([float(x[4]) * float(x[5] or 0.0) for x in cands[-21:-1]])) / 1e7

        if l < l252 and c > l252 and lo_wick >= 0.50:
            item = {
                "symbol": sym,
                "signal_date": d_str,
                "open": round(o, 2),
                "high": round(h, 2),
                "low": round(l, 2),
                "close": round(c, 2),
                "l252": round(l252, 2),
                "lower_wick_pct": round(lo_wick * 100.0, 1),
                "rvol20": round(vr, 2),
                "avg_turnover_cr": round(avg_turn_cr, 2),
                "is_liquid": avg_turn_cr >= 2.0,
            }
            h20_matches.append(item)
            if vr >= 1.5:
                h15_rv15_matches.append(item)

    h20_matches.sort(key=lambda x: (x["signal_date"], x["rvol20"], x["lower_wick_pct"]), reverse=True)
    h15_rv15_matches.sort(key=lambda x: (x["signal_date"], x["rvol20"], x["lower_wick_pct"]), reverse=True)

    payload = {
        "generated_at": datetime.now(IST).isoformat(timespec="seconds"),
        "latest_signal_date": latest_date,
        "universe_scanned": scanned,
        "delivery_friction_pct": 0.28,
        "h15_rv15_count": len(h15_rv15_matches),
        "h20_count": len(h20_matches),
        "h15_rv15_matches": h15_rv15_matches,
        "h20_matches": h20_matches,
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Scanned {scanned} NSE stocks (latest date: {latest_date})")
    print(f"52W Low Spring (15D, RVOL>=1.5x): {len(h15_rv15_matches)} matches")
    print(f"52W Low Spring (20D, all vol):    {len(h20_matches)} matches")
    for m in h20_matches[:10]:
        tag = " [15D+RV1.5]" if m["rvol20"] >= 1.5 else ""
        print(f"  {m['symbol']:<12} Close {m['close']:>8.2f} | L252 {m['l252']:>8.2f} | Low {m['low']:>8.2f} | Wick {m['lower_wick_pct']:4.1f}% | RVOL {m['rvol20']:4.2f}x | Turn ₹{m['avg_turnover_cr']:.1f}Cr{tag}")
    print(f"Saved to {OUT_PATH}")


if __name__ == "__main__":
    main()
