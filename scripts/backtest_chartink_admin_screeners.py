"""
scripts/backtest_chartink_admin_screeners.py
--------------------------------------------
Backtest of the Chartink admin's (@admin) public daily screeners, taken 25 Dec 2026:

  1. "Potential breakouts" (id 10416, 3,923 likes)
       close * 1.05 > Max(200, high)            -> within 5% of the 200-day high
       Max(30, high) <= 30-days-ago Max(8, high) -> no new high for 30 days (base)
       volume > SMA(volume, 50)
       close > 90
  2. "Bullish - Momentum Stocks" (id 3346, 1,574 likes)
       close > 50; volume > SMA(volume,20); SMA(close,20) > SMA(close,50);
       RSI(14) > 50; close > SMA(close,50); close > yesterday's high;
       SMA(volume,20) > 500000
  3. "Strong stocks" (id 490, 2,131 likes)
       close higher than previous close for 5 days in a row
  4. "8 EMA and 20 SMA within 0.5% + daily gain > 0 + RSI(14) > 60" (id 25903734)

Same conventions as scripts/backtest_chartink_short_term_breakout.py:
  data/ohlcv_3y (969 symbols, 2023-09-18..2026-09-15), signal at close, entry
  next open, 0.28% cost, IS <= 2025-06-30, OOS >= 2025-07-01, Rs 1L / 20 slots.
Benchmark: average stock return on the same entry day for the same hold, from
scratch/chartink_breakout_baseline.json.
"""
import importlib.util
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scratch"))
import strategy_lab as L  # noqa: E402

spec = importlib.util.spec_from_file_location("ck", ROOT / "scripts" / "backtest_chartink_short_term_breakout.py")
ck = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ck)

OUT = ROOT / "data" / "chartink_admin_screeners_backtest.json"
BASE_PATH = ROOT / "scratch" / "chartink_breakout_baseline.json"
IS_END = "2025-06-30"
OOS_START = "2025-07-01"


def add_indicators(syms):
    for s in syms.values():
        c, h, v = s["c"], s["h"], s["v"]
        n = len(c)
        s["ema8"] = L.ema(c, 8)
        s["sma8"] = L.sma(c, 8)
        v50 = L.sma(v, 50)
        s["vol50_sma"] = v50
        hi200 = np.full(n, np.nan)
        hi30 = np.full(n, np.nan)
        hi8 = np.full(n, np.nan)
        for i in range(199, n):
            hi200[i] = h[i - 199:i + 1].max()
        for i in range(29, n):
            hi30[i] = h[i - 29:i + 1].max()
        for i in range(7, n):
            hi8[i] = h[i - 7:i + 1].max()
        s["hi200"] = hi200
        s["hi30"] = hi30
        s["hi8"] = hi8


def mask_potential_breakouts(s):
    c, v = s["c"], s["v"]
    n = len(c)
    base120 = s["base120_close"]
    ok = np.zeros(n, dtype=bool)
    hi200, hi30, hi30_before = s["hi200"], s["hi30"], s["hi8"]
    for i in range(240, n - 1):
        old8 = hi30_before[i - 30] if i - 30 >= 0 else np.nan
        if not (np.isfinite(hi200[i]) and np.isfinite(hi30[i]) and np.isfinite(old8) and np.isfinite(s["vol50_sma"][i])):
            continue
        if c[i] * 1.05 > hi200[i] and hi30[i] <= old8 and v[i] > s["vol50_sma"][i] and c[i] > 90:
            ok[i] = True
    return ok


def mask_bullish_momentum(s):
    c, h, v = s["c"], s["h"], s["v"]
    n = len(c)
    ok = np.zeros(n, dtype=bool)
    for i in range(55, n - 1):
        if not (np.isfinite(s["rsi14"][i]) and np.isfinite(s["vol20"][i]) and np.isfinite(s["ma20"][i]) and np.isfinite(s["ma50"][i])):
            continue
        if (c[i] > 50 and v[i] > s["vol20"][i] and s["ma20"][i] > s["ma50"][i]
                and s["rsi14"][i] > 50 and c[i] > s["ma50"][i] and c[i] > h[i - 1]
                and s["vol20"][i] > 500000):
            ok[i] = True
    return ok


def mask_strong_stocks(s):
    c = s["c"]
    n = len(c)
    ok = np.zeros(n, dtype=bool)
    for i in range(6, n - 1):
        if c[i] > c[i - 1] > c[i - 2] > c[i - 3] > c[i - 4] > c[i - 5]:
            ok[i] = True
    return ok


def mask_ema_squeeze(s):
    c = s["c"]
    n = len(c)
    ok = np.zeros(n, dtype=bool)
    for i in range(25, n - 1):
        a, b = s["ema8"][i], s["ma20"][i]
        if not (np.isfinite(a) and np.isfinite(b) and a > 0 and b > 0 and np.isfinite(s["rsi14"][i])):
            continue
        hi = max(a, b)
        lo = min(a, b)
        if hi / lo < 1.005 and c[i] > c[i - 1] and s["rsi14"][i] > 60:
            ok[i] = True
    return ok


