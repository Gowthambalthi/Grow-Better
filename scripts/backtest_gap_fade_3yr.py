"""
3-Year Gap-Up Fade Backtest:
  Part A: 3-Year Daily OHLCV (Dec 13, 2023 - Nov 30, 2026) on data/scanner_backtest_panel.parquet
          separated into In-Sample (<= 2025-06-30) and Out-of-Sample (>= 2025-07-01).
  Part B: 60-Day Exact 5m Intraday Test (yfinance 60d 5m, Top 250 liquid NSE stocks)
          testing the exact 09:45-10:30 VWAP-loss + 5m negative delta rule.
"""

import json
import math
import os
import sys
from typing import Any, Dict, List

import numpy as np
import pandas as pd
import yfinance as yf

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from backend_py.engine.market_engine import MarketEngine
from backend_py.engine.news_catalyst_service import news_catalyst_service

MIS_COST = 0.0010  # 0.06% statutory + 0.04% slippage
CAP = 100000.0


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n == 0:
        return [0.0, 0.0]
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = (z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)) / denom
    return [round(max(0.0, center - half) * 100.0, 1), round(min(1.0, center + half) * 100.0, 1)]


def summarize(label: str, trades: List[Dict[str, Any]]):
    n = len(trades)
    if n == 0:
        return {"label": label, "trades": 0, "wins": 0, "scratches": 0, "losses": 0, "wr_all": 0.0, "wr_excl_scratch": 0.0, "ci": [0.0, 0.0], "pf": 0.0, "exp_r": 0.0, "pnl": 0.0}
    wins = [t for t in trades if t["ret"] >= 0.0020]
    losses = [t for t in trades if t["ret"] <= -0.0020]
    scratches = [t for t in trades if -0.0020 < t["ret"] < 0.0020]
    gw = sum(t["pnl"] for t in trades if t["pnl"] > 0)
    gl = abs(sum(t["pnl"] for t in trades if t["pnl"] < 0))
    pf = round(gw / gl, 2) if gl > 0 else (99.0 if gw > 0 else 0.0)
    wl_n = len(wins) + len(losses)
    return {
        "label": label,
        "trades": n,
        "wins": len(wins),
        "scratches": len(scratches),
        "losses": len(losses),
        "wr_all": round(len(wins) / n * 100.0, 1),
        "wr_excl_scratch": round(len(wins) / wl_n * 100.0, 1) if wl_n else 0.0,
        "ci": wilson_ci(len(wins), n),
        "pf": pf,
        "exp_r": round(sum(t["r_mult"] for t in trades) / n, 3),
        "pnl": round(sum(t["pnl"] for t in trades), 2),
    }


def run_part_a_3yr_daily(me):
    panel_path = os.path.join(BASE_DIR, "data", "scanner_backtest_panel.parquet")
    df = pd.read_parquet(panel_path)
    sm = me.stock_metrics or {}
    liq_syms = set(sm.keys())
    df = df[df["SYMBOL"].isin(liq_syms)].copy()
    df["GAP_PCT"] = (df["OPEN_PRICE"] - df["PREV_CLOSE"]) / df["PREV_CLOSE"] * 100.0

    # Market breadth proxy per day: median 1d return across liquid universe
    df["DAY_RET"] = (df["CLOSE_PRICE"] - df["PREV_CLOSE"]) / df["PREV_CLOSE"] * 100.0
    mkt_med = df.groupby("DATE_INT")["DAY_RET"].median().to_dict()

    # Filter: liquid (>= 5 Cr turnover), price >= 50, clean gap +2.0% to +5.0%, market not strongly bullish (median <= +0.20%)
    cands = df[
        (df["TURNOVER_LACS"] >= 500.0)
        & (df["OPEN_PRICE"] >= 50.0)
        & (df["PREV_CLOSE"] > 0)
        & (df["GAP_PCT"] >= 2.0)
        & (df["GAP_PCT"] <= 5.0)
    ].copy()

    # Entry proxy: stock opens up >= 2%, fails to hold open (low <= open * 0.992), short at open*0.992, SL=open*1.008 (1.6% risk), Tgt=2.0R (3.2%), else close
    trades_is, trades_oos, trades_all = [], [], []
    for _, r in cands.iterrows():
        d_int = int(r["DATE_INT"])
        if mkt_med.get(d_int, 0.0) > 0.20:
            continue
        op = float(r["OPEN_PRICE"])
        hi = float(r["HIGH_PRICE"])
        lo = float(r["LOW_PRICE"])
        cl = float(r["CLOSE_PRICE"])
        # Confirm intraday failure below open (0.5% below open)
        ep = op * 0.995
        if lo > ep:
            continue
        sl = ep * 1.010  # 1.0% SL
        tgt = ep * 0.980  # 2.0% Target
        risk = sl - ep
        # Conservative daily OHLC resolution: if high >= sl, assume SL hit (unless open->low hit tgt first, unknown on daily so conservative SL first)
        if hi >= sl:
            exit_p = sl
        elif lo <= tgt:
            exit_p = tgt
        else:
            exit_p = cl
        net_ret = ((ep - exit_p) / ep) - MIS_COST
        r_m = ((ep - exit_p) / risk) - (MIS_COST * ep / risk)
        tr = {"date": d_int, "symbol": r["SYMBOL"], "ret": net_ret, "pnl": net_ret * CAP, "r_mult": r_m}
        trades_all.append(tr)
        if d_int <= 20250630:
            trades_is.append(tr)
        else:
            trades_oos.append(tr)

    return [
        summarize("3Y_Daily_ALL (2023-12 to 2026-11)", trades_all),
        summarize("3Y_Daily_IS (<= 2025-06-30)", trades_is),
        summarize("3Y_Daily_OOS (>= 2025-07-01)", trades_oos),
    ]


