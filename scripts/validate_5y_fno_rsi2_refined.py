"""
scripts/validate_5y_fno_rsi2_refined.py
---------------------------------------
Tests clean, non-overfit structural refinements of the 5Y F&O RSI(2) Pullback:
  A. Baseline: Close > EMA200, RSI(2) < 10
  B. Extreme Dip: Close > EMA200, RSI(2) < 5
  C. Strong Trend + Dip: Close > EMA50 > EMA200, RSI(2) < 10
  D. Market Regime + Dip: NIFTY > EMA200, Stock Close > EMA200, RSI(2) < 10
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
    top40 = [sym for _, sym, _ in load_top_liquid_stocks(40)]
    tickers = [f"{s}.NS" for s in top40]
    raw = yf.download(tickers, start="2021-01-01", end="2026-12-01", interval="1d", group_by="ticker", progress=False)
    nifty = yf.download("^NSEI", start="2021-01-01", end="2026-12-01", interval="1d", progress=False)
    if isinstance(nifty.columns, pd.MultiIndex):
        nifty.columns = [c[0].lower() for c in nifty.columns]
    else:
        nifty.columns = [str(c).lower() for c in nifty.columns]
    nifty["ema200"] = nifty["close"].ewm(span=200, adjust=False).mean()
    nifty_bull = {idx.strftime("%Y-%m-%d"): bool(r["close"] > r["ema200"]) for idx, r in nifty.iterrows()}

    cap = 500000.0
    variants = {
        "A_Baseline_RSI2_lt10": [],
        "B_ExtremeDip_RSI2_lt5": [],
        "C_StrongTrend_EMA50_lt10": [],
        "D_NiftyRegime_EMA200_lt10": [],
    }

    for sym, tkr in zip(top40, tickers):
        try:
            df = raw[tkr].copy() if tkr in raw.columns.levels[0] else None
        except Exception:
            df = None
        if df is None or df.empty:
            continue
        df.columns = [str(c).lower() for c in df.columns]
        df = df[["open", "high", "low", "close"]].dropna()
        if len(df) < 300:
            continue

        df["ema5"] = df["close"].ewm(span=5, adjust=False).mean()
        df["ema50"] = df["close"].ewm(span=50, adjust=False).mean()
        df["ema200"] = df["close"].ewm(span=200, adjust=False).mean()
        df["rsi2"] = rsi_series(df["close"], 2)
        df["tr"] = np.maximum(
            df["high"] - df["low"],
            np.maximum((df["high"] - df["close"].shift(1)).abs(), (df["low"] - df["close"].shift(1)).abs()),
        )
        df["atr14"] = df["tr"].rolling(14).mean()

        for vname in variants.keys():
            in_pos = False
            ep = sl = risk = 0.0
            ed = ""
            hold = 0
            for i in range(210, len(df)):
                r = df.iloc[i]
                d_str = df.index[i].strftime("%Y-%m-%d")
                o, l, c = float(r["open"]), float(r["low"]), float(r["close"])
                atr = float(r["atr14"])
                if not math.isfinite(atr) or atr <= 0:
                    continue

                if not in_pos:
                    if vname == "A_Baseline_RSI2_lt10":
                        ok = c > float(r["ema200"]) and float(r["rsi2"]) < 10.0
                    elif vname == "B_ExtremeDip_RSI2_lt5":
                        ok = c > float(r["ema200"]) and float(r["rsi2"]) < 5.0
                    elif vname == "C_StrongTrend_EMA50_lt10":
                        ok = c > float(r["ema50"]) > float(r["ema200"]) and float(r["rsi2"]) < 10.0
                    else:
                        ok = nifty_bull.get(d_str, False) and c > float(r["ema200"]) and float(r["rsi2"]) < 10.0
                    if ok:
                        ep = c; risk = 2.5 * atr; sl = ep - risk; ed = d_str; hold = 0; in_pos = True
                    continue

                hold += 1
                ex = None
                if o <= sl:
                    ex = o
                elif l <= sl:
                    ex = sl
                elif c > float(r["ema5"]) or hold >= 10:
                    ex = c

                if ex is not None:
                    ret = (ex - ep) / ep - FUT_PCT_COST
                    net = ret * cap
                    rm = (ex - ep - ep * FUT_PCT_COST) / risk
                    variants[vname].append({"date": ed, "exit_date": d_str, "sym": sym, "net_pnl": net, "r": rm})
                    in_pos = False

    cutoff = "2025-01-01"
    out = {}
    for vname, tr in variants.items():
        trn = [t for t in tr if t["date"] < cutoff]
        oos = [t for t in tr if t["date"] >= cutoff]
        m_trn = calc_stats(trn, "TRAIN")
        m_oos = calc_stats(oos, "OOS")
        m_all = calc_stats(tr, "ALL")
        out[vname] = {"train": m_trn, "oos": m_oos, "all": m_all}
        print(f"\n=== {vname} ===")
        print("  TRAIN:", m_trn)
        print("  OOS  :", m_oos)
        print("  ALL  :", m_all)

    Path("data/fno_5y_rsi2_refined.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
