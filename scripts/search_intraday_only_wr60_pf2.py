"""
scripts/search_intraday_only_wr60_pf2.py
----------------------------------------
Searches pure intraday (09:30 - 14:30 IST, NO 09:15 gap-open entries) across 205 F&O stocks (577 days)
for strategies hitting WR >= 60% AND PF >= 2.0 in BOTH Train & OOS:
  1. 15m Oversold Flush Bounce LONG: down >= 2.5% from open, 15m RSI(2) < 10, RVOL >= 2.0x, lo_w >= 50% & delta >= +10%, SL 1.0*ATR, Target 1.2R
  2. 15m Overbought Spike Fade SHORT: up >= 2.5% from open, 15m RSI(2) > 90, RVOL >= 2.0x, hi_w >= 50% & delta <= -10%, SL 1.0*ATR, Target 1.2R
  3. 15m 3-Red-Bar Flush < -1.5% below VWAP + Bullish Reversal (LONG to VWAP, 1.0*ATR SL)
  4. 15m 3-Green-Bar Spike > +1.5% above VWAP + Bearish Reversal (SHORT to VWAP, 1.0*ATR SL)
  5. V9 3D-High + Wick >= 75% + RVOL >= 2.0x + 5m Delta <= -20% + 1.0*ATR SL + 1.0R Target
  6. Gap +1.5..4% + 5m ORB (09:20-09:35) + RVOL >= 3.0x + 1.2*ATR5 SL + 1.1R Target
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


def rsi_wilder(close: np.ndarray, period: int = 2) -> np.ndarray:
    n = len(close)
    out = np.full(n, np.nan)
    if n <= period:
        return out
    diff = np.diff(close)
    up = np.maximum(diff, 0.0)
    dn = np.maximum(-diff, 0.0)
    au = np.mean(up[:period])
    ad = np.mean(dn[:period])
    out[period] = 100.0 if ad == 0 else 100.0 - 100.0 / (1.0 + au / ad)
    for i in range(period, len(diff)):
        au = (au * (period - 1) + up[i]) / period
        ad = (ad * (period - 1) + dn[i]) / period
        out[i + 1] = 100.0 if ad == 0 else 100.0 - 100.0 / (1.0 + au / ad)
    return out


def main():
    fno_set = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
    d1m = Path("data/ohlcv_1m_full")
    syms = sorted([s for s in fno_set if (d1m / f"{s}.json").exists()])
    print(f"Searching Pure Intraday WR>=60% & PF>=2.0 across {len(syms)} F&O stocks...")

    buckets = {
        "1_15m_FlushDown2.5_RSI2lt10_LONG_1.2R": [],
        "2_15m_SpikeUp2.5_RSI2gt90_SHORT_1.2R": [],
        "3_15m_3Red_BelowVWAP1.5_LONG_toVWAP": [],
        "4_15m_3Green_AboveVWAP1.5_SHORT_toVWAP": [],
        "5_V9_3D_W75_D20_SL1ATR_1.0R": [],
        "6_Gap1.5to4_5mORB_0935_RVOL3_SL1.2ATR_1.1R": [],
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
        df15["rsi2"] = rsi_wilder(df15["close"].to_numpy(dtype=float), 2)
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
            rsi2s = g["rsi2"].to_numpy(dtype=float)
            d5s = g["d5"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            if times[0] != "09:15":
                continue
            day_open = opens[0]
            tp = (highs + lows + closes) / 3.0
            cum_pv = np.cumsum(tp * vols)
            cum_v = np.cumsum(vols)

            taken = set()
            for i in range(3, len(g) - 1):
                t = times[i]
                if t < "09:30" or t > "14:15":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0 or not math.isfinite(rsi2s[i]):
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                rng = highs[i] - lows[i]
                if rng <= 0:
                    continue
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng
                lo_w = (min(opens[i], closes[i]) - lows[i]) / rng
                vwap = cum_pv[i] / cum_v[i] if cum_v[i] > 0 else closes[i]
                ep = opens[i + 1]
                chg_open = (closes[i] - day_open) / day_open

                def _book(bname, side, sl, tgt):
                    if bname in taken:
                        return
                    rp = abs(ep - sl) / ep
                    if not (0.004 <= rp <= 0.035):
                        return
                    if (side == "LONG" and (sl >= ep or tgt <= ep)) or (side == "SHORT" and (sl <= ep or tgt >= ep)):
                        return
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, side, ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken.add(bname)

                if vr >= 2.0:
                    if chg_open <= -0.025 and rsi2s[i] < 10.0 and lo_w >= 0.50 and d5s[i] >= 10.0:
                        sl = lows[i] - 1.0 * atr
                        _book("1_15m_FlushDown2.5_RSI2lt10_LONG_1.2R", "LONG", sl, ep + 1.2 * (ep - sl))
                    if chg_open >= 0.025 and rsi2s[i] > 90.0 and hi_w >= 0.50 and d5s[i] <= -10.0:
                        sl = highs[i] + 1.0 * atr
                        _book("2_15m_SpikeUp2.5_RSI2gt90_SHORT_1.2R", "SHORT", sl, ep - 1.2 * (sl - ep))

                    if t <= "11:30" and hi_w >= 0.75 and d5s[i] <= -20.0 and highs[i] > h3_max and closes[i] < h3_max:
                        sl = highs[i] + 1.0 * atr
                        _book("5_V9_3D_W75_D20_SL1ATR_1.0R", "SHORT", sl, ep - 1.0 * (sl - ep))

                if vr >= 1.5 and vwap > 0:
                    vw_dist = (closes[i] - vwap) / vwap
                    three_red = closes[i - 1] < opens[i - 1] and closes[i - 2] < opens[i - 2]
                    three_grn = closes[i - 1] > opens[i - 1] and closes[i - 2] > opens[i - 2]
                    if three_red and vw_dist <= -0.015 and closes[i] > opens[i] and d5s[i] >= 10.0:
                        _book("3_15m_3Red_BelowVWAP1.5_LONG_toVWAP", "LONG", lows[i] - 1.0 * atr, vwap)
                    if three_grn and vw_dist >= 0.015 and closes[i] < opens[i] and d5s[i] <= -10.0:
                        _book("4_15m_3Green_AboveVWAP1.5_SHORT_toVWAP", "SHORT", highs[i] + 1.0 * atr, vwap)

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
            for i in range(1, min(len(g5) - 1, 5)):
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
                    sl = lows[i] - 1.2 * (atr / 3.0)
                    rp = (ep - sl) / ep
                    if 0.003 <= rp <= 0.030:
                        ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "LONG", ep, sl, ep + 1.1 * (ep - sl), rp)
                        buckets["6_Gap1.5to4_5mORB_0935_RVOL3_SL1.2ATR_1.1R"].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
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
