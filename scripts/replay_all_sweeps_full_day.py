"""
scripts/replay_all_sweeps_full_day.py
-------------------------------------
Replays ALL Liquidity Sweep engines across a complete 09:30 - 15:14 IST exact 1m session
(latest complete date in data/ohlcv_1m_recent: 2026-10-28, 454 stocks, zero Angel One 403)
so the user can inspect every call and spot any rule/direction/SL/target issues:
  - V1 (3D, 5D, 7D, 10D, 15D, 20D High) — Strict Morning 09:30-11:30
  - V2b (Prior-Day Red PDH) — Strict Morning 09:30-11:30
  - V3 (PDH All-Day, 3D/5D/20D Morning Delta-Flip)
  - V5 (Strict Morning 09:30-11:30, No Doji)
  - V6 (Strict Fresh All-Day 09:30-15:14, 1.5R)
  - V8 (Strict Confluence <= 0.8%, All-Day 09:45-15:14)
  - V9 (Strict 3D-High NF, All-Day 09:30-15:14)
All gated by _has_active_5m_tape (>= Rs 5L turnover, active 5m sub-bars).
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

from backend_py.engine.strategy_live_tracker import _has_active_5m_tape
from backtest_15m_sweep_orb_upgrade import simulate_15m_trade


def main():
    target_date = "2026-10-28"
    d1m = Path("data/ohlcv_1m_recent")
    fno_set = {
        str(s).upper()
        for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])
    }
    files = sorted(d1m.glob("*.json"))
    print(f"Replaying ALL Liquidity Sweeps (09:30-15:14) on {target_date} across {len(files)} exact 1m files...\n", flush=True)

    hits = []
    for p in files:
        sym = p.stem.upper()
        is_fno = sym in fno_set
        req_vr = 1.5 if is_fno else 2.0
        try:
            raw = json.loads(p.read_text(encoding="utf-8")).get("candles", [])
            if len(raw) < 500:
                continue
            df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
            df1["dt"] = pd.to_datetime(df1["ts"])
            df1 = df1.set_index("dt").sort_index()
        except Exception:
            continue

        daily = df1.resample("1D").agg({"open": "first", "high": "max", "close": "last"}).dropna()
        daily["pdh"] = daily["high"].shift(1)
        daily["pdo"] = daily["open"].shift(1)
        daily["pdc"] = daily["close"].shift(1)
        for lb in (3, 5, 7, 10, 15, 20):
            daily[f"h{lb}"] = daily["high"].rolling(lb).max().shift(1)

        if target_date not in daily.index.strftime("%Y-%m-%d").values:
            continue
        dr = daily[daily.index.strftime("%Y-%m-%d") == target_date].iloc[0]
        pdh = float(dr["pdh"]) if math.isfinite(dr["pdh"]) else 0.0
        prior_red = bool(math.isfinite(dr["pdo"]) and math.isfinite(dr["pdc"]) and dr["pdc"] < dr["pdo"])
        nd_lvls = {lb: (float(dr[f"h{lb}"]) if math.isfinite(dr[f"h{lb}"]) else 0.0) for lb in (3, 5, 7, 10, 15, 20)}
        if pdh <= 0:
            continue

        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        pc15 = df15["close"].shift(1)
        tr15 = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc15).abs(), (df15["low"] - pc15).abs()))
        df15["atr14"] = tr15.rolling(14).mean()
        df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
        rng15 = (df15["high"] - df15["low"]).replace(0, np.nan)
        df15["d15"] = (((2.0 * (df15["close"] - df15["low"]) / rng15) - 1.0).fillna(0.0) * 100.0)

        df5 = df1.resample("5min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last"
        }).dropna(subset=["open", "close"])
        rng5 = (df5["high"] - df5["low"]).replace(0, np.nan)
        df5["d5"] = (((2.0 * (df5["close"] - df5["low"]) / rng5) - 1.0).fillna(0.0) * 100.0)
        d5s = df5["d5"].copy()
        d5s.index = d5s.index - np.timedelta64(10, "m")
        df15["d5"] = d5s.reindex(df15.index).fillna(0.0)

        g = df15[df15.index.strftime("%Y-%m-%d") == target_date]
        if len(g) < 18:
            continue
        opens = g["open"].to_numpy(dtype=float)
        highs = g["high"].to_numpy(dtype=float)
        lows = g["low"].to_numpy(dtype=float)
        closes = g["close"].to_numpy(dtype=float)
        vols = g["volume"].to_numpy(dtype=float)
        vol20s = g["vol20"].to_numpy(dtype=float)
        atrs = g["atr14"].to_numpy(dtype=float)
        d15s_arr = g["d15"].to_numpy(dtype=float)
        d5s_arr = g["d5"].to_numpy(dtype=float)
        times = g.index.strftime("%H:%M").to_numpy()
        if times[0] != "09:15":
            continue
        orb_hi = highs[0]
        pdh_fresh = orb_hi < pdh
        taken = set()

        for i in range(1, len(g) - 1):
            t = times[i]
            if t < "09:30" or t > "15:00":
                continue
            atr = atrs[i]
            if not math.isfinite(atr) or atr <= 0:
                continue
            vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
            if vr < req_vr:
                continue
            o, h, l, c, v = opens[i], highs[i], lows[i], closes[i], vols[i]
            rng = h - l
            if rng <= 0:
                continue
            uw = (h - max(o, c)) / rng
            if uw < 0.70:
                continue
            d5 = d5s_arr[i]
            prev_d = d15s_arr[i - 1]
            b0 = int(t[:2]) * 60 + int(t[3:5])
            if not _has_active_5m_tape(df1, None, target_date, b0, 15, c, v):
                continue

            ep = opens[i + 1]
            sl = round(h + 0.5 * atr, 2)
            rp = (sl - ep) / ep if ep > 0 else 0.0
            if not (0.003 <= rp <= 0.030):
                continue
            is_morn = (t <= "11:15")

            def _emit(sid, lvl_n, lvl_v, r_mult):
                if sid in taken:
                    return
                tgt = round(ep - max(r_mult * (sl - ep), ep * (0.008 if r_mult == 1.5 else 0.010)), 2)
                ret, st = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                hits.append((t, sid, sym, lvl_n, lvl_v, uw * 100, vr, prev_d, d5, ep, sl, tgt, st, ret * 100))
                taken.add(sid)

            if d5 <= -10.0:
                if is_morn:
                    if h > pdh and c < pdh:
                        _emit("V5_Morn", "PDH", pdh, 2.0)
                    elif t >= "09:45" and h > orb_hi and c < orb_hi:
                        _emit("V5_Morn", "ORB", orb_hi, 2.0)
                    if pdh_fresh and prior_red and h > pdh and c < pdh:
                        _emit("V2b_PDH_Red", "PDH", pdh, 2.0)
                    for lb in (3, 5, 7, 10, 15, 20):
                        lv = nd_lvls[lb]
                        if lv > 0 and orb_hi < lv and h > lv and c < lv:
                            _emit(f"V1_{lb}D", f"{lb}D", lv, 2.0)

                if pdh_fresh and h > pdh and c < pdh:
                    _emit("V6_AllDay", "PDH", pdh, 1.5)
                elif t >= "09:45" and h > orb_hi and c < orb_hi:
                    _emit("V6_AllDay", "ORB", orb_hi, 1.5)

                if t >= "09:45" and abs(pdh - orb_hi) / pdh <= 0.008:
                    zl = min(pdh, orb_hi)
                    if h > zl and c < zl:
                        _emit("V8_Conf", "CONF", zl, 2.0)

                h3 = nd_lvls[3]
                if h3 > 0 and orb_hi < h3 and h > h3 and c < h3:
                    _emit("V9_3D_NF", "3D", h3, 2.0)

            if prev_d >= 20.0 and d5 <= -15.0:
                if pdh_fresh and h > pdh and c < pdh:
                    _emit("V3_PDH_Flip", "PDH", pdh, 2.0)
                if is_morn:
                    for lb in (3, 5, 20):
                        lv = nd_lvls[lb]
                        if lv > 0 and orb_hi < lv and h > lv and c < lv:
                            _emit(f"V3_{lb}D_Flip", f"{lb}D", lv, 2.0)

    hits.sort()
    print(f"=== ALL LIQUIDITY SWEEPS ({target_date}, 09:30-15:14) | TOTAL: {len(hits)} CALLS ===")
    print(f"{'Bar':<5} | {'Strategy':<12} | {'Symbol':<12} | {'Lvl':<4} | {'Wick':>4} | {'RVOL':>5} | {'p15D':>5} | {'5mD':>5} | {'Entry':>8} | {'SL':>8} | {'Tgt':>8} | {'Status':<6} | {'Ret%'}")
    print("-" * 128)
    for row in hits:
        t, sid, sym, ln, lv, wk, vr, pd_, d5, ep, sl, tgt, st, rp_ = row
        print(f"{t:<5} | {sid:<12} | {sym:<12} | {ln:<4} | {wk:3.0f}% | {vr:4.1f}x | {pd_:+4.0f}% | {d5:+4.0f}% | {ep:8.2f} | {sl:8.2f} | {tgt:8.2f} | {st:<6} | {rp_:+5.2f}%")

    # Group summary
    from collections import defaultdict
    by_s = defaultdict(list)
    for r in hits:
        by_s[r[1]].append(r[-1])
    print("\n=== SUMMARY BY STRATEGY ===")
    for s in sorted(by_s):
        rs = by_s[s]
        w = sum(1 for x in rs if x > 0)
        print(f"  {s:<14}: {len(rs):2d} calls | {w}W / {len(rs)-w}L | AvgRet={np.mean(rs):+.2f}%")


if __name__ == "__main__":
    main()
