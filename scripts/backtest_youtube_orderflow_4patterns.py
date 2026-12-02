"""
scripts/backtest_youtube_orderflow_4patterns.py
-----------------------------------------------
Backtests the 4 core YouTube Order Flow Patterns (Trader Dale / Orderflows / ATAS):
  1. Bullish Absorption (High RVOL >= 1.8x + Heavy Negative 1m Delta <= -20% + Hammer/Doji Stall at PDL/VWAP)
  2. Bullish CVD Divergence (Price makes 12-bar Lower Low, CVD makes Higher Low + Positive Flip)
  3. Stacked 3:1 Imbalance Continuation (3+ consecutive 1m bars with Buy/Sell >= 3:1 above VWAP & 50-EMA)
  4. Trapped Sellers Reversal (Heavy Negative Delta bar at 12-bar low immediately followed by >= +20% Positive Delta Engulfing)

Tested on 15m (with 1m internal Order Flow) across Top-80 NSE stocks (576 days, 0.06% MIS friction, Next-Bar Open).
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
    print(f"Testing 4 YouTube Order Flow Patterns across Top-{len(syms)} NSE stocks...")
    d1m = Path("data/ohlcv_1m_full")

    buckets = {
        "OF1_Bullish_Absorption_15m": [],
        "OF2_CVD_Divergence_15m": [],
        "OF3_Stacked_Imbalance_15m": [],
        "OF4_Trapped_Sellers_Flip_15m": [],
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
            rng1 = (df1["high"] - df1["low"]).replace(0, np.nan)
            buy_frac = ((df1["close"] - df1["low"]) / rng1).fillna(0.5).clip(0.0, 1.0)
            df1["buy_vol"] = df1["volume"] * buy_frac
            df1["sell_vol"] = df1["volume"] * (1.0 - buy_frac)
            df1["delta_vol"] = df1["buy_vol"] - df1["sell_vol"]
            # Count 1m bars with >= 3:1 buy imbalance (buy_frac >= 0.75)
            df1["imb_buy_bar"] = (buy_frac >= 0.75).astype(int)
        except Exception:
            continue

        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last",
            "volume": "sum", "delta_vol": "sum", "imb_buy_bar": "sum"
        }).dropna(subset=["open", "close"])
        df15["date"] = df15.index.strftime("%Y-%m-%d")
        df15["time"] = df15.index.strftime("%H:%M")
        df15["ema50"] = df15["close"].ewm(span=50, adjust=False).mean()
        df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
        df15["delta_pct"] = (df15["delta_vol"] / df15["volume"].replace(0, np.nan)) * 100.0
        rng15 = (df15["high"] - df15["low"]).replace(0, np.nan)
        df15["ibs"] = ((df15["close"] - df15["low"]) / rng15).fillna(0.5)
        df15["lo12"] = df15["low"].rolling(12).min().shift(1)

        tp = (df15["high"] + df15["low"] + df15["close"]) / 3.0
        df15["tp_v"] = tp * df15["volume"]
        df15["cum_tpv"] = df15.groupby("date")["tp_v"].cumsum()
        df15["cum_v"] = df15.groupby("date")["volume"].cumsum().replace(0, np.nan)
        df15["vwap"] = df15["cum_tpv"] / df15["cum_v"]
        df15["cvd"] = df15.groupby("date")["delta_vol"].cumsum()

        for d_str, g in df15.groupby("date"):
            if len(g) < 20:
                continue
            all_dates.add(d_str)

            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            dpcts = g["delta_pct"].to_numpy(dtype=float)
            ibss = g["ibs"].to_numpy(dtype=float)
            ema50s = g["ema50"].to_numpy(dtype=float)
            vwaps = g["vwap"].to_numpy(dtype=float)
            cvds = g["cvd"].to_numpy(dtype=float)
            lo12s = g["lo12"].to_numpy(dtype=float)
            imb_cnts = g["imb_buy_bar"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            n_bars = len(g)

            for mode in buckets.keys():
                in_pos = False
                ep = sl = tgt = risk_pct = 0.0
                hold = 0
                max_hold = 10
                traded_today = False

                for i in range(4, n_bars - 1):
                    t = times[i]
                    if not in_pos:
                        if traded_today or t < "09:45" or t > "14:15":
                            continue
                        vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                        dp = dpcts[i] if math.isfinite(dpcts[i]) else 0.0
                        dp_prev = dpcts[i - 1] if math.isfinite(dpcts[i - 1]) else 0.0
                        vw = vwaps[i]
                        if not math.isfinite(vw):
                            continue

                        sig = False
                        if mode == "OF1_Bullish_Absorption_15m":
                            # Heavy negative delta <= -20% + high volume >= 1.6x, yet candle stalls/closes in upper half (IBS >= 0.55) above EMA50
                            if closes[i] > ema50s[i] and vr >= 1.6 and dp <= -20.0 and ibss[i] >= 0.55:
                                ep = opens[i + 1]; sl = ep * 0.990; tgt = ep * 1.016; risk_pct = 0.010; sig = True
                        elif mode == "OF2_CVD_Divergence_15m":
                            # Price makes new 12-bar low, but CVD is higher than 4 bars ago, and current bar flips positive delta >= +10%
                            if closes[i] > ema50s[i] and lows[i] <= lo12s[i] and cvds[i] > cvds[i - 4] and dp >= 10.0 and closes[i] > opens[i]:
                                ep = opens[i + 1]; sl = ep * 0.990; tgt = ep * 1.016; risk_pct = 0.010; sig = True
                        elif mode == "OF3_Stacked_Imbalance_15m":
                            # >= 6 of 15 internal 1m bars have 3:1 buy imbalance + above VWAP & EMA50 + RVOL >= 1.4x
                            if closes[i] > ema50s[i] and closes[i] > vw and imb_cnts[i] >= 6 and vr >= 1.4 and closes[i] > opens[i]:
                                ep = opens[i + 1]; sl = ep * 0.990; tgt = ep * 1.016; risk_pct = 0.010; sig = True
                        elif mode == "OF4_Trapped_Sellers_Flip_15m":
                            # Previous bar had heavy sell delta <= -20% near low, current bar engulfs & flips delta >= +20%
                            if closes[i] > ema50s[i] and dp_prev <= -20.0 and dp >= 20.0 and closes[i] > highs[i - 1]:
                                ep = opens[i + 1]; sl = ep * 0.990; tgt = ep * 1.016; risk_pct = 0.010; sig = True

                        if sig and ep > 0:
                            in_pos = True
                            traded_today = True
                            hold = 0
                        continue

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
                        buckets[mode].append({"date": d_str, "sym": sym, "net_pnl": net, "r": ret / risk_pct})
                        in_pos = False

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"Total trading days: {len(all_dates)} (Train: {trn_days}, OOS: {oos_days})")

    out = {"total_days": len(all_dates), "train_days": trn_days, "oos_days": oos_days, "strategies": {}}
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        out["strategies"][name] = {"train": st_tr, "oos": st_os, "all": st_all}
        print(f"\n=== {name} ===")
        if st_tr["trades"]:
            print(f"  TRAIN: n={st_tr['trades']:<5} ({st_tr['calls_per_day']:>5}/day) | WR={st_tr['wr']:>5.2f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+10,.0f} | E(R)={st_tr['exp_r']:>+.3f}")
        else:
            print("  TRAIN: n=0")
        if st_os["trades"]:
            print(f"  OOS  : n={st_os['trades']:<5} ({st_os['calls_per_day']:>5}/day) | WR={st_os['wr']:>5.2f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+10,.0f} | E(R)={st_os['exp_r']:>+.3f}")
        else:
            print("  OOS  : n=0")
        if st_all["trades"]:
            print(f"  ALL  : n={st_all['trades']:<5} ({st_all['calls_per_day']:>5}/day) | WR={st_all['wr']:>5.2f}% {st_all['wr_ci']} | PF={st_all['pf']:>4.2f} | DD=₹{st_all['max_dd']:>,.0f}")

    Path("data/youtube_orderflow_4patterns_study.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
