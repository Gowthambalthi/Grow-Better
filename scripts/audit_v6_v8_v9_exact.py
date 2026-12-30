"""
scripts/audit_v6_v8_v9_exact.py
-------------------------------
Exact apples-to-apples re-backtest of V6, V8, V9, and MTF 20D High Sweep
across 205 F&O stocks (577 days: Train < 2025-09-01 vs OOS >= 2025-09-01),
comparing:
  - Morning-only (09:30-11:30) vs All-day (09:30-14:45, as currently coded live!)
  - Strict true sweep (h > lvl and c < lvl and hi_w >= 0.70)
    vs Live _is_top_sweep_or_doji (h >= lvl*0.9980 and c <= lvl and (hi_w>=0.70 or (body<=0.25 and hi_w>=0.35)))
"""

import json
import math
import sys
import time
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))

from backtest_scalping_5m_100stocks import CAP_PER_TRADE, TRAIN_CUTOFF, calc_stats
from backtest_15m_sweep_orb_upgrade import simulate_15m_trade


def is_top_sweep_or_doji(o, h, l, c, lvl, min_wick=0.70, near_pct=0.0020):
    if lvl <= 0:
        return False
    rng = h - l
    if rng <= 0:
        return False
    hi_w = (h - max(o, c)) / rng
    body_r = abs(c - o) / rng
    at_or_near_top = h >= lvl * (1.0 - near_pct) and c <= lvl
    return at_or_near_top and (hi_w >= min_wick or (body_r <= 0.25 and hi_w >= 0.35))


def is_strict_sweep(o, h, l, c, lvl, min_wick=0.70):
    if lvl <= 0:
        return False
    rng = h - l
    if rng <= 0:
        return False
    hi_w = (h - max(o, c)) / rng
    return h > lvl and c < lvl and hi_w >= min_wick


