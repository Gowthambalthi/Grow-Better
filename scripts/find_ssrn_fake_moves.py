"""
Scans 60 trading days (and highlights Dec 7-11, 2026) across the top 250 liquid NSE stocks
to FIND actual FAKE moves using the 4 testable SSRN fake-move detectors:
  1. Fake Breakout / Stop-Hunt (PDH/PDL poke + >=70% wick + opposing delta + reversal)
  2. Fake Non-News Gap-Up (2%-5% gap, no material news, weak sector/Nifty, VWAP loss 09:45-10:30)
  3. Fake Volume / Churn Spike (RVOL >= 2.5x, wide range >= 1.5x ATR or >0.8% from VWAP, fails to hold)
  4. Fake / Priced-In News Drive (routine/weak-sector/already-gapped >=1.5% news drive that fails)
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

MIS_COST = 0.0010
CAP = 100000.0
WEEK_DATES = {"2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"}


def summarize(trades: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"n": 0, "wins": 0, "losses": 0, "wr": 0.0, "pf": 0.0, "exp_r": 0.0, "pnl": 0.0}
    wins = [t for t in trades if t["ret"] >= 0.0020]
    losses = [t for t in trades if t["ret"] <= -0.0020]
    gw = sum(t["pnl"] for t in trades if t["pnl"] > 0)
    gl = abs(sum(t["pnl"] for t in trades if t["pnl"] < 0))
    pf = round(gw / gl, 2) if gl > 0 else (99.0 if gw > 0 else 0.0)
    return {
        "n": n,
        "wins": len(wins),
        "losses": len(losses),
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

    all_news_syms = set(news_catalyst_service.recent_filings_map.keys()) | set(news_catalyst_service.calendar_map.keys())
    material_news_syms = {
        sym for sym, items in (news_catalyst_service.recent_filings_map or {}).items()
        if any(bool(it.get("takeTrade")) for it in items)
    }

    tickers = [f"{s}.NS" for s in syms]
    print(f"Scanning {len(syms)} liquid NSE stocks over 60 trading days (highlighting Dec 7-11, 2026)...")
    raw_15m = yf.download(tickers, period="60d", interval="15m", group_by="ticker", progress=False, threads=True)
    raw_5m = yf.download(tickers, period="60d", interval="5m", group_by="ticker", progress=False, threads=True)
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

    detectors: Dict[str, List[Dict[str, Any]]] = {
        "1_Fake_Breakout_StopHunt_15m": [],
        "2_Fake_GapUp_Fade_5m": [],
        "3_Fake_Volume_Churn_5m": [],
        "4_Fake_News_Trap_5m": [],
    }

    for s in syms:
        tkr = f"{s}.NS"
        sec = (sm.get(s) or {}).get("sector") or "NIFTY 500"

        # 1. Fake Breakout / Stop-Hunt (15m PDH/PDL sweep with >=70% wick, aligned sector/Nifty, natural 1.2%-1.5% SL)
        df15 = raw_15m[tkr] if isinstance(raw_15m.columns, pd.MultiIndex) and tkr in raw_15m.columns.levels[0] else None
        if df15 is not None and not df15.empty and len(df15) >= 30:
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
                for _, row in cur_df[(cur_df["time"] >= "09:30") & (cur_df["time"] <= "10:30")].iterrows():
                    o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                    atr = float(row["atr14"]) if math.isfinite(float(row["atr14"])) else 0.0
                    v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                    vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                    rng = h - l
                    if atr <= 0 or vr < 1.5 or rng <= 0 or (c * v) < 10_000_000:
                        continue
                    hi_w, lo_w = (h - max(o, c)) / rng, (min(o, c) - l) / rng
                    bd = ((c - l) - (h - c)) / rng * 100.0
                    sh = h > pdh and c < pdh and hi_w >= 0.70 and bd <= -10.0 and s_chg <= 0.35 and n_chg <= 0.30
                    lg = pdl > 0 and l < pdl and c > pdl and lo_w >= 0.70 and bd >= 10.0 and s_chg >= -0.35 and n_chg >= -0.30
                    if not (sh or lg):
                        continue
                    side = "SHORT" if sh else "LONG"
                    sl = (h + 0.5 * atr) if side == "SHORT" else (l - 0.5 * atr)
                    rp = abs(sl - c) / c
                    if not (0.008 <= rp <= 0.015):
                        continue
                    risk = abs(sl - c)
                    tgt = (c - 2.0 * risk) if side == "SHORT" else (c + 2.0 * risk)
                    exit_p = c
                    for _, b in cur_df[cur_df["time"] > str(row["time"])].iterrows():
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
                    net_ret = (((c - exit_p) / c) if side == "SHORT" else ((exit_p - c) / c)) - MIS_COST
                    r_m = (((c - exit_p) / risk) if side == "SHORT" else ((exit_p - c) / risk)) - (MIS_COST * c / risk)
                    detectors["1_Fake_Breakout_StopHunt_15m"].append({
                        "symbol": s, "date": d_str, "time": str(row["time"]), "fade_side": side,
                        "fake_type": "PDH_BULL_TRAP" if sh else "PDL_BEAR_TRAP",
                        "entry": round(c, 2), "exit": round(exit_p, 2),
                        "ret": round(net_ret, 5), "pnl": round(net_ret * CAP, 2), "r_mult": round(r_m, 3),
                    })
                    break

        # 2, 3, 4 on 5m
        df5 = raw_5m[tkr] if isinstance(raw_5m.columns, pd.MultiIndex) and tkr in raw_5m.columns.levels[0] else None
        if df5 is None or df5.empty or len(df5) < 60:
            continue
        d5 = df5.dropna().copy()
        d5.columns = [str(c).lower() for c in d5.columns]
        if d5.index.tz is not None:
            d5.index = d5.index.tz_convert("Asia/Kolkata").tz_localize(None)
        d5["date"] = d5.index.strftime("%Y-%m-%d")
        d5["time"] = d5.index.strftime("%H:%M")
        pc5 = d5["close"].shift(1)
        tr5 = np.maximum(d5["high"] - d5["low"], np.maximum((d5["high"] - pc5).abs(), (d5["low"] - pc5).abs()))
        d5["atr14"] = tr5.rolling(14).mean()
        d5["vol20"] = d5["volume"].rolling(20).mean().shift(1)
        rng5 = (d5["high"] - d5["low"]).replace(0, np.nan)
        d5["bdelta"] = ((d5["close"] - d5["low"]) - (d5["high"] - d5["close"])) / rng5 * 100.0
        dates5 = sorted(d5["date"].unique())

        for di in range(1, len(dates5)):
            d_str = dates5[di]
            prev5, cur5 = d5[d5["date"] == dates5[di - 1]], d5[d5["date"] == d_str].copy()
            if prev5.empty or len(cur5) < 10:
                continue
            prev_c = float(prev5["close"].iloc[-1])
            tp5 = (cur5["high"] + cur5["low"] + cur5["close"]) / 3.0
            cur5["vwap"] = (tp5 * cur5["volume"]).cumsum() / cur5["volume"].replace(0, np.nan).cumsum()
            s_chg = sec_avg.get((sec, d_str), 0.0)
            n_chg = nifty_ret.get(d_str, 0.0)
            open_p = float(cur5["open"].iloc[0])
            gap_pct = (open_p - prev_c) / prev_c * 100.0 if prev_c > 0 else 0.0

            def _walk5(start_idx, ep, sl, tgt, side, max_bars=60):
                risk = abs(ep - sl)
                exit_p = ep
                for k, (_, b) in enumerate(cur5.iloc[start_idx + 1:].iterrows(), 1):
                    if str(b["time"]) > "15:00" or k > max_bars:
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
                return exit_p, nr, rm

            # 2. Fake Non-News Gap-Up (2%-5% gap, weak sector & Nifty, VWAP loss <= 10:30)
            if 2.0 <= gap_pct <= 5.0 and s not in material_news_syms and s_chg <= 0.2 and n_chg <= 0.2:
                for idx_i in range(6, min(16, len(cur5) - 2)):
                    c = float(cur5["close"].iloc[idx_i])
                    vw = float(cur5["vwap"].iloc[idx_i])
                    bd = float(cur5["bdelta"].iloc[idx_i])
                    if c < vw and math.isfinite(bd) and bd <= -20.0:
                        ep, nr, rm = _walk5(idx_i, c, c * 1.010, c * 0.980, "SHORT", max_bars=60)
                        detectors["2_Fake_GapUp_Fade_5m"].append({
                            "symbol": s, "date": d_str, "time": str(cur5["time"].iloc[idx_i]), "fade_side": "SHORT",
                            "fake_type": f"NON_NEWS_GAP_{gap_pct:.1f}%",
                            "entry": round(c, 2), "exit": round(ep, 2),
                            "ret": round(nr, 5), "pnl": round(nr * CAP, 2), "r_mult": round(rm, 3),
                        })
                        break

            # 3. Fake Volume / Churn Spike (RVOL >= 3.0x, wide range >= 1.5x ATR, >0.8% extended from VWAP, closes weak -> fade)
            for idx_i in range(3, min(30, len(cur5) - 6)):
                t_cur = str(cur5["time"].iloc[idx_i])
                if not ("09:30" <= t_cur <= "11:30"):
                    continue
                o = float(cur5["open"].iloc[idx_i])
                h = float(cur5["high"].iloc[idx_i])
                l = float(cur5["low"].iloc[idx_i])
                c = float(cur5["close"].iloc[idx_i])
                vw = float(cur5["vwap"].iloc[idx_i])
                atr = float(cur5["atr14"].iloc[idx_i]) if math.isfinite(float(cur5["atr14"].iloc[idx_i])) else 0.0
                v = float(cur5["volume"].iloc[idx_i])
                v20 = float(cur5["vol20"].iloc[idx_i]) if math.isfinite(float(cur5["vol20"].iloc[idx_i])) else 0.0
                vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                rng = h - l
                if atr <= 0 or rng <= 0 or vw <= 0 or vr < 3.0 or (c * v) < 10_000_000:
                    continue
                hi_w = (h - max(o, c)) / rng
                if rng >= 1.5 * atr and (c - vw) / vw * 100.0 > 0.8 and hi_w >= 0.50 and s_chg <= 0.2:
                    ep, nr, rm = _walk5(idx_i, c, h + 0.2 * atr, c * 0.985, "SHORT", max_bars=12)
                    detectors["3_Fake_Volume_Churn_5m"].append({
                        "symbol": s, "date": d_str, "time": t_cur, "fade_side": "SHORT",
                        "fake_type": f"CHURN_SPIKE_RVOL_{vr:.1f}x",
                        "entry": round(c, 2), "exit": round(ep, 2),
                        "ret": round(nr, 5), "pnl": round(nr * CAP, 2), "r_mult": round(rm, 3),
                    })
                    break

            # 4. Fake News Trap (stock with news that gaps >=1.5% or has weak sector/Nifty and fails below VWAP)
            if s in all_news_syms and (gap_pct >= 1.5 or s_chg < 0 or n_chg < 0):
                hi1 = float(cur5["high"].iloc[0])
                for idx_i in range(2, min(12, len(cur5) - 2)):
                    c = float(cur5["close"].iloc[idx_i])
                    vw = float(cur5["vwap"].iloc[idx_i])
                    bd = float(cur5["bdelta"].iloc[idx_i])
                    if float(cur5["high"].iloc[:idx_i].max()) >= hi1 and c < vw and math.isfinite(bd) and bd <= -20.0:
                        ep, nr, rm = _walk5(idx_i, c, c * 1.010, c * 0.980, "SHORT", max_bars=60)
                        detectors["4_Fake_News_Trap_5m"].append({
                            "symbol": s, "date": d_str, "time": str(cur5["time"].iloc[idx_i]), "fade_side": "SHORT",
                            "fake_type": "PRICED_IN_OR_WEAK_MKT_NEWS",
                            "entry": round(c, 2), "exit": round(ep, 2),
                            "ret": round(nr, 5), "pnl": round(nr * CAP, 2), "r_mult": round(rm, 3),
                        })
                        break

    out = {
        "summary_60d": {k: summarize(v) for k, v in detectors.items()},
        "dec_7_to_11_detected_fakes": {
            k: [x for x in v if x["date"] in WEEK_DATES] for k, v in detectors.items()
        },
    }
    out_path = os.path.join(BASE_DIR, "data", "ssrn_detected_fake_moves.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved {out_path}")
    print("\n=== 60-Day Fading Detected FAKE Moves ===")
    for k, st in out["summary_60d"].items():
        print(f"  {k:32s} | n={st['n']:4d} | WR={st['wr']:5.1f}% | PF={st['pf']:5.2f} | E(R)={st['exp_r']:+6.3f} | PnL={st['pnl']:+10.2f}")
    print("\n=== Dec 7-11, 2026 Detected FAKE Moves (Sample) ===")
    for k, items in out["dec_7_to_11_detected_fakes"].items():
        print(f"  {k}: {len(items)} fake moves detected")
        for it in items[:8]:
            print(f"    {it['date']} {it['time']} {it['symbol']:12s} | {it['fake_type']:26s} | {it['fade_side']} {it['entry']}->{it['exit']} | PnL={it['pnl']:+8.2f}")


if __name__ == "__main__":
    main()
