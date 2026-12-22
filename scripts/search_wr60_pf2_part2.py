"""
scripts/search_wr60_pf2_part2.py
----------------------------------
Tests whether wider SL (1.0*ATR) + 1.0R/1.2R target (without BE trail cutting winners)
or Extreme Gap Fade (Pre-Open Reversal) can hit WR >= 60% AND PF >= 2.0 in BOTH Train & OOS.
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))

from backtest_scalping_5m_100stocks import MIS_COST, CAP_PER_TRADE, TRAIN_CUTOFF, calc_stats
from backtest_15m_sweep_orb_upgrade import simulate_15m_trade


def main():
    fno_set = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
    d1m = Path("data/ohlcv_1m_full")
    syms = sorted([s for s in fno_set if (d1m / f"{s}.json").exists()])
    print(f"Testing Part 2 (Wider SL / 1.0R-1.2R / Extreme Gap Fade) across {len(syms)} F&O stocks...")

    buckets = {
        "1_V9_3D_RVOL2_W75_SL1ATR_Tgt1.2R": [],
        "2_V8_Conf_RVOL2_W75_SL1ATR_Tgt1.2R": [],
        "3_Gap1.5to4_5mORB_RVOL3_SL1ATR5_Tgt1.2R": [],
        "4_Gap1.5to4_5mORB_RVOL2.5_SL0.8ATR_Tgt1.5R": [],
        "5_ExtremeGapUp_gt3pct_Fade_0915_0940_SL2pct": [],
        "6_ExtremeGapDn_lt3pct_Bounce_0915_0940_SL2pct": [],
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

        daily = df1.resample("1D").agg({"high": "max", "close": "last"}).dropna()
        daily["h1"] = daily["high"].shift(1)
        daily["h2"] = daily["high"].shift(2)
        daily["h3"] = daily["high"].shift(3)
        daily["pc"] = daily["close"].shift(1)
        d_map = {}
        for idx, r in daily.iterrows():
            h1, h2, h3, pc = float(r["h1"]), float(r["h2"]), float(r["h3"]), float(r["pc"])
            if math.isfinite(h1) and math.isfinite(h2) and math.isfinite(h3) and math.isfinite(pc) and pc > 0:
                d_map[idx.strftime("%Y-%m-%d")] = (h1, max(h1, h2, h3), pc)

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
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        rng5 = (df5["high"] - df5["low"]).replace(0, np.nan)
        df5["delta_pct"] = (((2.0 * (df5["close"] - df5["low"]) / rng5) - 1.0).fillna(0.0) * 100.0)
        df5["vol20"] = df5["volume"].rolling(20).mean().shift(1)
        df5["date"] = df5.index.strftime("%Y-%m-%d")
        df5["time"] = df5.index.strftime("%H:%M")
        df5_delta_shift = df5["delta_pct"].copy()
        df5_delta_shift.index = df5_delta_shift.index - np.timedelta64(10, "m")
        df15["d5"] = df5_delta_shift.reindex(df15.index).fillna(0.0)
        atr15_map = df15["atr14"].to_dict()
        df5["atr15"] = df5.index.floor("15min").map(atr15_map)

        for d_str, g in df15.groupby("date"):
            if d_str not in d_map or len(g) < 18:
                continue
            pdh, h3_max, _ = d_map[d_str]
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
                if t < "09:30" or t > "11:30":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                rng = highs[i] - lows[i]
                if rng <= 0 or vr < 2.0:
                    continue
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng
                if hi_w < 0.75 or d5s[i] > -10.0:
                    continue
                ep = opens[i + 1]
                sl = highs[i] + 1.0 * atr
                rp = (sl - ep) / ep
                if not (0.004 <= rp <= 0.035):
                    continue
                tgt = ep - 1.2 * (sl - ep)
                if "1_V9_3D_RVOL2_W75_SL1ATR_Tgt1.2R" not in taken and highs[i] > h3_max and closes[i] < h3_max:
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                    buckets["1_V9_3D_RVOL2_W75_SL1ATR_Tgt1.2R"].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken.add("1_V9_3D_RVOL2_W75_SL1ATR_Tgt1.2R")
                if "2_V8_Conf_RVOL2_W75_SL1ATR_Tgt1.2R" not in taken and abs(pdh - orb_hi) / pdh <= 0.008 and highs[i] > min(pdh, orb_hi) and closes[i] < min(pdh, orb_hi):
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                    buckets["2_V8_Conf_RVOL2_W75_SL1ATR_Tgt1.2R"].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken.add("2_V8_Conf_RVOL2_W75_SL1ATR_Tgt1.2R")

        for d_str, g5 in df5.groupby("date"):
            if d_str not in d_map or len(g5) < 40:
                continue
            _, _, pc_day = d_map[d_str]
            opens = g5["open"].to_numpy(dtype=float)
            highs = g5["high"].to_numpy(dtype=float)
            lows = g5["low"].to_numpy(dtype=float)
            closes = g5["close"].to_numpy(dtype=float)
            vols = g5["volume"].to_numpy(dtype=float)
            vol20s = g5["vol20"].to_numpy(dtype=float)
            atrs = g5["atr15"].to_numpy(dtype=float)
            deltas = g5["delta_pct"].to_numpy(dtype=float)
            times = g5["time"].to_numpy()
            if times[0] != "09:15":
                continue
            gap_pct = (opens[0] - pc_day) / pc_day

            # 5 & 6: Extreme Gap Fade 09:15 -> 09:40 (2% SL)
            if gap_pct >= 0.030:
                ep = opens[0]
                sl = ep * 1.02
                ex = closes[5]
                for j in range(0, 6):
                    if highs[j] >= sl: ex = sl; break
                ret = ((ep - ex) / ep) - MIS_COST
                buckets["5_ExtremeGapUp_gt3pct_Fade_0915_0940_SL2pct"].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / 0.02})
            elif gap_pct <= -0.030:
                ep = opens[0]
                sl = ep * 0.98
                ex = closes[5]
                for j in range(0, 6):
                    if lows[j] <= sl: ex = sl; break
                ret = ((ex - ep) / ep) - MIS_COST
                buckets["6_ExtremeGapDn_lt3pct_Bounce_0915_0940_SL2pct"].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / 0.02})

            if not (0.015 <= gap_pct <= 0.040):
                continue
            orb5_hi = highs[0]
            tp = (highs + lows + closes) / 3.0
            cum_pv = np.cumsum(tp * vols)
            cum_v = np.cumsum(vols)
            taken5 = set()
            for i in range(1, min(len(g5) - 1, 7)):
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                rng = highs[i] - lows[i]
                if rng <= 0:
                    continue
                vwap = cum_pv[i] / cum_v[i] if cum_v[i] > 0 else closes[i]
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng
                body_r = abs(closes[i] - opens[i]) / rng
                if vr >= 2.5 and closes[i] > opens[i] and body_r >= 0.50 and hi_w <= 0.25 and deltas[i] >= 10.0 and closes[i] > vwap and opens[i] <= orb5_hi and closes[i] > orb5_hi:
                    ep = opens[i + 1]
                    if "4_Gap1.5to4_5mORB_RVOL2.5_SL0.8ATR_Tgt1.5R" not in taken5:
                        sl4 = lows[i] - 0.8 * (atr / 3.0)
                        rp4 = (ep - sl4) / ep
                        if 0.003 <= rp4 <= 0.030:
                            ret4, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "LONG", ep, sl4, ep + 1.5 * (ep - sl4), rp4)
                            buckets["4_Gap1.5to4_5mORB_RVOL2.5_SL0.8ATR_Tgt1.5R"].append({"date": d_str, "sym": sym, "net_pnl": ret4 * CAP_PER_TRADE, "r": ret4 / rp4})
                            taken5.add("4_Gap1.5to4_5mORB_RVOL2.5_SL0.8ATR_Tgt1.5R")
                    if vr >= 3.0 and "3_Gap1.5to4_5mORB_RVOL3_SL1ATR5_Tgt1.2R" not in taken5:
                        sl3 = lows[i] - 1.0 * (atr / 3.0)
                        rp3 = (ep - sl3) / ep
                        if 0.003 <= rp3 <= 0.030:
                            ret3, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "LONG", ep, sl3, ep + 1.2 * (ep - sl3), rp3)
                            buckets["3_Gap1.5to4_5mORB_RVOL3_SL1ATR5_Tgt1.2R"].append({"date": d_str, "sym": sym, "net_pnl": ret3 * CAP_PER_TRADE, "r": ret3 / rp3})
                            taken5.add("3_Gap1.5to4_5mORB_RVOL3_SL1ATR5_Tgt1.2R")
                    break

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        print(f"\n=== {name} ===")
        print(f"  TRAIN: n={st_tr['trades']:<4} | WR={st_tr['wr']:>5.1f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+9,.0f}")
        print(f"  OOS  : n={st_os['trades']:<4} | WR={st_os['wr']:>5.1f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+9,.0f}")
        print(f"  ALL  : n={st_all['trades']:<4} | WR={st_all['wr']:>5.1f}% | PF={st_all['pf']:>4.2f} | E(R)={st_all['exp_r']:+.3f}")


if __name__ == "__main__":
    main()
