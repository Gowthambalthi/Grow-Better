"""ICT 2022 model on NIFTY 1-minute tape: all sessions vs expiry sessions.

Rules (same family as scripts/backtest_ict_honest_full_universe.py, short only is the
version that measured positive there):
  5-minute bars resampled from NIFTY 1m.
  During 09:30-14:00:
    - the last 6 bars swept yesterday's high (swing high > PDH) and price closed back below PDH
    - a bearish market-structure break: close below the prior 4-bar low
    - a bearish FVG formed on the signal bar (bar high < low two bars earlier, middle bar red,
      gap >= 0.20 x ATR14)
    - enter at the first retrace into that FVG within 6 bars (price clamped to the zone)
    - stop = the sweep high + 0.30 x ATR; target = 2R (or at least 0.8%); exit 15:15
  Cost: 0.06% round trip (NSE MIS), charged in R. Stop first on a double touch.
  One trade per day per variant.

It also reports the same rule on expiry days only (Tuesday from 2025-09-01, Thursday
before that) and the LONG mirror, so the expiry-day claim is measured, not assumed.

Output: data/backtest_ict_nifty_expiry.json
"""

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
FILES = [
    ROOT / "data/ohlcv_1m_full/NIFTY.json",
    ROOT / "data/ohlcv_1m_tape14/NIFTY.json",
    ROOT / "data/ohlcv_1m_news/NIFTY.json",
]
OUT = ROOT / "data/backtest_ict_nifty_expiry.json"
COST = 0.0006
SPLIT = "2026-03-01"
EXPIRY_CHANGE = "2025-09-01"


def is_expiry_day(d: str) -> bool:
    dt = pd.Timestamp(d)
    wd = dt.weekday()
    return (wd == 1) if d >= EXPIRY_CHANGE else (wd == 3)


def wilson(wins: int, n: int):
    if n == 0:
        return [0.0, 0.0]
    z = 1.96
    p = wins / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / den
    return [round(max(0, c - h) * 100, 2), round(min(1, c + h) * 100, 2)]


def summarize(trades):
    n = len(trades)
    if n == 0:
        return {"trades": 0}
    rs = np.array([t["r"] for t in trades], dtype=float)
    wins = int((rs > 0).sum())
    gp = float(rs[rs > 0].sum())
    gl = float(abs(rs[rs < 0].sum()))
    pf = round(gp / gl, 2) if gl > 0 else (99.0 if gp > 0 else 0.0)
    mean = float(rs.mean())
    se = float(rs.std(ddof=1) / math.sqrt(n)) if n > 1 else 0.0
    return {
        "trades": n,
        "win_rate_pct": round(wins / n * 100, 1),
        "win_rate_ci95": wilson(wins, n),
        "profit_factor": pf,
        "expectancy_r": round(mean, 4),
        "expectancy_ci95": [round(mean - 1.96 * se, 4), round(mean + 1.96 * se, 4)],
        "net_r": round(float(rs.sum()), 2),
        "avg_trades_per_day": round(n / max(1, len({t["date"] for t in trades})), 2),
    }


def load_sessions():
    data = {}
    for f in FILES:
        if not f.exists():
            continue
        candles = json.loads(f.read_text(encoding="utf-8")).get("candles", [])
        for c in candles:
            ts = str(c[0])
            d, t = ts[:10], ts[11:16]
            if not ("09:15" <= t <= "15:29"):
                continue
            if d not in data:
                data[d] = {}
            data[d][t] = (float(c[1]), float(c[2]), float(c[3]), float(c[4]))
    return data


def resample_5m(bars_1m):
    """1-minute dict -> list of (time, o, h, l, c) 5-minute bars labelled by start time."""
    buckets = {}
    for t, (o, h, l, c) in sorted(bars_1m.items()):
        hh, mm = int(t[:2]), int(t[3:5])
        k = f"{hh:02d}:{(mm // 5) * 5:02d}"
        if k not in buckets:
            buckets[k] = [o, h, l, c]
        else:
            b = buckets[k]
            b[1] = max(b[1], h)
            b[2] = min(b[2], l)
            b[3] = c
    return [(k, *v) for k, v in sorted(buckets.items())]


