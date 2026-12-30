"""
scripts/backtest_doji_top_sweeps.py
------------------------------------
575-day backtest on 205 F&O stocks comparing:
  - V6 (PDH + ORB, W70, OF-10, 1.5R) WITHOUT Doji vs WITH Doji-at-top near level
  - V8 (Confluence <=0.8%, W70, OF-10, 2.0R) WITHOUT Doji vs WITH Doji-at-top near level
  - V9 (3-Day High, W70, OF-10, 2.0R) WITHOUT Doji vs WITH Doji-at-top near level
  - MTF 20D High (W65, OF-10, 2.0R) WITHOUT Doji vs WITH Doji-at-top near level
Doji-at-top near level: body <= 20% of range, high >= level * 0.997 (within 0.3% of or above level), close <= level * 1.001.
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
    print(f"Backtesting Doji-at-top impact across {len(syms)} F&O stocks (575 days)...")

    buckets = {
        "V6_Base": [], "V6_With_Doji": [],
        "V8_Base": [], "V8_With_Doji": [],
        "V9_Base": [], "V9_With_Doji": [],
        "MTF20D_Base": [], "MTF20D_With_Doji": [],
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
        daily["h20"] = daily["high"].rolling(20).max().shift(1)
        d_map = {}
        for idx, r in daily.iterrows():
            h1, h2, h3, h20 = float(r["h1"]), float(r["h2"]), float(r["h3"]), float(r["h20"])
            if math.isfinite(h1) and math.isfinite(h2) and math.isfinite(h3) and math.isfinite(h20):
                d_map[idx.strftime("%Y-%m-%d")] = (h1, max(h1, h2, h3), h20)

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
            pdh, h3_max, h20_max = d_map[d_str]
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
                body_r = abs(closes[i] - opens[i]) / rng
                is_doji = body_r <= 0.20

                ep = opens[i + 1]
                sl = highs[i] + 0.5 * atr
                rp = (sl - ep) / ep
                if not (0.003 <= rp <= 0.030):
                    continue

                def _try(bname, r_mult):
                    if bname in taken:
                        return
                    tgt = ep - max(r_mult * (sl - ep), ep * 0.008)
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken.add(bname)

                # V6 (PDH fresh or ORB)
                v6_lvl = pdh if (orb_hi < pdh and highs[i] >= pdh * 0.997) else orb_hi
                if highs[i] > v6_lvl and closes[i] < v6_lvl and hi_w >= 0.70:
                    _try("V6_Base", 1.5)
                    _try("V6_With_Doji", 1.5)
                elif is_doji and highs[i] >= v6_lvl * 0.997 and closes[i] <= v6_lvl * 1.001:
                    _try("V6_With_Doji", 1.5)

                # V8 (Confluence <= 0.8%)
                if abs(pdh - orb_hi) / pdh <= 0.008:
                    z_lo = min(pdh, orb_hi)
                    if highs[i] > z_lo and closes[i] < z_lo and hi_w >= 0.70:
                        _try("V8_Base", 2.0)
                        _try("V8_With_Doji", 2.0)
                    elif is_doji and highs[i] >= z_lo * 0.997 and closes[i] <= z_lo * 1.001:
                        _try("V8_With_Doji", 2.0)

                # V9 (3-Day High)
                if highs[i] > h3_max and closes[i] < h3_max and hi_w >= 0.70:
                    _try("V9_Base", 2.0)
                    _try("V9_With_Doji", 2.0)
                elif is_doji and highs[i] >= h3_max * 0.997 and closes[i] <= h3_max * 1.001:
                    _try("V9_With_Doji", 2.0)

                # MTF 20D High
                if highs[i] > h20_max and closes[i] < h20_max and hi_w >= 0.65:
                    _try("MTF20D_Base", 2.0)
                    _try("MTF20D_With_Doji", 2.0)
                elif is_doji and highs[i] >= h20_max * 0.997 and closes[i] <= h20_max * 1.001:
                    _try("MTF20D_With_Doji", 2.0)

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    for pair in [("V6_Base", "V6_With_Doji"), ("V8_Base", "V8_With_Doji"), ("V9_Base", "V9_With_Doji"), ("MTF20D_Base", "MTF20D_With_Doji")]:
        b_n = len(buckets[pair[0]])
        d_n = len(buckets[pair[1]])
        print(f"\n=== {pair[0]} -> {pair[1]} (Trades: {b_n} -> {d_n}, +{d_n - b_n} / +{((d_n - b_n) / max(b_n,1) * 100):.1f}%) ===")
        for name in pair:
            tr = buckets[name]
            trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
            oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
            st_tr = calc_stats(trn, trn_days, "TRAIN")
            st_os = calc_stats(oos, oos_days, "OOS")
            st_all = calc_stats(tr, len(all_dates), "ALL")
            print(f"  {name:<16}: n={st_all['trades']:<4} | Train WR={st_tr['wr']:>5.1f}% PF={st_tr['pf']:>4.2f} | OOS WR={st_os['wr']:>5.1f}% PF={st_os['pf']:>4.2f} | ALL WR={st_all['wr']:>5.1f}% PF={st_all['pf']:>4.2f} Net=₹{st_all['total_pnl']:>+8,.0f}")


if __name__ == "__main__":
    main()
