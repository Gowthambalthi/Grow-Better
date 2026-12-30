"""Final institutional audit for our Top-2 IS+OOS SSRN winners across 998 NSE stocks:
1. S1: SSRN Top-5 RVOL ORB15 SHORT (Body >= 50%, EOD 15:25)
2. S2: SSRN MTF 10D High Sweep (Morn 09:30-11:30, Wick >= 70%, Close < VWAP, 2.0R)

Reports:
- Friction stress test (0.06%, 0.10%, 0.15% round-trip)
- Month-by-month PnL & Win Rate
- F&O vs Non-F&O breakdown
- Max Drawdown (in %), Max Losing Streak, Avg Win / Avg Loss, Calls/Day
- Combined Portfolio summary (S1 + S2)
"""

import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
FNO_PATH = ROOT / "data" / "fno_underlyings.json"
DIR_15M = ROOT / "data" / "ohlcv_15m"
OUT_PATH = ROOT / "data" / "final_audit_top2_ssrn.json"


def sim_short_raw(future: List[Tuple[str, float, float, float, float, float, float]], ep: float, sl: float, tgt: float = 0.0) -> Tuple[float, float, str]:
    ex_px = future[-1][4]
    ex_t = future[-1][0]
    for ft, _, fh, fl, _, _, _ in future:
        if fh >= sl:
            ex_px, ex_t = sl, ft
            break
        if tgt > 0 and fl <= tgt:
            ex_px, ex_t = tgt, ft
            break
    raw_ret = (ep - ex_px) / ep
    risk_pct = max(abs(sl - ep) / ep, 1e-6)
    return raw_ret, risk_pct, ex_t


def stats_block(trades: List[Dict[str, Any]], cost: float, total_days: int) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"n": 0}
    rets = [t["raw_ret"] - cost for t in trades]
    rvals = [(t["raw_ret"] - cost) / t["risk_pct"] for t in trades]
    wins = [r for r in rets if r > 0]
    losses = [r for r in rets if r <= 0]
    gw = sum(wins)
    gl = abs(sum(losses))
    pf = round(gw / gl, 3) if gl > 0 else 99.0

    # Max losing streak & cumulative equity curve max drawdown (equal-weight 1% position basis)
    max_ls = 0
    cur_ls = 0
    eq = 0.0
    peak = 0.0
    max_dd = 0.0
    for r in rets:
        if r <= 0:
            cur_ls += 1
            if cur_ls > max_ls:
                max_ls = cur_ls
        else:
            cur_ls = 0
        eq += r * 100.0
        if eq > peak:
            peak = eq
        dd = peak - eq
        if dd > max_dd:
            max_dd = dd

    avg_w = float(np.mean(wins) * 100.0) if wins else 0.0
    avg_l = float(np.mean(losses) * 100.0) if losses else 0.0
    return {
        "n": n,
        "per_day": round(n / max(total_days, 1), 2),
        "wr_pct": round(len(wins) / n * 100.0, 2),
        "pf": pf,
        "exp_r": round(float(np.mean(rvals)), 3),
        "avg_net_pct": round(float(np.mean(rets) * 100.0), 3),
        "cum_pct_1x": round(sum(rets) * 100.0, 2),
        "max_dd_pct_1x": round(max_dd, 2),
        "avg_win_pct": round(avg_w, 3),
        "avg_loss_pct": round(avg_l, 3),
        "payoff_ratio": round(abs(avg_w / avg_l), 2) if avg_l != 0 else 99.0,
        "max_loss_streak": max_ls,
    }


