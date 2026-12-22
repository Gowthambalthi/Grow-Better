"""
scripts/ablate_5m_3d_consol_choch_breakout.py
---------------------------------------------
575-day backtest on 205 F&O stocks testing the user's 5m intraday breakout:
  - Past 3 to 4 trading days on 5m chart:
    * Price touches the same resistance ceiling >= 3 distinct times (within 0.4% of ceiling, >= 6 bars apart)
    * CHoCH: recent 5m swing low is higher than prior swing low (bullish structure shift)
    * Breakout: 5m candle closes > ceiling with Body >= 50%, Wick <= 25%, RVOL >= 1.5x / 2.0x (+ Above VWAP, Delta >= +10%)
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
    print(f"Testing 5m 3-4 Day Consolidation + 3-Touch + CHoCH Breakout across {len(syms)} F&O stocks...")

    buckets = {
        "1_5m_3D_3Touch_Vol1.5_1.5R": [],
        "2_5m_3D_3Touch_CHoCH_Vol1.5_OF_1.5R": [],
        "3_5m_3D_3Touch_CHoCH_Vol2.0_VWAP_1.5R": [],
        "4_5m_3D_Tight4pct_3Touch_CHoCH_Vol2.0_2.0R": [],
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

        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last"
        }).dropna(subset=["open", "close"])
        pc15 = df15["close"].shift(1)
        tr15 = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc15).abs(), (df15["low"] - pc15).abs()))
        df15["atr14"] = tr15.rolling(14).mean()
        atr15_map = df15["atr14"].to_dict()

        df5 = df1.resample("5min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        df5["rng"] = (df5["high"] - df5["low"]).replace(0, np.nan)
        df5["delta_pct"] = ((2.0 * (df5["close"] - df5["low"]) / df5["rng"]) - 1.0).fillna(0.0) * 100.0
        df5["vol20"] = df5["volume"].rolling(20).mean().shift(1)
        df5["date"] = df5.index.strftime("%Y-%m-%d")
        df5["time"] = df5.index.strftime("%H:%M")
        df5["atr15"] = df5.index.floor("15min").map(atr15_map)

        # Rolling 3-4 day window = ~260 five-minute bars (75 bars/day * 3.5 days)
        opens = df5["open"].to_numpy(dtype=float)
        highs = df5["high"].to_numpy(dtype=float)
        lows = df5["low"].to_numpy(dtype=float)
        closes = df5["close"].to_numpy(dtype=float)
        vols = df5["volume"].to_numpy(dtype=float)
        vol20s = df5["vol20"].to_numpy(dtype=float)
        atrs = df5["atr15"].to_numpy(dtype=float)
        deltas = df5["delta_pct"].to_numpy(dtype=float)
        dates = df5["date"].to_numpy()
        times = df5["time"].to_numpy()
        n = len(df5)

        # Group indices by date for fast simulation
        day_slices = {}
        cur_d, st_i = None, 0
        for idx in range(n):
            if dates[idx] != cur_d:
                if cur_d is not None:
                    day_slices[cur_d] = (st_i, idx)
                cur_d, st_i = dates[idx], idx
        if cur_d is not None:
            day_slices[cur_d] = (st_i, n)

        for d_str, (s_i, e_i) in day_slices.items():
            if s_i < 260 or (e_i - s_i) < 30:
                continue
            all_dates.add(d_str)
            d_opens = opens[s_i:e_i]
            d_highs = highs[s_i:e_i]
            d_lows = lows[s_i:e_i]
            d_closes = closes[s_i:e_i]
            d_vols = vols[s_i:e_i]
            d_times = times[s_i:e_i]

            tp = (d_highs + d_lows + d_closes) / 3.0
            cum_pv = np.cumsum(tp * d_vols)
            cum_v = np.cumsum(d_vols)

            taken = set()
            for k in range(1, (e_i - s_i) - 1):
                i = s_i + k
                t = times[i]
                if t < "09:20" or t > "14:30":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 1.5:
                    continue
                rng = highs[i] - lows[i]
                if rng <= 0:
                    continue
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng
                body_r = abs(closes[i] - opens[i]) / rng
                if not (closes[i] > opens[i] and body_r >= 0.50 and hi_w <= 0.25):
                    continue

                # 3-4 day consolidation ceiling up to i-1 (260 bars)
                w0 = i - 260
                ceil = float(np.max(highs[w0:i]))
                floor = float(np.min(lows[w0:i]))
                if ceil <= 0 or not (opens[i] <= ceil and closes[i] > ceil):
                    continue

                # Count distinct touches within 0.4% of ceiling (>= 6 bars apart)
                touches = 0
                last_t = -20
                for m in range(w0, i):
                    if highs[m] >= ceil * 0.996:
                        if m - last_t >= 6:
                            touches += 1
                        last_t = m
                if touches < 3:
                    continue

                # CHoCH proxy: recent 12-bar low > prior 24-bar low (higher low structure shift)
                choch_ok = float(np.min(lows[i - 12:i])) > float(np.min(lows[i - 36:i - 12]))
                vwap = cum_pv[k] / cum_v[k] if cum_v[k] > 0 else closes[i]

                ep = opens[i + 1]
                sl = lows[i] - 0.5 * (atr / 3.0)
                rp = (ep - sl) / ep
                if not (0.003 <= rp <= 0.025):
                    continue

                def _try(bname, r_mult):
                    if bname in taken:
                        return
                    tgt = ep + max(r_mult * (ep - sl), ep * 0.008)
                    ret, _ = simulate_15m_trade(d_opens, d_highs, d_lows, d_closes, d_times, k + 1, "LONG", ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken.add(bname)

                _try("1_5m_3D_3Touch_Vol1.5_1.5R", 1.5)
                if choch_ok and deltas[i] >= 10.0:
                    _try("2_5m_3D_3Touch_CHoCH_Vol1.5_OF_1.5R", 1.5)
                    if vr >= 2.0 and closes[i] > vwap:
                        _try("3_5m_3D_3Touch_CHoCH_Vol2.0_VWAP_1.5R", 1.5)
                        if (ceil - floor) / ceil <= 0.04:
                            _try("4_5m_3D_Tight4pct_3Touch_CHoCH_Vol2.0_2.0R", 2.0)

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"F&O Days: {len(all_dates)} (Train: {trn_days}, OOS: {oos_days})")

    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        print(f"\n=== {name} ===")
        print(f"  TRAIN: n={st_tr['trades']:<4} | WR={st_tr['wr']:>5.1f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+9,.0f}")
        print(f"  OOS  : n={st_os['trades']:<4} | WR={st_os['wr']:>5.1f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+9,.0f}")
        print(f"  ALL  : n={st_all['trades']:<4} | WR={st_all['wr']:>5.1f}% | PF={st_all['pf']:>4.2f} | Net=₹{st_all['total_pnl']:>+9,.0f} | E(R)={st_all['exp_r']:+.3f}")


if __name__ == "__main__":
    main()
