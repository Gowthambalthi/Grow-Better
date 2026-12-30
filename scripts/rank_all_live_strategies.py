"""
scripts/rank_all_live_strategies.py
-----------------------------------
Full-universe (data/universe_filtered.json, ~1,000 NSE stocks, ~577 trading days)
apples-to-apples benchmark of ALL active live Liquidity Sweep & SSRN intraday strategies
with realistic NSE MIS_COST, strict Train (<2025-09-01) vs OOS (>=2025-09-01) separation,
95% Wilson CI on WR, and 95% CI on E(R).

Outputs: data/all_strategies_final_ranking.json
"""

import json
import math
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))

from backtest_scalping_5m_100stocks import MIS_COST, CAP_PER_TRADE, TRAIN_CUTOFF, calc_stats
from backtest_15m_sweep_orb_upgrade import simulate_15m_trade

V1_LBS = (3, 5, 7, 10, 14, 15, 20, 22, 30, 45, 60)
V3_LBS = (3, 5, 20)


def _best_eq_low(vals, tol=0.003):
    """Same helper as strategy_live_tracker._best_eq_low: two equal lows within tol -> lower one."""
    s = sorted([float(x) for x in vals if x > 0])
    for i in range(len(s) - 1):
        lo, hi = s[i], s[i + 1]
        if hi > 0 and (hi - lo) / hi <= tol:
            return lo
    return 0.0


def wilson_ci(wins, n, z=1.96):
    if n <= 0:
        return 0.0, 0.0
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return max(0.0, (center - half) * 100.0), min(100.0, (center + half) * 100.0)


def exp_r_ci(rs, z=1.96):
    n = len(rs)
    if n <= 1:
        m = rs[0] if n == 1 else 0.0
        return m, m, m
    arr = np.asarray(rs, dtype=float)
    m = float(np.mean(arr))
    se = float(np.std(arr, ddof=1) / math.sqrt(n))
    return m, m - z * se, m + z * se


