"""
scripts/backtest_double_sweep_5m_15m.py
---------------------------------------
575-day backtest on 205 F&O stocks testing the Double-Sweep (2nd Hit at PDH / 3D-High / ORB High):
  - Tap 1: Price pokes above key level (PDH / 3D-High / 15m ORB High), then pulls back below the level.
  - Tap 2 (2-8 bars later on 5m, or 1-4 bars later on 15m): Price pushes back up to re-test the level
    (>= lvl * 0.9985), fails/rejects with a red candle closing below the level + 5m Delta <= -10%.
  - Tests 5m Double-Sweep, 15m Double-Sweep, and Hybrid (15m Tap 1 -> 5m Tap 2) across Train & OOS.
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
    print(f"Backtesting Double-Sweep (2nd Hit at Level) across {len(syms)} F&O stocks...")

    buckets = {
        "1_5m_DblSweep_PDH_ORB_AnyRed_1.5R": [],
        "2_5m_DblSweep_PDH_ORB_AnyRed_2.0R": [],
        "3_5m_DblSweep_PDH_ORB_Wick50_1.5R": [],
        "4_5m_DblSweep_PDH_ORB_RVOL1.5_1.5R": [],
        "5_5m_DblSweep_3DHigh_AnyRed_1.5R": [],
        "6_15m_DblSweep_PDH_ORB_AnyRed_1.5R": [],
        "7_15m_DblSweep_PDH_ORB_AnyRed_2.0R": [],
        "8_15m_DblSweep_3DHigh_AnyRed_2.0R": [],
        "9_Hybrid_15mTap1_5mTap2_PDH_1.5R": [],
        "10_Hybrid_15mTap1_5mTap2_PDH_2.0R": [],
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

        # ── 5m Double-Sweep & Hybrid (15m Tap 1 -> 5m Tap 2) ──────────────────────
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

            def _find_5m_double_sweep(i, lvl_v):
                """Return highest sweep high if Tap 1 (> lvl_v) happened 2-8 bars ago, pulled back < lvl_v, and bar i re-tests >= lvl_v*0.9985 & closes < lvl_v."""
                if lvl_v <= 0 or highs[i] < lvl_v * 0.9985 or closes[i] >= lvl_v:
                    return None
                lo_idx = max(0, i - 8)
                hi_idx = i - 2  # at least 1 pullback bar between Tap 1 and Tap 2
                if hi_idx < lo_idx:
                    return None
                # Find Tap 1 bar(s) that poked above lvl_v
                tap1_hi = 0.0
                tap1_idx = -1
                for a in range(hi_idx, lo_idx - 1, -1):
                    if highs[a] > lvl_v:
                        tap1_hi = max(tap1_hi, highs[a])
                        if tap1_idx == -1:
                            tap1_idx = a
                if tap1_idx == -1:
                    return None
                # Require at least one pullback bar between tap1_idx and i to stay below lvl_v (close < lvl_v and high < lvl_v)
                pulled_back = False
                for k in range(tap1_idx + 1, i):
                    if closes[k] < lvl_v and highs[k] <= lvl_v:
                        pulled_back = True
                        break
                if not pulled_back:
                    return None
                return max(tap1_hi, highs[i])

            def _find_hybrid_double_sweep(i, lvl_v):
                """Tap 1 happened in an earlier 15m window (e.g. 09:15-09:30 or >= 3 bars ago), pulled back, and 5m bar i re-tests >= lvl_v*0.9985."""
                if lvl_v <= 0 or highs[i] < lvl_v * 0.9985 or closes[i] >= lvl_v:
                    return None
                # Earlier Tap 1 anytime from 09:15 up to i-3 (at least 15m ago)
                if i < 3:
                    return None
                prior_highs = highs[:i - 2]
                if len(prior_highs) == 0 or np.max(prior_highs) <= lvl_v:
                    return None
                # Last 2 bars before i must have stayed below lvl_v (clear pullback)
                if closes[i - 1] >= lvl_v or highs[i - 1] > lvl_v:
                    return None
                return max(float(np.max(prior_highs)), highs[i])

            for i in range(4, len(g5) - 1):
                t = times[i]
                if t < "09:30" or t > "11:25":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                if deltas[i] > -10.0 or closes[i] >= opens[i]:
                    continue

                rng = highs[i] - lows[i]
                uw = highs[i] - max(opens[i], closes[i])
                wick_pct = (uw / rng * 100.0) if rng > 0 else 0.0
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                ep = opens[i + 1]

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

                sw_pdh = _find_5m_double_sweep(i, pdh) if pdh_fresh else None
                sw_orb = _find_5m_double_sweep(i, orb_hi) if orb_hi > 0 else None
                sw_po = sw_pdh or sw_orb
                if sw_po:
                    _run5("1_5m_DblSweep_PDH_ORB_AnyRed_1.5R", sw_po, 1.5)
                    _run5("2_5m_DblSweep_PDH_ORB_AnyRed_2.0R", sw_po, 2.0)
                    if wick_pct >= 50.0:
                        _run5("3_5m_DblSweep_PDH_ORB_Wick50_1.5R", sw_po, 1.5)
                    if vr >= 1.5:
                        _run5("4_5m_DblSweep_PDH_ORB_RVOL1.5_1.5R", sw_po, 1.5)

                sw_3d = _find_5m_double_sweep(i, h3_max) if h3_fresh else None
                if sw_3d:
                    _run5("5_5m_DblSweep_3DHigh_AnyRed_1.5R", sw_3d, 1.5)

                if pdh > 0:
                    sw_hyb = _find_hybrid_double_sweep(i, pdh)
                    if sw_hyb:
                        _run5("9_Hybrid_15mTap1_5mTap2_PDH_1.5R", sw_hyb, 1.5)
                        _run5("10_Hybrid_15mTap1_5mTap2_PDH_2.0R", sw_hyb, 2.0)

        # ── 15m Double-Sweep ───────────────────────────────────────────────────────
        for d_str, g in df15.groupby("date"):
            if d_str not in d_map or len(g) < 18:
                continue
            pdh, h3_max = d_map[d_str]
            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            d5s = g["d5"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            if times[0] != "09:15":
                continue
            orb_hi = highs[0]
            pdh_fresh = pdh > 0 and orb_hi < pdh
            h3_fresh = h3_max > 0 and orb_hi < h3_max

            taken15 = set()

            def _find_15m_double_sweep(i, lvl_v):
                if lvl_v <= 0 or highs[i] < lvl_v * 0.9985 or closes[i] >= lvl_v:
                    return None
                lo_idx = max(0, i - 4)
                hi_idx = i - 1
                for a in range(hi_idx, lo_idx - 1, -1):
                    if highs[a] > lvl_v and closes[a] < lvl_v:
                        return max(highs[a], highs[i])
                return None

            for i in range(2, len(g) - 1):
                t = times[i]
                if t < "09:45" or t > "11:15":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                if d5s[i] > -10.0 or closes[i] >= opens[i]:
                    continue
                ep = opens[i + 1]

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

                sw_pdh = _find_15m_double_sweep(i, pdh) if pdh_fresh else None
                sw_orb = _find_15m_double_sweep(i, orb_hi) if orb_hi > 0 else None
                sw_po = sw_pdh or sw_orb
                if sw_po:
                    _run15("6_15m_DblSweep_PDH_ORB_AnyRed_1.5R", sw_po, 1.5)
                    _run15("7_15m_DblSweep_PDH_ORB_AnyRed_2.0R", sw_po, 2.0)

                sw_3d = _find_15m_double_sweep(i, h3_max) if h3_fresh else None
                if sw_3d:
                    _run15("8_15m_DblSweep_3DHigh_AnyRed_2.0R", sw_3d, 2.0)

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))
    print(f"\n=== DOUBLE-SWEEP (2ND HIT AT LEVEL) BACKTEST | {n_days} days (Train {n_train}d | OOS {n_oos}d) ===")
    print(f"{'Variant':<36} | {'All (n / WR / PF / Net)':<35} | {'Train (<2025-09)':<28} | {'OOS (>=2025-09)':<28}")
    print("-" * 135)
    for name, trs in buckets.items():
        s_all = calc_stats(trs, n_days, "ALL")
        s_tr = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TRAIN")
        s_oos = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OOS")
        a_s = f"{s_all['trades']:4d} | {s_all['wr']:4.1f}% | PF {s_all['pf']:.2f} | ₹{s_all['total_pnl']:+8.0f}"
        t_s = f"{s_tr['trades']:3d} | {s_tr['wr']:4.1f}% | PF {s_tr['pf']:.2f} | ₹{s_tr['total_pnl']:+7.0f}"
        o_s = f"{s_oos['trades']:3d} | {s_oos['wr']:4.1f}% | PF {s_oos['pf']:.2f} | ₹{s_oos['total_pnl']:+7.0f}"
        print(f"{name:<36} | {a_s:<35} | {t_s:<28} | {o_s:<28}")


if __name__ == "__main__":
    main()
