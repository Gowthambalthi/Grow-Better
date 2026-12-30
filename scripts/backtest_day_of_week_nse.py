"""
scripts/backtest_day_of_week_nse.py
-----------------------------------
Checks Day-of-Week (Mon / Tue / Wed / Thu / Fri) Win Rate, PF & Net PnL
across 205 F&O stocks (~577 days) for our top live intraday strategies:
  1. F&O Gap-Down Bounce (<= -3.0%, 09:20 -> 09:40, LONG)
  2. V5 Morning Strict (PDH/ORB, W>=70%, 5mD<=-10%, 2.0R, SHORT)
  3. V1 (20D High, W>=70%, 5mD<=-10%, 2.0R, SHORT)
  4. V3 (PDH Delta-Flip, W>=70%, +20->-15%, 2.0R, SHORT)
"""

import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))

from backtest_scalping_5m_100stocks import MIS_COST, CAP_PER_TRADE, calc_stats
from backtest_15m_sweep_orb_upgrade import simulate_15m_trade

DOW_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri"]


def main():
    t0 = time.time()
    fno_set = sorted({
        str(s).upper()
        for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])
    })
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in fno_set if (d1m / f"{s}.json").exists()]
    print(f"Testing Day-of-Week effect (Mon-Fri) across {len(syms)} F&O stocks...", flush=True)

    buckets = {
        "FNO_GapDown_Bounce_LONG": defaultdict(list),
        "V5_Morn_Strict_SHORT": defaultdict(list),
        "V1_20D_High_SHORT": defaultdict(list),
        "V3_PDH_DeltaFlip_SHORT": defaultdict(list),
    }

    for idx_s, sym in enumerate(syms):
        if (idx_s + 1) % 50 == 0:
            print(f"  ...{idx_s + 1}/{len(syms)} stocks ({time.time() - t0:.1f}s)", flush=True)
        try:
            raw = json.loads((d1m / f"{sym}.json").read_text(encoding="utf-8")).get("candles", [])
            if len(raw) < 10000:
                continue
            df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
            df1["dt"] = pd.to_datetime(df1["ts"])
            df1 = df1.set_index("dt").sort_index()
        except Exception:
            continue

        daily = df1.resample("1D").agg({"high": "max", "close": "last"}).dropna()
        daily["pdh"] = daily["high"].shift(1)
        daily["pdc"] = daily["close"].shift(1)
        daily["h20"] = daily["high"].rolling(20).max().shift(1)
        d_map = {}
        for idx, r in daily.iterrows():
            pdh, pdc, h20 = float(r["pdh"]), float(r["pdc"]), float(r["h20"])
            if math.isfinite(pdh) and pdh > 0 and math.isfinite(pdc) and pdc > 0:
                d_map[idx.strftime("%Y-%m-%d")] = (pdh, pdc, h20 if math.isfinite(h20) else 0.0, idx.weekday())

        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        pc15 = df15["close"].shift(1)
        tr15 = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc15).abs(), (df15["low"] - pc15).abs()))
        df15["atr14"] = tr15.rolling(14).mean()
        df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
        df15["date"] = df15.index.strftime("%Y-%m-%d")
        df15["time"] = df15.index.strftime("%H:%M")
        rng15 = (df15["high"] - df15["low"]).replace(0, np.nan)
        df15["d15"] = (((2.0 * (df15["close"] - df15["low"]) / rng15) - 1.0).fillna(0.0) * 100.0)

        df5 = df1.resample("5min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last"
        }).dropna(subset=["open", "close"])
        rng5 = (df5["high"] - df5["low"]).replace(0, np.nan)
        df5["d5"] = (((2.0 * (df5["close"] - df5["low"]) / rng5) - 1.0).fillna(0.0) * 100.0)
        df5["date"] = df5.index.strftime("%Y-%m-%d")
        df5["time"] = df5.index.strftime("%H:%M")

        d5s = df5["d5"].copy()
        d5s.index = d5s.index - np.timedelta64(10, "m")
        df15["d5"] = d5s.reindex(df15.index).fillna(0.0)

        # Gap-Down Bounce (5m)
        for d_str, g in df5.groupby("date"):
            if d_str not in d_map or len(g) < 10:
                continue
            _, pdc, _, dow = d_map[d_str]
            if dow > 4:
                continue
            opens = g["open"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            if times[0] != "09:15":
                continue
            gap_pct = (opens[0] - pdc) / pdc * 100.0
            if gap_pct <= -3.0:
                ep0 = opens[1]
                sl0 = ep0 * 0.975
                ex = closes[5]
                for j in range(1, 6):
                    if lows[j] <= sl0:
                        ex = sl0; break
                ret = (ex - ep0) / ep0 - MIS_COST
                buckets["FNO_GapDown_Bounce_LONG"][dow].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / 0.025})

        # 15m Sweeps
        for d_str, g in df15.groupby("date"):
            if d_str not in d_map or len(g) < 18:
                continue
            pdh, _, h20, dow = d_map[d_str]
            if dow > 4:
                continue
            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            d15a = g["d15"].to_numpy(dtype=float)
            d5a = g["d5"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            if times[0] != "09:15":
                continue
            orb_hi = highs[0]
            taken = set()
            for i in range(1, len(g) - 1):
                t = times[i]
                if t < "09:30" or t > "14:30":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 1.5:
                    continue
                o, h, l, c, v = opens[i], highs[i], lows[i], closes[i], vols[i]
                if (c * v) < 500_000.0:
                    continue
                rng = h - l
                if rng <= 0 or (h - max(o, c)) / rng < 0.70:
                    continue
                ep = opens[i + 1]
                sl = h + 0.5 * atr
                rp = (sl - ep) / ep if ep > 0 else 0.0
                if not (0.003 <= rp <= 0.030):
                    continue
                is_morn = (t <= "11:15")
                ret_c = None

                def _add(bname):
                    nonlocal ret_c
                    if bname in taken:
                        return
                    if ret_c is None:
                        tgt = ep - max(2.0 * (sl - ep), ep * 0.010)
                        ret_c, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                    buckets[bname][dow].append({"date": d_str, "sym": sym, "net_pnl": ret_c * CAP_PER_TRADE, "r": ret_c / rp})
                    taken.add(bname)

                if is_morn and d5a[i] <= -10.0:
                    if (h > pdh and c < pdh) or (t >= "09:45" and h > orb_hi and c < orb_hi):
                        _add("V5_Morn_Strict_SHORT")
                    if h20 > 0 and orb_hi < h20 and h > h20 and c < h20:
                        _add("V1_20D_High_SHORT")
                if orb_hi < pdh and h > pdh and c < pdh and d15a[i - 1] >= 20.0 and d5a[i] <= -15.0:
                    _add("V3_PDH_DeltaFlip_SHORT")

    for sname, dow_map in buckets.items():
        print(f"\n=== {sname} ===")
        print(f"{'Day':<5} | {'Trades':>6} | {'WR':>6} | {'PF':>5} | {'Net PnL':>10}")
        print("-" * 44)
        for d in range(5):
            trs = dow_map[d]
            if not trs:
                print(f"{DOW_NAMES[d]:<5} |      0 |   0.0% |  0.00 | ₹       +0")
                continue
            sa = calc_stats(trs, 1, DOW_NAMES[d])
            print(f"{DOW_NAMES[d]:<5} | {sa['trades']:6d} | {sa['wr']:5.1f}% | {sa['pf']:5.2f} | ₹{sa['total_pnl']:+9,.0f}")


if __name__ == "__main__":
    main()
