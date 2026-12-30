"""
scripts/backtest_near_level_rejection.py
----------------------------------------
575-day backtest on 205 F&O stocks testing Near-Level Rejection Wicks:
  - Strict: High > level, Close < level, Wick >= 70%, 5m Delta <= -10%
  - Near 0.15%: High >= level * 0.9985, Close < level, Wick >= 70%, 5m Delta <= -10%
  - Near 0.30%: High >= level * 0.9970, Close < level, Wick >= 70%, 5m Delta <= -10%
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))

from backtest_scalping_5m_100stocks import CAP_PER_TRADE, TRAIN_CUTOFF, calc_stats
from backtest_15m_sweep_orb_upgrade import simulate_15m_trade


def main():
    fno_set = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
    d1m = Path("data/ohlcv_1m_full")
    syms = sorted([s for s in fno_set if (d1m / f"{s}.json").exists()])
    print(f"Testing Near-Level Rejection Wicks across {len(syms)} F&O stocks (575 days)...")

    buckets = {
        "V8_Strict": [], "V8_Near0.15": [], "V8_Near0.30": [],
        "V9_Strict": [], "V9_Near0.15": [], "V9_Near0.30": [],
    }
    all_dates = set()

    for sym in syms:
        try:
            raw = json.loads((d1m / f"{sym}.json").read_text(encoding="utf-8")).get("candles", [])
            if len(raw) < 10000:
                continue
            df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
            df1["dt"] = pd.to_datetime(df1["ts"])
            df1 = df1.set_index("dt").sort_index()
        except Exception:
            continue

        daily = df1.resample("1D").agg({"high": "max"}).dropna()
        daily["h1"] = daily["high"].shift(1)
        daily["h2"] = daily["high"].shift(2)
        daily["h3"] = daily["high"].shift(3)
        d_map = {}
        for idx, r in daily.iterrows():
            h1, h2, h3 = float(r["h1"]), float(r["h2"]), float(r["h3"])
            if math.isfinite(h1) and math.isfinite(h2) and math.isfinite(h3):
                d_map[idx.strftime("%Y-%m-%d")] = (h1, max(h1, h2, h3))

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
        df5_delta = (((2.0 * (df5["close"] - df5["low"]) / rng5) - 1.0).fillna(0.0) * 100.0)
        df5_delta.index = df5_delta.index - np.timedelta64(10, "m")
        df15["d5"] = df5_delta.reindex(df15.index).fillna(0.0)

        for d_str, g in df15.groupby("date"):
            if d_str not in d_map or len(g) < 18:
                continue
            pdh, h3_max = d_map[d_str]
            all_dates.add(d_str)
            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            d5s = g["d5"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            if times[0] != "09:15":
                continue
            orb_hi = highs[0]

            taken = set()
            for i in range(1, len(g) - 1):
                t = times[i]
                if t < "09:30" or t > "11:15":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 1.5 or d5s[i] > -10.0:
                    continue
                rng = highs[i] - lows[i]
                if rng <= 0:
                    continue
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng
                if hi_w < 0.70:
                    continue
                ep = opens[i + 1]
                sl = highs[i] + 0.5 * atr
                rp = (sl - ep) / ep
                if not (0.003 <= rp <= 0.030):
                    continue
                tgt = ep - max(2.0 * (sl - ep), ep * 0.008)

                def _try(bname):
                    if bname in taken:
                        return
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken.add(bname)

                if abs(pdh - orb_hi) / pdh <= 0.008:
                    z_lo = min(pdh, orb_hi)
                    if closes[i] < z_lo:
                        if highs[i] > z_lo:
                            _try("V8_Strict")
                        if highs[i] >= z_lo * 0.9985:
                            _try("V8_Near0.15")
                        if highs[i] >= z_lo * 0.9970:
                            _try("V8_Near0.30")

                if closes[i] < h3_max:
                    if highs[i] > h3_max:
                        _try("V9_Strict")
                    if highs[i] >= h3_max * 0.9985:
                        _try("V9_Near0.15")
                    if highs[i] >= h3_max * 0.9970:
                        _try("V9_Near0.30")

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        print(f"{name:<12}: n={st_all['trades']:<4} | Train WR={st_tr['wr']:>5.1f}% PF={st_tr['pf']:>4.2f} | OOS WR={st_os['wr']:>5.1f}% PF={st_os['pf']:>4.2f} | ALL WR={st_all['wr']:>5.1f}% PF={st_all['pf']:>4.2f} Net=₹{st_all['total_pnl']:>+8,.0f}")


if __name__ == "__main__":
    main()
