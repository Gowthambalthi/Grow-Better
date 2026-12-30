"""
scripts/backtest_ssrn_pdh_sweeps.py
-----------------------------------
Tests SSRN & microstructure-backed PDH Liquidity Sweep hypotheses across
205 F&O stocks (577 days: Train < 2025-09-01 vs OOS >= 2025-09-01):
  1. Osler (2003/2005) Round-Number + PDH confluence / absorption
  2. Microstructure Delta Flip (Bull Trap: buying surge into PDH -> sharp sell flip)
  3. Trap Spring Confirmation (Entry ONLY on breakdown below sweep bar low!)
  4. HTF Supply Context (Akbas et al. / Baltussen et al.: Daily Close < 20 EMA
     or Prior Day Red / Shooting Star, so breakout buyers have NO HTF tailwind)
  5. Exhaustion Extension (Extended above VWAP >= 1.0 ATR + Volume Churn >= 2.0x)
  6. Deep Rejection Close (Closes in bottom 25% of sweep bar + back below PDH)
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
    print(f"Testing SSRN & Microstructure PDH Sweep upgrades across {len(syms)} F&O stocks...")

    strats = [
        # Baseline (generic PDH sweep for direct apples-to-apples comparison)
        "0_BASE_PDH_W70_OF10_1.5R",
        "0b_BASE_PDH_W70_OF10_2.0R",
        # 1. HTF Supply Context (Akbas/Baltussen: Daily < EMA20 or Prior Day Red)
        "1_HTF_BelowEMA20_PDH_W70_OF10_1.5R",
        "2_HTF_BelowEMA20_PDH_W70_OF10_2.0R",
        "3_HTF_PriorDayRed_PDH_W70_OF10_1.5R",
        "4_HTF_PriorDayRed_PDH_W70_OF10_2.0R",
        # 2. Microstructure Delta Flip (Bull Trap: prev bar buying, sweep bar selling)
        "5_DeltaFlip_BuyToSell_PDH_W70_1.5R",
        "6_DeltaFlip_BuyToSell_PDH_W70_2.0R",
        # 3. Trap Spring Confirmation (wait for next bar to break sweep bar LOW!)
        "7_TrapSpring_BrkLow_PDH_W70_OF10_1.5R",
        "8_TrapSpring_BrkLow_PDH_W70_OF10_2.0R",
        # 4. Osler Absorption: RVOL >= 2.0x + Deep Rejection (close in bottom 25% of bar)
        "9_Absorption_RVOL2_Bot25_PDH_1.5R",
        "10_Absorption_RVOL2_Bot25_PDH_2.0R",
        # 5. Exhaustion Extension: Gap Up >= 0.8% OR Extended > VWAP + 0.5 ATR
        "11_GapUpFade_PDH_W70_OF10_1.5R",
        "12_ExtVWAP0.5_PDH_W70_OF10_1.5R",
        # 6. Clean Combos (2-rule max to avoid overfitting!)
        "13_COMBO_BelowEMA20_RVOL2_PDH_W65_1.5R",
        "14_COMBO_BelowEMA20_RVOL2_PDH_W65_2.0R",
        "15_COMBO_PriorRed_Bot25_PDH_1.5R",
        "16_COMBO_ExtVWAP_TrapSpring_PDH_1.5R",
        "17_COMBO_PDH_ORB_W70_OF10_2.0R",
        "18_COMBO_PDH_ORB_BelowEMA20_W70_2.0R",
        "19_COMBO_PDH_3DHigh_BelowEMA20_W65_2.0R",
        "20_COMBO_PDH_CloseBot30_OF10_1.0R",
        "21_COMBO_BelowEMA20_PDH_W70_OF10_1.0R",
        "22_COMBO_PriorRed_PDH_W70_OF10_1.0R",
    ]
    buckets = {k: [] for k in strats}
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

        daily = df1.resample("1D").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
        daily["pdh"] = daily["high"].shift(1)
        daily["pdo"] = daily["open"].shift(1)
        daily["pdc"] = daily["close"].shift(1)
        daily["h3"] = daily["high"].rolling(3).max().shift(1)
        daily["ema20"] = daily["close"].ewm(span=20, adjust=False).mean().shift(1)
        d_map = {}
        for idx, r in daily.iterrows():
            pdh, pdo, pdc = float(r["pdh"]), float(r["pdo"]), float(r["pdc"])
            h3, ema20 = float(r["h3"]), float(r["ema20"])
            if math.isfinite(pdh) and math.isfinite(pdc) and math.isfinite(ema20) and pdh > 0:
                d_map[idx.strftime("%Y-%m-%d")] = (pdh, pdo, pdc, h3, ema20)

        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        pc15 = df15["close"].shift(1)
        tr15 = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc15).abs(), (df15["low"] - pc15).abs()))
        df15["atr14"] = tr15.rolling(14).mean()
        df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
        df15["date"] = df15.index.strftime("%Y-%m-%d")
        df15["time"] = df15.index.strftime("%H:%M")

        tp = (df15["high"] + df15["low"] + df15["close"]) / 3.0
        pv = tp * df15["volume"]
        df15["vwap"] = pv.groupby(df15["date"]).cumsum() / df15["volume"].groupby(df15["date"]).cumsum().replace(0, np.nan)

        # Bar delta proxy on 15m and last 5m bar delta
        rng15 = (df15["high"] - df15["low"]).replace(0, np.nan)
        df15["d15"] = (((2.0 * (df15["close"] - df15["low"]) / rng15) - 1.0).fillna(0.0) * 100.0)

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
            pdh, pdo, pdc, h3, ema20 = d_map[d_str]
            all_dates.add(d_str)
            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            vwaps = g["vwap"].to_numpy(dtype=float)
            d15s = g["d15"].to_numpy(dtype=float)
            d5s = g["d5"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            if times[0] != "09:15":
                continue

            orb_hi = highs[0]
            pdh_fresh = pdh > 0 and orb_hi < pdh
            h3_fresh = math.isfinite(h3) and h3 > 0 and orb_hi < h3
            below_ema20 = pdc < ema20
            prior_red = pdc < pdo
            gap_up = (opens[0] - pdc) / pdc * 100.0 >= 0.8

            taken = set()

            def _sim(bname, start_j, ep, sw_hi, atr, r_mult):
                if bname in taken or start_j >= len(g):
                    return
                sl = sw_hi + 0.5 * atr
                rp = (sl - ep) / ep
                if not (0.003 <= rp <= 0.030):
                    return
                tgt = ep - max(r_mult * (sl - ep), ep * 0.008)
                ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, start_j, "SHORT", ep, sl, tgt, rp)
                buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                taken.add(bname)

            for i in range(1, len(g) - 2):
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
                close_pos = (closes[i] - lows[i]) / rng  # 0.0 = at low, 1.0 = at high
                d5 = d5s[i]
                ep = opens[i + 1]

                sw_pdh = pdh_fresh and highs[i] > pdh and closes[i] < pdh
                sw_orb = highs[i] > orb_hi and closes[i] < orb_hi
                sw_3d = h3_fresh and highs[i] > h3 and closes[i] < h3

                if not (sw_pdh or sw_orb or sw_3d):
                    continue

                # Check next-bar trap spring breakdown below sweep bar low
                spring_j = None
                spring_ep = None
                for k in (i + 1, i + 2):
                    if k < len(g) and lows[k] < lows[i] and closes[k - 1] < pdh:
                        spring_j = k
                        spring_ep = min(opens[k], lows[i])
                        break

                if sw_pdh:
                    if uw_pct >= 70.0 and d5 <= -10.0:
                        _sim("0_BASE_PDH_W70_OF10_1.5R", i + 1, ep, highs[i], atr, 1.5)
                        _sim("0b_BASE_PDH_W70_OF10_2.0R", i + 1, ep, highs[i], atr, 2.0)
                        if below_ema20:
                            _sim("1_HTF_BelowEMA20_PDH_W70_OF10_1.5R", i + 1, ep, highs[i], atr, 1.5)
                            _sim("2_HTF_BelowEMA20_PDH_W70_OF10_2.0R", i + 1, ep, highs[i], atr, 2.0)
                            _sim("21_COMBO_BelowEMA20_PDH_W70_OF10_1.0R", i + 1, ep, highs[i], atr, 1.0)
                        if prior_red:
                            _sim("3_HTF_PriorDayRed_PDH_W70_OF10_1.5R", i + 1, ep, highs[i], atr, 1.5)
                            _sim("4_HTF_PriorDayRed_PDH_W70_OF10_2.0R", i + 1, ep, highs[i], atr, 2.0)
                            _sim("22_COMBO_PriorRed_PDH_W70_OF10_1.0R", i + 1, ep, highs[i], atr, 1.0)
                        if gap_up:
                            _sim("11_GapUpFade_PDH_W70_OF10_1.5R", i + 1, ep, highs[i], atr, 1.5)
                        if ep > vw + 0.5 * atr:
                            _sim("12_ExtVWAP0.5_PDH_W70_OF10_1.5R", i + 1, ep, highs[i], atr, 1.5)
                            if spring_j is not None:
                                _sim("16_COMBO_ExtVWAP_TrapSpring_PDH_1.5R", spring_j, spring_ep, highs[i], atr, 1.5)
                        if spring_j is not None:
                            _sim("7_TrapSpring_BrkLow_PDH_W70_OF10_1.5R", spring_j, spring_ep, highs[i], atr, 1.5)
                            _sim("8_TrapSpring_BrkLow_PDH_W70_OF10_2.0R", spring_j, spring_ep, highs[i], atr, 2.0)

                    # Delta flip (prev bar net buyers, current bar net sellers)
                    if uw_pct >= 70.0 and d15s[i - 1] >= 20.0 and d5 <= -15.0:
                        _sim("5_DeltaFlip_BuyToSell_PDH_W70_1.5R", i + 1, ep, highs[i], atr, 1.5)
                        _sim("6_DeltaFlip_BuyToSell_PDH_W70_2.0R", i + 1, ep, highs[i], atr, 2.0)

                    # Osler absorption: RVOL >= 2.0 + deep close in bottom 25% of bar
                    if vr >= 2.0 and close_pos <= 0.25:
                        _sim("9_Absorption_RVOL2_Bot25_PDH_1.5R", i + 1, ep, highs[i], atr, 1.5)
                        _sim("10_Absorption_RVOL2_Bot25_PDH_2.0R", i + 1, ep, highs[i], atr, 2.0)

                    if below_ema20 and vr >= 2.0 and uw_pct >= 65.0:
                        _sim("13_COMBO_BelowEMA20_RVOL2_PDH_W65_1.5R", i + 1, ep, highs[i], atr, 1.5)
                        _sim("14_COMBO_BelowEMA20_RVOL2_PDH_W65_2.0R", i + 1, ep, highs[i], atr, 2.0)

                    if prior_red and close_pos <= 0.25:
                        _sim("15_COMBO_PriorRed_Bot25_PDH_1.5R", i + 1, ep, highs[i], atr, 1.5)

                    if close_pos <= 0.30 and d5 <= -10.0:
                        _sim("20_COMBO_PDH_CloseBot30_OF10_1.0R", i + 1, ep, highs[i], atr, 1.0)

                if sw_pdh or sw_orb:
                    if uw_pct >= 70.0 and d5 <= -10.0:
                        _sim("17_COMBO_PDH_ORB_W70_OF10_2.0R", i + 1, ep, highs[i], atr, 2.0)
                        if below_ema20:
                            _sim("18_COMBO_PDH_ORB_BelowEMA20_W70_2.0R", i + 1, ep, highs[i], atr, 2.0)

                if (sw_pdh or sw_3d) and below_ema20 and uw_pct >= 65.0 and d5 <= -10.0:
                    _sim("19_COMBO_PDH_3DHigh_BelowEMA20_W65_2.0R", i + 1, ep, highs[i], atr, 2.0)

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))
    print(f"\n=== SSRN & MICROSTRUCTURE PDH SWEEP TEST ({len(syms)} F&O | {n_days}d: Train {n_train}d | OOS {n_oos}d) ===")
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
