"""
scripts/find_surviving_fno_real_v3.py
-------------------------------------
100% REAL-PRICE F&O FUTURES BACKTEST (ZERO Black-Scholes, ZERO fantasy fills).
Tests 4 institutional strategies across Top-150 liquid NSE stocks (data/ohlcv/*.json)
with strict Train (< 2026-07-01) vs Out-of-Sample (>= 2026-07-01) & 0.06% Futures cost:
  1. RSI(2) < 10 Deep Pullback above EMA200 (exit Close > EMA5 or 2.5*ATR SL)
  2. Bollinger(20, 2) Lower-Band Reversal above EMA200 (exit BB_Mid or 2*ATR SL)
  3. Engine 1: 30D High Breakout + NIFTY > EMA50 Regime + Vol >= 1.5x
  4. Engine 5: Tight Base (<10% 20d range) Breakout above EMA200
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import yfinance as yf

sys.stdout.reconfigure(encoding="utf-8")

from find_surviving_fno_real import FUT_PCT_COST, calc_stats, rsi_series
from find_surviving_fno_real_v2 import load_top_liquid_stocks


def main():
    stocks = load_top_liquid_stocks(150)
    nifty = yf.download("^NSEI", start="2025-07-01", end="2026-12-01", interval="1d", progress=False)
    if isinstance(nifty.columns, pd.MultiIndex):
        nifty.columns = [c[0].lower() for c in nifty.columns]
    else:
        nifty.columns = [str(c).lower() for c in nifty.columns]
    nifty["ema50"] = nifty["close"].ewm(span=50, adjust=False).mean()
    nifty_bull = {idx.strftime("%Y-%m-%d"): bool(r["close"] > r["ema50"]) for idx, r in nifty.iterrows()}

    cap = 500000.0
    buckets = {
        "1_FnO_RSI2_Pullback_EMA200": [],
        "2_FnO_BB_Lower_Bounce_EMA200": [],
        "3_FnO_Engine1_30D_Breakout_Regime": [],
        "4_FnO_Engine5_TightBase_Breakout": [],
    }

    for _, sym, df in stocks:
        df = df.copy()
        df["date"] = df["ts"].astype(str).str[:10]
        df["ema5"] = df["close"].ewm(span=5, adjust=False).mean()
        df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()
        df["ema50"] = df["close"].ewm(span=50, adjust=False).mean()
        df["ema200"] = df["close"].ewm(span=200, adjust=False).mean()
        df["rsi2"] = rsi_series(df["close"], 2)
        df["bb_mid"] = df["close"].rolling(20).mean()
        df["bb_std"] = df["close"].rolling(20).std()
        df["bb_lo"] = df["bb_mid"] - 2.0 * df["bb_std"]
        df["hi30"] = df["high"].rolling(30).max().shift(1)
        df["hi20"] = df["high"].rolling(20).max().shift(1)
        df["lo20"] = df["low"].rolling(20).min().shift(1)
        df["rng20_pct"] = (df["hi20"] - df["lo20"]) / df["lo20"].replace(0, np.nan)
        df["vol20"] = df["volume"].rolling(20).mean().shift(1)
        df["tr"] = np.maximum(
            df["high"] - df["low"],
            np.maximum((df["high"] - df["close"].shift(1)).abs(), (df["low"] - df["close"].shift(1)).abs()),
        )
        df["atr14"] = df["tr"].rolling(14).mean()

        for mode in buckets.keys():
            in_pos = False
            ep = sl = tgt = risk = 0.0
            ed = ""
            hold = 0
            for i in range(205, len(df)):
                r = df.iloc[i]
                d_str = r["date"]
                o, h, l, c = float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])
                atr = float(r["atr14"])
                if not math.isfinite(atr) or atr <= 0:
                    continue

                if not in_pos:
                    if mode == "1_FnO_RSI2_Pullback_EMA200":
                        if c > float(r["ema200"]) and float(r["rsi2"]) < 10.0:
                            ep = c; risk = 2.5 * atr; sl = ep - risk; tgt = 0.0; ed = d_str; hold = 0; in_pos = True
                    elif mode == "2_FnO_BB_Lower_Bounce_EMA200":
                        prev = df.iloc[i - 1]
                        if c > float(r["ema200"]) and float(prev["close"]) < float(prev["bb_lo"]) and c > o:
                            ep = c; risk = 2.0 * atr; sl = ep - risk; tgt = float(r["bb_mid"]); ed = d_str; hold = 0; in_pos = True
                    elif mode == "3_FnO_Engine1_30D_Breakout_Regime":
                        if (
                            nifty_bull.get(d_str, False)
                            and c > float(r["hi30"])
                            and float(r["ema20"]) > float(r["ema50"]) > float(r["ema200"])
                            and float(r["volume"]) >= 1.5 * float(r["vol20"])
                        ):
                            ep = c; risk = 2.0 * atr; sl = ep - risk; tgt = ep + 4.0 * atr; ed = d_str; hold = 0; in_pos = True
                    elif mode == "4_FnO_Engine5_TightBase_Breakout":
                        if (
                            c > float(r["ema200"])
                            and float(r["rng20_pct"]) < 0.10
                            and c > float(r["hi20"])
                            and float(r["volume"]) >= 1.5 * float(r["vol20"])
                        ):
                            ep = c; risk = 2.0 * atr; sl = ep - risk; tgt = ep + 4.0 * atr; ed = d_str; hold = 0; in_pos = True
                    continue

                hold += 1
                ex = None
                if o <= sl:
                    ex = o
                elif l <= sl:
                    ex = sl
                elif tgt > 0 and o >= tgt:
                    ex = o
                elif tgt > 0 and h >= tgt:
                    ex = tgt
                elif mode == "1_FnO_RSI2_Pullback_EMA200" and (c > float(r["ema5"]) or hold >= 10):
                    ex = c
                elif mode in ("3_FnO_Engine1_30D_Breakout_Regime", "4_FnO_Engine5_TightBase_Breakout") and c < float(r["ema20"]):
                    ex = c
                elif mode == "2_FnO_BB_Lower_Bounce_EMA200" and (c >= float(r["bb_mid"]) or hold >= 12):
                    ex = c

                if ex is not None:
                    ret = (ex - ep) / ep - FUT_PCT_COST
                    net = ret * cap
                    rm = (ex - ep - ep * FUT_PCT_COST) / risk
                    buckets[mode].append({"date": ed, "exit_date": d_str, "sym": sym, "net_pnl": net, "r": rm})
                    in_pos = False

    cutoff = "2026-07-01"
    out = {}
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < cutoff]
        oos = [t for t in tr if t["date"] >= cutoff]
        m_trn = calc_stats(trn, f"{name}_TRAIN")
        m_oos = calc_stats(oos, f"{name}_OOS")
        m_all = calc_stats(tr, f"{name}_ALL")
        out[name] = {"train": m_trn, "oos": m_oos, "all": m_all}
        print(f"\n=== {name} (OOS >= {cutoff}) ===")
        print("  TRAIN:", m_trn)
        print("  OOS  :", m_oos)
        print("  ALL  :", m_all)

    Path("data/surviving_fno_real_v3.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("\nSaved: data/surviving_fno_real_v3.json")


if __name__ == "__main__":
    main()
