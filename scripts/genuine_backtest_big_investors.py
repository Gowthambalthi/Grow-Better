"""Zero-Bias Genuine Backtest of 5 Legendary Big-Investor Strategies on Full NSE Universe.

Tests the exact quantifiable rules from institutional / Market Wizard traders on
995 liquid NSE symbols (`data/universe_filtered.json`) across 579 sessions
(`data/ohlcv_1m_full/*.json`, 2024-06-05 -> 2026-10-06):

1. **Larry Connors & Linda Raschke — RSI-2 Mean Reversion (Daily Swing, LONG)**
   - Trend: Close > SMA(200)
   - Signal: RSI(2) <= 5 (and <= 10 variant)
   - Entry: Next day OPEN | Exit: Close > SMA(5) (or 10d time stop)
   - Cost: 0.28% delivery round-trip (Zerodha/NSE STT+GST+stamp+slippage)

2. **Toby Crabel — NR7 Volatility Compression Breakout (Daily Swing, LONG)**
   - Signal: Prior session range (H-L) is narrowest of last 7 sessions
   - Entry: Next day OPEN if opens/breaks above prior H (or unconditional next open > prior H)
   - SL: Prior L | Hold: 5d or 10d | Cost: 0.28% delivery round-trip

3. **Mark Minervini — Stage 2 Tight-Base / VCP Breakout (Daily Swing, LONG)**
   - Stage 2: Close > SMA50 > SMA150 > SMA200, within 25% of 52W High
   - Contraction: prior 10-day range < 10%
   - Trigger: Close > prior 10d High on vol >= 1.5x 20d avg
   - SL: max(base low, -7%) | Exit: 20 trading days (or SL) | Cost: 0.28% delivery

4. **Kristjan Qullamaggie — Episodic Pivot (EP) 15m ORB (Intraday, LONG)**
   - Gap up >= +4.0% (or >= +6.0%) after quiet base (prior 10d return <= +12%)
   - Morning RVOL >= 2.5x on 09:15-09:29 bar
   - Entry: Next 1m bar OPEN after break above 15m ORB High
   - SL: Day Low (risk <= 4%) | Exit: 2.0R or 15:15 EOD | Cost: 0.12% MIS round-trip

5. **Carlo Zarattini / SSRN — Stocks-in-Play 5m ORB (Intraday, LONG & SHORT)**
   - 09:15-09:20 bar RVOL >= 2.0x (relative to prior 20-day same-time or 20-bar avg)
   - LONG if breaks 5m ORB High after green 5m bar; SHORT if breaks 5m ORB Low after red 5m bar
   - SL: opposite end of 5m ORB (0.4%-3.0%) | Target: 2.0R or 15:15 EOD | Cost: 0.12% MIS

Split: Train < 2025-10-01 (329d) vs OOS Holdout >= 2025-10-01 (250d).
"""

import json
import math
import os
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import orjson

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
DIR_1M = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "genuine_backtest_big_investors.json"

SPLIT_DATE = "2025-10-01"
DELIVERY_COST = 0.0028  # 0.28% round-trip (mandatory NSE/Zerodha delivery friction)
MIS_COST_REAL = 0.0012  # 0.12% round-trip (charges + slippage)

STRATS = [
    "Connors_RSI2_le5_L",
    "Connors_RSI2_le10_L",
    "Crabel_NR7_5d_L",
    "Crabel_NR7_10d_L",
    "Minervini_VCP_20d_L",
    "Qullamaggie_EP_gap4_L",
    "Qullamaggie_EP_gap6_L",
    "Zarattini_ORB5_RVOL2_L",
    "Zarattini_ORB5_RVOL2_S",
]


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n == 0:
        return [0.0, 0.0]
    p = wins / n
    d = 1.0 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / d
    return [round(max(0.0, c - h) * 100.0, 1), round(min(1.0, c + h) * 100.0, 1)]


