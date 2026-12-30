"""
scripts/backtest_chartink_short_term_breakout.py
------------------------------------------------
Backtest of the public Chartink screener "Short term breakouts Test"
(https://chartink.com/screener/short-term-breakouts-test-4), taken on 25 Dec 2026.

Exact scan clauses (cash segment, daily):
  1. Daily Close > 1 day ago Close
  2. Daily Max(5, Daily Close) > 6 days ago Max(120, Daily Close) * 1.05
     -> highest close of the last 5 sessions is >= 5% above the highest close
        of the 120 sessions that ended 6 sessions ago
  3. Daily Volume > Daily SMA(volume, 5)

Test design (same conventions as scratch/strategy_lab.py):
  * Data: data/ohlcv_3y (NSE daily, 969 usable symbols, 2023-09-18..2026-09-15)
  * Signal at the close of day t, entry at the open of day t+1.
  * 0.28% round-trip delivery cost per trade.
  * In-sample: entry <= 2025-06-30; out-of-sample: entry >= 2025-07-01.
  * Portfolio: Rs 1,00,000, Rs 10,000/position, max 20 open, cash-limited.
  * Two universes:
      - "chartink": no price/turnover filter (same as the screen)
      - "liquid": prior close >= Rs 50 and 20-day average turnover >= Rs 5 Cr
"""

import json
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scratch"))
import strategy_lab as L  # noqa: E402

OUT = ROOT / "data" / "chartink_short_term_breakout_backtest.json"

IS_END = "2025-06-30"
OOS_START = "2025-07-01"
MIN_PRICE = 50.0
MIN_TURNOVER = 5e7
SETTLE_DAYS = 6          # "6 days ago"
BASE_WINDOW = 120        # Max(120, close) ending 6 days ago
HI_WINDOW = 5            # Max(5, close) ending today
DEFAULT_MARGIN = 1.05
COST = 0.0028


def add_signal_arrays(syms):
    for s in syms.values():
        c, v = s["c"], s["v"]
        n = len(c)
        hi5 = np.full(n, np.nan)
        base120 = np.full(n, np.nan)
        for i in range(4, n):
            hi5[i] = c[i - 4:i + 1].max()
        for i in range(BASE_WINDOW + SETTLE_DAYS - 1, n):
            # 120 closes ending 6 sessions ago: i-125 .. i-6 inclusive
            base120[i] = c[i - BASE_WINDOW - SETTLE_DAYS + 1:i - SETTLE_DAYS + 1].max()
        s["hi5_close"] = hi5
        s["base120_close"] = base120
        vol5 = np.full(n, np.nan)
        for i in range(4, n):
            vol5[i] = v[i - 4:i + 1].mean()
        s["vol5_sma"] = vol5


def simulate_flex(sym, entries, min_i=126):
    """L.simulate.copy with configurable min_i; entries are (i, hold, stop, target, score)."""
    s = L.SYMS[sym]
    n = len(s["c"])
    out = []
    busy = -1
    for e in sorted(entries, key=lambda x: x["i"]):
        i = e["i"]
        if i <= busy or i < min_i or i + 1 >= n:
            continue
        c = s["c"][i]
        if not (np.isfinite(c) and c > 0):
            continue
        j = i + 1
        entry_px = s["o"][j]
        if not (np.isfinite(entry_px) and entry_px > 0):
            continue
        stop_pct = e.get("stop_pct")
        tgt_pct = e.get("target_pct")
        stop_px = entry_px * (1 - stop_pct) if stop_pct else -np.inf
        tgt_px = entry_px * (1 + tgt_pct) if tgt_pct else np.inf
        hold = int(e["hold"])
        exit_i = exit_px = reason = None
        last = min(j + hold - 1, n - 1)
        for d in range(j, last + 1):
            lo, hi, op = s["l"][d], s["h"][d], s["o"][d]
            if lo <= stop_px:
                exit_i, reason = d, "stop"
                exit_px = min(stop_px, op) if op < stop_px else stop_px
                break
            if hi >= tgt_px:
                exit_i, reason = d, "target"
                exit_px = tgt_px
                break
            if d == last:
                exit_i, exit_px, reason = d, s["c"][d], "time"
        if exit_i is None or exit_px is None:
            continue
        gross = exit_px / entry_px - 1
        out.append({
            "sym": sym, "signal_i": i, "entry_i": j, "exit_i": exit_i,
            "entry_date": s["dates"][j], "exit_date": s["dates"][exit_i],
            "entry_px": float(entry_px), "exit_px": float(exit_px),
            "turn": float(s["turn20"][i]) if np.isfinite(s["turn20"][i]) else 0.0,
            "score": float(e.get("score", 0.0)),
            "gross": float(gross), "net": float(gross - COST), "reason": reason,
        })
        busy = exit_i
    return out


