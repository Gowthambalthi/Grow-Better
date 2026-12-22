"""
scripts/ablate_5m_real_breakout_sip.py
--------------------------------------
575-day backtest on 205 F&O stocks testing 5m Real Breakout (LONG) "Stocks in Play" variants:
  1. 5m ORB High break (09:20-09:45), Above VWAP, Body >= 50%, Wick <= 25%, Delta >= +10%, RVOL >= 2.0x vs 3.0x, 1.0R vs 1.5R
  2. 5m PDH break (09:20-10:30), Above VWAP, RVOL >= 3.0x
  3. 5m 3-Day High / Multi-Touch EQH (<= 0.5%) break (09:20-11:00), Above VWAP, RVOL >= 2.0x vs 3.0x
  4. Overnight Gap +1.0%..+5.0% + 5m ORB High break (09:20-09:45), Above VWAP, RVOL >= 2.5x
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
    print(f"Backtesting 5m Stocks-in-Play Real Breakouts across {len(syms)} F&O stocks...")

    buckets = {
        "1_5m_ORB_RVOL2_1.5R": [],
        "2_5m_ORB_RVOL3_1.5R": [],
        "3_5m_ORB_RVOL3_1.0R": [],
        "4_5m_PDH_RVOL3_1.5R": [],
        "5_5m_3D_EQH_RVOL2_1.5R": [],
        "6_5m_3D_EQH_RVOL3_1.5R": [],
        "7_5m_Gap1to5_ORB_RVOL2.5_1.5R": [],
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
                pairs = [(h1, h2), (h1, h3), (h2, h3)]
                eqh = [max(a, b) for a, b in pairs if max(a, b) > 0 and abs(a - b) / max(a, b) <= 0.005]
                d_map[idx.strftime("%Y-%m-%d")] = (h1, max(h1, h2, h3), max(eqh) if eqh else None, pc)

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

        for d_str, g in df5.groupby("date"):
            if d_str not in d_map or len(g) < 40:
                continue
            pdh, h3_max, eqh_lvl, prev_close = d_map[d_str]
            all_dates.add(d_str)

            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr15"].to_numpy(dtype=float)
            deltas = g["delta_pct"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            n_bars = len(g)
            if times[0] != "09:15":
                continue
            orb5_hi = highs[0]
            gap_pct = (opens[0] - prev_close) / prev_close

            tp = (highs + lows + closes) / 3.0
            cum_pv = np.cumsum(tp * vols)
            cum_v = np.cumsum(vols)

            taken = set()
            for i in range(1, n_bars - 1):
                t = times[i]
                if t < "09:20" or t > "11:00":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 2.0:
                    continue
                rng = highs[i] - lows[i]
                if rng <= 0:
                    continue
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng
                body_r = abs(closes[i] - opens[i]) / rng
                vwap = cum_pv[i] / cum_v[i] if cum_v[i] > 0 else closes[i]
                if not (closes[i] > opens[i] and body_r >= 0.50 and hi_w <= 0.25 and deltas[i] >= 10.0 and closes[i] > vwap):
                    continue

                ep = opens[i + 1]
                sl = lows[i] - 0.5 * (atr / 3.0)
                rp = (ep - sl) / ep
                if not (0.003 <= rp <= 0.025):
                    continue

                def _try(bname, r_mult):
                    if bname in taken:
                        return
                    tgt = ep + max(r_mult * (ep - sl), ep * 0.006)
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "LONG", ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken.add(bname)

                if t <= "09:45" and opens[i] <= orb5_hi and closes[i] > orb5_hi:
                    _try("1_5m_ORB_RVOL2_1.5R", 1.5)
                    if vr >= 3.0:
                        _try("2_5m_ORB_RVOL3_1.5R", 1.5)
                        _try("3_5m_ORB_RVOL3_1.0R", 1.0)
                    if 0.010 <= gap_pct <= 0.050 and vr >= 2.5:
                        _try("7_5m_Gap1to5_ORB_RVOL2.5_1.5R", 1.5)

                if t <= "10:30" and vr >= 3.0 and opens[i] <= pdh and closes[i] > pdh:
                    _try("4_5m_PDH_RVOL3_1.5R", 1.5)

                lvl_multi = eqh_lvl if eqh_lvl is not None else h3_max
                if opens[i] <= lvl_multi and closes[i] > lvl_multi:
                    _try("5_5m_3D_EQH_RVOL2_1.5R", 1.5)
                    if vr >= 3.0:
                        _try("6_5m_3D_EQH_RVOL3_1.5R", 1.5)

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"F&O Days: {len(all_dates)} (Train: {trn_days}, OOS: {oos_days})")

    out = {}
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        out[name] = {"train": st_tr, "oos": st_os, "all": st_all}
        print(f"\n=== {name} ===")
        print(f"  TRAIN: n={st_tr['trades']:<4} ({st_tr['calls_per_day']:>4}/d) | WR={st_tr['wr']:>5.1f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+9,.0f}")
        print(f"  OOS  : n={st_os['trades']:<4} ({st_os['calls_per_day']:>4}/d) | WR={st_os['wr']:>5.1f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+9,.0f}")
        print(f"  ALL  : n={st_all['trades']:<4} ({st_all['calls_per_day']:>4}/d) | WR={st_all['wr']:>5.1f}% | PF={st_all['pf']:>4.2f} | Net=₹{st_all['total_pnl']:>+9,.0f} | E(R)={st_all['exp_r']:+.3f}")

    Path("data/ablate_5m_real_breakout_sip.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
