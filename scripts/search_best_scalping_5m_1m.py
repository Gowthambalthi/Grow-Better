"""
scripts/search_best_scalping_5m_1m.py
------------------------------------
Systematic, non-overfit search for 5m & 1m Intraday / Scalping strategies
across 224 F&O stocks (577 days: Train < 2025-09-01 vs OOS >= 2025-09-01).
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
    fno_set = sorted({str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])})
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in fno_set if (d1m / f"{s}.json").exists()]
    print(f"Scanning {len(syms)} F&O stocks for 5m & 1m Intraday/Scalping edges...")

    strats = [
        # 1. 5m ORB Breakout Scalps (Morning momentum)
        "1_5m_ORB_Long_Gap1.5_RVOL3_1.0R",
        "2_5m_ORB_Long_Gap1.5_RVOL3_0.8R",
        "3_5m_ORB_Short_GapDn1.5_RVOL3_1.0R",
        "4_5m_ORB_Both_Gap1.5_RVOL3_1.0R",
        # 2. 5m VWAP Extension Exhaustion Scalps
        "5_5m_VWAP_Ext1.5ATR_W60_OF20_Short_1.0R",
        "6_5m_VWAP_Ext2.0ATR_W60_OF20_Short_1.0R",
        "7_5m_VWAP_Ext1.5ATR_W60_OF20_Long_1.0R",
        "8_5m_VWAP_Ext2.0ATR_W60_OF20_Both_1.0R",
        # 3. 5m PDH/PDL Scalp (with ATR5 SL & 1.0R)
        "9_5m_PDH_W70_OF20_RVOL2_1.0R",
        "10_5m_PDL_W70_OF20_RVOL2_1.0R",
        "11_5m_PDH_ExtVWAP_W65_OF20_1.0R",
        # 4. 5m Gap-Down Bounce / Gap-Up Fade Scalps
        "12_5m_GapDn2.5_0920_Long_1.0R",
        "13_5m_GapDn3.0_0920_Long_Time0940",
        "14_5m_GapUp2.5_0920_RedRev_Short_1.0R",
        "15_5m_GapUp3.0_0920_RedRev_Short_0.8R",
        # 5. 1m Opening Flush Exhaustion Scalp (09:16-09:40)
        "16_1m_3RedFlush_GapDn_Reclaim_Long_1.0R",
        "17_1m_3GrnSpike_GapUp_Reclaim_Short_1.0R",
    ]
    buckets = {k: [] for k in strats}
    all_dates = set()

    for idx_s, sym in enumerate(syms):
        if (idx_s + 1) % 50 == 0:
            print(f"  ...processed {idx_s + 1}/{len(syms)} F&O stocks ({time.time() - t0:.1f}s)", flush=True)
        try:
            raw = json.loads((d1m / f"{sym}.json").read_text(encoding="utf-8")).get("candles", [])
            if len(raw) < 10000:
                continue
            df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
            df1["dt"] = pd.to_datetime(df1["ts"])
            df1 = df1.set_index("dt").sort_index()
        except Exception:
            continue

        daily = df1.resample("1D").agg({"high": "max", "low": "min", "close": "last"}).dropna()
        daily["pdh"] = daily["high"].shift(1)
        daily["pdl"] = daily["low"].shift(1)
        daily["pdc"] = daily["close"].shift(1)
        d_map = {}
        for idx, r in daily.iterrows():
            pdh, pdl, pdc = float(r["pdh"]), float(r["pdl"]), float(r["pdc"])
            if math.isfinite(pdh) and math.isfinite(pdl) and math.isfinite(pdc) and pdc > 0:
                d_map[idx.strftime("%Y-%m-%d")] = (pdh, pdl, pdc)

        df5 = df1.resample("5min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        pc5 = df5["close"].shift(1)
        tr5 = np.maximum(df5["high"] - df5["low"], np.maximum((df5["high"] - pc5).abs(), (df5["low"] - pc5).abs()))
        df5["atr14"] = tr5.rolling(14).mean()
        df5["vol20"] = df5["volume"].rolling(20).mean().shift(1)
        rng5 = (df5["high"] - df5["low"]).replace(0, np.nan)
        df5["delta"] = (((2.0 * (df5["close"] - df5["low"]) / rng5) - 1.0).fillna(0.0) * 100.0)
        df5["date"] = df5.index.strftime("%Y-%m-%d")
        df5["time"] = df5.index.strftime("%H:%M")

        tp5 = (df5["high"] + df5["low"] + df5["close"]) / 3.0
        pv5 = tp5 * df5["volume"]
        df5["vwap"] = pv5.groupby(df5["date"]).cumsum() / df5["volume"].groupby(df5["date"]).cumsum().replace(0, np.nan)

        # Group 5m
        for d_str, g in df5.groupby("date"):
            if d_str not in d_map or len(g) < 40:
                continue
            pdh, pdl, pdc = d_map[d_str]
            all_dates.add(d_str)
            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            vwaps = g["vwap"].to_numpy(dtype=float)
            deltas = g["delta"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            if times[0] != "09:15":
                continue

            gap_pct = (opens[0] - pdc) / pdc * 100.0
            orb5_hi, orb5_lo = highs[0], lows[0]
            taken = set()

            def _sim5(bname, i_bar, side, ep, sl, tgt):
                if bname in taken:
                    return
                rp = (sl - ep) / ep if side == "SHORT" else (ep - sl) / ep
                if not (0.002 <= rp <= 0.030):
                    return
                ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i_bar + 1, side, ep, sl, tgt, rp)
                buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                taken.add(bname)

            # Gap-down / Gap-up at 09:15 close (enter 09:20 open)
            if len(g) > 6 and math.isfinite(atrs[0]) and atrs[0] > 0:
                ep0 = opens[1]
                if gap_pct <= -2.5:
                    sl0 = ep0 * 0.975
                    _sim5("12_5m_GapDn2.5_0920_Long_1.0R", 0, "LONG", ep0, sl0, ep0 + (ep0 - sl0))
                if gap_pct <= -3.0:
                    # Exit at 09:40 (bar 5) or 2.5% SL
                    sl0 = ep0 * 0.975
                    ex = closes[5] if len(g) > 5 else closes[-1]
                    for j in range(1, min(6, len(g))):
                        if lows[j] <= sl0:
                            ex = sl0; break
                    ret = (ex - ep0) / ep0 - MIS_COST
                    buckets["13_5m_GapDn3.0_0920_Long_Time0940"].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / 0.025})
                if gap_pct >= 2.5 and closes[0] < opens[0]:
                    sl0 = highs[0] + 0.5 * atrs[0]
                    _sim5("14_5m_GapUp2.5_0920_RedRev_Short_1.0R", 0, "SHORT", ep0, sl0, ep0 - (sl0 - ep0))
                if gap_pct >= 3.0 and closes[0] < opens[0]:
                    sl0 = highs[0] + 0.5 * atrs[0]
                    _sim5("15_5m_GapUp3.0_0920_RedRev_Short_0.8R", 0, "SHORT", ep0, sl0, ep0 - 0.8 * (sl0 - ep0))

            for i in range(1, len(g) - 1):
                t = times[i]
                atr = atrs[i]
                vw = vwaps[i]
                if not math.isfinite(atr) or atr <= 0 or not math.isfinite(vw) or vw <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                rng = highs[i] - lows[i]
                if rng <= 0:
                    continue
                uw = (highs[i] - max(opens[i], closes[i])) / rng * 100.0
                lw = (min(opens[i], closes[i]) - lows[i]) / rng * 100.0
                ep = opens[i + 1]

                # 1. 5m ORB Breakouts (09:20 - 09:40)
                if "09:20" <= t <= "09:40" and vr >= 3.0:
                    if 1.5 <= gap_pct <= 4.0 and closes[i] > orb5_hi and closes[i] > vw and closes[i - 1] <= orb5_hi:
                        sl_b = ep - 1.2 * atr
                        _sim5("1_5m_ORB_Long_Gap1.5_RVOL3_1.0R", i, "LONG", ep, sl_b, ep + 1.0 * (ep - sl_b))
                        _sim5("2_5m_ORB_Long_Gap1.5_RVOL3_0.8R", i, "LONG", ep, sl_b, ep + 0.8 * (ep - sl_b))
                        _sim5("4_5m_ORB_Both_Gap1.5_RVOL3_1.0R", i, "LONG", ep, sl_b, ep + 1.0 * (ep - sl_b))
                    if -4.0 <= gap_pct <= -1.5 and closes[i] < orb5_lo and closes[i] < vw and closes[i - 1] >= orb5_lo:
                        sl_s = ep + 1.2 * atr
                        _sim5("3_5m_ORB_Short_GapDn1.5_RVOL3_1.0R", i, "SHORT", ep, sl_s, ep - 1.0 * (sl_s - ep))
                        _sim5("4_5m_ORB_Both_Gap1.5_RVOL3_1.0R", i, "SHORT", ep, sl_s, ep - 1.0 * (sl_s - ep))

                # 2. 5m VWAP Extension Exhaustion (09:30 - 11:30)
                if "09:30" <= t <= "11:30":
                    if highs[i] >= vw + 1.5 * atr and uw >= 60.0 and deltas[i] <= -20.0:
                        sl_v = highs[i] + 0.5 * atr
                        _sim5("5_5m_VWAP_Ext1.5ATR_W60_OF20_Short_1.0R", i, "SHORT", ep, sl_v, ep - (sl_v - ep))
                        if highs[i] >= vw + 2.0 * atr:
                            _sim5("6_5m_VWAP_Ext2.0ATR_W60_OF20_Short_1.0R", i, "SHORT", ep, sl_v, ep - (sl_v - ep))
                            _sim5("8_5m_VWAP_Ext2.0ATR_W60_OF20_Both_1.0R", i, "SHORT", ep, sl_v, ep - (sl_v - ep))
                    if lows[i] <= vw - 1.5 * atr and lw >= 60.0 and deltas[i] >= 20.0:
                        sl_vl = lows[i] - 0.5 * atr
                        _sim5("7_5m_VWAP_Ext1.5ATR_W60_OF20_Long_1.0R", i, "LONG", ep, sl_vl, ep + (ep - sl_vl))
                        if lows[i] <= vw - 2.0 * atr:
                            _sim5("8_5m_VWAP_Ext2.0ATR_W60_OF20_Both_1.0R", i, "LONG", ep, sl_vl, ep + (ep - sl_vl))

                    # 3. 5m PDH/PDL Scalp
                    if vr >= 2.0 and uw >= 70.0 and deltas[i] <= -20.0 and highs[i] > pdh and closes[i] < pdh:
                        sl_p = highs[i] + 0.5 * atr
                        _sim5("9_5m_PDH_W70_OF20_RVOL2_1.0R", i, "SHORT", ep, sl_p, ep - (sl_p - ep))
                    if vr >= 2.0 and lw >= 70.0 and deltas[i] >= 20.0 and lows[i] < pdl and closes[i] > pdl:
                        sl_pl = lows[i] - 0.5 * atr
                        _sim5("10_5m_PDL_W70_OF20_RVOL2_1.0R", i, "LONG", ep, sl_pl, ep + (ep - sl_pl))
                    if uw >= 65.0 and deltas[i] <= -20.0 and highs[i] > pdh and closes[i] < pdh and ep > vw + 1.0 * atr:
                        sl_pe = highs[i] + 0.5 * atr
                        _sim5("11_5m_PDH_ExtVWAP_W65_OF20_1.0R", i, "SHORT", ep, sl_pe, ep - (sl_pe - ep))

        # Group 1m for fast opening flush scalp (09:18-09:40)
        df1_m = df1.between_time("09:15", "10:30").copy()
        df1_m["date"] = df1_m.index.strftime("%Y-%m-%d")
        df1_m["time"] = df1_m.index.strftime("%H:%M")
        for d_str, g1 in df1_m.groupby("date"):
            if d_str not in d_map or len(g1) < 30:
                continue
            _, _, pdc = d_map[d_str]
            o1 = g1["open"].to_numpy(dtype=float)
            h1 = g1["high"].to_numpy(dtype=float)
            l1 = g1["low"].to_numpy(dtype=float)
            c1 = g1["close"].to_numpy(dtype=float)
            t1 = g1["time"].to_numpy()
            if t1[0] != "09:15":
                continue
            gap1 = (o1[0] - pdc) / pdc * 100.0
            taken1 = set()
            for i in range(3, min(26, len(g1) - 1)):
                if "16_1m_3RedFlush_GapDn_Reclaim_Long_1.0R" not in taken1 and gap1 <= -1.5:
                    if c1[i-3] < o1[i-3] and c1[i-2] < o1[i-2] and c1[i-1] < o1[i-1] and c1[i] > h1[i-1]:
                        ep = o1[i + 1]
                        sl = min(l1[i-2:i+1]) * 0.999
                        rp = (ep - sl) / ep
                        if 0.002 <= rp <= 0.025:
                            tgt = ep + (ep - sl)
                            ret, _ = simulate_15m_trade(o1, h1, l1, c1, t1, i + 1, "LONG", ep, sl, tgt, rp)
                            buckets["16_1m_3RedFlush_GapDn_Reclaim_Long_1.0R"].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                            taken1.add("16_1m_3RedFlush_GapDn_Reclaim_Long_1.0R")
                if "17_1m_3GrnSpike_GapUp_Reclaim_Short_1.0R" not in taken1 and gap1 >= 1.5:
                    if c1[i-3] > o1[i-3] and c1[i-2] > o1[i-2] and c1[i-1] > o1[i-1] and c1[i] < l1[i-1]:
                        ep = o1[i + 1]
                        sl = max(h1[i-2:i+1]) * 1.001
                        rp = (sl - ep) / ep
                        if 0.002 <= rp <= 0.025:
                            tgt = ep - (sl - ep)
                            ret, _ = simulate_15m_trade(o1, h1, l1, c1, t1, i + 1, "SHORT", ep, sl, tgt, rp)
                            buckets["17_1m_3GrnSpike_GapUp_Reclaim_Short_1.0R"].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                            taken1.add("17_1m_3GrnSpike_GapUp_Reclaim_Short_1.0R")

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))
    print(f"\n=== 5m & 1m INTRADAY / SCALPING SEARCH ({len(syms)} F&O stocks | {n_days} days: Train {n_train}d | OOS {n_oos}d) ===")
    print(f"{'Strategy':<42} | {'ALL (n / /d / WR / PF / Net)':<36} | {'TRAIN (WR / PF / Net)':<24} | {'OOS (WR / PF / Net)':<24}")
    print("-" * 136)
    rows = []
    for k in strats:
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


if __name__ == "__main__":
    main()