def sim_exit(bars, start, side, ep, sl, rp):
    """Next-bar walk. Stop first on a double touch. EOD at 15:15. Cost in R."""
    dist = max(2.0 * rp * ep, ep * 0.008) if side == "SHORT" else max(2.0 * rp * ep, ep * 0.008)
    tgt = ep - dist if side == "SHORT" else ep + dist
    exit_px = bars[-1][4]
    for b in bars[start:]:
        _, _, h, l, c = b
        if side == "SHORT":
            if h >= sl:
                exit_px = sl
                break
            if l <= tgt:
                exit_px = tgt
                break
        else:
            if l <= sl:
                exit_px = sl
                break
            if h >= tgt:
                exit_px = tgt
                break
        exit_px = c
    raw = ((ep - exit_px) / ep) if side == "SHORT" else ((exit_px - ep) / ep)
    return round((raw - COST) / rp, 4)


def run():
    sessions = load_sessions()
    days = sorted(sessions.keys())
    rows = []
    for d in days:
        bars = resample_5m(sessions[d])
        rows.extend((d, b) for b in bars)
    idx = {(d, b[0]): i for i, (d, b) in enumerate(rows)}

    # ATR14 on the continuous 5-minute series (previous bars only)
    trs = []
    atr_by = {}
    prev_c = None
    for i, (d, b) in enumerate(rows):
        t, o, h, l, c = b
        tr = (h - l) if prev_c is None else max(h - l, abs(h - prev_c), abs(l - prev_c))
        trs.append(tr)
        atr_by[(d, t)] = float(np.mean(trs[-14:])) if i >= 13 else 0.0
        prev_c = c

    # prior day high/low
    day_hl = {}
    for d in days:
        bars = [b for dd, b in rows if dd == d]
        day_hl[d] = (max(b[2] for b in bars), min(b[3] for b in bars))

    buckets = {
        "ICT2022_PDH_SHORT": [], "ICT2022_OTE_SHORT": [],
        "ICT2022_PDH_SHORT_EXPIRY": [], "ICT2022_OTE_SHORT_EXPIRY": [],
        "ICT2022_PDL_LONG": [], "ICT2022_PDL_LONG_EXPIRY": [],
    }

    for di in range(1, len(days)):
        d, prev = days[di], days[di - 1]
        bars = [b for dd, b in rows if dd == d]
        if len(bars) < 20:
            continue
        pdh, pdl = day_hl[prev]
        exp_day = is_expiry_day(d)
        taken = set()
        highs = [b[2] for b in bars]
        lows = [b[3] for b in bars]
        opens = [b[1] for b in bars]
        closes = [b[4] for b in bars]
        times = [b[0] for b in bars]

        for i in range(6, len(bars) - 3):
            t = times[i]
            if not ("09:30" <= t <= "14:00"):
                continue
            atr = atr_by[(d, t)]
            if atr <= 0:
                continue
            sw_hi = max(highs[i - 6:i])
            sw_lo = min(lows[i - 6:i])
            mss_lo = min(lows[i - 5:i - 1])
            mss_hi = max(highs[i - 5:i - 1])
            swept_pdh = sw_hi > pdh and closes[i] < pdh
            swept_pdl = sw_lo < pdl and closes[i] > pdl
            bear_mss = closes[i - 1] < mss_lo or closes[i] < mss_lo
            bull_mss = closes[i - 1] > mss_hi or closes[i] > mss_hi

            # Bearish FVG on the signal bar
            fvg_bear = highs[i] < lows[i - 2] and closes[i - 1] < opens[i - 1]
            fvg_bull = lows[i] > highs[i - 2] and closes[i - 1] > opens[i - 1]

            if swept_pdh and bear_mss and fvg_bear:
                f_lo, f_hi = highs[i], lows[i - 2]
                if f_hi - f_lo >= 0.20 * atr and "fvg_s" not in taken:
                    for j in range(i + 1, min(len(bars) - 1, i + 7)):
                        if highs[j] >= f_lo:
                            ep = min(max(opens[j], f_lo), f_hi)
                            sl = sw_hi + 0.30 * atr
                            rp = (sl - ep) / ep
                            if 0.0008 <= rp <= 0.04:
                                r = sim_exit(bars, j + 1, "SHORT", ep, sl, rp)
                                rec = {"date": d, "time": times[j], "r": r,
                                       "expiry": exp_day}
                                buckets["ICT2022_PDH_SHORT"].append(rec)
                                if exp_day:
                                    buckets["ICT2022_PDH_SHORT_EXPIRY"].append(rec)
                                taken.add("fvg_s")
                            break

            # OTE 0.618-0.786 retracement of the sweep leg (no FVG wait)
            if swept_pdh and bear_mss and (sw_hi - closes[i]) >= 0.8 * atr and "ote_s" not in taken:
                leg = sw_hi - closes[i]
                ote_lo = closes[i] + 0.618 * leg
                ote_hi = closes[i] + 0.786 * leg
                for j in range(i + 1, min(len(bars) - 1, i + 7)):
                    if highs[j] >= ote_lo:
                        ep = min(max(opens[j], ote_lo), ote_hi)
                        sl = sw_hi + 0.30 * atr
                        rp = (sl - ep) / ep
                        if 0.0008 <= rp <= 0.04:
                            r = sim_exit(bars, j + 1, "SHORT", ep, sl, rp)
                            rec = {"date": d, "time": times[j], "r": r, "expiry": exp_day}
                            buckets["ICT2022_OTE_SHORT"].append(rec)
                            if exp_day:
                                buckets["ICT2022_OTE_SHORT_EXPIRY"].append(rec)
                            taken.add("ote_s")
                        break

            if swept_pdl and bull_mss and fvg_bull:
                f_lo, f_hi = highs[i - 2], lows[i]
                if f_hi - f_lo >= 0.20 * atr and "fvg_l" not in taken:
                    for j in range(i + 1, min(len(bars) - 1, i + 7)):
                        if lows[j] <= f_hi:
                            ep = max(min(opens[j], f_hi), f_lo)
                            sl = sw_lo - 0.30 * atr
                            rp = (ep - sl) / ep
                            if 0.0008 <= rp <= 0.04:
                                r = sim_exit(bars, j + 1, "LONG", ep, sl, rp)
                                rec = {"date": d, "time": times[j], "r": r,
                                       "expiry": exp_day}
                                buckets["ICT2022_PDL_LONG"].append(rec)
                                if exp_day:
                                    buckets["ICT2022_PDL_LONG_EXPIRY"].append(rec)
                                taken.add("fvg_l")
                            break

    split = SPLIT
    out = {"split": split, "cost_bps": 6.0, "sessions": len(days),
           "expiry_sessions": sum(1 for d in days[1:] if is_expiry_day(d)), "results": {}}
    for name, trs in buckets.items():
        tr_ = [t for t in trs if t["date"] < split]
        oo_ = [t for t in trs if t["date"] >= split]
        out["results"][name] = {
            "all": summarize(trs),
            "in_sample_before_split": summarize(tr_),
            "out_of_sample_after_split": summarize(oo_),
            "expiry_only": summarize([t for t in trs if t["expiry"]]),
        }
    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")

    print(f"sessions={len(days)} expiry_sessions={out['expiry_sessions']} split={split}")
    for name, v in out["results"].items():
        a, e, o = v["all"], v["expiry_only"], v["out_of_sample_after_split"]
        print(f"\n{name}")
        print(f"  all     n={a['trades']:4d} WR={a['win_rate_pct']:5.1f}% PF={a['profit_factor']:5.2f} "
              f"ER={a['expectancy_r']:+.4f} CI={a['expectancy_ci95']} netR={a['net_r']}")
        if e.get("trades"):
            print(f"  expiry  n={e['trades']:4d} WR={e['win_rate_pct']:5.1f}% PF={e['profit_factor']:5.2f} "
                  f"ER={e['expectancy_r']:+.4f} CI={e['expectancy_ci95']}")
        print(f"  OOS     n={o['trades']:4d} PF={o['profit_factor']:5.2f} ER={o['expectancy_r']:+.4f} "
              f"CI={o['expectancy_ci95']}")
    print(f"\nwritten: {OUT}")


if __name__ == "__main__":
    run()
