"""
scripts/search_wr60_pf2_intraday.py
-------------------------------------
Searches 577-day F&O intraday data (205 stocks) for strategies achieving:
  Win Rate >= 60% AND Profit Factor >= 2.0 in BOTH Train and OOS.
Tests:
  1. V8 Confluence + High RVOL (>=2.0/2.5) + Wick >= 75% + 1.3R/1.5R (+ BE trail)
  2. V9 3D-High + High RVOL (>=2.0/2.5) + Wick >= 75% + 1.3R/1.5R (+ BE trail)
  3. Gap-Up + 5m ORB Stocks in Play (Gap +1.5..4%, RVOL >= 3.0x, + BE trail)
  4. Morning PDH Sweep -> VWAP Breakdown SHORT (double confirmation)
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


def sim_trade_be(opens, highs, lows, closes, times, start_idx, side, ep, sl, tgt, be_trigger_r=None):
    n = len(opens)
    risk = abs(ep - sl)
    cur_sl = sl
    be_armed = False
    ex = None
    for j in range(start_idx, n):
        if side == "SHORT":
            if opens[j] >= cur_sl: ex = opens[j]; break
            if highs[j] >= cur_sl: ex = cur_sl; break
            if opens[j] <= tgt: ex = opens[j]; break
            if lows[j] <= tgt: ex = tgt; break
            if be_trigger_r and not be_armed and lows[j] <= ep - be_trigger_r * risk:
                cur_sl = ep
                be_armed = True
        else:
            if opens[j] <= cur_sl: ex = opens[j]; break
            if lows[j] <= cur_sl: ex = cur_sl; break
            if opens[j] >= tgt: ex = opens[j]; break
            if highs[j] >= tgt: ex = tgt; break
            if be_trigger_r and not be_armed and highs[j] >= ep + be_trigger_r * risk:
                cur_sl = ep
                be_armed = True
        if times[j] >= "15:15":
            ex = closes[j]; break
    if ex is None:
        ex = closes[-1]
    ret = ((ep - ex) / ep if side == "SHORT" else (ex - ep) / ep) - MIS_COST
    return ret


def main():
    fno_set = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
    d1m = Path("data/ohlcv_1m_full")
    syms = sorted([s for s in fno_set if (d1m / f"{s}.json").exists()])
    print(f"Searching Intraday WR>=60% & PF>=2.0 across {len(syms)} F&O stocks (577 days)...")

    buckets = {
        "A_V8_Conf0.8_RVOL2_W75_1.5R_BE0.8": [],
        "B_V9_3D_RVOL2_W75_1.5R_BE0.8": [],
        "C_V9_3D_RVOL2.5_W75_2.0R_BE1.0": [],
        "D_V8orV9_RVOL2.5_W75_1.5R_BE0.8": [],
        "E_Gap1.5to4_5mORB_RVOL3_1.5R_BE0.8": [],
        "F_PDH_Sweep_then_VWAP_Break_1.5R": [],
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
            pdh, h3_max, pc_day = d_map[d_str]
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
            tp = (highs + lows + closes) / 3.0
            cum_pv = np.cumsum(tp * vols)
            cum_v = np.cumsum(vols)

            swept_pdh_flag = False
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
                if rng <= 0:
                    continue
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng
                vwap = cum_pv[i] / cum_v[i] if cum_v[i] > 0 else closes[i]
                ep = opens[i + 1]
                sl = highs[i] + 0.5 * atr
                rp = (sl - ep) / ep
                if not (0.003 <= rp <= 0.025):
                    continue

                if highs[i] > pdh and closes[i] < pdh:
                    swept_pdh_flag = True

                def _run(bname, r_mult, be_r):
                    if bname in taken:
                        return
                    tgt = ep - max(r_mult * (sl - ep), ep * 0.008)
                    ret = sim_trade_be(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, be_r)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken.add(bname)

                if vr >= 2.0 and hi_w >= 0.75 and d5s[i] <= -10.0:
                    if abs(pdh - orb_hi) / pdh <= 0.008 and highs[i] > min(pdh, orb_hi) and closes[i] < min(pdh, orb_hi):
                        _run("A_V8_Conf0.8_RVOL2_W75_1.5R_BE0.8", 1.5, 0.8)
                        if vr >= 2.5:
                            _run("D_V8orV9_RVOL2.5_W75_1.5R_BE0.8", 1.5, 0.8)
                    if highs[i] > h3_max and closes[i] < h3_max:
                        _run("B_V9_3D_RVOL2_W75_1.5R_BE0.8", 1.5, 0.8)
                        if vr >= 2.5:
                            _run("C_V9_3D_RVOL2.5_W75_2.0R_BE1.0", 2.0, 1.0)
                            _run("D_V8orV9_RVOL2.5_W75_1.5R_BE0.8", 1.5, 0.8)

                if swept_pdh_flag and vr >= 1.5 and opens[i] >= vwap and closes[i] < vwap and d5s[i] <= -15.0:
                    _run("F_PDH_Sweep_then_VWAP_Break_1.5R", 1.5, 0.8)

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
            if not (0.015 <= gap_pct <= 0.040):
                continue
            orb5_hi = highs[0]
            tp = (highs + lows + closes) / 3.0
            cum_pv = np.cumsum(tp * vols)
            cum_v = np.cumsum(vols)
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
                if vr >= 3.0 and closes[i] > opens[i] and body_r >= 0.50 and hi_w <= 0.25 and deltas[i] >= 10.0 and closes[i] > vwap and opens[i] <= orb5_hi and closes[i] > orb5_hi:
                    ep = opens[i + 1]
                    sl = lows[i] - 0.5 * (atr / 3.0)
                    rp = (ep - sl) / ep
                    if 0.003 <= rp <= 0.025:
                        tgt = ep + max(1.5 * (ep - sl), ep * 0.006)
                        ret = sim_trade_be(opens, highs, lows, closes, times, i + 1, "LONG", ep, sl, tgt, 0.8)
                        buckets["E_Gap1.5to4_5mORB_RVOL3_1.5R_BE0.8"].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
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
