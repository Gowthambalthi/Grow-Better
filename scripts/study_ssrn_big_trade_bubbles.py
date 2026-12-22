"""
SSRN Deep Research Study on Big Trade Bubbles (Institutional Volume Spikes >= 2.5x RVOL)
across 60 trading days (200 liquid NSE stocks, 15m bars, 0.10% MIS friction).
Tests:
  1. All Big Buy / Big Sell Bubbles (unfiltered)
  2. REAL Institutional Big Buy (RVOL >= 2.5x, close > VWAP, body >= 50%, Sector >= 0%, NOT extended <= +1.5% above VWAP)
  3. EXHAUSTION / FAKE Big Buy (> +1.5% above VWAP or upper wick >= 50%)
  4. REAL Institutional Big Sell (RVOL >= 2.5x, close < VWAP, body >= 50%, Sector <= 0%, NOT extended)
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

    frames: Dict[str, pd.DataFrame] = {}
    print(f"Downloading 60d 15m + 4mo 1d in gentle batches for {len(syms)} liquid NSE stocks...")
    for i in range(0, len(syms), 50):
        chunk = syms[i:i + 50]
        tkrs = [f"{s}.NS" for s in chunk]
        raw = yf.download(tkrs, period="60d", interval="15m", group_by="ticker", progress=False, threads=True)
        if raw is not None and not raw.empty:
            for s, tkr in zip(chunk, tkrs):
                try:
                    df15 = raw[tkr] if isinstance(raw.columns, pd.MultiIndex) and tkr in raw.columns.levels[0] else None
                    if df15 is None or df15.empty:
                        continue
                    d = df15.dropna().copy()
                    d.columns = [str(c).lower() for c in d.columns]
                    if d.index.tz is not None:
                        d.index = d.index.tz_convert("Asia/Kolkata").tz_localize(None)
                    d["date"] = d.index.strftime("%Y-%m-%d")
                    d["time"] = d.index.strftime("%H:%M")
                    pc = d["close"].shift(1)
                    tr = np.maximum(d["high"] - d["low"], np.maximum((d["high"] - pc).abs(), (d["low"] - pc).abs()))
                    d["atr14"] = tr.rolling(14).mean()
                    d["vol20"] = d["volume"].rolling(20).mean().shift(1)
                    frames[s] = d
                except Exception:
                    pass
        time.sleep(0.4)

    raw_1d = yf.download([f"{s}.NS" for s in syms], period="4mo", interval="1d", group_by="ticker", progress=False, threads=True)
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

    buckets: Dict[str, List[Dict[str, Any]]] = {
        "1_All_Big_Buy_Follow": [],
        "2_REAL_Inst_Big_Buy_Follow": [],
        "3_FAKE_Exhaustion_Big_Buy_Follow": [],
        "4_All_Big_Sell_Follow": [],
        "5_REAL_Inst_Big_Sell_Follow": [],
    }

    for s, d in frames.items():
        sec = (sm.get(s) or {}).get("sector") or "NIFTY 500"
        dates = sorted(d["date"].unique())
        for di in range(1, len(dates)):
            d_str = dates[di]
            cur = d[d["date"] == d_str].copy()
            if len(cur) < 10:
                continue
            tp = (cur["high"] + cur["low"] + cur["close"]) / 3.0
            cur["vwap"] = (tp * cur["volume"]).cumsum() / cur["volume"].replace(0, np.nan).cumsum()
            s_chg = sec_avg.get((sec, d_str), 0.0)

            opens = cur["open"].to_numpy()
            highs = cur["high"].to_numpy()
            lows = cur["low"].to_numpy()
            closes = cur["close"].to_numpy()
            vwaps = cur["vwap"].to_numpy()
            atrs = cur["atr14"].to_numpy()
            vols = cur["volume"].to_numpy()
            v20s = cur["vol20"].to_numpy()
            times = cur["time"].to_numpy()

            def _walk(idx_i, side, ep, sl, tgt):
                risk = abs(ep - sl)
                exit_p = ep
                for j in range(idx_i + 1, len(closes)):
                    if str(times[j]) > "15:00":
                        break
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

            got_b, got_s = False, False
            for idx_i in range(1, len(closes) - 2):
                t_cur = str(times[idx_i])
                if not ("09:30" <= t_cur <= "13:30"):
                    continue
                o, h, l, c, v = float(opens[idx_i]), float(highs[idx_i]), float(lows[idx_i]), float(closes[idx_i]), float(vols[idx_i])
                vw = float(vwaps[idx_i]) if math.isfinite(float(vwaps[idx_i])) else 0.0
                atr = float(atrs[idx_i]) if math.isfinite(float(atrs[idx_i])) else 0.0
                v20 = float(v20s[idx_i]) if math.isfinite(float(v20s[idx_i])) else 0.0
                vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                rng = h - l
                if atr <= 0 or vw <= 0 or rng <= 0 or vr < 2.5 or (c * v) < 10_000_000:
                    continue
                body = abs(c - o) / rng
                hi_w = (h - max(o, c)) / rng
                vw_dist = (c - vw) / vw * 100.0
                if not got_b and c >= o and body >= 0.40:
                    sl = c * 0.990
                    tgt = c * 1.020
                    tr = _walk(idx_i, "LONG", c, sl, tgt)
                    buckets["1_All_Big_Buy_Follow"].append(tr)
                    if c > vw and body >= 0.50 and s_chg >= 0.0 and vw_dist <= 1.5 and hi_w < 0.35:
                        buckets["2_REAL_Inst_Big_Buy_Follow"].append(tr)
                    elif vw_dist > 1.5 or hi_w >= 0.50:
                        buckets["3_FAKE_Exhaustion_Big_Buy_Follow"].append(tr)
                    got_b = True
                if not got_s and c < o and body >= 0.40:
                    sl = c * 1.010
                    tgt = c * 0.980
                    tr = _walk(idx_i, "SHORT", c, sl, tgt)
                    buckets["4_All_Big_Sell_Follow"].append(tr)
                    if c < vw and body >= 0.50 and s_chg <= 0.0 and vw_dist >= -1.5:
                        buckets["5_REAL_Inst_Big_Sell_Follow"].append(tr)
                    got_s = True

    out = {k: summarize(v) for k, v in buckets.items()}
    out_path = os.path.join(BASE_DIR, "data", "ssrn_big_trade_bubbles_60d.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved {out_path}")
    for k, st in out.items():
        print(f"  {k:36s} | n={st['n']:4d} | WR={st['wr']:5.1f}% | PF={st['pf']:5.2f} | E(R)={st['exp_r']:+6.3f} | PnL={st['pnl']:+10.2f}")


if __name__ == "__main__":
    main()
