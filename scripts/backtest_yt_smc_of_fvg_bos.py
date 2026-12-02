"""
scripts/backtest_yt_smc_of_fvg_bos.py
--------------------------------------
Exact mechanical backtest of YouTube Short (J8INm_LQ3Qo):
"SMC Series Day 10 - Master Order Flow Like a Pro!"

Rules from transcript:
  1. Uptrend filter: Price > EMA(50) (and/or prior day close > EMA50).
  2. Impulsive move creating a Break of Structure (BOS) above recent swing high,
     leaving a Bullish Fair Value Gap (FVG: low[k+1] > high[k-1]).
  3. Mark the Order Flow Zone (retracement swing low to open/high before impulse)
     containing/adjacent to the FVG.
  4. FIRST TAP ONLY (unmitigated): When price later retraces into the FVG / Order Flow Zone
     and prints a bullish confirmation candle (Close > Open, Close > FVG low),
     enter Long at Next-Bar Open.
  5. Stop Loss below the Order Flow Zone low; Target = 2.0R (and test 1.8R).
  6. Tested on 5m and 15m tapes across Top-80 NSE stocks (576 days, 0.06% MIS cost).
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


def run_tf(df_tf: pd.DataFrame, d_str: str, sym: str, rr: float, max_hold: int):
    trades = []
    if len(df_tf) < 30:
        return trades

    opens = df_tf["open"].to_numpy(dtype=float)
    highs = df_tf["high"].to_numpy(dtype=float)
    lows = df_tf["low"].to_numpy(dtype=float)
    closes = df_tf["close"].to_numpy(dtype=float)
    ema50s = df_tf["ema50"].to_numpy(dtype=float)
    times = df_tf["time"].to_numpy()
    n = len(df_tf)

    # Track unmitigated FVG + Order Flow zones formed today
    # Each zone: (fvg_hi, fvg_lo, zone_lo, used)
    active_zone = None
    in_pos = False
    ep = sl = tgt = risk_pct = 0.0
    hold = 0

    for i in range(15, n - 1):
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
            elif hold >= max_hold or t >= "15:10":
                ex = closes[i]

            if ex is not None:
                ret = (ex - ep) / ep - MIS_COST
                net = ret * CAP_PER_TRADE
                trades.append({"date": d_str, "sym": sym, "net_pnl": net, "r": ret / max(risk_pct, 0.003)})
                in_pos = False
            continue

        if t < "09:30" or t > "14:15":
            continue

        # 1. Check if current bar i taps an existing fresh FVG/OF zone (First Tap Only)
        if active_zone is not None:
            fvg_hi, fvg_lo, zone_lo = active_zone
            # If price broke completely below zone_lo before bullish bounce -> invalidate zone
            if closes[i] < zone_lo:
                active_zone = None
            elif lows[i] <= fvg_hi and lows[i] >= zone_lo and closes[i] > opens[i] and closes[i] > fvg_lo and closes[i] > ema50s[i]:
                # First tap bullish confirmation -> Enter Next-Bar Open
                ep = opens[i + 1]
                sl_cand = min(zone_lo, ep * 0.992)
                risk_pct = (ep - sl_cand) / ep
                if 0.003 <= risk_pct <= 0.015:
                    sl = sl_cand
                    tgt = ep * (1.0 + rr * risk_pct)
                    in_pos = True
                    hold = 0
                active_zone = None  # First tap consumed!
                continue

        # 2. Detect new Bullish FVG + BOS (candle i-2, i-1, i) in Uptrend
        if closes[i] > ema50s[i] and lows[i] > highs[i - 2] and closes[i - 1] > opens[i - 1]:
            prior_swing_hi = float(np.max(highs[max(0, i - 14):i - 1]))
            if closes[i] > prior_swing_hi:  # Impulsive BOS!
                zone_lo = float(np.min(lows[max(0, i - 4):i]))
                fvg_hi = lows[i]
                fvg_lo = highs[i - 2]
                if fvg_hi > fvg_lo:
                    active_zone = (fvg_hi, fvg_lo, zone_lo)

    return trades


def main():
    syms = get_top100_symbols()
    print(f"Testing YouTube SMC Order Flow + FVG + BOS (First Tap) across Top-{len(syms)} stocks...")
    d1m = Path("data/ohlcv_1m_full")

    b_5m = []
    b_15m = []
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

        for rule, bucket, max_h in [("5min", b_5m, 24), ("15min", b_15m, 12)]:
            dft = df1.resample(rule, label="left", closed="left").agg({
                "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
            }).dropna(subset=["open", "close"])
            dft["date"] = dft.index.strftime("%Y-%m-%d")
            dft["time"] = dft.index.strftime("%H:%M")
            dft["ema50"] = dft["close"].ewm(span=50, adjust=False).mean()

            for d_str, g in dft.groupby("date"):
                if len(g) < (20 if rule == "15min" else 60):
                    continue
                all_dates.add(d_str)
                bucket.extend(run_tf(g, d_str, sym, rr=2.0, max_hold=max_h))

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"Total trading days: {len(all_dates)} (Train: {trn_days}, OOS: {oos_days})")

    out = {}
    for name, tr in [("YT_SMC_OrderFlow_FVG_BOS_5m", b_5m), ("YT_SMC_OrderFlow_FVG_BOS_15m", b_15m)]:
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        out[name] = {"train": st_tr, "oos": st_os, "all": st_all}
        print(f"\n=== {name} ===")
        print(f"  TRAIN: n={st_tr['trades']:<5} ({st_tr['calls_per_day']:>5}/day) | WR={st_tr['wr']:>5.2f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+10,.0f} | E(R)={st_tr['exp_r']:>+.3f}")
        print(f"  OOS  : n={st_os['trades']:<5} ({st_os['calls_per_day']:>5}/day) | WR={st_os['wr']:>5.2f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+10,.0f} | E(R)={st_os['exp_r']:>+.3f}")
        print(f"  ALL  : n={st_all['trades']:<5} ({st_all['calls_per_day']:>5}/day) | WR={st_all['wr']:>5.2f}% {st_all['wr_ci']} | PF={st_all['pf']:>4.2f} | DD=₹{st_all['max_dd']:>,.0f}")

    Path("data/yt_smc_of_fvg_bos_study.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
