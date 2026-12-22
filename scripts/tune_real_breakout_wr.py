"""
Tunes REAL_BREAKOUT_CONTINUATION on 60d 15m data (top 250 liquid NSE stocks)
to achieve higher Win Rate (60%+) and strict 4-5 calls/week calibration.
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
    syms = [s for s, _ in ranked[:120]]

    fno_path = os.path.join(BASE_DIR, "data", "fno_underlyings.json")
    fno_set = set(str(x).upper() for x in (json.load(open(fno_path, "r")).get("symbols") or [])) if os.path.exists(fno_path) else set()

    tickers = [f"{s}.NS" for s in syms]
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

    variants: Dict[str, List[Dict[str, Any]]] = {
        "V1_Base_2R_all": [],
        "V2_1R_Target_all": [],
        "V3_1R_Target_RVOL3_Delta50": [],
        "V4_1R_Target_Morning_0930_1015": [],
        "V5_1R_Target_StrongSec05_RVOL3": [],
        "V6_12R_Target_FNO_RVOL3_Sec05": [],
    }

    for s in syms:
        tkr = f"{s}.NS"
        is_fno = s in fno_set
        sec = (sm.get(s) or {}).get("sector") or "NIFTY 500"
        df15 = raw_15m[tkr] if isinstance(raw_15m.columns, pd.MultiIndex) and tkr in raw_15m.columns.levels[0] else None
        if df15 is None or df15.empty or len(df15) < 30:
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

            def _sim(ent_t, side, ep, sl, rr):
                risk = abs(ep - sl)
                tgt = (ep + rr * risk) if side == "LONG" else (ep - rr * risk)
                exit_p = ep
                for _, b in cur_df[cur_df["time"] > ent_t].iterrows():
                    if str(b["time"]) > "15:00":
                        break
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

            for _, row in cur_df[(cur_df["time"] >= "09:30") & (cur_df["time"] <= "11:30")].iterrows():
                o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                atr = float(row["atr14"]) if math.isfinite(float(row["atr14"])) else 0.0
                v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                rng = h - l
                if atr <= 0 or vr < 2.0 or rng <= 0 or (c * v) < 10_000_000:
                    continue
                hi_w, lo_w = (h - max(o, c)) / rng, (min(o, c) - l) / rng
                bd = ((c - l) - (h - c)) / rng * 100.0
                t_cur = str(row["time"])
                brk_lg = c > pdh and o <= pdh * 1.01 and hi_w < 0.30 and bd >= 35.0 and s_chg >= 0.2 and n_chg >= 0.0
                brk_sh = pdl > 0 and c < pdl and o >= pdl * 0.99 and lo_w < 0.30 and bd <= -35.0 and s_chg <= -0.2 and n_chg <= 0.0
                if not (brk_lg or brk_sh):
                    continue
                side = "LONG" if brk_lg else "SHORT"
                sl = (l - 0.3 * atr) if brk_lg else (h + 0.3 * atr)
                rp = abs(c - sl) / c
                if not (0.008 <= rp <= 0.018):
                    continue

                variants["V1_Base_2R_all"].append(_sim(t_cur, side, c, sl, 2.0))
                variants["V2_1R_Target_all"].append(_sim(t_cur, side, c, sl, 1.0))
                if vr >= 3.0 and abs(bd) >= 50.0:
                    variants["V3_1R_Target_RVOL3_Delta50"].append(_sim(t_cur, side, c, sl, 1.0))
                if t_cur <= "10:15":
                    variants["V4_1R_Target_Morning_0930_1015"].append(_sim(t_cur, side, c, sl, 1.0))
                sec_strong = (brk_lg and s_chg >= 0.5) or (brk_sh and s_chg <= -0.5)
                if sec_strong and vr >= 3.0:
                    variants["V5_1R_Target_StrongSec05_RVOL3"].append(_sim(t_cur, side, c, sl, 1.0))
                if is_fno and sec_strong and vr >= 3.0:
                    variants["V6_12R_Target_FNO_RVOL3_Sec05"].append(_sim(t_cur, side, c, sl, 1.2))
                break

    for k, v in variants.items():
        st = summarize(v)
        print(f"{k:32s} | n={st['n']:4d} | WR={st['wr']:5.1f}% | PF={st['pf']:5.2f} | E(R)={st['exp_r']:+6.3f} | PnL={st['pnl']:+10.2f}")


if __name__ == "__main__":
    main()
