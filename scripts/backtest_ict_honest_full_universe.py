"""
scripts/backtest_ict_honest_full_universe.py
--------------------------------------------
Strict, anti-overfit backtest of core canonical ICT intraday models
across the FULL liquid NSE universe (~995 stocks in data/universe_filtered.json):

  1. ICT 2022 (PDH/PDL Sweep + MSS + FVG) — Raw & RVOL>=1.5x
  2. ICT OTE (PDH/PDL Sweep + MSS + 0.618-0.786 retracement)
  3. ICT Judas Swing (09:15-09:45 ORB manipulation -> 09:45-11:00 reversal)
  4. ICT Silver Bullet (10:00-11:00 IST Sweep/MSS + FVG) — Raw & RVOL>=1.5x
  5. ICT FVG CE 50% (Consequent Encroachment + Daily EMA20 + RVOL>=1.5x)

Strict statistical rigor:
  - Train (< 2025-10-01) vs OOS (>= 2025-10-01)
  - 95% Wilson CI on Win Rate, 95% CI on Expectancy E(R)
  - Leave-top-5-winners-out PF (noT5_PF) to catch outlier inflation
  - Realistic NSE intraday friction (MIS_COST = 0.0006 inside simulate_15m_trade)
"""

import json
import math
import os
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))

from backtest_scalping_5m_100stocks import CAP_PER_TRADE, TRAIN_CUTOFF, calc_stats
from backtest_15m_sweep_orb_upgrade import simulate_15m_trade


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


def pf_drop_top5(trs):
    pnls = sorted((t["net_pnl"] for t in trs), reverse=True)
    if len(pnls) <= 10:
        return 0.0
    trimmed = pnls[5:]
    gw = sum(x for x in trimmed if x > 0)
    gl = abs(sum(x for x in trimmed if x < 0))
    return (gw / gl) if gl > 0 else 0.0


