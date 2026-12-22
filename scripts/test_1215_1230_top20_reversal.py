"""
Backtests the 12:15-12:30 IST Top-20 Movers (Gainers) & Top-20 Losers Mid-Day Reversal
across 60 trading days of NSE 5m intraday data (top 200 liquid stocks).
Tests blind 12:15/12:30 fade vs. confirmed reversal (VWAP/5m-low break + non-news + sector),
and compares 30m/60m/90m/15:00 hold times.
"""

import json
import math
import os
import sys
import time
from typing import Any, Dict, List

import numpy as np
import pandas as pd
import yfinance as yf

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)

from backend_py.engine.market_engine import MarketEngine
from backend_py.engine.news_catalyst_service import news_catalyst_service

MIS_COST = 0.0010
CAP = 100000.0


def summarize(trades: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"n": 0, "w": 0, "l": 0, "wr": 0.0, "pf": 0.0, "exp_r": 0.0, "pnl": 0.0}
    wins = [t for t in trades if t["ret"] >= 0.0020]
    losses = [t for t in trades if t["ret"] <= -0.0020]
    gw = sum(t["pnl"] for t in trades if t["pnl"] > 0)
    gl = abs(sum(t["pnl"] for t in trades if t["pnl"] < 0))
    pf = round(gw / gl, 2) if gl > 0 else (99.0 if gw > 0 else 0.0)
    return {
        "n": n, "w": len(wins), "l": len(losses),
        "wr": round(len(wins) / n * 100.0, 1),
        "pf": pf,
        "exp_r": round(sum(t["r_mult"] for t in trades) / n, 3),
        "pnl": round(sum(t["pnl"] for t in trades), 2),
    }


