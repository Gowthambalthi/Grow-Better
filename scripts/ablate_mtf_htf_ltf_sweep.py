"""
scripts/ablate_mtf_htf_ltf_sweep.py
-----------------------------------
577-day backtest on 205 F&O stocks testing Multi-Timeframe (MTF) Liquidity Sweeps:
  - Higher Timeframe (HTF): Daily 10D High/Low, Daily 20D High, Daily Multi-Touch High (2+ touches in 15d), 1H Swing High
  - Lower Timeframe (LTF): 15m vs 5m sweep candle + 5m Delta confirmation (09:30-11:30 IST).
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
    print(f"Backtesting MTF (HTF Level + 15m/5m Sweep) across {len(syms)} F&O stocks...")

    buckets = {
        "1_MTF_10DHigh_15m_SHORT_1.5R": [],
        "2_MTF_10DHigh_15m_SHORT_2.0R": [],
        "3_MTF_10DLow_15m_LONG_1.5R": [],
        "4_MTF_20DHigh_15m_SHORT_2.0R": [],
        "5_MTF_Daily2Touch_15m_SHORT_2.0R": [],
        "6_MTF_10DHigh_5m_SHORT_1.5R": [],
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

        daily = df1.resample("1D").agg({"high": "max", "low": "min"}).dropna()
        daily["h10"] = daily["high"].rolling(10).max().shift(1)
        daily["l10"] = daily["low"].rolling(10).min().shift(1)
        daily["h20"] = daily["high"].rolling(20).max().shift(1)

        # Daily 2+ touches within 0.5% of 15D high
        d_highs = daily["high"].to_numpy(dtype=float)
        d_idx = daily.index.strftime("%Y-%m-%d").to_numpy()
        d_map = {}
        for k in range(20, len(daily)):
            h10, l10, h20 = float(daily["h10"].iloc[k]), float(daily["l10"].iloc[k]), float(daily["h20"].iloc[k])
            if not (math.isfinite(h10) and math.isfinite(l10) and math.isfinite(h20)):
                continue
            w_hi = d_highs[max(0, k - 15):k]
            c15 = float(np.max(w_hi))
            touches = int(np.sum(w_hi >= c15 * 0.995))
            d_map[d_idx[k]] = (h10, l10, h20, c15 if touches >= 2 else None)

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
            h10, l10, h20, c2t = d_map[d_str]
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

            taken = set()
            for i in range(1, len(g) - 1):
                t = times[i]
                if t < "09:30" or t > "11:15":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                rng = highs[i] - lows[i]
                if rng <= 0 or vr < 1.5:
                    continue
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng
                lo_w = (min(opens[i], closes[i]) - lows[i]) / rng
                ep = opens[i + 1]

                def _try(bname, side, r_mult):
                    if bname in taken:
                        return
                    sl = (highs[i] + 0.5 * atr) if side == "SHORT" else (lows[i] - 0.5 * atr)
                    rp = abs(sl - ep) / ep
                    if not (0.003 <= rp <= 0.025):
                        return
                    tgt = (ep - max(r_mult * abs(sl - ep), ep * 0.008)) if side == "SHORT" else (ep + max(r_mult * abs(sl - ep), ep * 0.008))
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, side, ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken.add(bname)

                if hi_w >= 0.65 and d5s[i] <= -10.0:
                    if highs[i] > h10 and closes[i] < h10:
                        _try("1_MTF_10DHigh_15m_SHORT_1.5R", "SHORT", 1.5)
                        _try("2_MTF_10DHigh_15m_SHORT_2.0R", "SHORT", 2.0)
                    if highs[i] > h20 and closes[i] < h20:
                        _try("4_MTF_20DHigh_15m_SHORT_2.0R", "SHORT", 2.0)
                    if c2t is not None and highs[i] > c2t and closes[i] < c2t:
                        _try("5_MTF_Daily2Touch_15m_SHORT_2.0R", "SHORT", 2.0)

                if lo_w >= 0.65 and d5s[i] >= 10.0 and lows[i] < l10 and closes[i] > l10:
                    _try("3_MTF_10DLow_15m_LONG_1.5R", "LONG", 1.5)

        for d_str, g5 in df5.groupby("date"):
            if d_str not in d_map or len(g5) < 40:
                continue
            h10, _, _, _ = d_map[d_str]
            opens = g5["open"].to_numpy(dtype=float)
            highs = g5["high"].to_numpy(dtype=float)
            lows = g5["low"].to_numpy(dtype=float)
            closes = g5["close"].to_numpy(dtype=float)
            vols = g5["volume"].to_numpy(dtype=float)
            vol20s = g5["vol20"].to_numpy(dtype=float)
            atrs = g5["atr15"].to_numpy(dtype=float)
            deltas = g5["delta_pct"].to_numpy(dtype=float)
            times = g5["time"].to_numpy()
            for i in range(3, len(g5) - 1):
                t = times[i]
                if t < "09:30" or t > "11:25":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                rng = highs[i] - lows[i]
                if rng <= 0 or vr < 1.5 or deltas[i] > -10.0:
                    continue
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng
                if hi_w >= 0.70 and highs[i] > h10 and closes[i] < h10:
                    ep = opens[i + 1]
                    sl = highs[i] + 0.5 * atr
                    rp = (sl - ep) / ep
                    if 0.003 <= rp <= 0.025:
                        tgt = ep - max(1.5 * (sl - ep), ep * 0.008)
                        ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                        buckets["6_MTF_10DHigh_5m_SHORT_1.5R"].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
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
        print(f"  TRAIN: n={st_tr['trades']:<4} ({st_tr['calls_per_day']:>4}/d) | WR={st_tr['wr']:>5.1f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+9,.0f}")
        print(f"  OOS  : n={st_os['trades']:<4} ({st_os['calls_per_day']:>4}/d) | WR={st_os['wr']:>5.1f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+9,.0f}")
        print(f"  ALL  : n={st_all['trades']:<4} ({st_all['calls_per_day']:>4}/d) | WR={st_all['wr']:>5.1f}% | PF={st_all['pf']:>4.2f} | E(R)={st_all['exp_r']:+.3f}")


if __name__ == "__main__":
    main()