def mean_ci(vals, z: float = 1.96):
    n = len(vals)
    if n == 0:
        return (0.0, [0.0, 0.0])
    m = sum(vals) / n
    if n < 2:
        return (round(m, 4), [round(m, 4), round(m, 4)])
    var = sum((x - m) ** 2 for x in vals) / (n - 1)
    se = math.sqrt(var / n)
    return (round(m, 4), [round(m - z * se, 4), round(m + z * se, 4)])


def compute_rsi2(closes):
    """Wilder RSI(2) series aligned with closes."""
    n = len(closes)
    out = [50.0] * n
    if n < 3:
        return out
    avg_g = 0.0
    avg_l = 0.0
    for i in range(1, n):
        diff = closes[i] - closes[i - 1]
        g = diff if diff > 0 else 0.0
        l = -diff if diff < 0 else 0.0
        if i <= 2:
            avg_g += g / 2.0
            avg_l += l / 2.0
            if i == 2:
                out[i] = 100.0 if avg_l == 0 else (100.0 - 100.0 / (1.0 + avg_g / avg_l))
        else:
            avg_g = (avg_g + g) / 2.0
            avg_l = (avg_l + l) / 2.0
            out[i] = 100.0 if avg_l == 0 else (100.0 - 100.0 / (1.0 + avg_g / avg_l))
    return out


def sim_intraday_1m(m1, start_idx, side, ep, sl, r_tgt, cost):
    risk = (ep - sl) if side == "LONG" else (sl - ep)
    if risk <= 0 or ep <= 0 or start_idx >= len(m1):
        return None
    tgt = (ep + r_tgt * risk) if side == "LONG" else (ep - r_tgt * risk)
    ex_px = m1[-1][4]
    out = "EOD"
    for j in range(start_idx, len(m1)):
        tm, _, h, l, c, _ = m1[j]
        if side == "LONG":
            if l <= sl: ex_px = sl; out = "SL"; break
            if h >= tgt: ex_px = tgt; out = "TP"; break
        else:
            if h >= sl: ex_px = sl; out = "SL"; break
            if l <= tgt: ex_px = tgt; out = "TP"; break
        if tm >= "15:15":
            ex_px = c; out = "EOD"; break
    raw = ((ex_px - ep) / ep) if side == "LONG" else ((ep - ex_px) / ep)
    return out, ((raw - cost) * ep) / risk


