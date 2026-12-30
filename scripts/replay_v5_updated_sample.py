"""
scripts/replay_v5_updated_sample.py
-----------------------------------
Runs the exact updated Liquidity Sweep V5 rules against real local 1m OHLCV candles
(data/ohlcv_1m_recent, zero Angel One 403 limits) for the most recent 5 trading days:
  - Strict Morning only: 09:30 - 11:15 (15m bars, end <= 11:30)
  - Strict Pierce & Close Inside: High > Level AND Close < Level (no Doji fallback)
  - Upper Wick >= 70%
  - RVOL >= 1.5x (F&O) / 2.0x (Cash)
  - Last 5m Delta <= -10%
  - Active 5m Tape Guard (_has_active_5m_tape >= Rs 5L turnover, active sub-bars)
  - SL = Sweep High + 0.5 * ATR(14), Target = max(2.0R, 1.0%), Exit 15:15 EOD
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

from backend_py.engine.strategy_live_tracker import _has_active_5m_tape
from backtest_15m_sweep_orb_upgrade import simulate_15m_trade


def main():
    d1m = Path("data/ohlcv_1m_recent")
    fno_set = {
        str(s).upper()
        for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])
    }
    files = sorted(d1m.glob("*.json"))
    print(f"Replaying updated strict V5 across {len(files)} local exact 1m files ({d1m})...", flush=True)

    all_hits = []
    seen_dates = set()
    for p in files:
        sym = p.stem.upper()
        is_fno = sym in fno_set
        req_vr = 1.5 if is_fno else 2.0
        try:
            raw = json.loads(p.read_text(encoding="utf-8")).get("candles", [])
            if len(raw) < 500:
                continue
            df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
            df1["dt"] = pd.to_datetime(df1["ts"])
            df1 = df1.set_index("dt").sort_index()
        except Exception:
            continue

        daily = df1.resample("1D").agg({"high": "max"}).dropna()
        daily["pdh"] = daily["high"].shift(1)
        pdh_map = {idx.strftime("%Y-%m-%d"): float(v) for idx, v in daily["pdh"].items() if math.isfinite(v) and v > 0}

        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        pc15 = df15["close"].shift(1)
        tr15 = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc15).abs(), (df15["low"] - pc15).abs()))
        df15["atr14"] = tr15.rolling(14).mean()
        df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
        df15["date"] = df15.index.strftime("%Y-%m-%d")
        df15["time"] = df15.index.strftime("%H:%M")

        df5 = df1.resample("5min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last"
        }).dropna(subset=["open", "close"])
        rng5 = (df5["high"] - df5["low"]).replace(0, np.nan)
        df5["d5"] = (((2.0 * (df5["close"] - df5["low"]) / rng5) - 1.0).fillna(0.0) * 100.0)
        d5s = df5["d5"].copy()
        d5s.index = d5s.index - np.timedelta64(10, "m")
        df15["d5"] = d5s.reindex(df15.index).fillna(0.0)

        for d_str, g in df15.groupby("date"):
            seen_dates.add(d_str)
            if d_str not in pdh_map or len(g) < 18:
                continue
            pdh = pdh_map[d_str]
            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            d5s_arr = g["d5"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            if times[0] != "09:15":
                continue
            orb_hi = highs[0]

            for i in range(1, len(g) - 1):
                t = times[i]
                if t < "09:30" or t > "11:15":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < req_vr or d5s_arr[i] > -10.0:
                    continue
                o, h, l, c, v = opens[i], highs[i], lows[i], closes[i], vols[i]
                rng = h - l
                if rng <= 0:
                    continue
                uw = (h - max(o, c)) / rng
                if uw < 0.70:
                    continue

                lvl_name, lvl_val = None, 0.0
                if h > pdh and c < pdh:
                    lvl_name, lvl_val = "PDH", pdh
                elif t >= "09:45" and orb_hi > 0 and h > orb_hi and c < orb_hi:
                    lvl_name, lvl_val = "ORB", orb_hi
                if lvl_name is None:
                    continue

                b0 = int(t[:2]) * 60 + int(t[3:5])
                if not _has_active_5m_tape(df1, None, d_str, b0, 15, c, v):
                    continue

                ep = opens[i + 1]
                sl = round(h + 0.5 * atr, 2)
                rp = (sl - ep) / ep if ep > 0 else 0.0
                if not (0.003 <= rp <= 0.030):
                    continue
                tgt = round(ep - max(2.0 * (sl - ep), ep * 0.010), 2)
                ret, status = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                all_hits.append((d_str, t, sym, is_fno, lvl_name, lvl_val, uw * 100, vr, d5s_arr[i], ep, sl, tgt, status, ret * 100))
                break  # 1 call per symbol per day

    last_dates = sorted(seen_dates)[-5:]
    recent = [x for x in all_hits if x[0] in set(last_dates)]
    print(f"Latest 5 dates in dataset: {last_dates}")
    print(f"Total V5 calls in last 5 days: {len(recent)}\n")
    print(f"{'Date':<10} | {'Bar':<5} | {'Symbol':<12} | {'Lvl':<3} | {'LvlVal':>8} | {'Wick':>4} | {'RVOL':>5} | {'5mD':>5} | {'Entry':>8} | {'SL':>8} | {'Tgt':>8} | {'Status':<6} | {'Ret%'}")
    print("-" * 124)
    wins = losses = 0
    for row in sorted(recent):
        d_str, t, sym, is_fno, ln, lv, wk, vr, d5, ep, sl, tgt, st, rpct = row
        if rpct > 0: wins += 1
        else: losses += 1
        print(f"{d_str:<10} | {t:<5} | {sym:<12} | {ln:<3} | {lv:8.2f} | {wk:3.0f}% | {vr:4.1f}x | {d5:+4.0f}% | {ep:8.2f} | {sl:8.2f} | {tgt:8.2f} | {st:<6} | {rpct:+5.2f}%")
    print(f"\nLast 5 days summary: {wins}W / {losses}L (WR {(wins/max(1,wins+losses)*100):.1f}%)")


if __name__ == "__main__":
    main()