def run_part_b_60d_5m(me):
    sm = me.stock_metrics or {}
    ranked = sorted([(s, float(m.get("turnoverCr") or 0)) for s, m in sm.items()], key=lambda x: x[1], reverse=True)
    syms = [s for s, _ in ranked[:250]]
    news_syms = set(news_catalyst_service.recent_filings_map.keys()) | set(news_catalyst_service.calendar_map.keys())
    tickers = [f"{s}.NS" for s in syms]
    print(f"Downloading 60d 5m + 3mo 1d for {len(syms)} liquid NSE stocks...")
    raw_5m = yf.download(tickers, period="60d", interval="5m", group_by="ticker", progress=False, threads=True)
    raw_1d = yf.download(tickers, period="4mo", interval="1d", group_by="ticker", progress=False, threads=True)

    sec_day_ret = {}
    for s in syms:
        tkr = f"{s}.NS"
        d1 = raw_1d[tkr] if isinstance(raw_1d.columns, pd.MultiIndex) and tkr in raw_1d.columns.levels[0] else None
        if d1 is None or d1.empty:
            continue
        d1 = d1.dropna().copy()
        d1.columns = [str(c).lower() for c in d1.columns]
        d1["date"] = pd.to_datetime(d1.index).strftime("%Y-%m-%d")
        d1["ret"] = d1["close"].pct_change() * 100.0
        sec = (sm.get(s) or {}).get("sector") or "NIFTY 500"
        for _, r in d1.iterrows():
            if math.isfinite(float(r["ret"] or 0)):
                sec_day_ret.setdefault((sec, str(r["date"])), []).append(float(r["ret"]))
    sec_avg = {k: sum(v) / len(v) for k, v in sec_day_ret.items() if v}

    trades_60d = []
    for s in syms:
        tkr = f"{s}.NS"
        df5 = raw_5m[tkr] if isinstance(raw_5m.columns, pd.MultiIndex) and tkr in raw_5m.columns.levels[0] else None
        if df5 is None or df5.empty or len(df5) < 60:
            continue
        d5 = df5.dropna().copy()
        d5.columns = [str(c).lower() for c in d5.columns]
        if d5.index.tz is not None:
            d5.index = d5.index.tz_convert("Asia/Kolkata").tz_localize(None)
        d5["date"] = d5.index.strftime("%Y-%m-%d")
        d5["time"] = d5.index.strftime("%H:%M")
        rng5 = (d5["high"] - d5["low"]).replace(0, np.nan)
        d5["bdelta"] = ((d5["close"] - d5["low"]) - (d5["high"] - d5["close"])) / rng5 * 100.0
        sec = (sm.get(s) or {}).get("sector") or "NIFTY 500"
        dates5 = sorted(d5["date"].unique())

        for di in range(1, len(dates5)):
            d_str = dates5[di]
            prev5, cur5 = d5[d5["date"] == dates5[di - 1]], d5[d5["date"] == d_str].copy()
            if prev5.empty or len(cur5) < 12:
                continue
            prev_c = float(prev5["close"].iloc[-1])
            open_p = float(cur5["open"].iloc[0])
            gap_pct = (open_p - prev_c) / prev_c * 100.0 if prev_c > 0 else 0.0
            s_chg = sec_avg.get((sec, d_str), 0.0)
            if gap_pct < 2.0 or s in news_syms or s_chg > 0.2:
                continue
            tp5 = (cur5["high"] + cur5["low"] + cur5["close"]) / 3.0
            cur5["vwap"] = (tp5 * cur5["volume"]).cumsum() / cur5["volume"].replace(0, np.nan).cumsum()
            for idx_i in range(6, min(16, len(cur5) - 2)):
                c = float(cur5["close"].iloc[idx_i])
                vw = float(cur5["vwap"].iloc[idx_i])
                bd = float(cur5["bdelta"].iloc[idx_i])
                if c < vw and math.isfinite(bd) and bd <= -20.0:
                    ep, sl, tgt = c, c * 1.010, c * 0.980
                    risk = sl - ep
                    exit_p = ep
                    for _, b in cur5.iloc[idx_i + 1 :].iterrows():
                        if str(b["time"]) > "15:00":
                            break
                        bh, bl, bc = float(b["high"]), float(b["low"]), float(b["close"])
                        if bh >= sl: exit_p = sl; break
                        if bl <= tgt: exit_p = tgt; break
                        exit_p = bc
                    net_ret = ((ep - exit_p) / ep) - MIS_COST
                    r_m = ((ep - exit_p) / risk) - (MIS_COST * ep / risk)
                    trades_60d.append({"symbol": s, "date": d_str, "ret": net_ret, "pnl": net_ret * CAP, "r_mult": r_m})
                    break

    return summarize("60D_Exact_5m_Intraday (last 60 trading days)", trades_60d)


def main():
    me = MarketEngine.get_instance()
    part_a = run_part_a_3yr_daily(me)
    part_b = run_part_b_60d_5m(me)
    all_rows = part_a + [part_b]
    out_path = os.path.join(BASE_DIR, "data", "gap_fade_3yr_report.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(all_rows, f, indent=2)
    print(f"\nSaved {out_path}")
    for r in all_rows:
        print(f"{r['label']:42s} | T={r['trades']:4d} | W={r['wins']:3d} Scr={r['scratches']:3d} L={r['losses']:3d} | WR(all)={r['wr_all']:5.1f}% WR(exclScr)={r['wr_excl_scratch']:5.1f}% CI{r['ci']} | PF={r['pf']:5.2f} | E(R)={r['exp_r']:+6.3f} | PnL={r['pnl']:+11.2f}")


if __name__ == "__main__":
    main()