def process_symbol(args):
    sym, path_str = args
    p = Path(path_str)
    local_buckets = defaultdict(list)
    local_dates = set()
    try:
        raw = json.loads(p.read_text(encoding="utf-8")).get("candles", [])
        if len(raw) < 10000:
            return local_buckets, local_dates
        df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
        df1["dt"] = pd.to_datetime(df1["ts"])
        df1 = df1.set_index("dt").sort_index()
    except Exception:
        return local_buckets, local_dates

    daily = df1.resample("1D").agg({"high": "max", "low": "min", "close": "last"}).dropna()
    daily["pdh"] = daily["high"].shift(1)
    daily["pdl"] = daily["low"].shift(1)
    daily["pdc"] = daily["close"].shift(1)
    daily["ema20"] = daily["close"].ewm(span=20, adjust=False).mean().shift(1)
    d_map = {
        idx.strftime("%Y-%m-%d"): (float(r["pdh"]), float(r["pdl"]), float(r["pdc"]), float(r["ema20"]))
        for idx, r in daily.iterrows()
        if math.isfinite(r["pdh"]) and math.isfinite(r["pdl"]) and math.isfinite(r["ema20"])
    }

    df = df1.resample("15min", label="left", closed="left").agg({
        "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
    }).dropna(subset=["open", "close"])
    pc = df["close"].shift(1)
    tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
    df["atr14"] = tr.rolling(14).mean()
    df["vol20"] = df["volume"].rolling(20).mean().shift(1)
    df["date"] = df.index.strftime("%Y-%m-%d")
    df["time"] = df.index.strftime("%H:%M")

    for d_str, g in df.groupby("date"):
        if d_str not in d_map or len(g) < 18:
            continue
        local_dates.add(d_str)
        pdh, pdl, pdc, ema20 = d_map[d_str]
        opens = g["open"].to_numpy(dtype=float)
        highs = g["high"].to_numpy(dtype=float)
        lows = g["low"].to_numpy(dtype=float)
        closes = g["close"].to_numpy(dtype=float)
        vols = g["volume"].to_numpy(dtype=float)
        vol20s = g["vol20"].to_numpy(dtype=float)
        atrs = g["atr14"].to_numpy(dtype=float)
        times = g["time"].to_numpy()
        n = len(opens)
        taken = set()

        def _sim(bname, start_j, side, ep, sl, rm=2.0):
            if bname in taken or start_j >= n:
                return
            rp = ((ep - sl) / ep) if side == "LONG" else ((sl - ep) / ep)
            if not (0.0025 <= rp <= 0.030):
                return
            tgt = (ep + max(rm * (ep - sl), ep * 0.008)) if side == "LONG" else (ep - max(rm * (sl - ep), ep * 0.008))
            ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, start_j, side, ep, sl, tgt, rp)
            local_buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
            taken.add(bname)

        # Judas Swing Opening Range (09:15 & 09:30 -> 2x15m bars = 09:15-09:45)
        judas_hi, judas_lo = 0.0, 0.0
        if n >= 3 and times[0] == "09:15" and times[1] == "09:30":
            judas_hi = float(max(highs[0], highs[1]))
            judas_lo = float(min(lows[0], lows[1]))

        for i in range(2, n - 3):
            t = times[i]
            atr = atrs[i]
            if not math.isfinite(atr) or atr <= 0:
                continue
            vr = vols[i - 1] / max(vol20s[i - 1], 1.0) if math.isfinite(vol20s[i - 1]) else 0.0
            in_sb = ("10:00" <= t <= "11:00")
            in_sess = ("09:30" <= t <= "14:00")

            # --- 3. ICT Judas Swing (09:45 - 11:00) ---
            if judas_hi > 0 and "09:45" <= t <= "11:00":
                rng_b = max(highs[i] - lows[i], 1e-9)
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng_b
                lo_w = (min(opens[i], closes[i]) - lows[i]) / rng_b
                if highs[i] > judas_hi and closes[i] < judas_hi and hi_w >= 0.50:
                    _sim("3_Judas_Swing_SHORT_2R", i + 1, "SHORT", closes[i], highs[i] + 0.25 * atr, 2.0)
                    if vols[i] / max(vol20s[i], 1.0) >= 1.5 if math.isfinite(vol20s[i]) else False:
                        _sim("3b_Judas_Swing_RV1.5_SHORT_2R", i + 1, "SHORT", closes[i], highs[i] + 0.25 * atr, 2.0)
                if lows[i] < judas_lo and closes[i] > judas_lo and lo_w >= 0.50:
                    _sim("3_Judas_Swing_LONG_2R", i + 1, "LONG", closes[i], lows[i] - 0.25 * atr, 2.0)
                    if vols[i] / max(vol20s[i], 1.0) >= 1.5 if math.isfinite(vol20s[i]) else False:
                        _sim("3b_Judas_Swing_RV1.5_LONG_2R", i + 1, "LONG", closes[i], lows[i] - 0.25 * atr, 2.0)

            if i < 4 or not in_sess:
                continue

            lo_w = max(0, i - 6)
            sw_hi = float(np.max(highs[lo_w:i]))
            sw_lo = float(np.min(lows[lo_w:i]))
            mss_lo = float(np.min(lows[max(0, i - 5):i - 1]))
            mss_hi = float(np.max(highs[max(0, i - 5):i - 1]))
            swept_pdh = (pdh > 0 and sw_hi > pdh and closes[i] < pdh)
            swept_pdl = (pdl > 0 and sw_lo < pdl and closes[i] > pdl)
            bear_mss = (closes[i - 1] < mss_lo or closes[i] < mss_lo)
            bull_mss = (closes[i - 1] > mss_hi or closes[i] > mss_hi)
            htf_bear = (pdc < ema20)
            htf_bull = (pdc > ema20)

            # --- 2. ICT OTE (0.618 - 0.786 retracement after PDH/PDL sweep + MSS) ---
            if swept_pdh and bear_mss and (sw_hi - closes[i]) >= 0.8 * atr:
                leg = sw_hi - closes[i]
                ote_lo = closes[i] + 0.618 * leg
                ote_hi = closes[i] + 0.786 * leg
                for j in range(i + 1, min(n - 1, i + 7)):
                    if highs[j] >= ote_lo:
                        ep = min(max(opens[j], ote_lo), ote_hi)
                        _sim("2_OTE_62_79_PDH_SHORT_2R", j + 1, "SHORT", ep, sw_hi + 0.3 * atr, 2.0)
                        break

            if swept_pdl and bull_mss and (closes[i] - sw_lo) >= 0.8 * atr:
                leg = closes[i] - sw_lo
                ote_hi = closes[i] - 0.618 * leg
                ote_lo = closes[i] - 0.786 * leg
                for j in range(i + 1, min(n - 1, i + 7)):
                    if lows[j] <= ote_hi:
                        ep = max(min(opens[j], ote_hi), ote_lo)
                        _sim("2_OTE_62_79_PDL_LONG_2R", j + 1, "LONG", ep, sw_lo - 0.3 * atr, 2.0)
                        break

            # --- Bearish FVG ---
            if highs[i] < lows[i - 2] and closes[i - 1] < opens[i - 1]:
                f_lo, f_hi = float(highs[i]), float(lows[i - 2])
                if (f_hi - f_lo) >= 0.20 * atr:
                    ce = 0.5 * (f_lo + f_hi)
                    for j in range(i + 1, min(n - 1, i + 7)):
                        if highs[j] >= f_lo:
                            ep = min(max(opens[j], f_lo), f_hi)
                            if swept_pdh and bear_mss:
                                _sim("1_ICT2022_PDH_SHORT_2R", j + 1, "SHORT", ep, sw_hi + 0.3 * atr, 2.0)
                                if vr >= 1.5:
                                    _sim("1b_ICT2022_PDH_RV1.5_SHORT_2R", j + 1, "SHORT", ep, sw_hi + 0.3 * atr, 2.0)
                            if in_sb and bear_mss and swept_pdh:
                                _sim("4_SilverBullet_PDH_SHORT_2R", j + 1, "SHORT", ep, sw_hi + 0.3 * atr, 2.0)
                                if vr >= 1.5:
                                    _sim("4b_SilverBullet_PDH_RV1.5_SHORT_2R", j + 1, "SHORT", ep, sw_hi + 0.3 * atr, 2.0)
                            if htf_bear and vr >= 1.5 and highs[j] >= ce:
                                _sim("5_FVG_CE50_HTF_RV1.5_SHORT_2R", j + 1, "SHORT", min(max(opens[j], ce), f_hi), f_hi + 0.3 * atr, 2.0)
                            break

            # --- Bullish FVG ---
            if lows[i] > highs[i - 2] and closes[i - 1] > opens[i - 1]:
                f_lo, f_hi = float(highs[i - 2]), float(lows[i])
                if (f_hi - f_lo) >= 0.20 * atr:
                    ce = 0.5 * (f_lo + f_hi)
                    for j in range(i + 1, min(n - 1, i + 7)):
                        if lows[j] <= f_hi:
                            ep = max(min(opens[j], f_hi), f_lo)
                            if swept_pdl and bull_mss:
                                _sim("1_ICT2022_PDL_LONG_2R", j + 1, "LONG", ep, sw_lo - 0.3 * atr, 2.0)
                                if vr >= 1.5:
                                    _sim("1b_ICT2022_PDL_RV1.5_LONG_2R", j + 1, "LONG", ep, sw_lo - 0.3 * atr, 2.0)
                            if in_sb and bull_mss and swept_pdl:
                                _sim("4_SilverBullet_PDL_LONG_2R", j + 1, "LONG", ep, sw_lo - 0.3 * atr, 2.0)
                                if vr >= 1.5:
                                    _sim("4b_SilverBullet_PDL_RV1.5_LONG_2R", j + 1, "LONG", ep, sw_lo - 0.3 * atr, 2.0)
                            if htf_bull and vr >= 1.5 and lows[j] <= ce:
                                _sim("5_FVG_CE50_HTF_RV1.5_LONG_2R", j + 1, "LONG", max(min(opens[j], ce), f_lo), f_lo - 0.3 * atr, 2.0)
                            break

    return dict(local_buckets), local_dates