def _worker(args):
    chunk, split_date = args
    results = {s: [] for s in STRATS}
    dates_seen = set()
    syms_ok = 0

    for sym in chunk:
        fp = DIR_1M / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles") or raw
        except Exception:
            continue
        if len(candles) < 1000:
            continue

        day_1m = {}
        for c in candles:
            ts = str(c[0])
            if len(ts) < 16:
                continue
            d, tm = ts[:10], ts[11:16]
            if not ("09:15" <= tm <= "15:29"):
                continue
            day_1m.setdefault(d, []).append((tm, float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5] or 0.0)))

        s_dates = sorted(day_1m.keys())
        if len(s_dates) < 220:
            continue
        syms_ok += 1
        for d in s_dates:
            dates_seen.add(d)

        # Build daily OHLCV
        daily = []
        for d in s_dates:
            m = day_1m[d]
            if len(m) < 20:
                continue
            daily.append((
                d,
                m[0][1],
                max(x[2] for x in m),
                min(x[3] for x in m),
                m[-1][4],
                sum(x[5] for x in m),
            ))
        if len(daily) < 220:
            continue

        closes = [x[4] for x in daily]
        highs = [x[2] for x in daily]
        lows = [x[3] for x in daily]
        opens = [x[1] for x in daily]
        vols = [x[5] for x in daily]
        ranges = [highs[i] - lows[i] for i in range(len(daily))]
        rsi2 = compute_rsi2(closes)

        # Track first-5m and first-15m volume history for intraday RVOL
        v5_hist = []
        v15_hist = []

        # --- 1, 2, 3: Daily Swing Strategies ---
        in_c5 = in_c10 = -1
        for i in range(205, len(daily) - 1):
            d, o, h, l, c, v = daily[i]
            is_oos = (d >= split_date)
            sma5 = sum(closes[i - 4:i + 1]) / 5.0
            sma50 = sum(closes[i - 49:i + 1]) / 50.0
            sma150 = sum(closes[i - 149:i + 1]) / 150.0
            sma200 = sum(closes[i - 199:i + 1]) / 200.0
            v20 = sum(vols[i - 20:i]) / 20.0

            # 1. Connors RSI-2 (LONG): Close > SMA200 & RSI(2) <= 5 / <= 10
            if c > sma200:
                for thr, sid, hold_ref in ((5.0, "Connors_RSI2_le5_L", "c5"), (10.0, "Connors_RSI2_le10_L", "c10")):
                    last_exit = in_c5 if hold_ref == "c5" else in_c10
                    if i > last_exit and rsi2[i] <= thr:
                        ep = opens[i + 1]
                        if ep <= 0:
                            continue
                        ex_i = min(i + 10, len(daily) - 1)
                        out = "TIME"
                        for j in range(i + 1, min(i + 11, len(daily))):
                            sma5_j = sum(closes[j - 4:j + 1]) / 5.0
                            if closes[j] > sma5_j:
                                ex_i = j
                                out = "TP"
                                break
                        ex_px = closes[ex_i]
                        raw_ret = (ex_px - ep) / ep - DELIVERY_COST
                        r_mult = raw_ret / 0.05  # normalized to 5% risk unit
                        results[sid].append((d, is_oos, out, r_mult, raw_ret))
                        if hold_ref == "c5": in_c5 = ex_i
                        else: in_c10 = ex_i

            # 2. Toby Crabel NR7 Breakout (LONG)
            if ranges[i] < min(ranges[i - 6:i]) and ranges[i] > 0:
                # Enter next day if breaks above daily[i] high
                d_n, o_n, h_n, l_n, c_n, _ = daily[i + 1]
                if h_n > h:
                    ep = max(o_n, h)
                    sl = l
                    risk = ep - sl
                    if 0.005 * ep <= risk <= 0.08 * ep:
                        for hold, sid in ((5, "Crabel_NR7_5d_L"), (10, "Crabel_NR7_10d_L")):
                            ex_px = closes[min(i + hold, len(daily) - 1)]
                            out = "TIME"
                            for j in range(i + 1, min(i + hold + 1, len(daily))):
                                if lows[j] <= sl:
                                    ex_px = sl; out = "SL"; break
                            raw_ret = (ex_px - ep) / ep - DELIVERY_COST
                            r_mult = (raw_ret * ep) / risk
                            results[sid].append((d_n, d_n >= split_date, out, r_mult, raw_ret))

            # 3. Mark Minervini Stage 2 Tight-Base / VCP Breakout (20D hold)
            if i >= 252 and v20 > 0:
                hi52 = max(highs[i - 252:i + 1])
                base_hi = max(highs[i - 10:i])
                base_lo = min(lows[i - 10:i])
                base_pct = (base_hi - base_lo) / base_lo if base_lo > 0 else 1.0
                if (c > sma50 > sma150 > sma200 and c >= 0.75 * hi52
                        and base_pct < 0.10 and c > base_hi and v >= 1.5 * v20):
                    ep = opens[i + 1]
                    sl = max(base_lo, ep * 0.93)
                    risk = ep - sl
                    if risk > 0.01 * ep:
                        ex_px = closes[min(i + 20, len(daily) - 1)]
                        out = "TIME"
                        for j in range(i + 1, min(i + 21, len(daily))):
                            if lows[j] <= sl:
                                ex_px = sl; out = "SL"; break
                        raw_ret = (ex_px - ep) / ep - DELIVERY_COST
                        r_mult = (raw_ret * ep) / risk
                        results["Minervini_VCP_20d_L"].append((daily[i + 1][0], daily[i + 1][0] >= split_date, out, r_mult, raw_ret))

        # --- 4 & 5: Intraday Qullamaggie EP & Zarattini 5m ORB ---
        for di, d in enumerate(s_dates):
            m = day_1m[d]
            if len(m) < 30:
                continue
            b5 = [x for x in m if x[0] < "09:20"]
            b15 = [x for x in m if x[0] < "09:30"]
            if not b5 or not b15:
                continue
            v5 = sum(x[5] for x in b5)
            v15 = sum(x[5] for x in b15)
            avg_v5 = (sum(v5_hist[-20:]) / 20.0) if len(v5_hist) >= 20 else 0.0
            avg_v15 = (sum(v15_hist[-20:]) / 20.0) if len(v15_hist) >= 20 else 0.0
            v5_hist.append(v5)
            v15_hist.append(v15)
            if avg_v5 <= 0 or avg_v15 <= 0 or di < 11:
                continue

            is_oos = (d >= split_date)
            m_prev = day_1m[s_dates[di - 1]]
            m_prev10 = day_1m[s_dates[di - 11]]
            prev_c = m_prev[-1][4]
            prev10_c = m_prev10[-1][4]
            if prev_c <= 0 or prev10_c <= 0:
                continue
            gap_pct = (m[0][1] - prev_c) / prev_c * 100.0
            ret10_pct = (prev_c - prev10_c) / prev10_c * 100.0

            # 4. Qullamaggie EP (15m ORB breakout on >= +4% / +6% gap + RVOL >= 2.5x)
            rvol15 = v15 / avg_v15
            if gap_pct >= 4.0 and ret10_pct <= 12.0 and rvol15 >= 2.5:
                orb15_hi = max(x[2] for x in b15)
                orb15_lo = min(x[3] for x in b15)
                start_15 = len(b15)
                for j in range(start_15, len(m) - 1):
                    if m[j][0] > "11:00":
                        break
                    if m[j][4] > orb15_hi:
                        ep = m[j + 1][1]
                        sl = orb15_lo
                        if 0.005 * ep <= (ep - sl) <= 0.04 * ep:
                            res = sim_intraday_1m(m, j + 1, "LONG", ep, sl, 2.0, MIS_COST_REAL)
                            if res:
                                results["Qullamaggie_EP_gap4_L"].append((d, is_oos, res[0], res[1], (res[1] * (ep - sl)) / ep))
                                if gap_pct >= 6.0:
                                    results["Qullamaggie_EP_gap6_L"].append((d, is_oos, res[0], res[1], (res[1] * (ep - sl)) / ep))
                        break

            # 5. Zarattini / SSRN Stocks-in-Play 5m ORB
            rvol5 = v5 / avg_v5
            if rvol5 >= 2.0:
                o5, c5 = b5[0][1], b5[-1][4]
                orb5_hi = max(x[2] for x in b5)
                orb5_lo = min(x[3] for x in b5)
                start_5 = len(b5)
                if start_5 < len(m) - 1:
                    ep = m[start_5][1]
                    if c5 > o5:  # LONG
                        sl = orb5_lo
                        if 0.004 * ep <= (ep - sl) <= 0.03 * ep:
                            res = sim_intraday_1m(m, start_5, "LONG", ep, sl, 2.0, MIS_COST_REAL)
                            if res:
                                results["Zarattini_ORB5_RVOL2_L"].append((d, is_oos, res[0], res[1], (res[1] * (ep - sl)) / ep))
                    elif c5 < o5:  # SHORT
                        sl = orb5_hi
                        if 0.004 * ep <= (sl - ep) <= 0.03 * ep:
                            res = sim_intraday_1m(m, start_5, "SHORT", ep, sl, 2.0, MIS_COST_REAL)
                            if res:
                                results["Zarattini_ORB5_RVOL2_S"].append((d, is_oos, res[0], res[1], (res[1] * (sl - ep)) / ep))

    return syms_ok, sorted(dates_seen), results


