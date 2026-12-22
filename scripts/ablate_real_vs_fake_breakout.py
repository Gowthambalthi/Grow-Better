"""
scripts/ablate_real_vs_fake_breakout.py
----------------------------------------
575-day backtest on 205 F&O stocks comparing:
  1. Real Breakout (LONG) on PDH / 3-Day High / 15m ORB High:
     - 15m (or 5m) bar breaks & closes strong ABOVE level (Body >= 50%, Upper Wick <= 25%, 5m Delta >= +10%, RVOL >= 2.0x)
  2. Fake Breakout (SHORT) on 3-Day High / PDH / 15m ORB High:
     - 15m bar pokes ABOVE level & closes BELOW (Upper Wick >= 65%, 5m Delta <= -10%, RVOL >= 1.5x)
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
    print(f"Backtesting Real Breakout vs Fake Breakout across {len(syms)} F&O stocks...")

    buckets = {
        "RealBO_15m_PDH_LONG_1.5R": [],
        "RealBO_15m_3DHigh_LONG_1.5R": [],
        "RealBO_15m_ORB_LONG_1.5R": [],
        "RealBO_15m_PDH_LONG_2.0R_OF": [],
        "FakeBO_15m_PDH_3D_ORB_SHORT_1.5R_OF": [],
        "FakeBO_15m_PDH_3D_ORB_SHORT_2.0R_OF": [],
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
            n_bars = len(g)
            orb_hi = highs[0] if times[0] == "09:15" else None

            taken = set()
            for i in range(1, n_bars - 1):
                t = times[i]
                if t < "09:30" or t > "11:15":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                rng = highs[i] - lows[i]
                if rng <= 0:
                    continue
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng
                body_r = abs(closes[i] - opens[i]) / rng
                ep = opens[i + 1]

                def _try(bname, side, r_mult):
                    if bname in taken:
                        return
                    sl = (lows[i] - 0.5 * atr) if side == "LONG" else (highs[i] + 0.5 * atr)
                    rp = abs(sl - ep) / ep
                    if not (0.003 <= rp <= 0.025):
                        return
                    tgt = (ep + max(r_mult * abs(sl - ep), ep * 0.008)) if side == "LONG" else (ep - max(r_mult * abs(sl - ep), ep * 0.008))
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, side, ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken.add(bname)

                # Real Breakout (LONG): close > open, strong body >= 50%, small upper wick <= 25%, RVOL >= 2.0x
                if vr >= 2.0 and closes[i] > opens[i] and body_r >= 0.50 and hi_w <= 0.25:
                    if opens[i] <= pdh and closes[i] > pdh:
                        _try("RealBO_15m_PDH_LONG_1.5R", "LONG", 1.5)
                        if d5s[i] >= 10.0:
                            _try("RealBO_15m_PDH_LONG_2.0R_OF", "LONG", 2.0)
                    if opens[i] <= h3_max and closes[i] > h3_max:
                        _try("RealBO_15m_3DHigh_LONG_1.5R", "LONG", 1.5)
                    if orb_hi is not None and opens[i] <= orb_hi and closes[i] > orb_hi:
                        _try("RealBO_15m_ORB_LONG_1.5R", "LONG", 1.5)

                # Fake Breakout (SHORT): sweep above any of PDH / 3D-High / ORB High and close below + Wick >= 65% + OF <= -10%
                if vr >= 1.5 and hi_w >= 0.65 and d5s[i] <= -10.0:
                    is_fake = (
                        (highs[i] > pdh and closes[i] < pdh)
                        or (highs[i] > h3_max and closes[i] < h3_max)
                        or (orb_hi is not None and highs[i] > orb_hi and closes[i] < orb_hi)
                    )
                    if is_fake:
                        _try("FakeBO_15m_PDH_3D_ORB_SHORT_1.5R_OF", "SHORT", 1.5)
                        _try("FakeBO_15m_PDH_3D_ORB_SHORT_2.0R_OF", "SHORT", 2.0)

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

    Path("data/ablate_real_vs_fake_breakout.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
