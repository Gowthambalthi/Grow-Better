"""
Tests quick Order-Flow Scalping (max 20-25m hold, 0.5% SL / 0.8% Target) on Top-20 Movers & Losers
during 12:15-13:00 IST over 60 trading days (200 liquid NSE stocks, 5m bars, 0.10% MIS friction).
Compares Reversal Order-Flow Scalps vs. Pullback-Resume Order-Flow Scalps.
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

MIS_COST = 0.0010
CAP = 100000.0


def summarize(trades: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"n": 0, "w": 0, "l": 0, "wr": 0.0, "pf": 0.0, "exp_r": 0.0, "pnl": 0.0}
    wins = [t for t in trades if t["ret"] >= 0.0015]
    losses = [t for t in trades if t["ret"] <= -0.0015]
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
                    d5["vol20"] = d5["volume"].rolling(20).mean().shift(1)
                    rng5 = (d5["high"] - d5["low"]).replace(0, np.nan)
                    d5["bdelta"] = ((d5["close"] - d5["low"]) - (d5["high"] - d5["close"])) / rng5 * 100.0
                    frames[s] = d5
                except Exception:
                    pass
        time.sleep(0.5)

    all_dates = sorted({d for df in frames.values() for d in df["date"].unique()})
    print(f"Loaded {len(frames)} stocks across {len(all_dates)} trading days.")

    buckets: Dict[str, List[Dict[str, Any]]] = {
        "1_Mover_Exhaustion_Scalp_SHORT_2RedDelta_RVOL2": [],
        "2_Mover_VWAP_Loss_Scalp_SHORT": [],
        "3_Mover_Pullback_Resume_Scalp_LONG_AboveVWAP": [],
        "4_Loser_Reversal_Scalp_LONG_2GreenDelta_RVOL2": [],
        "5_Loser_VWAP_Reclaim_Scalp_LONG": [],
        "6_Loser_Bounce_Resume_Scalp_SHORT_BelowVWAP": [],
    }

    for di in range(1, len(all_dates)):
        d_prev, d_cur = all_dates[di - 1], all_dates[di]
        day_snaps = []
        for s, d5 in frames.items():
            prev_df = d5[d5["date"] == d_prev]
            cur_df = d5[d5["date"] == d_cur].copy()
            if prev_df.empty or len(cur_df) < 40:
                continue
            prev_c = float(prev_df["close"].iloc[-1])
            mid_df = cur_df[cur_df["time"] <= "12:15"]
            if prev_c <= 0 or mid_df.empty:
                continue
            tp5 = (cur_df["high"] + cur_df["low"] + cur_df["close"]) / 3.0
            cur_df["vwap"] = (tp5 * cur_df["volume"]).cumsum() / cur_df["volume"].replace(0, np.nan).cumsum()
            chg = (float(mid_df["close"].iloc[-1]) - prev_c) / prev_c * 100.0
            day_snaps.append((s, chg, cur_df))

        if len(day_snaps) < 50:
            continue
        day_snaps.sort(key=lambda x: x[1], reverse=True)
        top20_movers = day_snaps[:20]
        top20_losers = day_snaps[-20:]

        def _scalp(highs, lows, closes, idx_i, side, ep, sl_pct=0.005, tgt_pct=0.008, max_bars=4):
            sl = ep * (1.0 + sl_pct) if side == "SHORT" else ep * (1.0 - sl_pct)
            tgt = ep * (1.0 - tgt_pct) if side == "SHORT" else ep * (1.0 + tgt_pct)
            risk = abs(ep - sl)
            exit_p = ep
            end_i = min(len(closes), idx_i + 1 + max_bars)
            for j in range(idx_i + 1, end_i):
                bh, bl, bc = float(highs[j]), float(lows[j]), float(closes[j])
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

        for s, chg, cur_df in top20_movers:
            times = cur_df["time"].to_numpy()
            highs = cur_df["high"].to_numpy()
            lows = cur_df["low"].to_numpy()
            closes = cur_df["close"].to_numpy()
            vwaps = cur_df["vwap"].to_numpy()
            bds = cur_df["bdelta"].to_numpy()
            vols = cur_df["volume"].to_numpy()
            v20s = cur_df["vol20"].to_numpy()
            f1, f2, f3 = False, False, False
            for idx_i in range(2, len(closes) - 5):
                t_cur = str(times[idx_i])
                if not ("12:15" <= t_cur <= "13:00"):
                    continue
                c = float(closes[idx_i])
                vw = float(vwaps[idx_i]) if math.isfinite(float(vwaps[idx_i])) else 0.0
                bd0 = float(bds[idx_i]) if math.isfinite(float(bds[idx_i])) else 0.0
                bd1 = float(bds[idx_i - 1]) if math.isfinite(float(bds[idx_i - 1])) else 0.0
                v = float(vols[idx_i])
                v20 = float(v20s[idx_i]) if math.isfinite(float(v20s[idx_i])) else 0.0
                vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                if not f1 and bd0 <= -30.0 and bd1 <= -30.0 and vr >= 2.0:
                    buckets["1_Mover_Exhaustion_Scalp_SHORT_2RedDelta_RVOL2"].append(_scalp(highs, lows, closes, idx_i, "SHORT", c))
                    f1 = True
                if not f2 and vw > 0 and c < vw and bd0 <= -30.0:
                    buckets["2_Mover_VWAP_Loss_Scalp_SHORT"].append(_scalp(highs, lows, closes, idx_i, "SHORT", c))
                    f2 = True
                if not f3 and vw > 0 and c > vw and bd1 < 0 and bd0 >= 40.0 and vr >= 1.5:
                    buckets["3_Mover_Pullback_Resume_Scalp_LONG_AboveVWAP"].append(_scalp(highs, lows, closes, idx_i, "LONG", c))
                    f3 = True

        for s, chg, cur_df in top20_losers:
            times = cur_df["time"].to_numpy()
            highs = cur_df["high"].to_numpy()
            lows = cur_df["low"].to_numpy()
            closes = cur_df["close"].to_numpy()
            vwaps = cur_df["vwap"].to_numpy()
            bds = cur_df["bdelta"].to_numpy()
            vols = cur_df["volume"].to_numpy()
            v20s = cur_df["vol20"].to_numpy()
            f4, f5, f6 = False, False, False
            for idx_i in range(2, len(closes) - 5):
                t_cur = str(times[idx_i])
                if not ("12:15" <= t_cur <= "13:00"):
                    continue
                c = float(closes[idx_i])
                vw = float(vwaps[idx_i]) if math.isfinite(float(vwaps[idx_i])) else 0.0
                bd0 = float(bds[idx_i]) if math.isfinite(float(bds[idx_i])) else 0.0
                bd1 = float(bds[idx_i - 1]) if math.isfinite(float(bds[idx_i - 1])) else 0.0
                v = float(vols[idx_i])
                v20 = float(v20s[idx_i]) if math.isfinite(float(v20s[idx_i])) else 0.0
                vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                if not f4 and bd0 >= 30.0 and bd1 >= 30.0 and vr >= 2.0:
                    buckets["4_Loser_Reversal_Scalp_LONG_2GreenDelta_RVOL2"].append(_scalp(highs, lows, closes, idx_i, "LONG", c))
                    f4 = True
                if not f5 and vw > 0 and c > vw and bd0 >= 30.0:
                    buckets["5_Loser_VWAP_Reclaim_Scalp_LONG"].append(_scalp(highs, lows, closes, idx_i, "LONG", c))
                    f5 = True
                if not f6 and vw > 0 and c < vw and bd1 > 0 and bd0 <= -40.0 and vr >= 1.5:
                    buckets["6_Loser_Bounce_Resume_Scalp_SHORT_BelowVWAP"].append(_scalp(highs, lows, closes, idx_i, "SHORT", c))
                    f6 = True

    out = {k: summarize(v) for k, v in buckets.items()}
    out_path = os.path.join(BASE_DIR, "data", "top20_1215_orderflow_scalp_60d.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved {out_path}")
    for k, st in out.items():
        print(f"  {k:48s} | n={st['n']:4d} | WR={st['wr']:5.1f}% | PF={st['pf']:5.2f} | E(R)={st['exp_r']:+6.3f} | PnL={st['pnl']:+10.2f}")


if __name__ == "__main__":
    main()
