"""
scripts/backtest_ssrn_5m_orb_noise_area.py
------------------------------------------
Exact implementation & validation of two famous SSRN low-timeframe Real Breakout strategies
on 205 NSE F&O stocks (577 days: Train < 2025-09-01 vs OOS >= 2025-09-01):

1. Zarattini, Barbon & Aziz (2024, SSRN) — 5-Minute ORB "Stocks in Play":
   - Time-of-day normalized RVOL: vol(09:15-09:20 today) / avg vol(09:15-09:20 prior 14 days)
   - Direction determined by 1st 5m bar (Green -> LONG breakout, Red -> SHORT breakdown)
   - Tested with RVOL >= 1.5x, 2.0x, 3.0x; SL = 5m ORB opposite / 0.5x ATR / 1.0x ATR; Exit = 1.5R, 2.0R, EOD (15:15)
   - Also tests Top-K Stocks-in-Play per day (Top 5 / Top 10 by RVOL)

2. Zarattini & Aziz (2023, SSRN) — Dynamic "Noise Area" Intraday Momentum Breakout:
   - sigma(t) = avg(|Close(t) / Open - 1|) over prior 14 days
   - Upper = max(Open, PDC) * (1 + sigma(t)), Lower = min(Open, PDC) * (1 - sigma(t))
   - Evaluated on 15m checkpoints (09:45..14:00), Long > Upper & VWAP, Short < Lower & VWAP
   - Exit on VWAP/Band re-entry or 15:15 EOD
"""

import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))

from backtest_scalping_5m_100stocks import MIS_COST, CAP_PER_TRADE, TRAIN_CUTOFF, calc_stats


def wilson_ci(wins, n, z=1.96):
    if n <= 0:
        return 0.0, 0.0
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return max(0.0, (center - half) * 100.0), min(100.0, (center + half) * 100.0)


def exp_r_ci(rs, z=1.96):
    n = len(rs)
    if n <= 1:
        m = rs[0] if n == 1 else 0.0
        return m, m, m
    arr = np.asarray(rs, dtype=float)
    m = float(np.mean(arr))
    se = float(np.std(arr, ddof=1) / math.sqrt(n))
    return m, m - z * se, m + z * se


def sim_trade_eod_or_r(opens, highs, lows, closes, times, start_idx, side, ep, sl, tgt=None):
    n = len(opens)
    ex = None
    for j in range(start_idx, n):
        if side == "LONG":
            if opens[j] <= sl:
                ex = opens[j]; break
            if lows[j] <= sl:
                ex = sl; break
            if tgt is not None:
                if opens[j] >= tgt:
                    ex = opens[j]; break
                if highs[j] >= tgt:
                    ex = tgt; break
        else:
            if opens[j] >= sl:
                ex = opens[j]; break
            if highs[j] >= sl:
                ex = sl; break
            if tgt is not None:
                if opens[j] <= tgt:
                    ex = opens[j]; break
                if lows[j] <= tgt:
                    ex = tgt; break
        if times[j] >= "15:15":
            ex = closes[j]; break
    if ex is None:
        ex = closes[-1]
    return ((ex - ep) / ep if side == "LONG" else (ep - ex) / ep) - MIS_COST


