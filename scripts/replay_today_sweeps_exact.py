"""
scripts/replay_today_sweeps_exact.py
------------------------------------
Replays today's (2026-12-24) real Angel One 1m OHLCV candles through the updated
strict Liquidity Sweep rules (V5, V6, V8, V9, V1 3D-10D, V3 PDH/3D/5D) with:
  - exact Angel One 1m candles only (no quote-bar fallback)
  - active 5m tape guard (>= Rs 5L turnover, active sub-bars)
  - strict pierce & close back inside (no loose Doji fallback on V5/V1/V3)

Step 1: Instant batch quote screen on F&O stocks whose Day High > PDH (or Day High > 3D-High).
Step 2: Fetch exact Angel One 1m candles (respecting rate limit) & replay 09:30..14:00.
"""

import json
import math
import sys
import time
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent.parent))

from backend_py.engine.angel_engine import angel_engine
from backend_py.engine.strategy_live_tracker import _has_active_5m_tape


def main():
    today_str = "2026-12-24"
    fno_syms = sorted({
        str(s).upper()
        for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])
    })
    hl = json.loads(Path("data/angel_day_hl.json").read_text(encoding="utf-8"))
    days = hl.get("days") or {}
    # Filter out weekend dates
    prev_days = sorted([
        d for d in days
        if d < today_str and pd.Timestamp(d).weekday() < 5
    ])
    prev1 = prev_days[-1]
    prev3 = prev_days[-3:]
    prev5 = prev_days[-5:]
    prev10 = prev_days[-10:]
    print(f"Replay date: {today_str} | PDH={prev1} | Prior trading days available: {len(prev_days)}", flush=True)

    # Screen using angel_day_hl.json["days"]["2026-12-24"] (avoids duplicate batch quote limit)
    today_hl = days.get(today_str) or {}
    quotes = angel_engine.get_quotes(fno_syms, max_age_seconds=10.0) or {}
    candidates = []
    for sym in fno_syms:
        p1 = (days.get(prev1) or {}).get(sym)
        if not (isinstance(p1, list) and len(p1) >= 2 and float(p1[0]) > 0):
            continue
        pdh = float(p1[0])
        q = quotes.get(sym) or {}
        qh = float(q.get("high") or 0)
        ltp = float(q.get("ltp") or 0)
        if qh <= 0:
            th = today_hl.get(sym)
            if isinstance(th, list) and len(th) >= 2:
                qh = float(th[0])
                ltp = float(th[1])  # use day low as conservative proxy for sorting if ltp unavailable
        if qh > pdh:
            candidates.append((sym, pdh, qh, ltp))

    print(f"F&O stocks with live DayHigh > PDH today: {len(candidates)} / {len(fno_syms)}", flush=True)
    # Check top 15 rejection candidates with polite spacing & retry on 403
    candidates.sort(key=lambda x: (x[2] - x[3]) / x[2], reverse=True)
    check_list = candidates[:15]
    print(f"Checking top {len(check_list)} rejection candidates via exact Angel One 1m candles (polite retry)...\n", flush=True)

    hits = []
    for idx, (sym, pdh, qh, ltp) in enumerate(check_list, 1):
        bars = None
        for attempt in range(3):
            try:
                bars = angel_engine.get_historical_candles(
                    sym, interval="ONE_MINUTE",
                    from_date=f"{prev1} 09:15", to_date=f"{today_str} 14:45"
                )
            except Exception as exc:
                print(f"  [{idx}/{len(check_list)}] {sym}: fetch error {exc}", flush=True)
            if bars:
                break
            if attempt < 2:
                time.sleep(8.0)
        time.sleep(3.8)
        if not bars:
            print(f"  [{idx:2d}/{len(check_list)}] {sym:<12} SKIPPED (rate-limited/empty)", flush=True)
            continue
        df = pd.DataFrame(bars)
        df.columns = [str(c).lower() for c in df.columns]
        ts_col = "timestamp" if "timestamp" in df.columns else ("time" if "time" in df.columns else df.columns[0])
        df["dt"] = pd.to_datetime(df[ts_col])
        if df["dt"].dt.tz is not None:
            df["dt"] = df["dt"].dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
        df = df.set_index("dt").sort_index()
        for col in ("open", "high", "low", "close", "volume"):
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

        df15 = df.resample("15min", origin="start_day", offset="15min").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        pc15 = df15["close"].shift(1)
        tr15 = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc15).abs(), (df15["low"] - pc15).abs()))
        df15["atr14"] = tr15.rolling(14).mean()
        df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
        rng15 = (df15["high"] - df15["low"]).replace(0, np.nan)
        df15["d15"] = (((2.0 * (df15["close"] - df15["low"]) / rng15) - 1.0).fillna(0.0) * 100.0)

        df5 = df.resample("5min", origin="start_day", offset="15min").agg({
            "open": "first", "high": "max", "low": "min", "close": "last"
        }).dropna(subset=["open", "close"])
        rng5 = (df5["high"] - df5["low"]).replace(0, np.nan)
        df5["d5"] = (((2.0 * (df5["close"] - df5["low"]) / rng5) - 1.0).fillna(0.0) * 100.0)
        d5s = df5["d5"].copy()
        d5s.index = d5s.index - np.timedelta64(10, "m")
        df15["d5"] = d5s.reindex(df15.index).fillna(0.0)

        tdf = df15[df15.index.strftime("%Y-%m-%d") == today_str]
        if tdf.empty or len(tdf) < 2:
            continue
        orb_hi = float(tdf["high"].iloc[0])

        # Compute prior multi-day highs
        def _ndh(dlist):
            vs = [float((days.get(d) or {}).get(sym, [0])[0]) for d in dlist if isinstance((days.get(d) or {}).get(sym), list)]
            vs = [v for v in vs if v > 0]
            return max(vs) if len(vs) >= len(dlist) else 0.0

        h3 = _ndh(prev3)
        h5 = _ndh(prev5)
        h10 = _ndh(prev10)

        # Replay each closed 15m bar today
        for i in range(1, len(tdf)):
            ts = tdf.index[i]
            t = ts.strftime("%H:%M")
            if t < "09:30" or t > "14:00":
                continue
            r = tdf.iloc[i]
            o, h, l, c, v = float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]), float(r["volume"])
            atr = float(r["atr14"]) if math.isfinite(r["atr14"]) else 0.0
            vol20 = float(r["vol20"]) if math.isfinite(r["vol20"]) else 0.0
            vr = v / max(vol20, 1.0) if vol20 > 0 else 0.0
            rng = h - l
            if rng <= 0 or atr <= 0:
                continue
            hi_w = (h - max(o, c)) / rng
            d5 = float(r["d5"])
            prev_d = float(tdf["d15"].iloc[i - 1])
            b0 = ts.hour * 60 + ts.minute
            if not _has_active_5m_tape(df, None, today_str, b0, 15, c, v):
                continue

            is_morn = (t <= "11:15")
            ep = c
            sl = round(h + 0.5 * atr, 2)
            rp = (sl - ep) / ep if ep > 0 else 0.0
            if not (0.003 <= rp <= 0.030):
                continue

            def _log(sid, lvl_name, lvl_val, r_mult):
                tgt = round(ep - max(r_mult * (sl - ep), ep * (0.008 if r_mult == 1.5 else 0.010)), 2)
                chg = (ep - ltp) / ep * 100.0
                hits.append((t, sid, sym, lvl_name, lvl_val, hi_w * 100, vr, d5, ep, sl, tgt, ltp, chg))

            if vr >= 1.5 and hi_w >= 0.70 and d5 <= -10.0:
                # V5 (Strict Morning 09:30-11:30)
                if is_morn:
                    if h > pdh and c < pdh:
                        _log("V5_STRICT_Morn", "PDH", pdh, 2.0)
                    elif t >= "09:45" and h > orb_hi and c < orb_hi:
                        _log("V5_STRICT_Morn", "ORB", orb_hi, 2.0)
                    if h3 > 0 and orb_hi < h3 and h > h3 and c < h3:
                        _log("V1_3D", "3D-High", h3, 2.0)
                    if h5 > 0 and orb_hi < h5 and h > h5 and c < h5:
                        _log("V1_5D", "5D-High", h5, 2.0)
                    if h10 > 0 and orb_hi < h10 and h > h10 and c < h10:
                        _log("V1_10D", "10D-High", h10, 2.0)
                # V6 (Strict Fresh AllDay)
                if orb_hi < pdh and h > pdh and c < pdh:
                    _log("V6_STRICT", "PDH", pdh, 1.5)
                elif t >= "09:45" and h > orb_hi and c < orb_hi:
                    _log("V6_STRICT", "ORB", orb_hi, 1.5)
                # V8 (Confluence <= 0.8%)
                if t >= "09:45" and abs(pdh - orb_hi) / pdh <= 0.008:
                    z_lo = min(pdh, orb_hi)
                    if h > z_lo and c < z_lo:
                        _log("V8_STRICT", "CONF", z_lo, 2.0)
                # V3 PDH Delta-Flip
                if orb_hi < pdh and h > pdh and c < pdh and prev_d >= 20.0 and d5 <= -15.0:
                    _log("V3_PDH_Flip", "PDH", pdh, 2.0)

        print(f"  [{idx:2d}/{len(check_list)}] {sym:<12} OK (bars={len(tdf)}, ORB={orb_hi:.1f}, PDH={pdh:.1f})", flush=True)

    print(f"\n=== EXACT REPLAY RESULTS FOR {today_str} ({len(hits)} REAL SWEEP CALLS) ===")
    if not hits:
        print("ZERO genuine strict sweeps occurred among the top 30 F&O PDH-pierce candidates today.")
    else:
        print(f"{'Bar':<5} | {'Strategy':<15} | {'Symbol':<12} | {'Level':<8} | {'Wick':>5} | {'RVOL':>5} | {'5mD':>5} | {'Entry':>8} | {'SL':>8} | {'Tgt':>8} | {'LTP':>8} | {'Chg%':>6}")
        print("-" * 125)
        for row in hits:
            t, sid, sym, ln, lv, wk, vr, d5, ep, sl, tgt, ltp, chg = row
            print(f"{t:<5} | {sid:<15} | {sym:<12} | {ln:<8} | {wk:4.0f}% | {vr:4.1f}x | {d5:+4.0f}% | {ep:8.2f} | {sl:8.2f} | {tgt:8.2f} | {ltp:8.2f} | {chg:+5.2f}%")


if __name__ == "__main__":
    main()