def main():
    t0 = time.time()
    fno_set = sorted({str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])})
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in fno_set if (d1m / f"{s}.json").exists()]
    print(f"Auditing exact V6, V8, V9, and MTF 20D rules across {len(syms)} F&O stocks...")

    keys = [
        # V6 (PDH/ORB, W70, 5mD<=-10, 1.5R, NF)
        "V6_STRICT_Morning_1.5R",
        "V6_STRICT_AllDay_1.5R",
        "V6_LIVE_DOJI_AllDay_1.5R",
        # V5 (PDH/ORB, W70, 5mD<=-10, 2.0R, No NF)
        "V5_STRICT_Morning_2.0R",
        "V5_STRICT_AllDay_2.0R",
        # V8 (PDH & ORB within 0.8%, W70, 5mD<=-10, 2.0R)
        "V8_STRICT_Morning_2.0R",
        "V8_STRICT_AllDay_2.0R",
        "V8_LIVE_DOJI_AllDay_2.0R",
        # V9 (3D High, W70, 5mD<=-10, 2.0R)
        "V9_STRICT_Morning_NoNF_2.0R",
        "V9_STRICT_AllDay_NoNF_2.0R",
        "V9_STRICT_Morning_NF_2.0R",
        "V9_LIVE_DOJI_AllDay_NF_2.0R",
        # MTF 20D High
        "MTF20D_STRICT_Morning_2.0R",
        "MTF20D_STRICT_Morning_1.0R_SL1.0",
    ]
    buckets = {k: [] for k in keys}
    all_dates = set()

    for idx_s, sym in enumerate(syms):
        if (idx_s + 1) % 50 == 0:
            print(f"  ...processed {idx_s + 1}/{len(syms)} stocks ({time.time() - t0:.1f}s)", flush=True)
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
        daily["h3"] = daily["high"].rolling(3).max().shift(1)
        daily["h20"] = daily["high"].rolling(20).max().shift(1)
        d_map = {}
        for idx, r in daily.iterrows():
            pdh, h3, h20 = float(r["pdh"]), float(r["h3"]), float(r["h20"])
            if math.isfinite(pdh) and pdh > 0:
                d_map[idx.strftime("%Y-%m-%d")] = (pdh, h3, h20)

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
        df5["delta"] = (((2.0 * (df5["close"] - df5["low"]) / rng5) - 1.0).fillna(0.0) * 100.0)
        df5_s = df5["delta"].copy()
        df5_s.index = df5_s.index - np.timedelta64(10, "m")
        df15["d5"] = df5_s.reindex(df15.index).fillna(0.0)

        for d_str, g in df15.groupby("date"):
            if d_str not in d_map or len(g) < 18:
                continue
            pdh, h3, h20 = d_map[d_str]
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
            pdh_fresh = pdh > 0 and orb_hi < pdh
            h3_fresh = math.isfinite(h3) and h3 > 0 and orb_hi < h3
            h20_fresh = math.isfinite(h20) and h20 > 0 and orb_hi < h20
            has_conf = pdh > 0 and orb_hi > 0 and abs(pdh - orb_hi) / pdh <= 0.008
            z_lo = min(pdh, orb_hi) if has_conf else 0.0

            taken = set()

            def _sim(bname, i_bar, ep, sw_hi, atr, sl_mult, r_mult, min_tgt):
                if bname in taken:
                    return
                sl = sw_hi + sl_mult * atr
                rp = (sl - ep) / ep
                if not (0.003 <= rp <= 0.030):
                    return
                tgt = ep - max(r_mult * (sl - ep), ep * min_tgt)
                ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i_bar + 1, "SHORT", ep, sl, tgt, rp)
                buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                taken.add(bname)

            for i in range(1, len(g) - 1):
                t = times[i]
                if t < "09:30" or t > "14:30":
                    continue
                is_morn = ("09:30" <= t <= "11:15")
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 1.5 or d5s[i] > -10.0:
                    continue
                o, h, l, c = opens[i], highs[i], lows[i], closes[i]
                ep = opens[i + 1]

                # V6 (NF)
                v6_st = (pdh_fresh and is_strict_sweep(o, h, l, c, pdh, 0.70)) or (t >= "09:45" and is_strict_sweep(o, h, l, c, orb_hi, 0.70))
                v6_ld = (pdh_fresh and is_top_sweep_or_doji(o, h, l, c, pdh, 0.70)) or (t >= "09:45" and is_top_sweep_or_doji(o, h, l, c, orb_hi, 0.70))
                if v6_st:
                    _sim("V6_STRICT_AllDay_1.5R", i, ep, h, atr, 0.5, 1.5, 0.008)
                    if is_morn:
                        _sim("V6_STRICT_Morning_1.5R", i, ep, h, atr, 0.5, 1.5, 0.008)
                if v6_ld:
                    _sim("V6_LIVE_DOJI_AllDay_1.5R", i, ep, h, atr, 0.5, 1.5, 0.008)

                # V5 (No NF)
                v5_st = is_strict_sweep(o, h, l, c, pdh, 0.70) or (t >= "09:45" and is_strict_sweep(o, h, l, c, orb_hi, 0.70))
                if v5_st:
                    _sim("V5_STRICT_AllDay_2.0R", i, ep, h, atr, 0.5, 2.0, 0.010)
                    if is_morn:
                        _sim("V5_STRICT_Morning_2.0R", i, ep, h, atr, 0.5, 2.0, 0.010)

                # V8 (Confluence <= 0.8%)
                if has_conf and t >= "09:45":
                    if is_strict_sweep(o, h, l, c, z_lo, 0.70):
                        _sim("V8_STRICT_AllDay_2.0R", i, ep, h, atr, 0.5, 2.0, 0.010)
                        if is_morn:
                            _sim("V8_STRICT_Morning_2.0R", i, ep, h, atr, 0.5, 2.0, 0.010)
                    if is_top_sweep_or_doji(o, h, l, c, z_lo, 0.70):
                        _sim("V8_LIVE_DOJI_AllDay_2.0R", i, ep, h, atr, 0.5, 2.0, 0.010)

                # V9 (3D High)
                if math.isfinite(h3) and h3 > 0:
                    if is_strict_sweep(o, h, l, c, h3, 0.70):
                        _sim("V9_STRICT_AllDay_NoNF_2.0R", i, ep, h, atr, 0.5, 2.0, 0.010)
                        if is_morn:
                            _sim("V9_STRICT_Morning_NoNF_2.0R", i, ep, h, atr, 0.5, 2.0, 0.010)
                            if h3_fresh:
                                _sim("V9_STRICT_Morning_NF_2.0R", i, ep, h, atr, 0.5, 2.0, 0.010)
                    if h3_fresh and is_top_sweep_or_doji(o, h, l, c, h3, 0.70):
                        _sim("V9_LIVE_DOJI_AllDay_NF_2.0R", i, ep, h, atr, 0.5, 2.0, 0.010)

                # MTF 20D High
                if is_morn and h20_fresh and is_strict_sweep(o, h, l, c, h20, 0.70):
                    _sim("MTF20D_STRICT_Morning_2.0R", i, ep, h, atr, 0.5, 2.0, 0.010)
                    _sim("MTF20D_STRICT_Morning_1.0R_SL1.0", i, ep, h, atr, 1.0, 1.0, 0.008)

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))
    print(f"\n=== EXACT AUDIT: V5, V6, V8, V9, MTF20D ({len(syms)} F&O | {n_days}d: Train {n_train}d | OOS {n_oos}d) ===")
    print(f"{'Strategy':<34} | {'ALL (n / /d / WR / PF / Net)':<36} | {'TRAIN (WR / PF / Net)':<24} | {'OOS (WR / PF / Net)':<24}")
    print("-" * 128)
    for k in keys:
        trs = buckets[k]
        s_all = calc_stats(trs, n_days, "ALL")
        s_tr = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TRAIN")
        s_oos = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OOS")
        a_s = f"{s_all['trades']:4d} | {s_all['calls_per_day']:4.1f}/d | {s_all['wr']:4.1f}% | PF {s_all['pf']:.2f} | ₹{s_all['total_pnl']:+8.0f}"
        t_s = f"{s_tr['wr']:4.1f}% | PF {s_tr['pf']:.2f} | ₹{s_tr['total_pnl']:+7.0f}"
        o_s = f"{s_oos['wr']:4.1f}% | PF {s_oos['pf']:.2f} | ₹{s_oos['total_pnl']:+7.0f}"
        print(f"{k:<34} | {a_s:<36} | {t_s:<24} | {o_s:<24}")


if __name__ == "__main__":
    main()