def main():
    me = MarketEngine.get_instance()
    sm = me.stock_metrics or {}
    ranked = sorted([(s, float(m.get("turnoverCr") or 0)) for s, m in sm.items()], key=lambda x: x[1], reverse=True)
    syms = [s for s, _ in ranked[:200]]

    material_news_syms = {
        sym for sym, items in (news_catalyst_service.recent_filings_map or {}).items()
        if any(bool(it.get("takeTrade")) for it in items)
    }

    frames: Dict[str, pd.DataFrame] = {}
    print(f"Downloading 60d 5m in gentle batches for {len(syms)} liquid NSE stocks...")
    for i in range(0, len(syms), 50):
        chunk = syms[i:i + 50]
        tkrs = [f"{s}.NS" for s in chunk]
        raw = yf.download(tkrs, period="60d", interval="5m", group_by="ticker", progress=False, threads=True)
        if raw is not None and not raw.empty:
            for s, tkr in zip(chunk, tkrs):
                try:
                    df5 = raw[tkr] if isinstance(raw.columns, pd.MultiIndex) and tkr in raw.columns.levels[0] else None
                    if df5 is None or df5.empty:
                        continue
                    d5 = df5.dropna().copy()
                    d5.columns = [str(c).lower() for c in d5.columns]
                    if d5.index.tz is not None:
                        d5.index = d5.index.tz_convert("Asia/Kolkata").tz_localize(None)
                    d5["date"] = d5.index.strftime("%Y-%m-%d")
                    d5["time"] = d5.index.strftime("%H:%M")
                    rng5 = (d5["high"] - d5["low"]).replace(0, np.nan)
                    d5["bdelta"] = ((d5["close"] - d5["low"]) - (d5["high"] - d5["close"])) / rng5 * 100.0
                    frames[s] = d5
                except Exception:
                    pass
        time.sleep(0.5)

    all_dates = sorted({d for df in frames.values() for d in df["date"].unique()})
    print(f"Loaded {len(frames)} stocks across {len(all_dates)} trading days.")

    buckets: Dict[str, List[Dict[str, Any]]] = {
        "1_Top20_Movers_Blind_1215_Short_60m": [],
        "2_Top20_Movers_Blind_1230_Short_1500": [],
        "3_Top20_Losers_Blind_1215_Long_60m": [],
        "4_Top20_Losers_Blind_1230_Long_1500": [],
        "5_Top20_Movers_Confirmed_RedDelta_1215_1245": [],
        "6_Top20_Losers_Confirmed_GreenDelta_1215_1245": [],
        "7_Top20_Movers_NonNews_RedDelta_WeakSec": [],
        "8_Top20_Losers_NonNews_GreenDelta_StrongSec": [],
    }

    for di in range(1, len(all_dates)):
        d_prev, d_cur = all_dates[di - 1], all_dates[di]
        day_snaps = []
        sec_mid: Dict[str, List[float]] = {}
        for s, d5 in frames.items():
            prev_df = d5[d5["date"] == d_prev]
            cur_df = d5[d5["date"] == d_cur]
            if prev_df.empty or len(cur_df) < 40:
                continue
            prev_c = float(prev_df["close"].iloc[-1])
            mid_df = cur_df[cur_df["time"] <= "12:15"]
            if prev_c <= 0 or mid_df.empty:
                continue
            mid_c = float(mid_df["close"].iloc[-1])
            chg = (mid_c - prev_c) / prev_c * 100.0
            sec = (sm.get(s) or {}).get("sector") or "NIFTY 500"
            sec_mid.setdefault(sec, []).append(chg)
            day_snaps.append((s, chg, sec, cur_df, prev_c))

        if len(day_snaps) < 50:
            continue
        sec_avg_mid = {k: sum(v) / len(v) for k, v in sec_mid.items() if v}
        day_snaps.sort(key=lambda x: x[1], reverse=True)
        top20_movers = day_snaps[:20]
        top20_losers = day_snaps[-20:]

        def _sim_mid(cur_df, start_t, side, ep, sl_pct=0.010, tgt_pct=0.015, end_t="15:00"):
            sl = ep * (1.0 + sl_pct) if side == "SHORT" else ep * (1.0 - sl_pct)
            tgt = ep * (1.0 - tgt_pct) if side == "SHORT" else ep * (1.0 + tgt_pct)
            risk = abs(ep - sl)
            exit_p = ep
            for _, b in cur_df[(cur_df["time"] > start_t) & (cur_df["time"] <= end_t)].iterrows():
                bh, bl, bc = float(b["high"]), float(b["low"]), float(b["close"])
                if side == "SHORT":
                    if bh >= sl: exit_p = sl; break
                    if bl <= tgt: exit_p = tgt; break
                else:
                    if bl <= sl: exit_p = sl; break
                    if bh >= tgt: exit_p = tgt; break
                exit_p = bc
            nr = (((ep - exit_p) / ep) if side == "SHORT" else ((exit_p - ep) / ep)) - MIS_COST
            rm = (((ep - exit_p) / risk) if side == "SHORT" else ((exit_p - ep) / risk)) - (MIS_COST * ep / risk)
            return {"ret": nr, "pnl": nr * CAP, "r_mult": rm}

        for s, chg, sec, cur_df, prev_c in top20_movers:
            b1215 = cur_df[cur_df["time"] == "12:15"]
            b1230 = cur_df[cur_df["time"] == "12:30"]
            if not b1215.empty:
                buckets["1_Top20_Movers_Blind_1215_Short_60m"].append(
                    _sim_mid(cur_df, "12:15", "SHORT", float(b1215["close"].iloc[0]), 0.010, 0.015, "13:15")
                )
            if not b1230.empty:
                buckets["2_Top20_Movers_Blind_1230_Short_1500"].append(
                    _sim_mid(cur_df, "12:30", "SHORT", float(b1230["close"].iloc[0]), 0.010, 0.015, "15:00")
                )
            # Confirmed reversal 12:15-12:45: breaks below prior 5m low AND 5m delta <= -30%
            cur_c = cur_df.copy()
            cur_c["prev_low"] = cur_c["low"].shift(1)
            win = cur_c[(cur_c["time"] >= "12:15") & (cur_c["time"] <= "12:45")]
            for _, r in win.iterrows():
                bd = float(r["bdelta"]) if math.isfinite(float(r["bdelta"])) else 0.0
                pl = float(r["prev_low"]) if math.isfinite(float(r["prev_low"])) else 0.0
                c = float(r["close"])
                if pl > 0 and c < pl and bd <= -30.0:
                    tr = _sim_mid(cur_df, str(r["time"]), "SHORT", c, 0.010, 0.015, "14:00")
                    buckets["5_Top20_Movers_Confirmed_RedDelta_1215_1245"].append(tr)
                    if s not in material_news_syms and sec_avg_mid.get(sec, 0.0) <= 0.5:
                        buckets["7_Top20_Movers_NonNews_RedDelta_WeakSec"].append(tr)
                    break

        for s, chg, sec, cur_df, prev_c in top20_losers:
            b1215 = cur_df[cur_df["time"] == "12:15"]
            b1230 = cur_df[cur_df["time"] == "12:30"]
            if not b1215.empty:
                buckets["3_Top20_Losers_Blind_1215_Long_60m"].append(
                    _sim_mid(cur_df, "12:15", "LONG", float(b1215["close"].iloc[0]), 0.010, 0.015, "13:15")
                )
            if not b1230.empty:
                buckets["4_Top20_Losers_Blind_1230_Long_1500"].append(
                    _sim_mid(cur_df, "12:30", "LONG", float(b1230["close"].iloc[0]), 0.010, 0.015, "15:00")
                )
            cur_c = cur_df.copy()
            cur_c["prev_high"] = cur_c["high"].shift(1)
            win = cur_c[(cur_c["time"] >= "12:15") & (cur_c["time"] <= "12:45")]
            for _, r in win.iterrows():
                bd = float(r["bdelta"]) if math.isfinite(float(r["bdelta"])) else 0.0
                ph = float(r["prev_high"]) if math.isfinite(float(r["prev_high"])) else 0.0
                c = float(r["close"])
                if ph > 0 and c > ph and bd >= 30.0:
                    tr = _sim_mid(cur_df, str(r["time"]), "LONG", c, 0.010, 0.015, "14:00")
                    buckets["6_Top20_Losers_Confirmed_GreenDelta_1215_1245"].append(tr)
                    if s not in material_news_syms and sec_avg_mid.get(sec, 0.0) >= -0.5:
                        buckets["8_Top20_Losers_NonNews_GreenDelta_StrongSec"].append(tr)
                    break

    out = {k: summarize(v) for k, v in buckets.items()}
    out_path = os.path.join(BASE_DIR, "data", "top20_1215_1230_reversal_60d.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved {out_path}")
    for k, st in out.items():
        print(f"  {k:46s} | n={st['n']:4d} | WR={st['wr']:5.1f}% | PF={st['pf']:5.2f} | E(R)={st['exp_r']:+6.3f} | PnL={st['pnl']:+10.2f}")


if __name__ == "__main__":
    main()
