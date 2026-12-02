"""
scripts/backtest_trap_liquidity_sweep_mss.py
--------------------------------------------
Backtests the exact "Trap Liquidity Sweep + Market Structure Shift (MSS)" rules:
  1. Liquidity Pool: Prior Day Low (PDL) or Equal Lows.
  2. The Sweep / Trap: Candle wicks below PDL and closes back above PDL (long lower wick, IBS >= 0.50).
  3. Market Structure Shift (MSS / CHoCH): Do NOT buy the sweep candle! Wait within 4 bars
     for price to break ABOVE the internal 4-bar swing high formed before/at the sweep.
  4. Entry: Next-Bar Open after MSS confirmation; SL below the Sweep Wick Low; Target 2.0R.
  5. Tested on 5m and 15m across Top-80 NSE stocks (576 days, 0.06% MIS cost).
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")

from backtest_scalping_5m_100stocks import (
    MIS_COST,
    CAP_PER_TRADE,
    TRAIN_CUTOFF,
    calc_stats,
    get_top100_symbols,
)


def main():
    syms = get_top100_symbols()
    print(f"Testing Trap Liquidity Sweep + MSS across Top-{len(syms)} NSE stocks...")
    d1m = Path("data/ohlcv_1m_full")

    buckets = {
        "TrapLiqSweep_MSS_5m_All": [],
        "TrapLiqSweep_MSS_15m_All": [],
        "TrapLiqSweep_MSS_15m_Uptrend50": [],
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

        daily = df1.resample("1D").agg({"low": "min", "close": "last"}).dropna()
        daily["pdl"] = daily["low"].shift(1)
        daily["ema50_d"] = daily["close"].ewm(span=50, adjust=False).mean()
        daily["uptrend"] = daily["close"].shift(1) > daily["ema50_d"].shift(1)
        day_info = {
            idx.strftime("%Y-%m-%d"): (float(r["pdl"]), bool(r["uptrend"]))
            for idx, r in daily.iterrows()
            if math.isfinite(r["pdl"])
        }

        for rule, mode_list, max_h in [
            ("5min", ["TrapLiqSweep_MSS_5m_All"], 24),
            ("15min", ["TrapLiqSweep_MSS_15m_All", "TrapLiqSweep_MSS_15m_Uptrend50"], 12),
        ]:
            dft = df1.resample(rule, label="left", closed="left").agg({
                "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
            }).dropna(subset=["open", "close"])
            dft["date"] = dft.index.strftime("%Y-%m-%d")
            dft["time"] = dft.index.strftime("%H:%M")

            for d_str, g in dft.groupby("date"):
                info = day_info.get(d_str)
                if info is None or len(g) < (20 if rule == "15min" else 60):
                    continue
                pdl, is_up = info
                all_dates.add(d_str)

                opens = g["open"].to_numpy(dtype=float)
                highs = g["high"].to_numpy(dtype=float)
                lows = g["low"].to_numpy(dtype=float)
                closes = g["close"].to_numpy(dtype=float)
                times = g["time"].to_numpy()
                n_bars = len(g)

                for mode in mode_list:
                    if mode == "TrapLiqSweep_MSS_15m_Uptrend50" and not is_up:
                        continue
                    in_pos = False
                    ep = sl = tgt = risk_pct = 0.0
                    hold = 0
                    traded_today = False
                    pending_sweep = None  # (sweep_low, mss_target_hi, expiry_bar)

                    for i in range(4, n_bars - 1):
                        t = times[i]
                        if in_pos:
                            hold += 1
                            ex = None
                            if opens[i] <= sl:
                                ex = opens[i]
                            elif lows[i] <= sl:
                                ex = sl
                            elif opens[i] >= tgt:
                                ex = opens[i]
                            elif highs[i] >= tgt:
                                ex = tgt
                            elif hold >= max_h or t >= "15:10":
                                ex = closes[i]

                            if ex is not None:
                                ret = (ex - ep) / ep - MIS_COST
                                net = ret * CAP_PER_TRADE
                                buckets[mode].append({"date": d_str, "sym": sym, "net_pnl": net, "r": ret / risk_pct})
                                in_pos = False
                            continue

                        if traded_today or t < "09:30" or t > "14:15":
                            continue

                        # Step 3: Check if pending sweep breaks internal swing high (MSS!)
                        if pending_sweep is not None:
                            sw_lo, mss_hi, exp_i = pending_sweep
                            if i > exp_i or lows[i] < sw_lo:
                                pending_sweep = None
                            elif closes[i] > mss_hi:
                                ep = opens[i + 1]
                                sl_cand = min(sw_lo, ep * 0.992)
                                risk_pct = (ep - sl_cand) / ep
                                if 0.003 <= risk_pct <= 0.015:
                                    sl = sl_cand
                                    tgt = ep * (1.0 + 2.0 * risk_pct)
                                    in_pos = True
                                    traded_today = True
                                    hold = 0
                                pending_sweep = None
                                continue

                        # Step 2: Detect Trap Sweep of PDL (wick below PDL, close back above PDL)
                        rng = highs[i] - lows[i]
                        ibs = (closes[i] - lows[i]) / rng if rng > 0 else 0.5
                        if lows[i] < pdl and closes[i] > pdl and ibs >= 0.50:
                            mss_hi = float(np.max(highs[i - 3:i + 1]))
                            pending_sweep = (lows[i], mss_hi, i + 4)

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"Total trading days: {len(all_dates)} (Train: {trn_days}, OOS: {oos_days})")

    out = {}
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        out[name] = {"train": st_tr, "oos": st_os, "all": st_all}
        print(f"\n=== {name} ===")
        print(f"  TRAIN: n={st_tr['trades']:<5} ({st_tr['calls_per_day']:>5}/day) | WR={st_tr['wr']:>5.2f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+10,.0f}")
        print(f"  OOS  : n={st_os['trades']:<5} ({st_os['calls_per_day']:>5}/day) | WR={st_os['wr']:>5.2f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+10,.0f}")
        print(f"  ALL  : n={st_all['trades']:<5} ({st_all['calls_per_day']:>5}/day) | WR={st_all['wr']:>5.2f}% | PF={st_all['pf']:>4.2f}")

    Path("data/trap_liq_sweep_mss_study.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
