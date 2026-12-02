"""
scripts/find_surviving_fno_real_v2.py
-------------------------------------
100% REAL-PRICE F&O BACKTEST (ZERO Black-Scholes, ZERO synthetic options).
Every exit checks gap-through slippage (open past SL -> exit at open).
Tests:
  1. Top-100 Liquid F&O Stock Futures Swing (Breakout, EMA Pullback, RSI2 Pullback)
     using real daily OHLCV from data/ohlcv/*.json (Train < 2026-07-01, OOS >= 2026-07-01).
  2. NIFTY 5m Intraday Futures with Clean Session Filters (Morning Trend vs Afternoon Trend vs NR7).
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")

from find_surviving_fno_real import (
    LOT_NIFTY,
    NIFTY_FUT_COST_INR,
    FUT_PCT_COST,
    calc_stats,
    load_nifty_5m_sessions,
    rsi_series,
)


def load_top_liquid_stocks(limit=100):
    ohlcv_dir = Path("data/ohlcv")
    items = []
    for p in sorted(ohlcv_dir.glob("*.json")):
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            candles = raw.get("candles", raw) if isinstance(raw, dict) else raw
            if not isinstance(candles, list) or len(candles) < 220:
                continue
            df = pd.DataFrame(candles, columns=["ts", "open", "high", "low", "close", "volume"][:len(candles[0])])
            for c in ["open", "high", "low", "close", "volume"]:
                if c in df.columns:
                    df[c] = pd.to_numeric(df[c], errors="coerce")
            df = df.dropna(subset=["open", "high", "low", "close"]).reset_index(drop=True)
            if len(df) < 220:
                continue
            med_tv = float((df["close"] * df["volume"]).tail(60).median()) if "volume" in df.columns else 0.0
            items.append((med_tv, p.stem, df))
        except Exception:
            continue
    items.sort(reverse=True, key=lambda x: x[0])
    return items[:limit]


def run_stock_fno_strategies(stocks, capital_per_trade=500000.0):
    # A. 20>50 EMA Trend Pullback (dip below EMA20 or RSI2 < 20, bounce close > open, SL 1.5*ATR, Target 3*ATR)
    # B. 20-Day Breakout (Close > Hi20, EMA20 > EMA50, Vol >= 1.5x Vol20, SL 2*ATR, Target 4*ATR)
    # C. Bidirectional Short Breakdown (Close < Lo20, EMA20 < EMA50, Vol >= 1.5x Vol20, SL 2*ATR, Target 4*ATR)
    tr_pullback = []
    tr_breakout = []
    tr_short = []

    for _, sym, df in stocks:
        df = df.copy()
        df["date"] = df["ts"].astype(str).str[:10]
        df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()
        df["ema50"] = df["close"].ewm(span=50, adjust=False).mean()
        df["rsi2"] = rsi_series(df["close"], 2)
        df["hi20"] = df["high"].rolling(20).max().shift(1)
        df["lo20"] = df["low"].rolling(20).min().shift(1)
        df["tr"] = np.maximum(
            df["high"] - df["low"],
            np.maximum((df["high"] - df["close"].shift(1)).abs(), (df["low"] - df["close"].shift(1)).abs()),
        )
        df["atr14"] = df["tr"].rolling(14).mean()
        df["vol20"] = df["volume"].rolling(20).mean().shift(1)

        # Run each independently
        for mode, bucket in [("PULLBACK", tr_pullback), ("BREAKOUT", tr_breakout), ("SHORT_BRK", tr_short)]:
            in_pos = False
            ep = sl = tgt = risk = 0.0
            ed = ""
            for i in range(60, len(df)):
                r = df.iloc[i]
                d_str = r["date"]
                o, h, l, c = float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])
                atr = float(r["atr14"])
                if not math.isfinite(atr) or atr <= 0:
                    continue

                if not in_pos:
                    if mode == "PULLBACK":
                        cond = (
                            float(r["ema20"]) > float(r["ema50"])
                            and l <= float(r["ema20"])
                            and c > o
                            and c > float(r["ema20"])
                            and float(r["rsi2"]) < 65.0
                        )
                        if cond:
                            ep = c
                            risk = 1.5 * atr
                            sl = ep - risk
                            tgt = ep + 3.0 * atr
                            ed = d_str
                            in_pos = True
                    elif mode == "BREAKOUT":
                        cond = (
                            c > float(r["hi20"])
                            and float(r["ema20"]) > float(r["ema50"])
                            and float(r["volume"]) >= 1.5 * float(r["vol20"])
                        )
                        if cond:
                            ep = c
                            risk = 2.0 * atr
                            sl = ep - risk
                            tgt = ep + 4.0 * atr
                            ed = d_str
                            in_pos = True
                    elif mode == "SHORT_BRK":
                        cond = (
                            c < float(r["lo20"])
                            and float(r["ema20"]) < float(r["ema50"])
                            and float(r["volume"]) >= 1.5 * float(r["vol20"])
                        )
                        if cond:
                            ep = c
                            risk = 2.0 * atr
                            sl = ep + risk
                            tgt = ep - 4.0 * atr
                            ed = d_str
                            in_pos = True
                    continue

                if mode in ("PULLBACK", "BREAKOUT"):
                    if o <= sl:
                        ex = o; in_pos = False
                    elif l <= sl:
                        ex = sl; in_pos = False
                    elif o >= tgt:
                        ex = o; in_pos = False
                    elif h >= tgt:
                        ex = tgt; in_pos = False
                    elif c < float(r["ema20"]):
                        ex = c; in_pos = False
                    if not in_pos:
                        ret = (ex - ep) / ep - FUT_PCT_COST
                        net = ret * capital_per_trade
                        rm = (ex - ep - ep * FUT_PCT_COST) / risk
                        bucket.append({"date": ed, "exit_date": d_str, "sym": sym, "net_pnl": net, "r": rm})
                else:
                    if o >= sl:
                        ex = o; in_pos = False
                    elif h >= sl:
                        ex = sl; in_pos = False
                    elif o <= tgt:
                        ex = o; in_pos = False
                    elif l <= tgt:
                        ex = tgt; in_pos = False
                    elif c > float(r["ema20"]):
                        ex = c; in_pos = False
                    if not in_pos:
                        ret = (ep - ex) / ep - FUT_PCT_COST
                        net = ret * capital_per_trade
                        rm = (ep - ex - ep * FUT_PCT_COST) / risk
                        bucket.append({"date": ed, "exit_date": d_str, "sym": sym, "net_pnl": net, "r": rm})

    return tr_pullback, tr_breakout, tr_short


def run_nifty_5m_afternoon_trend(sessions):
    """
    NIFTY 5m Afternoon Momentum (13:00 - 15:10):
    Only trade after 12:45/13:00 when European markets open & directional trend is established.
    Entry: 13:00 - 14:15 when Close breaks morning (09:15-12:55) High/Low aligned with VWAP & EMA20.
    SL: 35 pts, Target: 70 pts (2:1), hard exit 15:15.
    """
    trades = []
    for d in sorted(sessions.keys()):
        df = sessions[d].copy()
        df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()
        tp = (df["high"] + df["low"] + df["close"]) / 3.0
        vol = df["vol"].replace(0, 1.0)
        df["vwap"] = (tp * vol).cumsum() / vol.cumsum()

        morn = df[(df["time"] >= "09:15") & (df["time"] <= "12:55")]
        if len(morn) < 20:
            continue
        m_hi = float(morn["high"].max())
        m_lo = float(morn["low"].min())
        if (m_hi - m_lo) > 220:
            continue

        scan = df[(df["time"] >= "13:00") & (df["time"] <= "15:15")]
        in_pos = False
        dirc = 0
        ep = sl = tgt = ex = 0.0
        for _, row in scan.iterrows():
            t = row["time"]
            o, h, l, c = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"])
            vw, e20 = float(row["vwap"]), float(row["ema20"])
            if not in_pos:
                if t > "14:15":
                    break
                if c > m_hi and c > vw and c > e20:
                    dirc = 1; ep = c; sl = ep - 35.0; tgt = ep + 70.0; in_pos = True
                elif c < m_lo and c < vw and c < e20:
                    dirc = -1; ep = c; sl = ep + 35.0; tgt = ep - 70.0; in_pos = True
                continue
            if dirc == 1:
                if o <= sl: ex = o; break
                if l <= sl: ex = sl; break
                if h >= tgt: ex = tgt; break
            else:
                if o >= sl: ex = o; break
                if h >= sl: ex = sl; break
                if l <= tgt: ex = tgt; break
            if t == scan["time"].iloc[-1]:
                ex = c; break
        else:
            if in_pos:
                ex = float(scan["close"].iloc[-1])
        if in_pos:
            net = (ex - ep) * dirc * LOT_NIFTY - NIFTY_FUT_COST_INR
            trades.append({"date": d, "net_pnl": net, "r": net / (35.0 * LOT_NIFTY)})
    return trades


def main():
    stocks = load_top_liquid_stocks(100)
    print(f"Loaded {len(stocks)} liquid NSE stocks from data/ohlcv/ (first={stocks[0][1]}, last={stocks[-1][1]})")
    tr_pb, tr_bo, tr_sh = run_stock_fno_strategies(stocks)
    sessions_5m = load_nifty_5m_sessions()
    tr_aft = run_nifty_5m_afternoon_trend(sessions_5m)

    cutoff = "2026-07-01"
    out = {}
    for name, tr in [
        ("FnO_Stocks_EMA20_Pullback_Long", tr_pb),
        ("FnO_Stocks_20D_Breakout_Long", tr_bo),
        ("FnO_Stocks_20D_Breakdown_Short", tr_sh),
        ("NIFTY_5m_Afternoon_Trend_Futures", tr_aft),
    ]:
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

    Path("data/surviving_fno_real_v2.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("\nSaved: data/surviving_fno_real_v2.json")


if __name__ == "__main__":
    main()