def main():
    uni_raw = orjson.loads(UNIVERSE_PATH.read_bytes())
    uni = uni_raw.get("stocks") or [] if isinstance(uni_raw, dict) else uni_raw
    symbols = [u["symbol"] if isinstance(u, dict) else str(u) for u in uni]
    fno_raw = orjson.loads(FNO_PATH.read_bytes()) if FNO_PATH.exists() else []
    fno_set = set(fno_raw.get("symbols") or fno_raw if isinstance(fno_raw, dict) else fno_raw)

    all_dates = set()
    sym_data = []
    for sym in symbols:
        fp = DIR_15M / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles") or []
        except Exception:
            continue
        days: Dict[str, List[Tuple[str, float, float, float, float, float]]] = {}
        for b in candles:
            if not isinstance(b, (list, tuple)) or len(b) < 6:
                continue
            ts = str(b[0])
            if len(ts) < 16:
                continue
            d, hhmm = ts[:10], ts[11:16]
            if "09:15" <= hhmm <= "15:25":
                days.setdefault(d, []).append((hhmm, float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5] or 0.0)))
        if len(days) < 15:
            continue
        s_days = sorted(days.keys())
        all_dates.update(s_days)
        sym_data.append((sym, sym in fno_set, s_days, days))

    sorted_dates = sorted(all_dates)
    total_days = len(sorted_dates)
    split_date = sorted_dates[int(total_days * 0.6)]

    daily_cands: Dict[str, List[Tuple[Any, ...]]] = {}
    s1_trades: List[Dict[str, Any]] = []
    s2_trades: List[Dict[str, Any]] = []

    for sym, is_fno, s_days, days in sym_data:
        req_vr = 1.5 if is_fno else 2.0
        orb_vols: List[float] = []
        hist_v: List[float] = []
        hist_tr: List[float] = []
        day_h: List[float] = []
        prev_c = 0.0

        for i, d in enumerate(s_days):
            raw_bars = sorted(days[d], key=lambda x: x[0])
            cum_pv = cum_v = 0.0
            dbars: List[Tuple[str, float, float, float, float, float, float]] = []
            for t, o, h, l, c, v in raw_bars:
                tp = (h + l + c) / 3.0
                cum_pv += tp * v
                cum_v += v
                vw = (cum_pv / cum_v) if cum_v > 0 else c
                dbars.append((t, o, h, l, c, v, vw))

            b0 = dbars[0]
            dh = max(x[2] for x in dbars)
            if i < 10:
                orb_vols.append(b0[5])
                day_h.append(dh)
                for _, o, h, l, c, v, _ in dbars:
                    hist_v.append(v)
                    tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                    hist_tr.append(tr)
                    prev_c = c
                continue

            avg_orb_v = float(np.mean(orb_vols[-14:])) if orb_vols else 0.0
            orb_rvol = (b0[5] / avg_orb_v) if avg_orb_v > 0 else 0.0
            h10 = max(day_h[-10:])
            atr14_start = float(np.mean(hist_tr[-14:])) if len(hist_tr) >= 10 else 0.0
            orb_vols.append(b0[5])
            day_h.append(dh)

            if b0[0] == "09:15" and orb_rvol >= 1.5 and atr14_start > 0 and len(dbars) > 2:
                o0, h0, l0, c0 = b0[1], b0[2], b0[3], b0[4]
                rng0 = h0 - l0
                if c0 < o0 and rng0 > 0 and ((o0 - c0) / rng0) >= 0.50:
                    daily_cands.setdefault(d, []).append((orb_rvol, sym, is_fno, o0, h0, l0, c0, atr14_start, dbars[1:]))

            taken_s2 = False
            for j, (t, o, h, l, c, v, vw) in enumerate(dbars):
                tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                vol20 = float(np.median(hist_v[-20:])) if len(hist_v) >= 10 else 0.0
                atr14 = float(np.mean(hist_tr[-14:])) if len(hist_tr) >= 5 else 0.0
                hist_v.append(v)
                hist_tr.append(tr)
                prev_c = c

                if taken_s2:
                    continue
                rng = h - l
                if rng <= 0 or vol20 <= 0 or atr14 <= 0 or t < "09:30" or t > "11:30":
                    continue
                if v / vol20 < req_vr:
                    continue
                hi_w = (h - max(o, c)) / rng
                if h > h10 and c < h10 and hi_w >= 0.70 and vw > 0 and c < vw:
                    sl = h + 0.5 * atr14
                    rp = (sl - c) / c if c > 0 else 0.0
                    if 0.003 <= rp <= 0.030 and j + 1 < len(dbars):
                        tgt = c - max(2.0 * (sl - c), c * 0.010)
                        raw_ret, risk_pct, ex_t = sim_short_raw(dbars[j + 1:], c, sl, tgt)
                        taken_s2 = True
                        s2_trades.append({
                            "date": d, "month": d[:7], "sym": sym, "is_fno": is_fno,
                            "raw_ret": raw_ret, "risk_pct": risk_pct, "ex_t": ex_t, "strat": "S2",
                        })

    for d in sorted(daily_cands.keys()):
        cands = sorted(daily_cands[d], key=lambda x: x[0], reverse=True)
        for rv, sym, is_fno, o0, h0, l0, c0, atr14, fut in cands[:5]:
            sl = min(h0, c0 + 1.5 * atr14)
            rp = (sl - c0) / c0 if c0 > 0 else 0.0
            if 0.003 <= rp <= 0.035:
                raw_ret, risk_pct, ex_t = sim_short_raw(fut, c0, sl, 0.0)
                s1_trades.append({
                    "date": d, "month": d[:7], "sym": sym, "is_fno": is_fno,
                    "raw_ret": raw_ret, "risk_pct": risk_pct, "ex_t": ex_t, "strat": "S1",
                })

    s1_trades.sort(key=lambda x: x["date"])
    s2_trades.sort(key=lambda x: x["date"])
    comb = sorted(s1_trades + s2_trades, key=lambda x: x["date"])

    report = {"split_date": split_date, "total_days": total_days, "strategies": {}}
    for label, tlist in [("S1_Top5_RVOL_Body50_SHORT_EOD", s1_trades), ("S2_MTF_10D_BelowVWAP_W70_2R", s2_trades), ("COMBINED_S1_PLUS_S2", comb)]:
        print(f"\n=== {label} ===", flush=True)
        # Friction stress test
        print("  Friction Stress Test (ALL sessions):", flush=True)
        stress = {}
        for cost in (0.0006, 0.0010, 0.0015):
            st = stats_block(tlist, cost, total_days)
            stress[f"{cost*100:.2f}%"] = st
            print(f"    Cost {cost*100:.2f}% -> N={st['n']} ({st['per_day']}/d) | WR={st['wr_pct']:.1f}% | PF={st['pf']:.3f} | E(R)={st['exp_r']:+.3f} | AvgNet={st['avg_net_pct']:+.3f}% | Cum={st['cum_pct_1x']:+.1f}% | MaxDD={st['max_dd_pct_1x']:.1f}% | Payoff={st['payoff_ratio']:.2f} | MaxLS={st['max_loss_streak']}", flush=True)

        # F&O vs Non-F&O at 0.06%
        fno_t = [t for t in tlist if t["is_fno"]]
        non_t = [t for t in tlist if not t["is_fno"]]
        print(f"  Universe Split (0.06%): F&O N={len(fno_t)} PF={stats_block(fno_t, 0.0006, total_days)['pf']:.3f} | Non-F&O N={len(non_t)} PF={stats_block(non_t, 0.0006, total_days)['pf']:.3f}", flush=True)

        # Monthly breakdown at 0.06%
        by_m: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for t in tlist:
            by_m[t["month"]].append(t)
        print("  Monthly Breakdown (0.06%):", flush=True)
        monthly = {}
        pos_m = 0
        for m in sorted(by_m.keys()):
            ms = stats_block(by_m[m], 0.0006, max(len({x["date"] for x in by_m[m]}), 1))
            monthly[m] = ms
            if ms["pf"] > 1.0:
                pos_m += 1
            print(f"    {m}: N={ms['n']:>3} | WR={ms['wr_pct']:>5.1f}% | PF={ms['pf']:>5.2f} | AvgNet={ms['avg_net_pct']:>+6.3f}% | Cum={ms['cum_pct_1x']:>+6.2f}%", flush=True)
        print(f"  Profitable Months: {pos_m}/{len(by_m)}", flush=True)

        report["strategies"][label] = {
            "stress": stress,
            "fno": stats_block(fno_t, 0.0006, total_days),
            "non_fno": stats_block(non_t, 0.0006, total_days),
            "monthly": monthly,
            "profitable_months": f"{pos_m}/{len(by_m)}",
        }

    OUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved to {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
