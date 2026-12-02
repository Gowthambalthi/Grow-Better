"""
scripts/validate_5y_fno_rsi2.py
-------------------------------
5-YEAR ZERO-BS VALIDATION (2021-01-01 to 2026-11-30) on Top-40 NSE F&O Stocks:
  Strategy: F&O Stock Futures / Deep-ITM RSI(2) Pullback
  Rules:
    - Trend Filter: Close > 200-EMA (Stage 2 Uptrend)
    - Entry: 2-period RSI(2) < 10.0 at daily close
    - Stop Loss: 2.5 * ATR(14) below entry (with real gap-through Open exit)
    - Exit: Close > 5-EMA OR max 10 trading days
    - Friction: 0.06% round-trip Futures cost (STT + brokerage + exchange + slippage)
    - Split: Train (< 2025-01-01) vs Out-of-Sample (>= 2025-01-01)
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
    print(f"Downloading 5Y daily OHLCV for {len(tickers)} F&O stocks...")
    raw = yf.download(tickers, start="2021-01-01", end="2026-12-01", interval="1d", group_by="ticker", progress=False)

    cap = 500000.0
    trades = []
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
        df["ema200"] = df["close"].ewm(span=200, adjust=False).mean()
        df["rsi2"] = rsi_series(df["close"], 2)
        df["tr"] = np.maximum(
            df["high"] - df["low"],
            np.maximum((df["high"] - df["close"].shift(1)).abs(), (df["low"] - df["close"].shift(1)).abs()),
        )
        df["atr14"] = df["tr"].rolling(14).mean()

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
                if c > float(r["ema200"]) and float(r["rsi2"]) < 10.0:
                    ep = c
                    risk = 2.5 * atr
                    sl = ep - risk
                    ed = d_str
                    hold = 0
                    in_pos = True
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
                trades.append({"date": ed, "exit_date": d_str, "sym": sym, "net_pnl": net, "r": rm})
                in_pos = False

    cutoff = "2025-01-01"
    trn = [t for t in trades if t["date"] < cutoff]
    oos = [t for t in trades if t["date"] >= cutoff]

    m_trn = calc_stats(trn, "5Y_FnO_RSI2_TRAIN (2021-2024)")
    m_oos = calc_stats(oos, "5Y_FnO_RSI2_OOS (2025-2026)")
    m_all = calc_stats(trades, "5Y_FnO_RSI2_ALL (2021-2026)")

    print("\n=== 5-YEAR VALIDATION: Top-40 F&O Stocks RSI(2) < 10 Pullback ===")
    print("  TRAIN:", m_trn)
    print("  OOS  :", m_oos)
    print("  ALL  :", m_all)

    Path("data/fno_5y_rsi2_validation.json").write_text(
        json.dumps({"train": m_trn, "oos": m_oos, "all": m_all, "recent_15": trades[-15:]}, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
