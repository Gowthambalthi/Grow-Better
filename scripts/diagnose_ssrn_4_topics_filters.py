"""
Diagnoses winning vs losing conditions across 60 trading days (5m & 15m intraday)
for all 4 SSRN Scalping Topics to establish exact 'Take Trade' vs 'Do NOT Take Trade' rules.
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

    fno_path = os.path.join(BASE_DIR, "data", "fno_underlyings.json")
    fno_set = set(str(x).upper() for x in (json.load(open(fno_path, "r")).get("symbols") or [])) if os.path.exists(fno_path) else set()

    all_news_syms = set(news_catalyst_service.recent_filings_map.keys()) | set(news_catalyst_service.calendar_map.keys())
    material_news_syms = set()
    for sym, items in (news_catalyst_service.recent_filings_map or {}).items():
        if any(bool(it.get("takeTrade")) for it in items):
            material_news_syms.add(sym)

    tickers = [f"{s}.NS" for s in syms]
    print(f"Downloading 60d 15m + 60d 5m + 4mo 1d for {len(syms)} liquid NSE stocks...")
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

    t1, t2, t3, t4 = [], [], [], []

    for s in syms:
        tkr = f"{s}.NS"
        is_fno = s in fno_set
        sec = (sm.get(s) or {}).get("sector") or "NIFTY 500"

        # --- Topic 1: Hawkes Liquidity Sweep (15m) ---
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
                for _, row in cur_df[(cur_df["time"] >= "09:30") & (cur_df["time"] <= "12:00")].iterrows():
                    o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                    atr = float(row["atr14"]) if math.isfinite(float(row["atr14"])) else 0.0
                    v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                    vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                    rng = h - l
                    if atr <= 0 or vr < 1.5 or rng <= 0 or (c * v) < 10_000_000:
                        continue
                    hi_w, lo_w = (h - max(o, c)) / rng, (min(o, c) - l) / rng
                    bd = ((c - l) - (h - c)) / rng * 100.0
                    sh = h > pdh and c < pdh and hi_w >= 0.70 and bd <= -10.0
                    lg = pdl > 0 and l < pdl and c > pdl and lo_w >= 0.70 and bd >= 10.0
                    if not (sh or lg):
                        continue
                    side = "SHORT" if sh else "LONG"
                    sl = (h + 0.5 * atr) if side == "SHORT" else (l - 0.5 * atr)
                    rp = abs(sl - c) / c
                    if not (0.003 <= rp <= 0.015):
                        continue
                    risk = abs(sl - c)
                    td = max(2.0 * risk, c * 0.010)
                    tgt = (c - td) if side == "SHORT" else (c + td)
                    be_lvl = (c - risk) if side == "SHORT" else (c + risk)
                    walk_sl, be_on, exit_p = sl, False, c
                    ent_t = str(row["time"])
                    bars_held = 0
                    for _, b in cur_df[cur_df["time"] > ent_t].iterrows():
                        if str(b["time"]) > "15:00":
                            break
                        bars_held += 1
                        bh, bl, bc = float(b["high"]), float(b["low"]), float(b["close"])
                        if side == "SHORT":
                            if bh >= walk_sl: exit_p = walk_sl; break
                            if bl <= tgt: exit_p = tgt; break
                            if not be_on and bl <= be_lvl: walk_sl, be_on = c, True
                            if bars_held >= 8 and (c - bc) < 0.5 * risk: exit_p = bc; break
                        else:
                            if bl <= walk_sl: exit_p = walk_sl; break
                            if bh >= tgt: exit_p = tgt; break
                            if not be_on and bh >= be_lvl: walk_sl, be_on = c, True
                            if bars_held >= 8 and (bc - c) < 0.5 * risk: exit_p = bc; break
                        exit_p = bc
                    net_ret = (((c - exit_p) / c) if side == "SHORT" else ((exit_p - c) / c)) - MIS_COST
                    r_m = (((c - exit_p) / risk) if side == "SHORT" else ((exit_p - c) / risk)) - (MIS_COST * c / risk)
                    sec_aligned = (side == "LONG" and s_chg >= -0.35 and n_chg >= -0.30) or (side == "SHORT" and s_chg <= 0.35 and n_chg <= 0.30)
                    t1.append({
                        "ret": net_ret, "pnl": net_ret * CAP, "r_mult": r_m,
                        "is_fno": is_fno, "side": side, "time": ent_t, "vr": vr,
                        "rp": rp * 100.0, "sec_aligned": sec_aligned, "abs_bd": abs(bd),
                    })
                    break

        # --- Topics 2, 3, 4 on 5m ---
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
                net_ret = (((ep - exit_p) / ep) if side == "SHORT" else ((exit_p - ep) / ep)) - MIS_COST
                r_m = (((ep - exit_p) / risk) if side == "SHORT" else ((exit_p - ep) / risk)) - (MIS_COST * ep / risk)
                return net_ret, r_m

            # Topic 2: OFI Acceleration (F&O)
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
                    if vr >= 2.0 and all(math.isfinite(x) for x in bds) and vw > 0:
                        vwap_dist = abs(c - vw) / vw * 100.0
                        day_chg = abs(c - prev_c) / prev_c * 100.0
                        if all(x >= 40.0 for x in bds) and c > vw:
                            nr, rm = _walk5(idx_i, c, c * 0.995, c * 1.010, "LONG", max_bars=6)
                            nr_w, rm_w = _walk5(idx_i, c, c * 0.992, c * 1.016, "LONG", max_bars=12)
                            t2.append({
                                "ret": nr, "pnl": nr * CAP, "r_mult": rm,
                                "ret_w": nr_w, "pnl_w": nr_w * CAP, "r_mult_w": rm_w,
                                "time": t_cur, "vr": vr, "vwap_dist": vwap_dist, "day_chg": day_chg,
                                "sec_aligned": s_chg >= 0 and n_chg >= 0, "side": "LONG",
                            })
                            break
                        if all(x <= -40.0 for x in bds) and c < vw:
                            nr, rm = _walk5(idx_i, c, c * 1.005, c * 0.990, "SHORT", max_bars=6)
                            nr_w, rm_w = _walk5(idx_i, c, c * 1.008, c * 0.984, "SHORT", max_bars=12)
                            t2.append({
                                "ret": nr, "pnl": nr * CAP, "r_mult": rm,
                                "ret_w": nr_w, "pnl_w": nr_w * CAP, "r_mult_w": rm_w,
                                "time": t_cur, "vr": vr, "vwap_dist": vwap_dist, "day_chg": day_chg,
                                "sec_aligned": s_chg <= 0 and n_chg <= 0, "side": "SHORT",
                            })
                            break

            # Topic 3: First-30m Non-News Gap Exhaustion Fade (open up >= 1.5%)
            if gap_pct >= 1.5 and s not in material_news_syms:
                for idx_i in range(6, min(18, len(cur5) - 2)):
                    t_cur = str(cur5["time"].iloc[idx_i])
                    c = float(cur5["close"].iloc[idx_i])
                    vw = float(cur5["vwap"].iloc[idx_i])
                    bd = float(cur5["bdelta"].iloc[idx_i])
                    v = float(cur5["volume"].iloc[idx_i])
                    v20 = float(cur5["vol20"].iloc[idx_i]) if math.isfinite(float(cur5["vol20"].iloc[idx_i])) else 0.0
                    vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                    if c < vw and math.isfinite(bd) and bd <= -20.0:
                        nr, rm = _walk5(idx_i, c, c * 1.010, c * 0.980, "SHORT", max_bars=60)
                        t3.append({
                            "ret": nr, "pnl": nr * CAP, "r_mult": rm,
                            "gap_pct": gap_pct, "time": t_cur, "is_fno": is_fno,
                            "s_chg": s_chg, "n_chg": n_chg, "bd": bd, "vr": vr,
                        })
                        break

            # Topic 4: News Catalyst Opening Drive
            if s in all_news_syms and -1.0 <= gap_pct < 3.5:
                hi1 = float(cur5["high"].iloc[0])
                for idx_i in range(1, min(7, len(cur5) - 2)):
                    c = float(cur5["close"].iloc[idx_i])
                    vw = float(cur5["vwap"].iloc[idx_i])
                    v = float(cur5["volume"].iloc[idx_i])
                    v20 = float(cur5["vol20"].iloc[idx_i]) if math.isfinite(float(cur5["vol20"].iloc[idx_i])) else 0.0
                    vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                    bd = float(cur5["bdelta"].iloc[idx_i])
                    if c > hi1 and vr >= 1.5 and math.isfinite(bd) and bd >= 25.0:
                        nr, rm = _walk5(idx_i, c, c * 0.988, c * 1.025, "LONG", max_bars=60)
                        t4.append({
                            "ret": nr, "pnl": nr * CAP, "r_mult": rm,
                            "is_material": s in material_news_syms, "gap_pct": gap_pct,
                            "above_vwap": c > vw, "vr": vr, "s_chg": s_chg, "n_chg": n_chg,
                        })
                        break

    report = {
        "topic_1_hawkes_sweep": {
            "all": summarize(t1),
            "TAKE_aligned_fno_or_rvol2": summarize([x for x in t1 if x["sec_aligned"] and (x["is_fno"] or x["vr"] >= 2.0) and x["rp"] <= 1.2]),
            "AVOID_counter_sector": summarize([x for x in t1 if not x["sec_aligned"]]),
            "AVOID_wide_sl_gt12": summarize([x for x in t1 if x["rp"] > 1.2]),
            "time_0930_1030": summarize([x for x in t1 if x["sec_aligned"] and "09:30" <= x["time"] <= "10:30"]),
            "time_1030_1200": summarize([x for x in t1 if x["sec_aligned"] and x["time"] > "10:30"]),
        },
        "topic_2_ofi_accel": {
            "all_tight_05_10": summarize(t2),
            "all_wider_08_16": summarize([{"ret": x["ret_w"], "pnl": x["pnl_w"], "r_mult": x["r_mult_w"]} for x in t2]),
            "TAKE_early_aligned_fresh_rvol25_wider": summarize([
                {"ret": x["ret_w"], "pnl": x["pnl_w"], "r_mult": x["r_mult_w"]}
                for x in t2 if x["sec_aligned"] and x["vr"] >= 2.5 and x["vwap_dist"] <= 0.6 and x["day_chg"] <= 2.0 and x["time"] <= "11:30"
            ]),
            "AVOID_chasing_extended_vwap_gt08": summarize([x for x in t2 if x["vwap_dist"] > 0.8]),
            "AVOID_counter_sector_nifty": summarize([x for x in t2 if not x["sec_aligned"]]),
            "AVOID_afternoon_gt1130": summarize([x for x in t2 if x["time"] > "11:30"]),
        },
        "topic_3_gap_fade": {
            "all_gap15": summarize(t3),
            "TAKE_gap20_50_weak_sec": summarize([x for x in t3 if 2.0 <= x["gap_pct"] <= 5.0 and x["s_chg"] <= 0.2 and x["time"] <= "10:30"]),
            "TAKE_gap20_50_weak_nifty_sec": summarize([x for x in t3 if 2.0 <= x["gap_pct"] <= 5.0 and x["s_chg"] <= 0.2 and x["n_chg"] <= 0.2 and x["time"] <= "10:30"]),
            "AVOID_strong_sector_gt02": summarize([x for x in t3 if x["s_chg"] > 0.2]),
            "AVOID_small_gap_15_20": summarize([x for x in t3 if 1.5 <= x["gap_pct"] < 2.0]),
            "AVOID_huge_gap_gt50": summarize([x for x in t3 if x["gap_pct"] > 5.0]),
        },
        "topic_4_news_open_drive": {
            "all_news_syms": summarize(t4),
            "TAKE_material_fresh_gap_aligned": summarize([x for x in t4 if x["is_material"] and x["gap_pct"] < 1.5 and x["above_vwap"] and x["s_chg"] >= 0 and x["n_chg"] >= 0]),
            "AVOID_routine_or_calendar_only": summarize([x for x in t4 if not x["is_material"]]),
            "AVOID_already_gapped_ge15": summarize([x for x in t4 if x["gap_pct"] >= 1.5]),
            "AVOID_weak_sector_or_nifty": summarize([x for x in t4 if x["s_chg"] < 0 or x["n_chg"] < 0]),
        },
    }

    out_path = os.path.join(BASE_DIR, "data", "ssrn_4_topics_filter_diagnostics.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"\nSaved {out_path}")
    for topic, buckets in report.items():
        print(f"\n=== {topic} ===")
        for bname, st in buckets.items():
            print(f"  {bname:38s} | n={st['n']:4d} | WR={st['wr']:5.1f}% | PF={st['pf']:5.2f} | E(R)={st['exp_r']:+6.3f} | PnL={st['pnl']:+10.2f}")


if __name__ == "__main__":
    main()
