"""
Tests SSRN Fake vs. Real Liquidity Sweep & Breakout theories over 60 trading days
across the top 250 liquid NSE stocks (15m + 5m intraday, 0.10% MIS friction).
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
        "n": n,
        "w": len(wins),
        "l": len(losses),
        "wr": round(len(wins) / n * 100.0, 1),
        "pf": pf,
        "exp_r": round(sum(t["r_mult"] for t in trades) / n, 3),
        "pnl": round(sum(t["pnl"] for t in trades), 2),
    }


def main():
    me = MarketEngine.get_instance()
    sm = me.stock_metrics or {}
    ranked = sorted([(s, float(m.get("turnoverCr") or 0)) for s, m in sm.items()], key=lambda x: x[1], reverse=True)
    syms = [s for s, _ in ranked[:250]]

    tickers = [f"{s}.NS" for s in syms]
    print(f"Downloading 60d 15m + 4mo 1d for {len(syms)} liquid NSE stocks...")
    raw_15m = yf.download(tickers, period="60d", interval="15m", group_by="ticker", progress=False, threads=True)
    raw_1d = yf.download(tickers, period="4mo", interval="1d", group_by="ticker", progress=False, threads=True)
    nifty_1d = yf.download("^NSEI", period="4mo", interval="1d", progress=False)

    nifty_ret = {}
    if nifty_1d is not None and not nifty_1d.empty:
        nd = nifty_1d.dropna().copy()
        nd.columns = [str(c[0] if isinstance(c, tuple) else c).lower() for c in nd.columns]
        nd["date"] = pd.to_datetime(nd.index).strftime("%Y-%m-%d")
        nd["ret"] = nd["close"].pct_change() * 100.0
        for _, r in nd.iterrows():
            if math.isfinite(float(r["ret"] or 0)):
                nifty_ret[str(r["date"])] = float(r["ret"])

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
        "REAL_SWEEP_REVERSAL": [],
        "FAKE_SWEEP_COUNTER_SEC": [],
        "FAKE_SWEEP_NO_ABSORPTION": [],
        "REAL_BREAKOUT_CONTINUATION": [],
        "FAKE_BREAKOUT_CONTINUATION": [],
    }

    for s in syms:
        tkr = f"{s}.NS"
        sec = (sm.get(s) or {}).get("sector") or "NIFTY 500"
        df15 = raw_15m[tkr] if isinstance(raw_15m.columns, pd.MultiIndex) and tkr in raw_15m.columns.levels[0] else None
        if df15 is None or df15.empty or len(df15) >= 30 is False:
            continue
        df = df15.dropna().copy()
        df.columns = [str(c).lower() for c in df.columns]
        if df.index.tz is not None:
            df.index = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
        df["date"] = df.index.strftime("%Y-%m-%d")
        df["time"] = df.index.strftime("%H:%M")
        pc = df["close"].shift(1)
        tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
        df["atr14"] = tr.rolling(14).mean()
        df["vol20"] = df["volume"].rolling(20).mean().shift(1)
        dates = sorted(df["date"].unique())

        for di in range(1, len(dates)):
            d_str = dates[di]
            prev_df, cur_df = df[df["date"] == dates[di - 1]], df[df["date"] == d_str]
            if prev_df.empty or cur_df.empty:
                continue
            pdh, pdl = float(prev_df["high"].max()), float(prev_df["low"].min())
            s_chg = sec_avg.get((sec, d_str), 0.0)
            n_chg = nifty_ret.get(d_str, 0.0)

            def _sim(ent_t, side, ep, sl, tgt, time_stop=False):
                risk = abs(ep - sl)
                exit_p = ep
                bars_held = 0
                for _, b in cur_df[cur_df["time"] > ent_t].iterrows():
                    if str(b["time"]) > "15:00":
                        break
                    bars_held += 1
                    bh, bl, bc = float(b["high"]), float(b["low"]), float(b["close"])
                    if side == "SHORT":
                        if bh >= sl: exit_p = sl; break
                        if bl <= tgt: exit_p = tgt; break
                        if time_stop and bars_held >= 8 and (ep - bc) < 0.5 * risk: exit_p = bc; break
                    else:
                        if bl <= sl: exit_p = sl; break
                        if bh >= tgt: exit_p = tgt; break
                        if time_stop and bars_held >= 8 and (bc - ep) < 0.5 * risk: exit_p = bc; break
                    exit_p = bc
                nr = (((ep - exit_p) / ep) if side == "SHORT" else ((exit_p - ep) / ep)) - MIS_COST
                rm = (((ep - exit_p) / risk) if side == "SHORT" else ((exit_p - ep) / risk)) - (MIS_COST * ep / risk)
                return {"ret": nr, "pnl": nr * CAP, "r_mult": rm}

            taken_sweep = False
            taken_brk = False
            for _, row in cur_df[(cur_df["time"] >= "09:30") & (cur_df["time"] <= "11:30")].iterrows():
                o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                atr = float(row["atr14"]) if math.isfinite(float(row["atr14"])) else 0.0
                v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                rng = h - l
                if atr <= 0 or vr < 1.5 or rng <= 0 or (c * v) < 10_000_000:
                    continue
                hi_w, lo_w = (h - max(o, c)) / rng, (min(o, c) - l) / rng
                bd = ((c - l) - (h - c)) / rng * 100.0
                t_cur = str(row["time"])

                # Sweep Reversal (close back inside PDH/PDL)
                if not taken_sweep:
                    sh = h > pdh and c < pdh
                    lg = pdl > 0 and l < pdl and c > pdl
                    if sh or lg:
                        side = "SHORT" if sh else "LONG"
                        sl = (h + 0.5 * atr) if sh else (l - 0.5 * atr)
                        rp = abs(sl - c) / c
                        if 0.008 <= rp <= 0.015:
                            tgt = (c - 2.0 * abs(sl - c)) if sh else (c + 2.0 * abs(sl - c))
                            wick_ok = (hi_w >= 0.70 and bd <= -20.0) if sh else (lo_w >= 0.70 and bd >= 20.0)
                            sec_ok = (s_chg <= 0.25 and n_chg <= 0.25) if sh else (s_chg >= -0.25 and n_chg >= -0.25)
                            if wick_ok and sec_ok and t_cur <= "10:30":
                                buckets["REAL_SWEEP_REVERSAL"].append(_sim(t_cur, side, c, sl, tgt, time_stop=False))
                                taken_sweep = True
                            elif wick_ok and not sec_ok:
                                buckets["FAKE_SWEEP_COUNTER_SEC"].append(_sim(t_cur, side, c, sl, tgt, time_stop=False))
                                taken_sweep = True
                            elif not wick_ok and sec_ok:
                                buckets["FAKE_SWEEP_NO_ABSORPTION"].append(_sim(t_cur, side, c, sl, tgt, time_stop=False))
                                taken_sweep = True

                # Breakout Continuation (close holds OUTSIDE PDH/PDL)
                if not taken_brk and vr >= 2.0:
                    brk_lg = c > pdh and o <= pdh * 1.01
                    brk_sh = pdl > 0 and c < pdl and o >= pdl * 0.99
                    if brk_lg or brk_sh:
                        side = "LONG" if brk_lg else "SHORT"
                        sl = (l - 0.3 * atr) if brk_lg else (h + 0.3 * atr)
                        rp = abs(c - sl) / c
                        if 0.008 <= rp <= 0.018:
                            tgt = (c + 2.0 * abs(c - sl)) if brk_lg else (c - 2.0 * abs(c - sl))
                            clean_body = (hi_w < 0.30 and bd >= 35.0) if brk_lg else (lo_w < 0.30 and bd <= -35.0)
                            sec_ok = (s_chg >= 0.2 and n_chg >= 0.0) if brk_lg else (s_chg <= -0.2 and n_chg <= 0.0)
                            if clean_body and sec_ok:
                                buckets["REAL_BREAKOUT_CONTINUATION"].append(_sim(t_cur, side, c, sl, tgt, time_stop=False))
                                taken_brk = True
                            elif not clean_body or not sec_ok:
                                buckets["FAKE_BREAKOUT_CONTINUATION"].append(_sim(t_cur, side, c, sl, tgt, time_stop=False))
                                taken_brk = True

    out = {k: summarize(v) for k, v in buckets.items()}
    out_path = os.path.join(BASE_DIR, "data", "fake_vs_real_sweeps_60d.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved {out_path}")
    for k, st in out.items():
        print(f"  {k:30s} | n={st['n']:4d} | WR={st['wr']:5.1f}% | PF={st['pf']:5.2f} | E(R)={st['exp_r']:+6.3f} | PnL={st['pnl']:+10.2f}")


if __name__ == "__main__":
    main()
