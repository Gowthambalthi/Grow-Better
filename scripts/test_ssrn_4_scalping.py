"""
Backtests all 4 SSRN Scalping Blueprints on Dec 7-11, 2026 NSE 5m & 15m data
with realistic 0.10% MIS friction+slippage and honest WIN / SCRATCH / LOSS classification.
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
WEEK_DATES = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11"]


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n == 0:
        return [0.0, 0.0]
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = (z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)) / denom
    return [round(max(0.0, center - half) * 100.0, 1), round(min(1.0, center + half) * 100.0, 1)]


def summarize(name: str, trades: List[Dict[str, Any]]):
    n = len(trades)
    if n == 0:
        return {"name": name, "trades": 0, "wins": 0, "scratches": 0, "losses": 0, "wr_all": 0.0, "wr_excl_scratch": 0.0, "ci": [0.0, 0.0], "pf": 0.0, "exp_r": 0.0, "pnl": 0.0}
    wins = [t for t in trades if t["ret"] >= 0.0020]
    losses = [t for t in trades if t["ret"] <= -0.0020]
    scratches = [t for t in trades if -0.0020 < t["ret"] < 0.0020]
    gw = sum(t["pnl"] for t in trades if t["pnl"] > 0)
    gl = abs(sum(t["pnl"] for t in trades if t["pnl"] < 0))
    pf = round(gw / gl, 2) if gl > 0 else (99.0 if gw > 0 else 0.0)
    wl_n = len(wins) + len(losses)
    return {
        "name": name,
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


def main():
    me = MarketEngine.get_instance()
    sm = me.stock_metrics or {}
    ranked = sorted([(s, float(m.get("turnoverCr") or 0)) for s, m in sm.items()], key=lambda x: x[1], reverse=True)
    syms = [s for s, _ in ranked[:250]]
    fno_path = os.path.join(BASE_DIR, "data", "fno_underlyings.json")
    fno_set = set(str(x).upper() for x in (json.load(open(fno_path, "r")).get("symbols") or [])) if os.path.exists(fno_path) else set()
    news_syms = set(news_catalyst_service.recent_filings_map.keys()) | set(news_catalyst_service.calendar_map.keys())

    tickers = [f"{s}.NS" for s in syms]
    print(f"Downloading 7d 15m + 7d 5m + 1mo 1d for {len(syms)} liquid NSE stocks...")
    raw_15m = yf.download(tickers, period="7d", interval="15m", group_by="ticker", progress=False, threads=True)
    raw_5m = yf.download(tickers, period="7d", interval="5m", group_by="ticker", progress=False, threads=True)
    raw_1d = yf.download(tickers, period="1mo", interval="1d", group_by="ticker", progress=False, threads=True)
    nifty_1d = yf.download("^NSEI", period="1mo", interval="1d", progress=False)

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
            if str(r["date"]) in WEEK_DATES and math.isfinite(float(r["ret"] or 0)):
                sec_day_ret.setdefault((sec, str(r["date"])), []).append(float(r["ret"]))
    sec_avg = {k: sum(v) / len(v) for k, v in sec_day_ret.items() if v}

    res = {
        "1_V1_Plus_TimeStop": [],
        "2_OFI_Accel_5m": [],
        "3_NonNews_Gap_Fade": [],
        "4_News_Open_Drive": [],
    }

    for s in syms:
        tkr = f"{s}.NS"
        is_fno = s in fno_set
        sec = (sm.get(s) or {}).get("sector") or "NIFTY 500"

        # --- Blueprint 1: Hawkes V1+ (SL<=1.2%, +1.0R BE trail, 120m time stop) ---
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
                if d_str not in WEEK_DATES:
                    continue
                prev_df, cur_df = df[df["date"] == dates[di - 1]], df[df["date"] == d_str]
                if prev_df.empty or cur_df.empty:
                    continue
                pdh, pdl = float(prev_df["high"].max()), float(prev_df["low"].min())
                s_chg, n_chg = sec_avg.get((sec, d_str)), nifty_ret.get(d_str)
                for _, row in cur_df[(cur_df["time"] >= "09:30") & (cur_df["time"] <= "11:30")].iterrows():
                    o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                    atr = float(row["atr14"]) if math.isfinite(float(row["atr14"])) else 0.0
                    v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                    vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                    rng = h - l
                    if atr <= 0 or vr < (1.5 if is_fno else 2.0) or rng <= 0 or (c * v) < 10_000_000:
                        continue
                    hi_w, lo_w = (h - max(o, c)) / rng, (min(o, c) - l) / rng
                    bd = ((c - l) - (h - c)) / rng * 100.0
                    sh = h > pdh and c < pdh and hi_w >= 0.70 and bd <= -10.0
                    lg = pdl > 0 and l < pdl and c > pdl and lo_w >= 0.70 and bd >= 10.0
                    if not (sh or lg):
                        continue
                    side = "SHORT" if sh else "LONG"
                    if side == "LONG" and ((s_chg is not None and s_chg < -0.35) or (n_chg is not None and n_chg < -0.30)):
                        continue
                    if side == "SHORT" and ((s_chg is not None and s_chg > 0.35) or (n_chg is not None and n_chg > 0.30)):
                        continue
                    sl = (h + 0.5 * atr) if side == "SHORT" else (l - 0.5 * atr)
                    rp = abs(sl - c) / c
                    if not (0.003 <= rp <= 0.012):  # Capped SL <= 1.2%
                        continue
                    risk = abs(sl - c)
                    td = max(2.0 * risk, c * 0.010)
                    tgt = (c - td) if side == "SHORT" else (c + td)
                    be_lvl = (c - risk) if side == "SHORT" else (c + risk)
                    walk_sl, be_on, exit_p = sl, False, c
                    ent_t = str(row["time"])
                    bars_held = 0
                    for _, b in cur_df[cur_df["time"] > ent_t].iterrows():
                        bt = str(b["time"])
                        if bt > "15:00":
                            break
                        bars_held += 1
                        bh, bl, bc = float(b["high"]), float(b["low"]), float(b["close"])
                        if side == "SHORT":
                            if bh >= walk_sl: exit_p = walk_sl; break
                            if bl <= tgt: exit_p = tgt; break
                            if not be_on and bl <= be_lvl: walk_sl, be_on = c, True
                            if bars_held >= 8 and (c - bc) < 0.5 * risk: exit_p = bc; break  # 120m time stop
                        else:
                            if bl <= walk_sl: exit_p = walk_sl; break
                            if bh >= tgt: exit_p = tgt; break
                            if not be_on and bh >= be_lvl: walk_sl, be_on = c, True
                            if bars_held >= 8 and (bc - c) < 0.5 * risk: exit_p = bc; break
                        exit_p = bc
                    net_ret = (((c - exit_p) / c) if side == "SHORT" else ((exit_p - c) / c)) - MIS_COST
                    r_m = (((c - exit_p) / risk) if side == "SHORT" else ((exit_p - c) / risk)) - (MIS_COST * c / risk)
                    res["1_V1_Plus_TimeStop"].append({"symbol": s, "date": d_str, "ret": net_ret, "pnl": net_ret * CAP, "r_mult": r_m})
                    break

        # --- Blueprints 2, 3, 4 on 5m bars ---
        df5 = raw_5m[tkr] if isinstance(raw_5m.columns, pd.MultiIndex) and tkr in raw_5m.columns.levels[0] else None
        if df5 is None or df5.empty or len(df5) < 60:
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
        dates5 = sorted(d5["date"].unique())

        for di in range(1, len(dates5)):
            d_str = dates5[di]
            if d_str not in WEEK_DATES:
                continue
            prev5, cur5 = d5[d5["date"] == dates5[di - 1]], d5[d5["date"] == d_str].copy()
            if prev5.empty or len(cur5) < 10:
                continue
            prev_c = float(prev5["close"].iloc[-1])
            tp5 = (cur5["high"] + cur5["low"] + cur5["close"]) / 3.0
            cur5["vwap"] = (tp5 * cur5["volume"]).cumsum() / cur5["volume"].replace(0, np.nan).cumsum()
            s_chg = sec_avg.get((sec, d_str), 0.0)

            def _walk5(start_idx, ep, sl, tgt, side, max_bars=60, eod_t="15:00"):
                risk = abs(ep - sl)
                exit_p = ep
                for k, (_, b) in enumerate(cur5.iloc[start_idx + 1 :].iterrows(), 1):
                    if str(b["time"]) > eod_t or k > max_bars:
                        break
                    bh, bl, bc = float(b["high"]), float(b["low"]), float(b["close"])
                    if side == "SHORT":
                        if bh >= sl: exit_p = sl; break
                        if bl <= tgt: exit_p = tgt; break
                    else:
                        if bl <= sl: exit_p = sl; break
                        if bh >= tgt: exit_p = tgt; break
                    exit_p = bc
                net_ret = (((ep - exit_p) / ep) if side == "SHORT" else ((exit_p - ep) / ep)) - MIS_COST
                r_m = (((ep - exit_p) / risk) if side == "SHORT" else ((exit_p - ep) / risk)) - (MIS_COST * ep / risk)
                return {"symbol": s, "date": d_str, "ret": net_ret, "pnl": net_ret * CAP, "r_mult": r_m}

            # Blueprint 2: 3-bar OFI Acceleration (5m proxy for 10s LOB imbalance)
            if is_fno:
                for idx_i in range(3, len(cur5) - 6):
                    t_cur = str(cur5["time"].iloc[idx_i])
                    if not ("09:30" <= t_cur <= "14:30"):
                        continue
                    bds = cur5["bdelta"].iloc[idx_i - 2 : idx_i + 1].tolist()
                    c = float(cur5["close"].iloc[idx_i])
                    vw = float(cur5["vwap"].iloc[idx_i])
                    v = float(cur5["volume"].iloc[idx_i])
                    v20 = float(cur5["vol20"].iloc[idx_i]) if math.isfinite(float(cur5["vol20"].iloc[idx_i])) else 0.0
                    vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                    if vr >= 2.0 and all(math.isfinite(x) for x in bds):
                        if all(x >= 40.0 for x in bds) and c > vw and s_chg >= 0:
                            res["2_OFI_Accel_5m"].append(_walk5(idx_i, c, c * 0.995, c * 1.010, "LONG", max_bars=6))
                            break
                        if all(x <= -40.0 for x in bds) and c < vw and s_chg <= 0:
                            res["2_OFI_Accel_5m"].append(_walk5(idx_i, c, c * 1.005, c * 0.990, "SHORT", max_bars=6))
                            break

            # Blueprint 3: First-30m Non-News Gap Exhaustion Fade
            open_p = float(cur5["open"].iloc[0])
            gap_pct = (open_p - prev_c) / prev_c * 100.0 if prev_c > 0 else 0.0
            if gap_pct >= 2.0 and s not in news_syms and s_chg <= 0.2:
                for idx_i in range(6, min(16, len(cur5) - 2)):
                    c = float(cur5["close"].iloc[idx_i])
                    vw = float(cur5["vwap"].iloc[idx_i])
                    bd = float(cur5["bdelta"].iloc[idx_i])
                    if c < vw and math.isfinite(bd) and bd <= -20.0:
                        res["3_NonNews_Gap_Fade"].append(_walk5(idx_i, c, c * 1.010, c * 0.980, "SHORT", max_bars=60))
                        break

            # Blueprint 4: News Catalyst Opening Drive (PEAD-Scalp)
            if s in news_syms and -1.0 <= gap_pct < 3.0:
                hi1 = float(cur5["high"].iloc[0])
                for idx_i in range(1, min(7, len(cur5) - 2)):
                    c = float(cur5["close"].iloc[idx_i])
                    v = float(cur5["volume"].iloc[idx_i])
                    v20 = float(cur5["vol20"].iloc[idx_i]) if math.isfinite(float(cur5["vol20"].iloc[idx_i])) else 0.0
                    vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                    bd = float(cur5["bdelta"].iloc[idx_i])
                    if c > hi1 and vr >= 1.5 and math.isfinite(bd) and bd >= 25.0:
                        res["4_News_Open_Drive"].append(_walk5(idx_i, c, c * 0.988, c * 1.025, "LONG", max_bars=60))
                        break

    rows = [summarize(k, v) for k, v in res.items()]
    out_path = os.path.join(BASE_DIR, "data", "ssrn_4_scalping_test_2026_12_11.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2)
    print(f"\nSaved {out_path}")
    for r in rows:
        print(f"{r['name']:22s} | T={r['trades']:3d} | W={r['wins']:2d} Scr={r['scratches']:2d} L={r['losses']:2d} | WR(all)={r['wr_all']:5.1f}% WR(exclScr)={r['wr_excl_scratch']:5.1f}% CI{r['ci']} | PF={r['pf']:5.2f} | E(R)={r['exp_r']:+6.3f} | PnL={r['pnl']:+9.2f}")


if __name__ == "__main__":
    main()