def process_symbol(args):
    sym, is_fno, path_str = args
    req_vr = 1.5 if is_fno else 2.0
    res = defaultdict(list)
    dates = set()
    try:
        raw = json.loads(Path(path_str).read_text(encoding="utf-8")).get("candles", [])
        if len(raw) < 10000:
            return res, dates
        df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
        df1["dt"] = pd.to_datetime(df1["ts"])
        df1 = df1.set_index("dt").sort_index()
    except Exception:
        return res, dates

    daily = df1.resample("1D").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    daily["pdh"] = daily["high"].shift(1)
    daily["pdl"] = daily["low"].shift(1)
    daily["pdo"] = daily["open"].shift(1)
    daily["pdc"] = daily["close"].shift(1)
    daily["ma20"] = daily["close"].rolling(20).mean().shift(1)
    for lb in V1_LBS:
        daily[f"h{lb}"] = daily["high"].rolling(lb).max().shift(1)

    d_map = {}
    for pos, (idx, r) in enumerate(daily.iterrows()):
        pdh, pdo, pdc = float(r["pdh"]), float(r["pdo"]), float(r["pdc"])
        if not (math.isfinite(pdh) and pdh > 0 and math.isfinite(pdc) and pdc > 0):
            continue
        nd = {}
        for lb in V1_LBS:
            v = float(r[f"h{lb}"])
            if math.isfinite(v) and v > 0:
                nd[lb] = v
        hi_prev = daily["high"].iloc[max(0, pos - 60):pos].tolist()
        lo_prev = daily["low"].iloc[max(0, pos - 60):pos].tolist()
        eqh2 = 0.0
        if len(hi_prev) >= 2:
            h1, h2 = hi_prev[-1], hi_prev[-2]
            hm = max(h1, h2)
            if hm > 0 and abs(h1 - h2) / hm <= 0.003:
                eqh2 = hm
        eql30 = _best_eq_low(lo_prev[-30:], 0.003) if len(lo_prev) >= 30 else 0.0
        eql60 = _best_eq_low(lo_prev[-60:], 0.003) if len(lo_prev) >= 60 else 0.0
        pdl = float(r["pdl"]) if math.isfinite(r["pdl"]) else 0.0
        ma20 = float(r["ma20"]) if math.isfinite(r["ma20"]) else 0.0
        extra = {"eqh2": eqh2, "eql30": eql30, "eql60": eql60, "ma20": ma20, "pdl": pdl}
        d_map[idx.strftime("%Y-%m-%d")] = (pdh, pdo, pdc, math.isfinite(pdo) and pdc < pdo, nd, extra)

    df15 = df1.resample("15min", label="left", closed="left").agg({
        "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
    }).dropna(subset=["open", "close"])
    pc15 = df15["close"].shift(1)
    tr15 = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc15).abs(), (df15["low"] - pc15).abs()))
    df15["atr14"] = tr15.rolling(14).mean()
    df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
    df15["date"] = df15.index.strftime("%Y-%m-%d")
    df15["time"] = df15.index.strftime("%H:%M")
    rng15 = (df15["high"] - df15["low"]).replace(0, np.nan)
    df15["d15"] = (((2.0 * (df15["close"] - df15["low"]) / rng15) - 1.0).fillna(0.0) * 100.0)

    df5 = df1.resample("5min", label="left", closed="left").agg({
        "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
    }).dropna(subset=["open", "close"])
    pc5 = df5["close"].shift(1)
    tr5 = np.maximum(df5["high"] - df5["low"], np.maximum((df5["high"] - pc5).abs(), (df5["low"] - pc5).abs()))
    df5["atr14"] = tr5.rolling(14).mean()
    df5["vol20"] = df5["volume"].rolling(20).mean().shift(1)
    rng5 = (df5["high"] - df5["low"]).replace(0, np.nan)
    df5["d5"] = (((2.0 * (df5["close"] - df5["low"]) / rng5) - 1.0).fillna(0.0) * 100.0)
    df5["date"] = df5.index.strftime("%Y-%m-%d")
    df5["time"] = df5.index.strftime("%H:%M")
    tp5 = (df5["high"] + df5["low"] + df5["close"]) / 3.0
    pv5 = tp5 * df5["volume"]
    df5["vwap"] = pv5.groupby(df5["date"]).cumsum() / df5["volume"].groupby(df5["date"]).cumsum().replace(0, np.nan)

    d5s = df5["d5"].copy()
    d5s.index = d5s.index - np.timedelta64(10, "m")
    df15["d5"] = d5s.reindex(df15.index).fillna(0.0)

    # 15m sweep strategies
    for d_str, g in df15.groupby("date"):
        if d_str not in d_map or len(g) < 18:
            continue
        pdh, pdo, pdc, prior_red, nd, extra = d_map[d_str]
        dates.add(d_str)
        opens = g["open"].to_numpy(dtype=float)
        highs = g["high"].to_numpy(dtype=float)
        lows = g["low"].to_numpy(dtype=float)
        closes = g["close"].to_numpy(dtype=float)
        vols = g["volume"].to_numpy(dtype=float)
        vol20s = g["vol20"].to_numpy(dtype=float)
        atrs = g["atr14"].to_numpy(dtype=float)
        d15a = g["d15"].to_numpy(dtype=float)
        d5a = g["d5"].to_numpy(dtype=float)
        times = g["time"].to_numpy()
        if times[0] != "09:15":
            continue
        orb_hi = highs[0]
        pdh_fresh = orb_hi < pdh
        taken = set()

        for i in range(1, len(g) - 1):
            t = times[i]
            if t < "09:30" or t > "14:30":
                continue
            atr = atrs[i]
            if not math.isfinite(atr) or atr <= 0:
                continue
            vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
            if vr < req_vr:
                continue
            o, h, l, c, v = opens[i], highs[i], lows[i], closes[i], vols[i]
            if (c * v) < 500_000.0:
                continue
            rng = h - l
            if rng <= 0:
                continue
            uw = (h - max(o, c)) / rng
            lw = (min(o, c) - l) / rng
            d5 = d5a[i]
            prev_d = d15a[i - 1]
            ep = opens[i + 1]
            is_morn = (t <= "11:15")
            ret_cache = {}

            def _emit_trade(sid, side_v, sl_v, tgt_v, rp_v):
                if sid in taken or ep <= 0 or rp_v <= 0:
                    return
                ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, side_v, ep, sl_v, tgt_v, rp_v)
                res[sid].append({"date": d_str, "sym": sym, "fno": is_fno, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp_v})
                taken.add(sid)

            def _add(sid, r_mult, min_t=0.010):
                if sid in taken or ep <= 0:
                    return
                sl_v = h + 0.5 * atr
                rp_v = (sl_v - ep) / ep
                if not (0.003 <= rp_v <= 0.030):
                    return
                key_r = (r_mult, min_t)
                if key_r not in ret_cache:
                    tgt = ep - max(r_mult * (sl_v - ep), ep * min_t)
                    ret_cache[key_r], _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl_v, tgt, rp_v)
                ret = ret_cache[key_r]
                res[sid].append({"date": d_str, "sym": sym, "fno": is_fno, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp_v})
                taken.add(sid)

            # ---- EQH 2D (SHORT, 1.0 ATR SL) and EQL 30D/60D (LONG, 0.5 ATR SL): morning bar close
            # 09:30-11:30, RVOL gate, wick >= 70%, 5m delta aligned, level outside the 09:15 ORB,
            # target = max(2R, 1%), exit 15:15. Entry here = next 15m open (live uses 1m confirm).
            if "09:30" <= t <= "11:15" and ep > 0:
                orb_lo = lows[0]
                eqh2 = float(extra.get("eqh2") or 0.0)
                if eqh2 > 0 and orb_hi < eqh2 and h > eqh2 and c < eqh2 and uw >= 0.70 and d5 <= -10.0:
                    sl_v = h + 1.0 * atr
                    rp_v = (sl_v - ep) / ep
                    if 0.003 <= rp_v <= 0.035:
                        _emit_trade("intraday_eqh_2d_sweep", "SHORT", sl_v,
                                    ep - max(2.0 * (sl_v - ep), ep * 0.010), rp_v)
                if d5 >= 10.0:
                    for _eid, _ek in (("intraday_eql_30d_sweep", "eql30"), ("intraday_eql_60d_sweep", "eql60")):
                        lv = float(extra.get(_ek) or 0.0)
                        if lv > 0 and orb_lo > lv and l < lv and c > lv and lw >= 0.70:
                            sl_v = l - 0.5 * atr
                            rp_v = (ep - sl_v) / ep
                            if 0.003 <= rp_v <= 0.030:
                                _emit_trade(_eid, "LONG", sl_v,
                                            ep + max(2.0 * (ep - sl_v), ep * 0.010), rp_v)

            # ---- Old Breakout V2 (Fake Breakout): RVOL >= 2.5x, Rs 1 Cr+ turnover, 0.5 ATR SL, 2.0R ----
            if vr >= 2.5 and (c * v) >= 10_000_000.0 and ep > 0:
                pdl_e = float(extra.get("pdl") or 0.0)
                if h > pdh and c < pdh and uw >= 0.70:
                    sl_v = h + 0.5 * atr
                    rp_v = (sl_v - ep) / ep
                    if 0.003 <= rp_v <= 0.025:
                        _emit_trade("ssrn_fake_breakout_v2", "SHORT", sl_v,
                                    ep - max(2.0 * (sl_v - ep), ep * 0.010), rp_v)
                elif pdl_e > 0 and l < pdl_e and c > pdl_e and lw >= 0.70:
                    sl_v = l - 0.5 * atr
                    rp_v = (ep - sl_v) / ep
                    if 0.003 <= rp_v <= 0.025:
                        _emit_trade("ssrn_fake_breakout_v2", "LONG", sl_v,
                                    ep + max(2.0 * (ep - sl_v), ep * 0.010), rp_v)

            if uw < 0.65:
                continue

            # MTF 20D (W>=65%)
            h20 = nd.get(20, 0.0)
            if is_morn and d5 <= -10.0 and h20 > 0 and orb_hi < h20 and h > h20 and c < h20:
                _add("intraday_mtf_20d_sweep", 2.0, 0.008)

            if uw < 0.70:
                continue

            if d5 <= -10.0:
                if is_morn:
                    for lb in V1_LBS:
                        lv = nd.get(lb, 0.0)
                        if lv > 0 and orb_hi < lv and h > lv and c < lv:
                            _add(f"intraday_v1_{lb}d_sweep", 2.0, 0.010)
                    if pdh_fresh and prior_red and h > pdh and c < pdh:
                        _add("intraday_15m_pdh_red_sweep", 2.0, 0.010)
                    if (h > pdh and c < pdh) or (t >= "09:45" and h > orb_hi and c < orb_hi):
                        _add("intraday_15m_sweep_v5", 2.0, 0.010)

                if (pdh_fresh and h > pdh and c < pdh) or (t >= "09:45" and h > orb_hi and c < orb_hi):
                    _add("intraday_15m_sweep_v6", 1.5, 0.008)
                if t >= "09:45" and abs(pdh - orb_hi) / pdh <= 0.008:
                    zl = min(pdh, orb_hi)
                    if h > zl and c < zl:
                        _add("intraday_15m_sweep_v8", 2.0, 0.010)
                h3 = nd.get(3, 0.0)
                if h3 > 0 and h > h3 and c < h3:
                    _add("intraday_15m_sweep_v9", 2.0, 0.010)

            if prev_d >= 20.0 and d5 <= -15.0:
                if pdh_fresh and h > pdh and c < pdh:
                    _add("intraday_15m_ssrn_delta_flip_pdh", 2.0, 0.010)
                if is_morn:
                    for lb in V3_LBS:
                        lv = nd.get(lb, 0.0)
                        if lv > 0 and orb_hi < lv and h > lv and c < lv:
                            _add(f"intraday_v3_{lb}d_delta_flip", 2.0, 0.010)

    # 5m F&O strategies (Gap-Down Bounce & gappey)
    if is_fno:
        for d_str, g in df5.groupby("date"):
            if d_str not in d_map or len(g) < 30:
                continue
            _, _, pdc, _, _, _extra = d_map[d_str]
            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            vwaps = g["vwap"].to_numpy(dtype=float)
            d5a = g["d5"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            if times[0] != "09:15":
                continue
            gap_pct = (opens[0] - pdc) / pdc * 100.0

            # F&O Gap-Down Bounce (<= -3.0%, 09:20 -> 09:40, 2.5% SL)
            if gap_pct <= -3.0 and len(g) > 5:
                ep0 = opens[1]
                sl0 = ep0 * 0.975
                ex = closes[5]
                for j in range(1, 6):
                    if lows[j] <= sl0:
                        ex = sl0; break
                ret = (ex - ep0) / ep0 - MIS_COST
                res["intraday_fno_gapdn_bounce"].append({"date": d_str, "sym": sym, "fno": True, "net_pnl": ret * CAP_PER_TRADE, "r": ret / 0.025})

            # gappey (5m ORB, Gap +1.5..+4.0%, RVOL >= 3.0x, > VWAP, body>=50%, wick<=25%, D>=+10%, 1.2 ATR SL, 1.1R)
            if 1.5 <= gap_pct <= 4.0:
                orb5_hi = highs[0]
                for i in range(1, min(6, len(g) - 1)):
                    t = times[i]
                    if t < "09:20" or t > "09:35":
                        continue
                    atr = atrs[i]
                    vw = vwaps[i]
                    if not math.isfinite(atr) or atr <= 0 or not math.isfinite(vw) or vw <= 0:
                        continue
                    vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                    rng = highs[i] - lows[i]
                    if rng <= 0:
                        continue
                    body = abs(closes[i] - opens[i]) / rng
                    uw = (highs[i] - max(opens[i], closes[i])) / rng
                    if vr >= 3.0 and closes[i] > orb5_hi and closes[i - 1] <= orb5_hi and closes[i] > vw and body >= 0.50 and uw <= 0.25 and d5a[i] >= 10.0:
                        ep = opens[i + 1]
                        sl = ep - 1.2 * atr
                        rp = (ep - sl) / ep
                        if 0.002 <= rp <= 0.030:
                            tgt = ep + 1.1 * (ep - sl)
                            ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "LONG", ep, sl, tgt, rp)
                            res["intraday_gappey_5m_orb"].append({"date": d_str, "sym": sym, "fno": True, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                        break

    # Gap-Go Aligned (all cash + F&O): gap +1.5..+5.5% vs prev close and the side of daily MA20,
    # then a break of the 09:15-09:20 range during 09:20-09:45; stop = range extreme -/+ 0.3*ATR,
    # target 1.5R, exit 15:15. Entry here = first 5m close past the range (live uses quote LTP).
    for d_str, g in df5.groupby("date"):
        if d_str not in d_map or len(g) < 30:
            continue
        _, _, pdc, _, _, _extra = d_map[d_str]
        ma20 = float(_extra.get("ma20") or 0.0)
        times = g["time"].to_numpy()
        if ma20 <= 0 or times[0] != "09:15":
            continue
        opens = g["open"].to_numpy(dtype=float)
        highs = g["high"].to_numpy(dtype=float)
        lows = g["low"].to_numpy(dtype=float)
        closes = g["close"].to_numpy(dtype=float)
        o0, h0, l0 = opens[0], highs[0], lows[0]
        if h0 <= l0 or l0 <= 0 or o0 <= 0 or pdc <= 0:
            continue
        gap = (o0 - pdc) / pdc
        if not (0.015 <= abs(gap) <= 0.055):
            continue
        long_ok = gap >= 0.015 and pdc > ma20
        short_ok = gap <= -0.015 and pdc < ma20
        if not (long_ok or short_ok):
            continue
        for j in range(1, min(len(g), 14)):
            t5 = times[j]
            if t5 < "09:20":
                continue
            if t5 > "09:45":
                break
            px = closes[j]
            side = "LONG" if (long_ok and px > h0) else ("SHORT" if (short_ok and px < l0) else None)
            if side is None:
                continue
            atr15 = max((h0 - l0) * 1.2, px * 0.005)
            if side == "LONG":
                sl_v = min(l0, float(lows[1:j + 1].min())) - 0.3 * atr15
                rk = abs(px - sl_v)
                if rk <= 1e-6 or rk / px > 0.03 or sl_v >= px:
                    break
                tgt_v = px + 1.5 * rk
            else:
                sl_v = max(h0, float(highs[1:j + 1].max())) + 0.3 * atr15
                rk = abs(sl_v - px)
                if rk <= 1e-6 or rk / px > 0.03 or sl_v <= px:
                    break
                tgt_v = px - 1.5 * rk
            ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, j + 1, side, px, sl_v, tgt_v, rk / px)
            res["intraday_gap_go_aligned"].append({"date": d_str, "sym": sym, "fno": is_fno, "net_pnl": ret * CAP_PER_TRADE, "r": ret / (rk / px)})
            break

    return dict(res), dates


def main():
    t0 = time.time()
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    fno_set = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
    d1m = Path("data/ohlcv_1m_full")
    tasks = [(s, s.upper() in fno_set, str(d1m / f"{s}.json")) for s in universe if (d1m / f"{s}.json").exists()]
    print(f"Ranking ALL 28 live strategies across {len(tasks)} NSE stocks (parallel, 4 workers)...", flush=True)

    merged = defaultdict(list)
    all_dates = set()
    done = 0
    with ProcessPoolExecutor(max_workers=4) as ex:
        for res, dates in ex.map(process_symbol, tasks, chunksize=8):
            done += 1
            all_dates.update(dates)
            for k, v in res.items():
                merged[k].extend(v)
            if done % 200 == 0:
                print(f"  ...{done}/{len(tasks)} stocks ({time.time() - t0:.1f}s)", flush=True)

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))

    names = {
        "intraday_fno_gapdn_bounce": "F&O Gap-Down Bounce",
        "intraday_gappey_5m_orb": "gappey (5m ORB)",
        "intraday_mtf_20d_sweep": "MTF 20D High Sweep",
        "intraday_eqh_2d_sweep": "EQH 2D High Sweep (SHORT)",
        "intraday_eql_30d_sweep": "EQL 30D Low Sweep (LONG)",
        "intraday_eql_60d_sweep": "EQL 60D Low Sweep (LONG)",
        "intraday_gap_go_aligned": "Gap (Gap-Go Aligned)",
        "ssrn_fake_breakout_v2": "Old Breakout V2 (Fake Breakout)",
        "intraday_15m_pdh_red_sweep": "V2b (PDH Prior-Red)",
        "intraday_15m_ssrn_delta_flip_pdh": "V3 (PDH Delta-Flip)",
        "intraday_15m_sweep_v5": "Sweep V5 (Morn)",
        "intraday_15m_sweep_v6": "Sweep V6 (NF)",
        "intraday_15m_sweep_v8": "Sweep V8 (Conf)",
        "intraday_15m_sweep_v9": "Sweep V9 (3D)",
    }
    for lb in V1_LBS:
        names[f"intraday_v1_{lb}d_sweep"] = f"V1 ({lb}D High)"
    for lb in V3_LBS:
        names[f"intraday_v3_{lb}d_delta_flip"] = f"V3 ({lb}D Delta-Flip)"

    ranked = []
    for sid, name in names.items():
        trs = merged.get(sid, [])
        sa = calc_stats(trs, n_days, "ALL")
        st = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TR")
        so = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OO")
        wins = sum(1 for t in trs if t["net_pnl"] > 0)
        wl, wh = wilson_ci(wins, len(trs))
        er, el, eh = exp_r_ci([t["r"] for t in trs])
        # Composite rank score: prioritize PF & E(R) stability on real sample size
        pf_cap = min(sa["pf"], 5.0)
        score = (pf_cap * 100.0) + (sa["wr"] * 0.5) + (10.0 if (st["pf"] >= 1.0 and so["pf"] >= 1.0) else 0.0)
        ranked.append({
            "strategy_id": sid,
            "name": name,
            "trades": sa["trades"],
            "calls_per_day": sa["calls_per_day"],
            "wr": sa["wr"],
            "wr_ci": [round(wl, 1), round(wh, 1)],
            "pf": sa["pf"],
            "exp_r": round(er, 3),
            "exp_r_ci": [round(el, 3), round(eh, 3)],
            "train_pf": st["pf"],
            "oos_pf": so["pf"],
            "net_pnl": round(sa["total_pnl"], 0),
            "score": round(score, 2),
        })

    # Rank strictly by PF (descending), breaking ties by WR and net_pnl
    ranked.sort(key=lambda x: (x["pf"], x["wr"], x["net_pnl"]), reverse=True)
    for idx, row in enumerate(ranked, 1):
        row["rank"] = idx

    out = {"universe_size": len(tasks), "days": n_days, "train_days": n_train, "oos_days": n_oos, "ranking": ranked}
    Path("data/all_strategies_final_ranking.json").write_text(json.dumps(out, indent=2), encoding="utf-8")

    print(f"\n=== FINAL RANKING: ALL 28 STRATEGIES ({len(tasks)} NSE stocks | {n_days}d: Train {n_train}d | OOS {n_oos}d) ===")
    print(f"{'#':>2} | {'Strategy':<24} | {'n (/d)':>11} | {'WR [95% CI]':>19} | {'PF':>5} | {'E(R) [95% CI]':>21} | {'TrPF':>5} | {'OOSPF':>5} | {'Net PnL':>10}")
    print("-" * 126)
    for r in ranked:
        print(
            f"{r['rank']:2d} | {r['name']:<24} | {r['trades']:4d} ({r['calls_per_day']:4.2f}) | "
            f"{r['wr']:4.1f}% [{r['wr_ci'][0]:4.1f}..{r['wr_ci'][1]:4.1f}] | {r['pf']:5.2f} | "
            f"{r['exp_r']:+.3f} [{r['exp_r_ci'][0]:+.2f}..{r['exp_r_ci'][1]:+.2f}] | "
            f"{r['train_pf']:5.2f} | {r['oos_pf']:5.2f} | ₹{r['net_pnl']:+9,.0f}"
        )


if __name__ == "__main__":
    main()