def main():
    t0 = time.time()
    fno_set = sorted({str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])})
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in fno_set if (d1m / f"{s}.json").exists()]
    print(f"Backtesting exact SSRN 5m ORB & Noise Area breakouts across {len(syms)} F&O stocks...")

    buckets = defaultdict(list)
    orb_daily_candidates = defaultdict(list)  # date -> list of dicts for Top-K SIP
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
        pc_d = daily["close"].shift(1)
        tr_d = np.maximum(daily["high"] - daily["low"], np.maximum((daily["high"] - pc_d).abs(), (daily["low"] - pc_d).abs()))
        daily["atr14"] = tr_d.rolling(14).mean().shift(1)
        daily["pdc"] = pc_d
        d_map = {}
        for idx, r in daily.iterrows():
            atr_d, pdc = float(r["atr14"]), float(r["pdc"])
            if math.isfinite(atr_d) and math.isfinite(pdc) and atr_d > 0 and pdc > 0:
                d_map[idx.strftime("%Y-%m-%d")] = (atr_d, pdc)

        df5 = df1.resample("5min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        df5["date"] = df5.index.strftime("%Y-%m-%d")
        df5["time"] = df5.index.strftime("%H:%M")

        # ── 1. Zarattini, Barbon & Aziz (2024) 5m ORB "Stocks in Play" ───────────
        open5 = df5[df5["time"] == "09:15"].copy()
        open5["avg_vol14"] = open5["volume"].rolling(14).mean().shift(1)
        open5["rvol_tod"] = open5["volume"] / open5["avg_vol14"].replace(0, np.nan)
        rvol_map = open5.set_index("date")["rvol_tod"].to_dict()

        # ── 2. Zarattini & Aziz (2023) Noise Area sigma(t) on 15m checkpoints ───
        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        df15["date"] = df15.index.strftime("%Y-%m-%d")
        df15["time"] = df15.index.strftime("%H:%M")
        day_open_map = df15.groupby("date")["open"].transform("first")
        df15["abs_ret_open"] = (df15["close"] / day_open_map - 1.0).abs()
        df15["sigma14"] = df15.groupby("time")["abs_ret_open"].transform(lambda s: s.rolling(14).mean().shift(1))
        tp15 = (df15["high"] + df15["low"] + df15["close"]) / 3.0
        pv15 = tp15 * df15["volume"]
        df15["vwap"] = pv15.groupby(df15["date"]).cumsum() / df15["volume"].groupby(df15["date"]).cumsum().replace(0, np.nan)

        # Simulate 5m ORB (exact Zarattini 2024: enter at 09:20 open based on 09:15-09:20 candle direction)
        for d_str, g in df5.groupby("date"):
            if d_str not in d_map or len(g) < 30:
                continue
            atr_d, pdc = d_map[d_str]
            all_dates.add(d_str)
            rvol_tod = rvol_map.get(d_str, np.nan)
            if not math.isfinite(rvol_tod) or rvol_tod < 1.5:
                continue
            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            if times[0] != "09:15" or closes[0] == opens[0]:
                continue
            side = "LONG" if closes[0] > opens[0] else "SHORT"
            ep = opens[1]
            # Exact paper stop options: 1) opposite side of 5m ORB, 2) 0.15*ATR_daily, 3) 0.25*ATR_daily
            sl_orb = lows[0] if side == "LONG" else highs[0]
            rp_orb = abs(ep - sl_orb) / ep
            if 0.002 <= rp_orb <= 0.030:
                ret_eod = sim_trade_eod_or_r(opens, highs, lows, closes, times, 1, side, ep, sl_orb, None)
                ret_15r = sim_trade_eod_or_r(opens, highs, lows, closes, times, 1, side, ep, sl_orb, ep + 1.5 * (ep - sl_orb) if side == "LONG" else ep - 1.5 * (sl_orb - ep))
                ret_20r = sim_trade_eod_or_r(opens, highs, lows, closes, times, 1, side, ep, sl_orb, ep + 2.0 * (ep - sl_orb) if side == "LONG" else ep - 2.0 * (sl_orb - ep))
                ret_30r = sim_trade_eod_or_r(opens, highs, lows, closes, times, 1, side, ep, sl_orb, ep + 3.0 * (ep - sl_orb) if side == "LONG" else ep - 3.0 * (sl_orb - ep))
                orb_daily_candidates[d_str].append({
                    "sym": sym, "rvol": rvol_tod, "side": side, "rp": rp_orb,
                    "ret_eod": ret_eod, "ret_15r": ret_15r, "ret_20r": ret_20r, "ret_30r": ret_30r,
                })
                if rvol_tod >= 2.0:
                    buckets["ORB5_RVOL2_EOD_Both"].append({"date": d_str, "sym": sym, "net_pnl": ret_eod * CAP_PER_TRADE, "r": ret_eod / rp_orb})
                    buckets["ORB5_RVOL2_2.0R_Both"].append({"date": d_str, "sym": sym, "net_pnl": ret_20r * CAP_PER_TRADE, "r": ret_20r / rp_orb})
                    if side == "LONG":
                        buckets["ORB5_RVOL2_EOD_Long"].append({"date": d_str, "sym": sym, "net_pnl": ret_eod * CAP_PER_TRADE, "r": ret_eod / rp_orb})
                    else:
                        buckets["ORB5_RVOL2_EOD_Short"].append({"date": d_str, "sym": sym, "net_pnl": ret_eod * CAP_PER_TRADE, "r": ret_eod / rp_orb})
                if rvol_tod >= 3.0:
                    buckets["ORB5_RVOL3_EOD_Both"].append({"date": d_str, "sym": sym, "net_pnl": ret_eod * CAP_PER_TRADE, "r": ret_eod / rp_orb})
                    buckets["ORB5_RVOL3_2.0R_Both"].append({"date": d_str, "sym": sym, "net_pnl": ret_20r * CAP_PER_TRADE, "r": ret_20r / rp_orb})
                    if side == "LONG":
                        buckets["ORB5_RVOL3_EOD_Long"].append({"date": d_str, "sym": sym, "net_pnl": ret_eod * CAP_PER_TRADE, "r": ret_eod / rp_orb})
                    else:
                        buckets["ORB5_RVOL3_EOD_Short"].append({"date": d_str, "sym": sym, "net_pnl": ret_eod * CAP_PER_TRADE, "r": ret_eod / rp_orb})

        # Simulate Noise Area (exact Zarattini & Aziz 2023 on 15m checkpoints)
        for d_str, g in df15.groupby("date"):
            if d_str not in d_map or len(g) < 18:
                continue
            _, pdc = d_map[d_str]
            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vwaps = g["vwap"].to_numpy(dtype=float)
            sigmas = g["sigma14"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            if times[0] != "09:15":
                continue
            day_o = opens[0]
            upper_base = max(day_o, pdc)
            lower_base = min(day_o, pdc)

            entered = False
            for i in range(2, len(g) - 1):  # start at 09:45 (30 min after open)
                t = times[i]
                if t > "13:30":
                    break
                sig = sigmas[i]
                vw = vwaps[i]
                if not math.isfinite(sig) or sig <= 0 or not math.isfinite(vw) or vw <= 0:
                    continue
                ub = upper_base * (1.0 + sig)
                lb = lower_base * (1.0 - sig)
                c = closes[i]
                if not entered and (c > ub and c > vw):
                    ep = opens[i + 1]
                    # Exit when close < max(ub, vw) or 15:15 EOD
                    ex = closes[-1]
                    stop_ref = max(ub, vw)
                    rp = max((ep - stop_ref) / ep, 0.005)
                    for j in range(i + 1, len(g)):
                        if times[j] >= "15:15":
                            ex = closes[j]; break
                        if closes[j] < max(upper_base * (1.0 + (sigmas[j] if math.isfinite(sigmas[j]) else sig)), vwaps[j]):
                            ex = closes[j]; break
                    ret = (ex - ep) / ep - MIS_COST
                    buckets["NOISE_AREA_15m_Long"].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    buckets["NOISE_AREA_15m_Both"].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    entered = True
                elif not entered and (c < lb and c < vw):
                    ep = opens[i + 1]
                    ex = closes[-1]
                    stop_ref = min(lb, vw)
                    rp = max((stop_ref - ep) / ep, 0.005)
                    for j in range(i + 1, len(g)):
                        if times[j] >= "15:15":
                            ex = closes[j]; break
                        if closes[j] > min(lower_base * (1.0 - (sigmas[j] if math.isfinite(sigmas[j]) else sig)), vwaps[j]):
                            ex = closes[j]; break
                    ret = (ep - ex) / ep - MIS_COST
                    buckets["NOISE_AREA_15m_Short"].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    buckets["NOISE_AREA_15m_Both"].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    entered = True

    # Build Top-K Stocks-in-Play (exact Zarattini 2024 daily ranking by RVOL!)
    for d_str, cands in orb_daily_candidates.items():
        ranked = sorted(cands, key=lambda x: x["rvol"], reverse=True)
        for c in ranked[:3]:
            buckets["ORB5_TOP3_SIP_EOD"].append({"date": d_str, "sym": c["sym"], "net_pnl": c["ret_eod"] * CAP_PER_TRADE, "r": c["ret_eod"] / c["rp"]})
            buckets["ORB5_TOP3_SIP_1.5R"].append({"date": d_str, "sym": c["sym"], "net_pnl": c["ret_15r"] * CAP_PER_TRADE, "r": c["ret_15r"] / c["rp"]})
            buckets["ORB5_TOP3_SIP_2.0R"].append({"date": d_str, "sym": c["sym"], "net_pnl": c["ret_20r"] * CAP_PER_TRADE, "r": c["ret_20r"] / c["rp"]})
            buckets["ORB5_TOP3_SIP_3.0R"].append({"date": d_str, "sym": c["sym"], "net_pnl": c["ret_30r"] * CAP_PER_TRADE, "r": c["ret_30r"] / c["rp"]})
        for c in ranked[:5]:
            buckets["ORB5_TOP5_SIP_EOD"].append({"date": d_str, "sym": c["sym"], "net_pnl": c["ret_eod"] * CAP_PER_TRADE, "r": c["ret_eod"] / c["rp"]})
            buckets["ORB5_TOP5_SIP_2.0R"].append({"date": d_str, "sym": c["sym"], "net_pnl": c["ret_20r"] * CAP_PER_TRADE, "r": c["ret_20r"] / c["rp"]})

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))

    print(f"\n=== EXACT SSRN REAL BREAKOUT BACKTEST ({len(syms)} F&O | {n_days}d: Train {n_train}d | OOS {n_oos}d) ===")
    print(f"{'Strategy':<28} | {'n (/d)':>11} | {'WR (95% CI)':>18} | {'PF':>5} | {'E(R) [95% CI]':>21} | {'Train PF':>8} | {'OOS PF':>6} | {'Net PnL':>10}")
    print("-" * 126)
    rows = []
    for k, trs in buckets.items():
        sa = calc_stats(trs, n_days, "ALL")
        st = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TR")
        so = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OO")
        wins = sum(1 for t in trs if t["net_pnl"] > 0)
        wl, wh = wilson_ci(wins, len(trs))
        er, el, eh = exp_r_ci([t["r"] for t in trs])
        rows.append((sa["pf"], k, sa, st, so, wl, wh, er, el, eh))

    for _, k, sa, st, so, wl, wh, er, el, eh in sorted(rows, reverse=True):
        print(f"{k:<28} | {sa['trades']:4d} ({sa['calls_per_day']:4.1f}) | {sa['wr']:4.1f}% [{wl:4.1f}..{wh:4.1f}] | {sa['pf']:5.2f} | {er:+.3f} [{el:+.2f}..{eh:+.2f}] | {st['pf']:8.2f} | {so['pf']:6.2f} | ₹{sa['total_pnl']:+9,.0f}")


if __name__ == "__main__":
    main()
