"""
scripts/ablate_v8_confluence_sweep.py
-------------------------------------
Tests V8 Master Plan: PDH + 15m ORB High Confluence Zone Sweep (SHORT) across 205 F&O stocks (577 days):
  - Confluence = abs(PDH - ORB_HI) / PDH <= threshold (0.3%, 0.5%, 0.8%, 1.0%)
  - Sweep = 15m (or 5m) bar sweeps above max(PDH, ORB_HI) or either level and closes below min(PDH, ORB_HI) / swept level
  - Compares Confluence vs Non-Confluence, 15m vs 5m, Wick >= 60% vs 70%, 1.5R vs 2.0R.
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
    print(f"Testing V8 PDH + 15m ORB High Confluence across {len(syms)} F&O stocks...")

    buckets = {
        "V8_15m_Conf0.5pct_W65_1.5R": [],
        "V8_15m_Conf0.8pct_W65_1.5R": [],
        "V8_15m_Conf0.8pct_W70_2.0R_OF": [],
        "V8_15m_Conf1.0pct_W65_1.5R": [],
        "V8_15m_NonConf_gt1.0pct_W65_1.5R": [],
        "V8_5m_Conf0.5pct_W70_1.5R_OF": [],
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
        daily["pdh"] = daily["high"].shift(1)
        pdh_map = {idx.strftime("%Y-%m-%d"): float(r["pdh"]) for idx, r in daily.iterrows() if math.isfinite(r["pdh"])}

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
        df5["rng"] = (df5["high"] - df5["low"]).replace(0, np.nan)
        df5["delta_pct"] = ((2.0 * (df5["close"] - df5["low"]) / df5["rng"]) - 1.0).fillna(0.0) * 100.0
        df5["vol20"] = df5["volume"].rolling(20).mean().shift(1)
        df5["date"] = df5.index.strftime("%Y-%m-%d")
        df5["time"] = df5.index.strftime("%H:%M")
        df5_delta_map = df5["delta_pct"].to_dict()

        atr15_by_date_time = {}
        orb_by_date = {}

        for d_str, g in df15.groupby("date"):
            if d_str not in pdh_map or len(g) < 18:
                continue
            pdh = pdh_map[d_str]
            all_dates.add(d_str)

            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            idx_ts = g.index
            n_bars = len(g)
            if times[0] != "09:15":
                continue
            orb_hi = highs[0]
            orb_by_date[d_str] = orb_hi
            dist_pct = abs(pdh - orb_hi) / pdh if pdh > 0 else 9.9
            zone_hi = max(pdh, orb_hi)
            zone_lo = min(pdh, orb_hi)
            for k in range(n_bars):
                atr15_by_date_time[(d_str, times[k])] = atrs[k]

            taken = set()
            for i in range(1, n_bars - 1):
                t = times[i]
                if t < "09:30" or t > "11:15":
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
                ep = opens[i + 1]
                sl = highs[i] + 0.5 * atr
                rp = (sl - ep) / ep
                if not (0.003 <= rp <= 0.025):
                    continue
                d5 = df5_delta_map.get(idx_ts[i] + pd.Timedelta("10min"), 0.0)

                def _try(bname, r_mult):
                    if bname in taken:
                        return
                    tgt = ep - max(r_mult * (sl - ep), ep * 0.008)
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken.add(bname)

                # Confluence sweep: bar sweeps above zone_lo (or zone_hi) and closes below zone_lo
                swept_zone = highs[i] > zone_lo and closes[i] < zone_lo
                if swept_zone and hi_w >= 0.65:
                    if dist_pct <= 0.005:
                        _try("V8_15m_Conf0.5pct_W65_1.5R", 1.5)
                    if dist_pct <= 0.008:
                        _try("V8_15m_Conf0.8pct_W65_1.5R", 1.5)
                        if hi_w >= 0.70 and d5 <= -10.0:
                            _try("V8_15m_Conf0.8pct_W70_2.0R_OF", 2.0)
                    if dist_pct <= 0.010:
                        _try("V8_15m_Conf1.0pct_W65_1.5R", 1.5)
                    if dist_pct > 0.010 and ((highs[i] > pdh and closes[i] < pdh) or (highs[i] > orb_hi and closes[i] < orb_hi)):
                        _try("V8_15m_NonConf_gt1.0pct_W65_1.5R", 1.5)

        # 5m Confluence test
        for d_str, g5 in df5.groupby("date"):
            if d_str not in pdh_map or d_str not in orb_by_date or len(g5) < 40:
                continue
            pdh = pdh_map[d_str]
            orb_hi = orb_by_date[d_str]
            dist_pct = abs(pdh - orb_hi) / pdh if pdh > 0 else 9.9
            if dist_pct > 0.005:
                continue
            zone_lo = min(pdh, orb_hi)

            opens = g5["open"].to_numpy(dtype=float)
            highs = g5["high"].to_numpy(dtype=float)
            lows = g5["low"].to_numpy(dtype=float)
            closes = g5["close"].to_numpy(dtype=float)
            vols = g5["volume"].to_numpy(dtype=float)
            vol20s = g5["vol20"].to_numpy(dtype=float)
            deltas = g5["delta_pct"].to_numpy(dtype=float)
            times = g5["time"].to_numpy()
            n_bars = len(g5)

            for i in range(3, n_bars - 1):
                t = times[i]
                if t < "09:30" or t > "11:25":
                    continue
                t15_key = f"{t[:3]}{int(t[3:5]) // 15 * 15:02d}"
                atr = atr15_by_date_time.get((d_str, t15_key), 0.0)
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 1.5 or deltas[i] > -10.0:
                    continue
                rng = highs[i] - lows[i]
                if rng <= 0:
                    continue
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng
                if highs[i] > zone_lo and closes[i] < zone_lo and hi_w >= 0.70:
                    ep = opens[i + 1]
                    sl = highs[i] + 0.5 * atr
                    rp = (sl - ep) / ep
                    if not (0.003 <= rp <= 0.025):
                        continue
                    tgt = ep - max(1.5 * (sl - ep), ep * 0.008)
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                    buckets["V8_5m_Conf0.5pct_W70_1.5R_OF"].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    break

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

    Path("data/ablate_v8_confluence_sweep.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
