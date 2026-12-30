"""
scripts/backtest_v1_nday_lookback.py
------------------------------------
Tests V1 (Major Anchor Liquidity Sweep) across multiple N-day high lookbacks
on 205 F&O stocks (577 days: Train < 2025-09-01 vs OOS >= 2025-09-01):
  Lookbacks: 3D, 5D (1 week), 7D, 10D (2 weeks), 14D, 15D, 20D (1 month),
             22D (trading month), 30D, 45D, 60D (quarter).

Same clean V1 rules (zero curve-fitting):
  - Morning window: 09:30 - 11:15 IST (15m bars)
  - Fresh level: 09:15-09:30 ORB High < N-Day High
  - True sweep: High > N-Day High AND Close < N-Day High
  - Rejection: Upper Wick >= 70%
  - Volume shock: RVOL >= 1.5x (vs prior 20 15m bars)
  - Flow confirmation: last 5m Delta <= -10%
  - Risk: SL = Sweep High + 0.5 * ATR(14), Target = 2.0R (min 1.0%), EOD 15:15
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

from backtest_scalping_5m_100stocks import CAP_PER_TRADE, TRAIN_CUTOFF, calc_stats
from backtest_15m_sweep_orb_upgrade import simulate_15m_trade

LOOKBACKS = [3, 5, 7, 10, 14, 15, 20, 22, 30, 45, 60]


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


def main():
    t0 = time.time()
    fno_set = sorted({
        str(s).upper()
        for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])
    })
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in fno_set if (d1m / f"{s}.json").exists()]
    print(f"Backtesting V1 N-Day High lookbacks {LOOKBACKS} across {len(syms)} F&O stocks...", flush=True)

    buckets = {lb: [] for lb in LOOKBACKS}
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
        for lb in LOOKBACKS:
            daily[f"h{lb}"] = daily["high"].rolling(lb).max().shift(1)

        d_map = {}
        for idx, r in daily.iterrows():
            vals = {}
            ok = False
            for lb in LOOKBACKS:
                v = float(r[f"h{lb}"])
                if math.isfinite(v) and v > 0:
                    vals[lb] = v
                    ok = True
            if ok:
                d_map[idx.strftime("%Y-%m-%d")] = vals

        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        pc15 = df15["close"].shift(1)
        tr15 = np.maximum(
            df15["high"] - df15["low"],
            np.maximum((df15["high"] - pc15).abs(), (df15["low"] - pc15).abs())
        )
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
            lvls = d_map[d_str]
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
            taken = set()

            for i in range(1, len(g) - 1):
                t = times[i]
                if t < "09:30" or t > "11:15":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 1.5 or d5s[i] > -10.0:
                    continue
                o, h, l, c = opens[i], highs[i], lows[i], closes[i]
                rng = h - l
                if rng <= 0:
                    continue
                uw = (h - max(o, c)) / rng
                if uw < 0.70:
                    continue
                ep = opens[i + 1]
                sl = h + 0.5 * atr
                rp = (sl - ep) / ep
                if not (0.003 <= rp <= 0.030):
                    continue
                tgt = ep - max(2.0 * (sl - ep), ep * 0.010)
                ret_cached = None

                for lb in LOOKBACKS:
                    if lb in taken or lb not in lvls:
                        continue
                    lvl = lvls[lb]
                    if orb_hi < lvl and h > lvl and c < lvl:
                        if ret_cached is None:
                            ret_cached, _ = simulate_15m_trade(
                                opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp
                            )
                        buckets[lb].append({
                            "date": d_str, "sym": sym,
                            "net_pnl": ret_cached * CAP_PER_TRADE,
                            "r": ret_cached / rp
                        })
                        taken.add(lb)

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))

    print(f"\n=== V1 N-DAY HIGH LOOKBACK SWEEP ({len(syms)} F&O | {n_days}d: Train {n_train}d | OOS {n_oos}d) ===")
    print(f"{'Lookback':<10} | {'n (/d)':>11} | {'WR [95% CI]':>19} | {'PF':>5} | {'E(R) [95% CI]':>21} | {'Train PF':>8} | {'OOS PF':>6} | {'Net PnL':>10}")
    print("-" * 112)
    for lb in LOOKBACKS:
        trs = buckets[lb]
        sa = calc_stats(trs, n_days, "ALL")
        st = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TR")
        so = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OO")
        wins = sum(1 for t in trs if t["net_pnl"] > 0)
        wl, wh = wilson_ci(wins, len(trs))
        er, el, eh = exp_r_ci([t["r"] for t in trs])
        print(
            f"{lb:2d}-Day     | {sa['trades']:4d} ({sa['calls_per_day']:.2f}) | "
            f"{sa['wr']:4.1f}% [{wl:4.1f}..{wh:4.1f}] | {sa['pf']:5.2f} | "
            f"{er:+.3f} [{el:+.2f}..{eh:+.2f}] | {st['pf']:8.2f} | {so['pf']:6.2f} | "
            f"₹{sa['total_pnl']:+9,.0f}"
        )


if __name__ == "__main__":
    main()