def main():
    t0 = time.time()
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    d1m = Path("data/ohlcv_1m_full")
    tasks = [(s, str(d1m / f"{s}.json")) for s in universe if (d1m / f"{s}.json").exists()]
    print(f"Testing canonical ICT models across FULL NSE universe ({len(tasks)} stocks, 15m, anti-overfit audit)...", flush=True)

    buckets = defaultdict(list)
    all_dates = set()
    workers = min(4, max(1, (os.cpu_count() or 2) - 1))
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for idx, (lb, ld) in enumerate(ex.map(process_symbol, tasks, chunksize=12), 1):
            for k, v in lb.items():
                buckets[k].extend(v)
            all_dates.update(ld)
            if idx % 200 == 0 or idx == len(tasks):
                print(f"  ...{idx}/{len(tasks)} stocks ({time.time() - t0:.1f}s)", flush=True)

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))

    order = [
        "1_ICT2022_PDH_SHORT_2R", "1_ICT2022_PDL_LONG_2R",
        "1b_ICT2022_PDH_RV1.5_SHORT_2R", "1b_ICT2022_PDL_RV1.5_LONG_2R",
        "2_OTE_62_79_PDH_SHORT_2R", "2_OTE_62_79_PDL_LONG_2R",
        "3_Judas_Swing_SHORT_2R", "3_Judas_Swing_LONG_2R",
        "3b_Judas_Swing_RV1.5_SHORT_2R", "3b_Judas_Swing_RV1.5_LONG_2R",
        "4_SilverBullet_PDH_SHORT_2R", "4_SilverBullet_PDL_LONG_2R",
        "4b_SilverBullet_PDH_RV1.5_SHORT_2R", "4b_SilverBullet_PDL_RV1.5_LONG_2R",
        "5_FVG_CE50_HTF_RV1.5_SHORT_2R", "5_FVG_CE50_HTF_RV1.5_LONG_2R",
    ]
    print(f"\n=== CANONICAL ICT MODELS | FULL NSE ({len(tasks)} stocks | {n_days}d | Train<{TRAIN_CUTOFF} vs OOS) ===")
    print(f"{'Strategy':<34} | {'n (/d)':>11} | {'WR [95% CI]':>19} | {'PF':>5} | {'noT5':>5} | {'E(R) [95% CI]':>21} | {'TrPF':>5} | {'OOSPF':>5} | {'Net PnL':>11}")
    print("-" * 142)

    out_rows = []
    for k in order:
        trs = buckets[k]
        if not trs:
            print(f"{k:<34} |    0 (0.00) |")
            continue
        sa = calc_stats(trs, n_days, "ALL")
        st = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TR")
        so = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OO")
        wins = sum(1 for t in trs if t["net_pnl"] > 0)
        wl, wh = wilson_ci(wins, len(trs))
        er, el, eh = exp_r_ci([t["r"] for t in trs])
        not5 = pf_drop_top5(trs)
        print(
            f"{k:<34} | {sa['trades']:4d} ({sa['calls_per_day']:4.2f}) | "
            f"{sa['wr']:4.1f}% [{wl:4.1f}..{wh:4.1f}] | {sa['pf']:5.2f} | {not5:5.2f} | "
            f"{er:+6.3f} [{el:+.2f}..{eh:+.2f}] | {st['pf']:5.2f} | {so['pf']:5.2f} | ₹{sa['total_pnl']:>10,.0f}"
        )
        out_rows.append({
            "strategy": k, "trades": sa["trades"], "calls_per_day": sa["calls_per_day"],
            "wr": sa["wr"], "wr_ci": [round(wl, 2), round(wh, 2)],
            "pf": sa["pf"], "no_top5_pf": round(not5, 3),
            "exp_r": round(er, 4), "exp_r_ci": [round(el, 4), round(eh, 4)],
            "train_pf": st["pf"], "oos_pf": so["pf"], "net_pnl": sa["total_pnl"],
        })

    Path("data/backtest_ict_honest_full_universe.json").write_text(json.dumps({
        "universe_size": len(tasks),
        "days": n_days,
        "train_cutoff": TRAIN_CUTOFF,
        "results": out_rows,
    }, indent=2), encoding="utf-8")
    print(f"\nSaved to data/backtest_ict_honest_full_universe.json ({time.time() - t0:.1f}s)")


if __name__ == "__main__":
    main()
