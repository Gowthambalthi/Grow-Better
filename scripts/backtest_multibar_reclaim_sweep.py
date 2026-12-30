"""
scripts/backtest_multibar_reclaim_sweep.py
------------------------------------------
575-day backtest on 205 F&O stocks testing the user's Multi-Bar Reclaim Sweep:
  - Price pushes above PDH / 3D-High / 15m ORB High over 1-4 bars (on 5m) or 1-2 bars (on 15m)
  - Then a red candle closes back BELOW the level (reclaim) with 5m Delta <= -10% & RVOL >= 1.5x
  - No 70% single-candle wick requirement; SL = highest high of those sweep bars + 0.5 * ATR15.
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
    print(f"Backtesting Multi-Bar Reclaim Sweep (5m & 15m) across {len(syms)} F&O stocks...")

    buckets = {
        "1_5m_Reclaim_PDH_ORB_1.5R": [],
        "2_5m_Reclaim_PDH_ORB_2.0R": [],
        "3_5m_Reclaim_3DHigh_1.5R": [],
        "4_15m_Reclaim_PDH_ORB_1.5R": [],
        "5_15m_Reclaim_3DHigh_2.0R": [],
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
        orb_map = {
            idx.strftime("%Y-%m-%d"): float(v)
            for idx, v in df15[df15.index.strftime("%H:%M") == "09:15"]["high"].items()
            if math.isfinite(v)
        }

        # 5m Multi-Bar Reclaim (2-4 bars above level -> red close below level)
        for d_str, g5 in df5.groupby("date"):
            if d_str not in d_map or len(g5) < 40:
                continue
            pdh, h3_max = d_map[d_str]
            orb_hi = orb_map.get(d_str, 0.0)
            all_dates.add(d_str)
            pdh_fresh = pdh > 0 and (orb_hi <= 0 or orb_hi < pdh)
            h3_fresh = h3_max > 0 and (orb_hi <= 0 or orb_hi < h3_max)

            opens = g5["open"].to_numpy(dtype=float)
            highs = g5["high"].to_numpy(dtype=float)
            lows = g5["low"].to_numpy(dtype=float)
            closes = g5["close"].to_numpy(dtype=float)
            vols = g5["volume"].to_numpy(dtype=float)
            vol20s = g5["vol20"].to_numpy(dtype=float)
            atrs = g5["atr15"].to_numpy(dtype=float)
            deltas = g5["delta_pct"].to_numpy(dtype=float)
            times = g5["time"].to_numpy()

            taken5 = set()
            for i in range(4, len(g5) - 1):
                t = times[i]
                if t < "09:30" or t > "11:25":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 1.5 or deltas[i] > -10.0 or closes[i] >= opens[i]:
                    continue

                ep = opens[i + 1]

                def _check_reclaim(lvl_v, max_look=3):
                    if lvl_v <= 0 or closes[i] >= lvl_v:
                        return None
                    # Must have closed >= lvl_v on previous bar (or poked > lvl_v in last 1..max_look bars)
                    # and not already closed < lvl_v on a prior bar after the poke
                    w_hi = float(np.max(highs[max(0, i - max_look):i + 1]))
                    if w_hi <= lvl_v:
                        return None
                    # Require at least one prior bar in [i-max_look .. i-1] was > lvl_v (multi-bar reclaim)
                    if np.max(highs[max(0, i - max_look):i]) > lvl_v and closes[i - 1] >= lvl_v * 0.999:
                        return w_hi
                    return None

                def _run5(bname, sw_hi, r_mult):
                    if bname in taken5:
                        return
                    sl = sw_hi + 0.5 * atr
                    rp = (sl - ep) / ep
                    if not (0.003 <= rp <= 0.030):
                        return
                    tgt = ep - max(r_mult * (sl - ep), ep * 0.008)
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken5.add(bname)

                sw_pdh = _check_reclaim(pdh) if pdh_fresh else None
                sw_orb = _check_reclaim(orb_hi) if orb_hi > 0 else None
                sw_po = sw_pdh or sw_orb
                if sw_po:
                    _run5("1_5m_Reclaim_PDH_ORB_1.5R", sw_po, 1.5)
                    _run5("2_5m_Reclaim_PDH_ORB_2.0R", sw_po, 2.0)

                sw_3d = _check_reclaim(h3_max) if h3_fresh else None
                if sw_3d:
                    _run5("3_5m_Reclaim_3DHigh_1.5R", sw_3d, 1.5)

        # 15m Multi-Bar Reclaim (previous 1-2 15m bars above level -> current 15m red close below level)
        for d_str, g in df15.groupby("date"):
            if d_str not in d_map or len(g) < 18:
                continue
            pdh, h3_max = d_map[d_str]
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
            pdh_fresh = pdh > 0 and orb_hi < pdh
            h3_fresh = h3_max > 0 and orb_hi < h3_max

            taken15 = set()
            for i in range(2, len(g) - 1):
                t = times[i]
                if t < "09:30" or t > "11:15":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 1.5 or d5s[i] > -10.0 or closes[i] >= opens[i]:
                    continue
                ep = opens[i + 1]

                def _check15(lvl_v):
                    if lvl_v <= 0 or closes[i] >= lvl_v:
                        return None
                    w_hi = float(np.max(highs[max(0, i - 2):i + 1]))
                    if np.max(highs[max(0, i - 2):i]) > lvl_v and closes[i - 1] >= lvl_v * 0.999:
                        return w_hi
                    return None

                def _run15(bname, sw_hi, r_mult):
                    if bname in taken15:
                        return
                    sl = sw_hi + 0.5 * atr
                    rp = (sl - ep) / ep
                    if not (0.003 <= rp <= 0.030):
                        return
                    tgt = ep - max(r_mult * (sl - ep), ep * 0.008)
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken15.add(bname)

                sw15_po = (_check15(pdh) if pdh_fresh else None) or (_check15(orb_hi) if orb_hi > 0 else None)
                if sw15_po:
                    _run15("4_15m_Reclaim_PDH_ORB_1.5R", sw15_po, 1.5)
                sw15_3d = _check15(h3_max) if h3_fresh else None
                if sw15_3d:
                    _run15("5_15m_Reclaim_3DHigh_2.0R", sw15_3d, 2.0)

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        print(f"\n=== {name} ===")
        print(f"  TRAIN: n={st_tr['trades']:<4} ({st_tr['calls_per_day']:>4}/d) | WR={st_tr['wr']:>5.1f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+9,.0f}")
        print(f"  OOS  : n={st_os['trades']:<4} ({st_os['calls_per_day']:>4}/d) | WR={st_os['wr']:>5.1f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+9,.0f}")
        print(f"  ALL  : n={st_all['trades']:<4} ({st_all['calls_per_day']:>4}/d) | WR={st_all['wr']:>5.1f}% | PF={st_all['pf']:>4.2f} | E(R)={st_all['exp_r']:+.3f}")


if __name__ == "__main__":
    main()
