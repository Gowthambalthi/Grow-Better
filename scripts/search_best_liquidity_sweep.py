"""
scripts/search_best_liquidity_sweep.py
--------------------------------------
Systematic, non-overfit search across the full NSE universe (and F&O subset)
for Liquidity Sweep setups targeting high Win Rate (>=75%), high PF (>=3.0),
and ~3 calls/day, strictly validated on TRAIN (<2025-09-01) vs OOS (>=2025-09-01).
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

from backtest_scalping_5m_100stocks import MIS_COST, CAP_PER_TRADE, TRAIN_CUTOFF, calc_stats
from backtest_15m_sweep_orb_upgrade import simulate_15m_trade


def main():
    t0 = time.time()
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    fno_set = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in universe if (d1m / f"{s}.json").exists()]
    print(f"Scanning {len(syms)} NSE stocks ({len(fno_set)} F&O) for high-WR / high-PF Liquidity Sweeps...")

    # Pre-defined clean hypotheses (no arbitrary magic thresholds)
    # Key -> list of trades
    strategies = [
        # --- SHORT sweeps ---
        "S1_PDH_ORB_W70_OF_1.0R_SL0.5",
        "S2_PDH_ORB_W70_OF_0.8R_SL1.0",
        "S3_PDH_ORB_W70_OF_1.0R_SL1.0",
        "S4_PDH_ORB_W70_OF_VWAP_SL1.0",
        "S5_3DHigh_W70_OF_1.0R_SL0.5",
        "S6_3DHigh_W70_OF_1.0R_SL1.0",
        "S7_3DHigh_W70_OF_VWAP_SL1.0",
        "S8_20DHigh_W70_OF_1.0R_SL1.0",
        "S9_PDH_ORB_W70_OF_RVOL2_1.0R_SL1.0",
        "S10_PDH_ORB_W70_OF30_1.0R_SL1.0",
        "S11_PDH_ORB_W70_OF_Red_1.0R_SL1.0",
        "S12_PDH_ORB_W70_OF_Red_VWAP_SL1.0",
        "S13_PDH_ORB_W70_OF_ExtVWAP_1.0R_SL1.0",
        # --- LONG sweeps ---
        "L1_PDL_ORB_W70_OF_1.0R_SL0.5",
        "L2_PDL_ORB_W70_OF_0.8R_SL1.0",
        "L3_PDL_ORB_W70_OF_1.0R_SL1.0",
        "L4_PDL_ORB_W70_OF_VWAP_SL1.0",
        "L5_3DLow_W70_OF_1.0R_SL0.5",
        "L6_3DLow_W70_OF_1.0R_SL1.0",
        "L7_3DLow_W70_OF_VWAP_SL1.0",
        "L8_20DLow_W70_OF_1.0R_SL1.0",
        "L9_PDL_ORB_W70_OF_RVOL2_1.0R_SL1.0",
        "L10_PDL_ORB_W70_OF30_1.0R_SL1.0",
        "L11_PDL_ORB_W70_OF_Grn_1.0R_SL1.0",
        "L12_PDL_ORB_W70_OF_Grn_VWAP_SL1.0",
        "L13_PDL_ORB_W70_OF_ExtVWAP_1.0R_SL1.0",
        # --- BOTH SIDES combined (PDH/PDL + ORB) ---
        "B1_Both_PDHL_ORB_W70_OF_1.0R_SL1.0",
        "B2_Both_PDHL_ORB_W70_OF_VWAP_SL1.0",
        "B3_Both_3DHL_W70_OF_1.0R_SL1.0",
        "B4_Both_3DHL_W70_OF_VWAP_SL1.0",
        "B5_Both_PDHL_ORB_W70_OF_RedGrn_1.0R_SL1.0",
        "B6_Both_PDHL_ORB_W70_OF30_1.0R_SL1.0",
        "B7_Both_PDHL_ORB_W70_OF_ExtVWAP_1.0R_SL1.0",
        "B8_Both_PDHL_ORB_W70_OF_0.75R_SL1.0",
        "B9_Both_PDHL_ORB_W70_OF_0.75R_SL1.5",
        "B10_Both_3DHL_W70_OF_0.75R_SL1.5",
    ]
    buckets = {k: [] for k in strategies}
    all_dates = set()

    for idx_s, sym in enumerate(syms):
        if (idx_s + 1) % 200 == 0:
            print(f"  ...processed {idx_s + 1}/{len(syms)} stocks ({time.time() - t0:.1f}s)")
        is_fno = sym.upper() in fno_set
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
        daily["pdh"] = daily["high"].shift(1)
        daily["pdl"] = daily["low"].shift(1)
        daily["h3"] = daily["high"].rolling(3).max().shift(1)
        daily["l3"] = daily["low"].rolling(3).min().shift(1)
        daily["h20"] = daily["high"].rolling(20).max().shift(1)
        daily["l20"] = daily["low"].rolling(20).min().shift(1)
        d_map = {}
        for idx, r in daily.iterrows():
            pdh, pdl = float(r["pdh"]), float(r["pdl"])
            h3, l3 = float(r["h3"]), float(r["l3"])
            h20, l20 = float(r["h20"]), float(r["l20"])
            if math.isfinite(pdh) and math.isfinite(pdl):
                d_map[idx.strftime("%Y-%m-%d")] = (pdh, pdl, h3, l3, h20, l20)

        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        pc15 = df15["close"].shift(1)
        tr15 = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc15).abs(), (df15["low"] - pc15).abs()))
        df15["atr14"] = tr15.rolling(14).mean()
        df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
        df15["date"] = df15.index.strftime("%Y-%m-%d")
        df15["time"] = df15.index.strftime("%H:%M")

        # Intraday VWAP at 15m close
        tp = (df15["high"] + df15["low"] + df15["close"]) / 3.0
        pv = tp * df15["volume"]
        df15["vwap"] = pv.groupby(df15["date"]).cumsum() / df15["volume"].groupby(df15["date"]).cumsum().replace(0, np.nan)

        # 5m delta of the last 5m bar inside each 15m candle
        df5 = df1.resample("5min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last"
        }).dropna(subset=["open", "close"])
        rng5 = (df5["high"] - df5["low"]).replace(0, np.nan)
        df5["delta_pct"] = (((2.0 * (df5["close"] - df5["low"]) / rng5) - 1.0).fillna(0.0) * 100.0)
        df5_shift = df5["delta_pct"].copy()
        df5_shift.index = df5_shift.index - np.timedelta64(10, "m")
        df15["d5"] = df5_shift.reindex(df15.index).fillna(0.0)

        for d_str, g in df15.groupby("date"):
            if d_str not in d_map or len(g) < 18:
                continue
            pdh, pdl, h3, l3, h20, l20 = d_map[d_str]
            all_dates.add(d_str)
            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            vwaps = g["vwap"].to_numpy(dtype=float)
            d5s = g["d5"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            if times[0] != "09:15":
                continue

            orb_hi = highs[0]
            orb_lo = lows[0]
            pdh_fresh = pdh > 0 and orb_hi < pdh
            pdl_fresh = pdl > 0 and orb_lo > pdl
            h3_fresh = math.isfinite(h3) and h3 > 0 and orb_hi < h3
            l3_fresh = math.isfinite(l3) and l3 > 0 and orb_lo > l3
            h20_fresh = math.isfinite(h20) and h20 > 0 and orb_hi < h20
            l20_fresh = math.isfinite(l20) and l20 > 0 and orb_lo > l20

            taken = set()

            def _sim(bname, i_bar, side, ep, sl, tgt):
                if bname in taken:
                    return
                rp = (sl - ep) / ep if side == "SHORT" else (ep - sl) / ep
                if not (0.002 <= rp <= 0.035):
                    return
                if side == "SHORT" and tgt >= ep * 0.997:
                    return
                if side == "LONG" and tgt <= ep * 1.003:
                    return
                ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i_bar + 1, side, ep, sl, tgt, rp)
                buckets[bname].append({"date": d_str, "sym": sym, "fno": is_fno, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                taken.add(bname)

            for i in range(1, len(g) - 1):
                t = times[i]
                if t < "09:30" or t > "11:15":
                    continue
                atr = atrs[i]
                vw = vwaps[i]
                if not math.isfinite(atr) or atr <= 0 or not math.isfinite(vw) or vw <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 1.5:
                    continue
                rng = highs[i] - lows[i]
                if rng <= 0:
                    continue
                uw_pct = (highs[i] - max(opens[i], closes[i])) / rng * 100.0
                lw_pct = (min(opens[i], closes[i]) - lows[i]) / rng * 100.0
                d5 = d5s[i]
                ep = opens[i + 1]

                # --- SHORT SWEEPS ---
                if uw_pct >= 70.0 and d5 <= -10.0:
                    sw_pdh = pdh_fresh and highs[i] > pdh and closes[i] < pdh
                    sw_orb = highs[i] > orb_hi and closes[i] < orb_hi
                    sw_3d = h3_fresh and highs[i] > h3 and closes[i] < h3
                    sw_20d = h20_fresh and highs[i] > h20 and closes[i] < h20
                    is_red = closes[i] < opens[i]
                    ext_vwap = ep > vw + 0.5 * atr

                    if sw_pdh or sw_orb:
                        sl05 = highs[i] + 0.5 * atr
                        sl10 = highs[i] + 1.0 * atr
                        sl15 = highs[i] + 1.5 * atr
                        _sim("S1_PDH_ORB_W70_OF_1.0R_SL0.5", i, "SHORT", ep, sl05, ep - 1.0 * (sl05 - ep))
                        _sim("S2_PDH_ORB_W70_OF_0.8R_SL1.0", i, "SHORT", ep, sl10, ep - 0.8 * (sl10 - ep))
                        _sim("S3_PDH_ORB_W70_OF_1.0R_SL1.0", i, "SHORT", ep, sl10, ep - 1.0 * (sl10 - ep))
                        _sim("S4_PDH_ORB_W70_OF_VWAP_SL1.0", i, "SHORT", ep, sl10, vw)
                        _sim("B1_Both_PDHL_ORB_W70_OF_1.0R_SL1.0", i, "SHORT", ep, sl10, ep - 1.0 * (sl10 - ep))
                        _sim("B2_Both_PDHL_ORB_W70_OF_VWAP_SL1.0", i, "SHORT", ep, sl10, vw)
                        _sim("B8_Both_PDHL_ORB_W70_OF_0.75R_SL1.0", i, "SHORT", ep, sl10, ep - 0.75 * (sl10 - ep))
                        _sim("B9_Both_PDHL_ORB_W70_OF_0.75R_SL1.5", i, "SHORT", ep, sl15, ep - 0.75 * (sl15 - ep))
                        if vr >= 2.0:
                            _sim("S9_PDH_ORB_W70_OF_RVOL2_1.0R_SL1.0", i, "SHORT", ep, sl10, ep - 1.0 * (sl10 - ep))
                        if d5 <= -30.0:
                            _sim("S10_PDH_ORB_W70_OF30_1.0R_SL1.0", i, "SHORT", ep, sl10, ep - 1.0 * (sl10 - ep))
                            _sim("B6_Both_PDHL_ORB_W70_OF30_1.0R_SL1.0", i, "SHORT", ep, sl10, ep - 1.0 * (sl10 - ep))
                        if is_red:
                            _sim("S11_PDH_ORB_W70_OF_Red_1.0R_SL1.0", i, "SHORT", ep, sl10, ep - 1.0 * (sl10 - ep))
                            _sim("S12_PDH_ORB_W70_OF_Red_VWAP_SL1.0", i, "SHORT", ep, sl10, vw)
                            _sim("B5_Both_PDHL_ORB_W70_OF_RedGrn_1.0R_SL1.0", i, "SHORT", ep, sl10, ep - 1.0 * (sl10 - ep))
                        if ext_vwap:
                            _sim("S13_PDH_ORB_W70_OF_ExtVWAP_1.0R_SL1.0", i, "SHORT", ep, sl10, ep - 1.0 * (sl10 - ep))
                            _sim("B7_Both_PDHL_ORB_W70_OF_ExtVWAP_1.0R_SL1.0", i, "SHORT", ep, sl10, ep - 1.0 * (sl10 - ep))

                    if sw_3d:
                        sl05 = highs[i] + 0.5 * atr
                        sl10 = highs[i] + 1.0 * atr
                        sl15 = highs[i] + 1.5 * atr
                        _sim("S5_3DHigh_W70_OF_1.0R_SL0.5", i, "SHORT", ep, sl05, ep - 1.0 * (sl05 - ep))
                        _sim("S6_3DHigh_W70_OF_1.0R_SL1.0", i, "SHORT", ep, sl10, ep - 1.0 * (sl10 - ep))
                        _sim("S7_3DHigh_W70_OF_VWAP_SL1.0", i, "SHORT", ep, sl10, vw)
                        _sim("B3_Both_3DHL_W70_OF_1.0R_SL1.0", i, "SHORT", ep, sl10, ep - 1.0 * (sl10 - ep))
                        _sim("B4_Both_3DHL_W70_OF_VWAP_SL1.0", i, "SHORT", ep, sl10, vw)
                        _sim("B10_Both_3DHL_W70_OF_0.75R_SL1.5", i, "SHORT", ep, sl15, ep - 0.75 * (sl15 - ep))

                    if sw_20d:
                        sl10 = highs[i] + 1.0 * atr
                        _sim("S8_20DHigh_W70_OF_1.0R_SL1.0", i, "SHORT", ep, sl10, ep - 1.0 * (sl10 - ep))

                # --- LONG SWEEPS ---
                if lw_pct >= 70.0 and d5 >= 10.0:
                    sw_pdl = pdl_fresh and lows[i] < pdl and closes[i] > pdl
                    sw_orb_l = lows[i] < orb_lo and closes[i] > orb_lo
                    sw_3dl = l3_fresh and lows[i] < l3 and closes[i] > l3
                    sw_20dl = l20_fresh and lows[i] < l20 and closes[i] > l20
                    is_grn = closes[i] > opens[i]
                    ext_vwap_l = ep < vw - 0.5 * atr

                    if sw_pdl or sw_orb_l:
                        sl05 = lows[i] - 0.5 * atr
                        sl10 = lows[i] - 1.0 * atr
                        sl15 = lows[i] - 1.5 * atr
                        _sim("L1_PDL_ORB_W70_OF_1.0R_SL0.5", i, "LONG", ep, sl05, ep + 1.0 * (ep - sl05))
                        _sim("L2_PDL_ORB_W70_OF_0.8R_SL1.0", i, "LONG", ep, sl10, ep + 0.8 * (ep - sl10))
                        _sim("L3_PDL_ORB_W70_OF_1.0R_SL1.0", i, "LONG", ep, sl10, ep + 1.0 * (ep - sl10))
                        _sim("L4_PDL_ORB_W70_OF_VWAP_SL1.0", i, "LONG", ep, sl10, vw)
                        _sim("B1_Both_PDHL_ORB_W70_OF_1.0R_SL1.0", i, "LONG", ep, sl10, ep + 1.0 * (ep - sl10))
                        _sim("B2_Both_PDHL_ORB_W70_OF_VWAP_SL1.0", i, "LONG", ep, sl10, vw)
                        _sim("B8_Both_PDHL_ORB_W70_OF_0.75R_SL1.0", i, "LONG", ep, sl10, ep + 0.75 * (ep - sl10))
                        _sim("B9_Both_PDHL_ORB_W70_OF_0.75R_SL1.5", i, "LONG", ep, sl15, ep + 0.75 * (ep - sl15))
                        if vr >= 2.0:
                            _sim("L9_PDL_ORB_W70_OF_RVOL2_1.0R_SL1.0", i, "LONG", ep, sl10, ep + 1.0 * (ep - sl10))
                        if d5 >= 30.0:
                            _sim("L10_PDL_ORB_W70_OF30_1.0R_SL1.0", i, "LONG", ep, sl10, ep + 1.0 * (ep - sl10))
                            _sim("B6_Both_PDHL_ORB_W70_OF30_1.0R_SL1.0", i, "LONG", ep, sl10, ep + 1.0 * (ep - sl10))
                        if is_grn:
                            _sim("L11_PDL_ORB_W70_OF_Grn_1.0R_SL1.0", i, "LONG", ep, sl10, ep + 1.0 * (ep - sl10))
                            _sim("L12_PDL_ORB_W70_OF_Grn_VWAP_SL1.0", i, "LONG", ep, sl10, vw)
                            _sim("B5_Both_PDHL_ORB_W70_OF_RedGrn_1.0R_SL1.0", i, "LONG", ep, sl10, ep + 1.0 * (ep - sl10))
                        if ext_vwap_l:
                            _sim("L13_PDL_ORB_W70_OF_ExtVWAP_1.0R_SL1.0", i, "LONG", ep, sl10, ep + 1.0 * (ep - sl10))
                            _sim("B7_Both_PDHL_ORB_W70_OF_ExtVWAP_1.0R_SL1.0", i, "LONG", ep, sl10, ep + 1.0 * (ep - sl10))

                    if sw_3dl:
                        sl05 = lows[i] - 0.5 * atr
                        sl10 = lows[i] - 1.0 * atr
                        sl15 = lows[i] - 1.5 * atr
                        _sim("L5_3DLow_W70_OF_1.0R_SL0.5", i, "LONG", ep, sl05, ep + 1.0 * (ep - sl05))
                        _sim("L6_3DLow_W70_OF_1.0R_SL1.0", i, "LONG", ep, sl10, ep + 1.0 * (ep - sl10))
                        _sim("L7_3DLow_W70_OF_VWAP_SL1.0", i, "LONG", ep, sl10, vw)
                        _sim("B3_Both_3DHL_W70_OF_1.0R_SL1.0", i, "LONG", ep, sl10, ep + 1.0 * (ep - sl10))
                        _sim("B4_Both_3DHL_W70_OF_VWAP_SL1.0", i, "LONG", ep, sl10, vw)
                        _sim("B10_Both_3DHL_W70_OF_0.75R_SL1.5", i, "LONG", ep, sl15, ep + 0.75 * (ep - sl15))

                    if sw_20dl:
                        sl10 = lows[i] - 1.0 * atr
                        _sim("L8_20DLow_W70_OF_1.0R_SL1.0", i, "LONG", ep, sl10, ep + 1.0 * (ep - sl10))

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))

    print(f"\n=== FULL NSE UNIVERSE ({len(syms)} stocks) | {n_days} days (Train {n_train}d | OOS {n_oos}d) ===")
    print(f"{'Strategy':<42} | {'ALL (n / /d / WR / PF / Net)':<36} | {'TRAIN (WR / PF / Net)':<24} | {'OOS (WR / PF / Net)':<24}")
    print("-" * 136)
    rows = []
    for k in strategies:
        trs = buckets[k]
        s_all = calc_stats(trs, n_days, "ALL")
        s_tr = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TRAIN")
        s_oos = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OOS")
        rows.append((s_all["pf"], k, s_all, s_tr, s_oos))

    for _, k, s_all, s_tr, s_oos in sorted(rows, reverse=True):
        a_s = f"{s_all['trades']:4d} | {s_all['calls_per_day']:4.1f}/d | {s_all['wr']:4.1f}% | PF {s_all['pf']:.2f} | ₹{s_all['total_pnl']:+8.0f}"
        t_s = f"{s_tr['wr']:4.1f}% | PF {s_tr['pf']:.2f} | ₹{s_tr['total_pnl']:+7.0f}"
        o_s = f"{s_oos['wr']:4.1f}% | PF {s_oos['pf']:.2f} | ₹{s_oos['total_pnl']:+7.0f}"
        print(f"{k:<42} | {a_s:<36} | {t_s:<24} | {o_s:<24}")

    print(f"\n=== F&O SUBSET ONLY ({len(fno_set)} stocks) ===")
    print(f"{'Strategy':<42} | {'ALL (n / /d / WR / PF / Net)':<36} | {'TRAIN (WR / PF / Net)':<24} | {'OOS (WR / PF / Net)':<24}")
    print("-" * 136)
    fno_rows = []
    for k in strategies:
        trs = [t for t in buckets[k] if t["fno"]]
        s_all = calc_stats(trs, n_days, "ALL")
        s_tr = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TRAIN")
        s_oos = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OOS")
        fno_rows.append((s_all["pf"], k, s_all, s_tr, s_oos))

    for _, k, s_all, s_tr, s_oos in sorted(fno_rows, reverse=True):
        a_s = f"{s_all['trades']:4d} | {s_all['calls_per_day']:4.1f}/d | {s_all['wr']:4.1f}% | PF {s_all['pf']:.2f} | ₹{s_all['total_pnl']:+8.0f}"
        t_s = f"{s_tr['wr']:4.1f}% | PF {s_tr['pf']:.2f} | ₹{s_tr['total_pnl']:+7.0f}"
        o_s = f"{s_oos['wr']:4.1f}% | PF {s_oos['pf']:.2f} | ₹{s_oos['total_pnl']:+7.0f}"
        print(f"{k:<42} | {a_s:<36} | {t_s:<24} | {o_s:<24}")


if __name__ == "__main__":
    main()