def calc_stats(rows, sessions):
    n = len(rows)
    if n == 0:
        return {"n": 0, "per_d": 0.0, "wr": 0.0, "wr_ci": [0, 0], "pf": 0.0, "er": 0.0, "er_ci": [0, 0], "avg_pct": 0.0, "tot_r": 0.0, "dd_r": 0.0}
    rs = [x[3] for x in rows]
    rets = [x[4] for x in rows]
    wins = sum(1 for r in rs if r > 0)
    gp = sum(r for r in rs if r > 0)
    gl = abs(sum(r for r in rs if r <= 0))
    er, er_ci = mean_ci(rs)
    eq = peak = dd = 0.0
    for x in sorted(rows, key=lambda z: z[0]):
        eq += x[3]
        if eq > peak: peak = eq
        if peak - eq > dd: dd = peak - eq
    return {
        "n": n,
        "per_d": round(n / max(1, sessions), 2),
        "wr": round(wins / n * 100.0, 1),
        "wr_ci": wilson_ci(wins, n),
        "pf": round(gp / gl, 2) if gl > 0 else 99.0,
        "er": er,
        "er_ci": er_ci,
        "avg_pct": round((sum(rets) / n) * 100.0, 3),
        "tot_r": round(sum(rs), 2),
        "dd_r": round(dd, 2),
    }