def scan(syms, margin=DEFAULT_MARGIN, vol_filter=True, hold=10, stop_pct=None,
         target_pct=None, liquid_only=False):
    trades = []
    n_sig = 0
    max_sig_day = 0
    sig_by_day = {}
    for name, s in syms.items():
        c, v = s["c"], s["v"]
        hi5, base = s["hi5_close"], s["base120_close"]
        vol_ok = (v > s["vol5_sma"]) if vol_filter else np.ones(len(c), dtype=bool)
        with np.errstate(invalid="ignore", divide="ignore"):
            base_ok = np.isfinite(hi5) & np.isfinite(base) & (hi5 > margin * base)
            up_ok = np.roll(c, 1) < c
            up_ok[0] = False
            base_ok = base_ok & up_ok & vol_ok
            if liquid_only:
                base_ok = base_ok & (c >= MIN_PRICE) & (s["turn20"] >= MIN_TURNOVER)
        idx = np.nonzero(base_ok)[0]
        entries = []
        for i in idx:
            i = int(i)
            if i + 1 >= len(c):
                continue
            entries.append({
                "i": i, "hold": hold, "stop_pct": stop_pct, "target_pct": target_pct,
                "score": float(hi5[i] / base[i] - 1),
            })
            n_sig += 1
            d = s["dates"][i]
            sig_by_day[d] = sig_by_day.get(d, 0) + 1
        trades.extend(simulate_flex(name, entries))
    max_sig_day = max(sig_by_day.values()) if sig_by_day else 0
    signals = {"signals": n_sig, "signal_days": len(sig_by_day), "max_signals_in_day": max_sig_day}
    return trades, signals


def pf_of(trades):
    if not trades:
        return None
    nets = np.array([t["net"] for t in trades])
    gp = float(nets[nets > 0].sum())
    gl = float(-nets[nets < 0].sum())
    return round(gp / gl, 3) if gl > 0 else None


def summarize(syms, trades):
    m = L.trade_metrics(trades)
    if trades:
        m.update(L.portfolio(syms, trades))
    tr = [t for t in trades if t["entry_date"] <= IS_END]
    oo = [t for t in trades if t["entry_date"] >= OOS_START]
    yr = {}
    for t in trades:
        yr.setdefault(t["entry_date"][:4], []).append(t)
    m["train_pf"] = pf_of(tr)
    m["train_n"] = len(tr)
    m["oos_pf"] = pf_of(oo)
    m["oos_n"] = len(oo)
    m["yearly_pf"] = {y: (pf_of(v), len(v)) for y, v in sorted(yr.items())}
    m["trades_per_month"] = round(len(trades) / max(1, (len({t["entry_date"][:7] for t in trades}))), 2) if trades else 0
    return m


