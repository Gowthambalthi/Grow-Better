"""
scripts/find_surviving_fno_real.py
----------------------------------
100% REAL-PRICE F&O BACKTEST (ZERO Black-Scholes, ZERO synthetic options, ZERO fantasy fills).
Every exit checks gap-through slippage: if a bar opens beyond Stop Loss, exit at bar OPEN + slippage.

Tests 5 F&O Futures strategies across multi-year Train vs Out-of-Sample:
  1. NIFTY Daily RSI(2) Pullback Long above 200-EMA (5Y: 2021-2026)
  2. NIFTY Daily Trend-Following (EMA20 > EMA50 + Donchian 20 + ATR Trail, 5Y: 2021-2026)
  3. NIFTY 5m Intraday Failed-Breakout Liquidity Sweep (336 sessions: 2025-07 to 2026-11)
  4. NIFTY 5m Intraday VWAP + EMA9/21 Pullback Trend (336 sessions: 2025-07 to 2026-11)
  5. Top-50 Liquid F&O Stock Futures Swing (5Y daily from data/ohlcv/, real gap-through SL)
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import yfinance as yf

sys.stdout.reconfigure(encoding="utf-8")

LOT_NIFTY = 65
NIFTY_FUT_COST_INR = 160.0   # ₹40 brokerage + 0.02% STT sell + NSE/GST/stamp + ~1pt slippage
FUT_PCT_COST = 0.0006        # 0.06% round-trip cost for Stock Futures (STT + fees + slippage)


def wilson_ci(wins: int, total: int):
    if total == 0:
        return 0.0, 0.0
    z = 1.96
    p = wins / total
    denom = 1.0 + z * z / total
    centre = (p + z * z / (2.0 * total)) / denom
    spread = (z * math.sqrt(p * (1.0 - p) / total + z * z / (4.0 * total * total))) / denom
    return max(0.0, (centre - spread) * 100.0), min(100.0, (centre + spread) * 100.0)


def calc_stats(trades, label=""):
    if not trades:
        return {"name": label, "trades": 0, "wr": 0.0, "pf": 0.0, "total_pnl": 0.0}
    n = len(trades)
    pnls = np.array([t["net_pnl"] for t in trades], dtype=float)
    rs = np.array([t["r"] for t in trades], dtype=float)
    wins = pnls[pnls > 0]
    losses = pnls[pnls <= 0]
    wr = len(wins) / n * 100.0
    ci_lo, ci_hi = wilson_ci(len(wins), n)
    tot_w = float(np.sum(wins)) if len(wins) else 0.0
    tot_l = float(abs(np.sum(losses))) if len(losses) else 1e-9
    pf = tot_w / tot_l if tot_l > 0 else 999.0
    exp_r = float(np.mean(rs))
    se_r = float(np.std(rs, ddof=1) / math.sqrt(n)) if n > 1 else 0.0
    cum = np.cumsum(pnls)
    dd = float(np.max(np.maximum.accumulate(cum) - cum)) if len(cum) else 0.0
    return {
        "name": label,
        "trades": n,
        "wins": int(len(wins)),
        "losses": int(len(losses)),
        "wr": round(wr, 2),
        "wr_ci": [round(ci_lo, 2), round(ci_hi, 2)],
        "pf": round(pf, 2),
        "total_pnl": round(float(np.sum(pnls)), 2),
        "avg_pnl": round(float(np.mean(pnls)), 2),
        "avg_win": round(float(np.mean(wins)), 2) if len(wins) else 0.0,
        "avg_loss": round(float(abs(np.mean(losses))), 2) if len(losses) else 0.0,
        "max_dd": round(dd, 2),
        "exp_r": round(exp_r, 3),
        "exp_r_ci": [round(exp_r - 1.96 * se_r, 3), round(exp_r + 1.96 * se_r, 3)],
    }


def rsi_series(close: pd.Series, period: int = 2) -> pd.Series:
    delta = close.diff()
    up = delta.clip(lower=0.0)
    dn = (-delta).clip(lower=0.0)
    roll_up = up.ewm(alpha=1.0 / period, adjust=False).mean()
    roll_dn = dn.ewm(alpha=1.0 / period, adjust=False).mean()
    rs = roll_up / roll_dn.replace(0.0, np.nan)
    return 100.0 - (100.0 / (1.0 + rs))


# ---------------------------------------------------------------------------
# 1. NIFTY 5Y Daily RSI(2) Pullback Long above 200-EMA
# ---------------------------------------------------------------------------
def run_nifty_rsi2_5y(df_d: pd.DataFrame):
    df = df_d.copy()
    df["ema200"] = df["close"].ewm(span=200, adjust=False).mean()
    df["ema5"] = df["close"].ewm(span=5, adjust=False).mean()
    df["rsi2"] = rsi_series(df["close"], 2)
    df["tr"] = np.maximum(
        df["high"] - df["low"],
        np.maximum((df["high"] - df["close"].shift(1)).abs(), (df["low"] - df["close"].shift(1)).abs()),
    )
    df["atr14"] = df["tr"].rolling(14).mean()

    trades = []
    in_pos = False
    ep = sl = risk = 0.0
    ed = ""
    hold_days = 0

    for i in range(210, len(df)):
        r = df.iloc[i]
        d_str = df.index[i].strftime("%Y-%m-%d")
        if not in_pos:
            if r["close"] > r["ema200"] and r["rsi2"] < 12.0:
                ep = float(r["close"])
                risk = max(float(r["atr14"]) * 2.0, 150.0)
                sl = ep - risk
                ed = d_str
                hold_days = 0
                in_pos = True
            continue

        hold_days += 1
        # Real gap-through stop check
        if float(r["open"]) <= sl:
            ex = float(r["open"])
            net = (ex - ep) * LOT_NIFTY - NIFTY_FUT_COST_INR
            trades.append({"date": ed, "exit_date": d_str, "net_pnl": net, "r": net / (risk * LOT_NIFTY)})
            in_pos = False
        elif float(r["low"]) <= sl:
            ex = sl
            net = (ex - ep) * LOT_NIFTY - NIFTY_FUT_COST_INR
            trades.append({"date": ed, "exit_date": d_str, "net_pnl": net, "r": net / (risk * LOT_NIFTY)})
            in_pos = False
        elif float(r["close"]) > float(r["ema5"]) or hold_days >= 10:
            ex = float(r["close"])
            net = (ex - ep) * LOT_NIFTY - NIFTY_FUT_COST_INR
            trades.append({"date": ed, "exit_date": d_str, "net_pnl": net, "r": net / (risk * LOT_NIFTY)})
            in_pos = False
    return trades


# ---------------------------------------------------------------------------
# 2. NIFTY 5Y Daily Bidirectional Trend-Following (EMA20/50 + Donchian20 + ATR)
# ---------------------------------------------------------------------------
def run_nifty_trend_5y(df_d: pd.DataFrame):
    df = df_d.copy()
    df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()
    df["ema50"] = df["close"].ewm(span=50, adjust=False).mean()
    df["hi20"] = df["high"].rolling(20).max().shift(1)
    df["lo20"] = df["low"].rolling(20).min().shift(1)
    df["tr"] = np.maximum(
        df["high"] - df["low"],
        np.maximum((df["high"] - df["close"].shift(1)).abs(), (df["low"] - df["close"].shift(1)).abs()),
    )
    df["atr14"] = df["tr"].rolling(14).mean()

    trades = []
    in_pos = False
    dirc = 0
    ep = sl = risk = 0.0
    ed = ""

    for i in range(60, len(df)):
        r = df.iloc[i]
        d_str = df.index[i].strftime("%Y-%m-%d")
        if not in_pos:
            if float(r["close"]) > float(r["hi20"]) and float(r["ema20"]) > float(r["ema50"]):
                dirc = 1
                ep = float(r["close"])
                risk = max(float(r["atr14"]) * 2.0, 150.0)
                sl = ep - risk
                ed = d_str
                in_pos = True
            elif float(r["close"]) < float(r["lo20"]) and float(r["ema20"]) < float(r["ema50"]):
                dirc = -1
                ep = float(r["close"])
                risk = max(float(r["atr14"]) * 2.0, 150.0)
                sl = ep + risk
                ed = d_str
                in_pos = True
            continue

        atr = float(r["atr14"])
        if dirc == 1:
            if float(r["open"]) <= sl:
                ex = float(r["open"])
                in_pos = False
            elif float(r["low"]) <= sl:
                ex = sl
                in_pos = False
            elif float(r["close"]) < float(r["ema20"]):
                ex = float(r["close"])
                in_pos = False
            else:
                sl = max(sl, float(r["close"]) - 2.0 * atr)
        else:
            if float(r["open"]) >= sl:
                ex = float(r["open"])
                in_pos = False
            elif float(r["high"]) >= sl:
                ex = sl
                in_pos = False
            elif float(r["close"]) > float(r["ema20"]):
                ex = float(r["close"])
                in_pos = False
            else:
                sl = min(sl, float(r["close"]) + 2.0 * atr)

        if not in_pos:
            net = (ex - ep) * dirc * LOT_NIFTY - NIFTY_FUT_COST_INR
            trades.append({"date": ed, "exit_date": d_str, "net_pnl": net, "r": net / (risk * LOT_NIFTY)})
    return trades


# ---------------------------------------------------------------------------
# Load 5m NIFTY sessions (336 days)
# ---------------------------------------------------------------------------
def load_nifty_5m_sessions():
    with open("data/ohlcv_1m_full/NIFTY.json", encoding="utf-8") as f:
        raw = json.load(f).get("candles", [])
    rows = [(c[0], float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5]) if len(c) > 5 else 0.0) for c in raw]
    df1 = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "vol"])
    df1["dt"] = pd.to_datetime(df1["ts"])
    df1 = df1.set_index("dt").sort_index()
    df5_l = df1.resample("5min", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "vol": "sum"}
    ).dropna()
    df5_l = df5_l[df5_l.index.strftime("%Y-%m-%d") < "2026-09-01"]

    yf5 = yf.download("^NSEI", period="60d", interval="5m", progress=False)
    if isinstance(yf5.columns, pd.MultiIndex):
        yf5.columns = [c[0].lower() for c in yf5.columns]
    else:
        yf5.columns = [str(c).lower() for c in yf5.columns]
    if yf5.index.tz is not None:
        yf5.index = yf5.index.tz_convert("Asia/Kolkata").tz_localize(None)
    yf5 = yf5[["open", "high", "low", "close", "volume"]].rename(columns={"volume": "vol"}).dropna()

    df5 = pd.concat([df5_l, yf5]).sort_index()
    df5 = df5[~df5.index.duplicated(keep="last")]
    df5["date"] = df5.index.strftime("%Y-%m-%d")
    df5["time"] = df5.index.strftime("%H:%M")
    return {d: grp.copy() for d, grp in df5.groupby("date") if len(grp) >= 50}


# ---------------------------------------------------------------------------
# 3. NIFTY 5m Intraday Liquidity Sweep (Failed ORB Trap)
# ---------------------------------------------------------------------------
def run_nifty_5m_liq_sweep(sessions):
    trades = []
    for d in sorted(sessions.keys()):
        df = sessions[d]
        orb = df[(df["time"] >= "09:15") & (df["time"] <= "09:40")]
        if len(orb) < 4:
            continue
        hi = float(orb["high"].max())
        lo = float(orb["low"].min())
        rng = hi - lo
        if rng < 25 or rng > 130:
            continue

        swept_hi = False
        swept_lo = False
        in_pos = False
        dirc = 0
        ep = sl = tgt = 0.0

        scan = df[(df["time"] >= "09:45") & (df["time"] <= "15:10")]
        for _, row in scan.iterrows():
            t = row["time"]
            o, h, l, c = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"])
            if not in_pos:
                if t > "13:30":
                    break
                if h > hi and c < hi:
                    swept_hi = True
                if l < lo and c > lo:
                    swept_lo = True

                if swept_hi and c < hi:
                    dirc = -1
                    ep = c
                    sl = h + 12.0
                    risk = max(sl - ep, 20.0)
                    tgt = ep - risk * 1.8
                    in_pos = True
                elif swept_lo and c > lo:
                    dirc = 1
                    ep = c
                    sl = l - 12.0
                    risk = max(ep - sl, 20.0)
                    tgt = ep + risk * 1.8
                    in_pos = True
                continue

            if dirc == 1:
                if o <= sl:
                    ex = o; break
                if l <= sl:
                    ex = sl; break
                if h >= tgt:
                    ex = tgt; break
            else:
                if o >= sl:
                    ex = o; break
                if h >= sl:
                    ex = sl; break
                if l <= tgt:
                    ex = tgt; break
            if t == scan["time"].iloc[-1]:
                ex = c
                break
        else:
            if in_pos:
                ex = float(scan["close"].iloc[-1])

        if in_pos:
            net = (ex - ep) * dirc * LOT_NIFTY - NIFTY_FUT_COST_INR
            trades.append({"date": d, "net_pnl": net, "r": net / (abs(ep - sl) * LOT_NIFTY)})
    return trades


# ---------------------------------------------------------------------------
# 4. NIFTY 5m Intraday VWAP + EMA9/21 Pullback
# ---------------------------------------------------------------------------
def run_nifty_5m_vwap_ema(sessions):
    trades = []
    for d in sorted(sessions.keys()):
        df = sessions[d].copy()
        df["ema9"] = df["close"].ewm(span=9, adjust=False).mean()
        df["ema21"] = df["close"].ewm(span=21, adjust=False).mean()
        tp = (df["high"] + df["low"] + df["close"]) / 3.0
        vol = df["vol"].replace(0, 1.0)
        df["vwap"] = (tp * vol).cumsum() / vol.cumsum()

        scan = df[(df["time"] >= "09:45") & (df["time"] <= "15:10")]
        in_pos = False
        dirc = 0
        ep = sl = tgt = 0.0
        ex = 0.0

        for _, row in scan.iterrows():
            t = row["time"]
            o, h, l, c = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"])
            e9, e21, vw = float(row["ema9"]), float(row["ema21"]), float(row["vwap"])

            if not in_pos:
                if t > "13:00":
                    break
                if c > vw and e9 > e21 and l <= e9 and c > o:
                    dirc = 1
                    ep = c
                    sl = min(l, e21) - 10.0
                    risk = max(ep - sl, 25.0)
                    sl = ep - risk
                    tgt = ep + risk * 2.0
                    in_pos = True
                elif c < vw and e9 < e21 and h >= e9 and c < o:
                    dirc = -1
                    ep = c
                    sl = max(h, e21) + 10.0
                    risk = max(sl - ep, 25.0)
                    sl = ep + risk
                    tgt = ep - risk * 2.0
                    in_pos = True
                continue

            if dirc == 1:
                if o <= sl:
                    ex = o; break
                if l <= sl:
                    ex = sl; break
                if h >= tgt:
                    ex = tgt; break
            else:
                if o >= sl:
                    ex = o; break
                if h >= sl:
                    ex = sl; break
                if l <= tgt:
                    ex = tgt; break
            if t == scan["time"].iloc[-1]:
                ex = c
                break
        else:
            if in_pos:
                ex = float(scan["close"].iloc[-1])

        if in_pos:
            net = (ex - ep) * dirc * LOT_NIFTY - NIFTY_FUT_COST_INR
            trades.append({"date": d, "net_pnl": net, "r": net / (abs(ep - sl) * LOT_NIFTY)})
    return trades


# ---------------------------------------------------------------------------
# 5. Top Liquid F&O Stock Futures Swing (5Y daily from data/ohlcv/)
# ---------------------------------------------------------------------------
def run_stock_fno_swing(capital_per_trade=500000.0):
    ohlcv_dir = Path("data/ohlcv")
    # Pick top 60 liquid stocks by file presence & median turnover
    candidates = []
    for p in sorted(ohlcv_dir.glob("*.json")):
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            candles = raw.get("candles", raw) if isinstance(raw, dict) else raw
            if not isinstance(candles, list) or len(candles) < 500:
                continue
            df = pd.DataFrame(candles, columns=["ts", "open", "high", "low", "close", "volume"][:len(candles[0])])
            for col in ["open", "high", "low", "close", "volume"]:
                if col in df.columns:
                    df[col] = pd.to_numeric(df[col], errors="coerce")
            df = df.dropna(subset=["open", "high", "low", "close"])
            if len(df) < 500:
                continue
            med_tv = float((df["close"] * df["volume"]).tail(60).median()) if "volume" in df.columns else 0.0
            candidates.append((med_tv, p.stem, df))
        except Exception:
            continue

    candidates.sort(reverse=True, key=lambda x: x[0])
    top_stocks = candidates[:60]

    trades = []
    for _, sym, df in top_stocks:
        df = df.copy()
        df["date"] = df["ts"].astype(str).str[:10]
        df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()
        df["ema50"] = df["close"].ewm(span=50, adjust=False).mean()
        df["ema200"] = df["close"].ewm(span=200, adjust=False).mean()
        df["hi20"] = df["high"].rolling(20).max().shift(1)
        df["tr"] = np.maximum(
            df["high"] - df["low"],
            np.maximum((df["high"] - df["close"].shift(1)).abs(), (df["low"] - df["close"].shift(1)).abs()),
        )
        df["atr14"] = df["tr"].rolling(14).mean()
        df["vol20"] = df["volume"].rolling(20).mean().shift(1) if "volume" in df.columns else 1.0

        in_pos = False
        ep = sl = tgt = risk = 0.0
        ed = ""
        for i in range(210, len(df)):
            r = df.iloc[i]
            d_str = r["date"]
            o, h, l, c = float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])
            if not in_pos:
                if (
                    c > float(r["hi20"])
                    and float(r["ema20"]) > float(r["ema50"]) > float(r["ema200"])
                    and float(r["volume"]) >= 1.5 * float(r["vol20"])
                ):
                    atr = float(r["atr14"])
                    if atr <= 0:
                        continue
                    ep = c
                    risk = 2.0 * atr
                    sl = ep - risk
                    tgt = ep + 4.0 * atr
                    ed = d_str
                    in_pos = True
                continue

            if o <= sl:
                ex = o
                in_pos = False
            elif l <= sl:
                ex = sl
                in_pos = False
            elif o >= tgt:
                ex = o
                in_pos = False
            elif h >= tgt:
                ex = tgt
                in_pos = False
            elif c < float(r["ema20"]):
                ex = c
                in_pos = False

            if not in_pos:
                ret = (ex - ep) / ep - FUT_PCT_COST
                net_pnl = ret * capital_per_trade
                r_mult = (ex - ep - ep * FUT_PCT_COST) / risk
                trades.append({"date": ed, "exit_date": d_str, "sym": sym, "net_pnl": net_pnl, "r": r_mult})
    return trades


def main():
    # 5Y NIFTY daily
    df_5y = yf.download("^NSEI", start="2021-01-01", end="2026-12-01", interval="1d", progress=False)
    if isinstance(df_5y.columns, pd.MultiIndex):
        df_5y.columns = [c[0].lower() for c in df_5y.columns]
    else:
        df_5y.columns = [str(c).lower() for c in df_5y.columns]
    df_5y = df_5y[["open", "high", "low", "close"]].dropna()

    sessions_5m = load_nifty_5m_sessions()

    experiments = [
        ("1_NIFTY_5Y_RSI2_Pullback_Long", run_nifty_rsi2_5y(df_5y), "2024-07-01"),
        ("2_NIFTY_5Y_Trend_EMA20_50", run_nifty_trend_5y(df_5y), "2024-07-01"),
        ("3_NIFTY_5m_Liq_Sweep_ORB_Trap", run_nifty_5m_liq_sweep(sessions_5m), "2026-07-01"),
        ("4_NIFTY_5m_VWAP_EMA_Pullback", run_nifty_5m_vwap_ema(sessions_5m), "2026-07-01"),
        ("5_Top60_FnO_Stocks_Breakout_5Y", run_stock_fno_swing(), "2025-01-01"),
    ]

    summary = {}
    for name, tr, cutoff in experiments:
        trn = [t for t in tr if t["date"] < cutoff]
        oos = [t for t in tr if t["date"] >= cutoff]
        m_all = calc_stats(tr, f"{name}_ALL")
        m_trn = calc_stats(trn, f"{name}_TRAIN")
        m_oos = calc_stats(oos, f"{name}_OOS")
        summary[name] = {"cutoff": cutoff, "all": m_all, "train": m_trn, "oos": m_oos}
        print(f"\n=== {name} (OOS >= {cutoff}) ===")
        print("  TRAIN:", m_trn)
        print("  OOS  :", m_oos)
        print("  ALL  :", m_all)

    Path("data/surviving_fno_real_study.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("\nSaved: data/surviving_fno_real_study.json")


if __name__ == "__main__":
    main()