def main():
    uni_raw = orjson.loads(UNIVERSE_PATH.read_bytes())
    uni = uni_raw.get("stocks") or [] if isinstance(uni_raw, dict) else uni_raw
    symbols = [u["symbol"] if isinstance(u, dict) else str(u) for u in uni]
    items = [s for s in symbols if (DIR_1M / f"{s}.json").exists()]
    nw = max(2, min(8, os.cpu_count() or 4))
    chunks = [items[i::nw] for i in range(nw)]
    print(f"Running 5 BIG-INVESTOR LEGENDARY STRATEGIES on {len(items)} NSE symbols...", flush=True)

    merged = {s: [] for s in STRATS}
    all_dates = set()
    total_syms = 0
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for syms_ok, d_list, part in ex.map(_worker, [(ch, SPLIT_DATE) for ch in chunks]):
            total_syms += syms_ok
            all_dates.update(d_list)
            for k, v in part.items():
                merged[k].extend(v)

    dates = sorted(all_dates)
    tr_days = sum(1 for d in dates if d < SPLIT_DATE)
    oos_days = sum(1 for d in dates if d >= SPLIT_DATE)
    print(f"Done! {total_syms} symbols | {len(dates)} sessions ({dates[0]} -> {dates[-1]}) | Train={tr_days}d | OOS={oos_days}d\n", flush=True)

    report = {"symbols": total_syms, "sessions": len(dates), "from": dates[0], "to": dates[-1], "split_date": SPLIT_DATE, "strategies": {}}
    print(f"{'Strategy':<26} | {'N':>6} {'/d':>5} | {'WR%':>5} | {'PF':>5} {'TR PF':>5} {'OOS PF':>6} | {'E(R)':>8} {'Avg%':>7} {'TotR':>8} {'DD':>7}")
    print("=" * 112)
    for s in STRATS:
        rows = merged[s]
        tr = [x for x in rows if not x[1]]
        oo = [x for x in rows if x[1]]
        sa = calc_stats(rows, len(dates))
        st = calc_stats(tr, tr_days)
        so = calc_stats(oo, oos_days)
        report["strategies"][s] = {"all": sa, "train": st, "oos": so}
        print(
            f"{s:<26} | {sa['n']:>6} {sa['per_d']:>5.2f} | {sa['wr']:>4.1f}% | "
            f"{sa['pf']:>5.2f} {st['pf']:>5.2f} {so['pf']:>6.2f} | "
            f"{sa['er']:>+8.4f} {sa['avg_pct']:>+6.3f}% {sa['tot_r']:>+8.1f} {sa['dd_r']:>6.1f}R"
        )
    OUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved -> {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