def main():
    t0 = time.time()
    syms = L.load()
    L.SYMS = syms
    add_signal_arrays(syms)
    print(f"symbols: {len(syms)} | data {min(s['dates'][0] for s in syms.values())} .. {max(s['dates'][-1] for s in syms.values())}", flush=True)

    out = {
        "screener": "https://chartink.com/screener/short-term-breakouts-test-4",
        "rules": [
            "Daily Close > 1 day ago Close",
            "Daily Max(5, Daily Close) > 6 days ago Max(120, Daily Close) * 1.05",
            "Daily Volume > Daily SMA(volume, 5)",
        ],
        "cost_round_trip": COST,
        "is_end": IS_END,
        "oos_start": OOS_START,
        "universe_symbols": len(syms),
        "exits": {},
        "neighbours": {},
        "volume_filter_off": {},
        "liquid_universe": {},
    }

    # 1) Exact rule, all symbols (same universe as the screen): 6 fixed exits
    exits = [
        ("hold5", dict(hold=5)),
        ("hold10", dict(hold=10)),
        ("hold15", dict(hold=15)),
        ("hold20", dict(hold=20)),
        ("hold10_sl8_tp15", dict(hold=10, stop_pct=0.08, target_pct=0.15)),
        ("hold15_sl8_tp15", dict(hold=15, stop_pct=0.08, target_pct=0.15)),
    ]
    print("\n=== EXACT CHARTINK RULE (1.05 / vol filter on) — ALL SYMBOLS ===")
    print(f"{'exit':<18} | {'n':>5} {'/mo':>4} | {'WR':>5} | {'PF':>5} | {'avg%':>6} | {'trPF':>5} {'oosPF':>5} | {'₹1L ret':>8} {'DD':>6} | yearly PF")
    for key, kw in exits:
        trades, sig = scan(syms, **kw)
        m = summarize(syms, trades)
        out["exits"][key] = {"signals": sig, **m}
        yp = " ".join(f"{y}:{v[0]}({v[1]})" for y, v in m.get("yearly_pf", {}).items())
        print(f"{key:<18} | {m.get('n',0):>5} {m.get('trades_per_month',0):>4} | {m.get('win_rate',0):>5} | "
              f"{str(m.get('profit_factor')):>5} | {m.get('avg_net_pct',0):>6} | {m.get('train_pf')} {m.get('oos_pf')} | "
              f"{m.get('total_return_pct')} {m.get('max_drawdown_pct')} | {yp}", flush=True)

    # 2) Neighbours on the breakout margin (hold 10, exact vol filter)
    print("\n=== BREAKOUT MARGIN NEIGHBOURS (hold 10, vol filter on, all symbols) ===")
    for margin in (1.00, 1.03, 1.05, 1.08, 1.10):
        trades, sig = scan(syms, margin=margin, hold=10)
        m = summarize(syms, trades)
        out["neighbours"][f"{margin:.2f}"] = {"signals": sig, **m}
        print(f"margin {margin:.2f} | n={m.get('n')} WR={m.get('win_rate')}% PF={m.get('profit_factor')} "
              f"avg={m.get('avg_net_pct')}% trPF={m.get('train_pf')} oosPF={m.get('oos_pf')} "
              f"₹1L={m.get('total_return_pct')}% DD={m.get('max_drawdown_pct')}%", flush=True)

    # 3) Volume filter off (hold 10, margin 1.05)
    print("\n=== VOLUME FILTER OFF (hold 10, margin 1.05) ===")
    trades, sig = scan(syms, margin=1.05, vol_filter=False, hold=10)
    m = summarize(syms, trades)
    out["volume_filter_off"]["hold10"] = {"signals": sig, **m}
    print(f"n={m.get('n')} WR={m.get('win_rate')}% PF={m.get('profit_factor')} trPF={m.get('train_pf')} oosPF={m.get('oos_pf')}", flush=True)

    # 4) Liquid universe (same rule, price/turnover floor)
    print("\n=== LIQUID UNIVERSE (close>=₹50, 20d turnover>=₹5 Cr) ===")
    for key, kw in exits:
        trades, sig = scan(syms, liquid_only=True, **kw)
        m = summarize(syms, trades)
        out["liquid_universe"][key] = {"signals": sig, **m}
        print(f"{key:<18} | n={m.get('n',0):>4} WR={m.get('win_rate',0):>5}% PF={m.get('profit_factor')} "
              f"avg={m.get('avg_net_pct')}% trPF={m.get('train_pf')} oosPF={m.get('oos_pf')} "
              f"₹1L={m.get('total_return_pct')}% DD={m.get('max_drawdown_pct')}%", flush=True)

    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved {OUT} | {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