def run_screen(syms, mask_fn, exits):
    res = {}
    for key, kw in exits.items():
        trades = []
        sig_count = 0
        days = set()
        for name, s in syms.items():
            m = mask_fn(s)
            idx = np.nonzero(m)[0]
            entries = []
            for i in idx:
                i = int(i)
                entries.append({"i": i, "hold": kw["hold"], "stop_pct": kw.get("stop_pct"),
                                "target_pct": kw.get("target_pct"), "score": 0.0})
                sig_count += 1
                days.add(s["dates"][i])
            trades.extend(ck.simulate_flex(name, entries, min_i=10))
        m = ck.summarize(syms, trades)
        m["signals"] = sig_count
        m["signal_days"] = len(days)
        m["signals_per_day"] = round(sig_count / max(1, len(days)), 2)
        res[key] = m
    return res


def add_excess(m, base_daily, hold):
    # weighted-average same-day baseline for the trades cannot be rebuilt here;
    # report the average baseline over signal days instead when trades exist.
    return m


def main():
    t0 = time.time()
    syms = L.load()
    L.SYMS = syms
    ck.add_signal_arrays(syms)
    add_indicators(syms)
    base = json.loads(BASE_PATH.read_text(encoding="utf-8"))
    base_daily = {int(h): v["all_daily_mean"] for h, v in base["holds"].items()}

    exits = {}
    for h in (5, 10, 15, 20):
        exits[f"hold{h}"] = {"hold": h}
    exits["hold15_sl8_tp15"] = {"hold": 15, "stop_pct": 0.08, "target_pct": 0.15}

    screens = [
        ("potential_breakouts", "Potential breakouts", mask_potential_breakouts),
        ("bullish_momentum", "Bullish - Momentum Stocks", mask_bullish_momentum),
        ("strong_stocks", "Strong stocks", mask_strong_stocks),
        ("ema20_sma8_squeeze", "8 EMA/20 SMA squeeze + RSI>60", mask_ema_squeeze),
    ]
    out = {
        "source": "https://chartink.com/@admin",
        "universe_symbols": len(syms),
        "cost_round_trip": 0.0028,
        "is_end": IS_END,
        "oos_start": OOS_START,
        "screens": {},
    }

    for sid, label, fn in screens:
        print(f"\n=== {label} ({sid}) ===", flush=True)
        res = run_screen(syms, fn, exits)
        out["screens"][sid] = {"label": label, "exits": res}
        for key, m in res.items():
            # same-day baseline averaged over that screen's signal dates (all stocks)
            print(f"  {key:<18} n={m.get('n', 0):>6} sig={m.get('signals', 0):>6} WR={m.get('win_rate', 0):>5}% "
                  f"PF={m.get('profit_factor')} avg={m.get('avg_net_pct')}% trPF={m.get('train_pf')} oosPF={m.get('oos_pf')} "
                  f"₹1L={m.get('total_return_pct')}% DD={m.get('max_drawdown_pct')}%", flush=True)

    # signal-day baseline comparison for the hold15 / hold20 exits
    for sid, label, fn in screens:
        for hold in (10, 15, 20):
            m = out["screens"][sid]["exits"][f"hold{hold}"]
            # need trade entry dates -> rebuild quickly
            trades = []
            for name, s in syms.items():
                msk = fn(s)
                for i in np.nonzero(msk)[0]:
                    i = int(i)
                    trades.extend(ck.simulate_flex(name, [{"i": i, "hold": hold, "stop_pct": None, "target_pct": None, "score": 0.0}], min_i=10))
            bd = base_daily[hold]
            ex = [t["net"] - bd[t["entry_date"]] for t in trades if t["entry_date"] in bd]
            if ex:
                a = np.array(ex)
                tstat = float(a.mean() / (a.std(ddof=1) / np.sqrt(len(a)))) if len(a) > 1 else 0.0
                out["screens"][sid]["exits"][f"hold{hold}"]["excess_vs_same_day_avg_pct"] = round(float(a.mean() * 100), 3)
                out["screens"][sid]["exits"][f"hold{hold}"]["excess_t_stat"] = round(tstat, 2)
                out["screens"][sid]["exits"][f"hold{hold}"]["baseline_same_day_avg_pct"] = round(float(np.mean([bd[t["entry_date"]] for t in trades if t["entry_date"] in bd]) * 100), 3)
                print(f"  [{sid} hold{hold}] signal {m.get('avg_net_pct')}% vs same-day avg {out['screens'][sid]['exits'][f'hold{hold}']['baseline_same_day_avg_pct']}% "
                      f"-> excess {out['screens'][sid]['exits'][f'hold{hold}']['excess_vs_same_day_avg_pct']}% t={tstat:.2f}", flush=True)

    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved {OUT} | {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
