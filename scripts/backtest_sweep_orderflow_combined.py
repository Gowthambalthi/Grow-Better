"""
scripts/backtest_sweep_orderflow_combined.py
--------------------------------------------
Combined SHORT liquidity-sweep + order-flow filter study on 15m bars.
Signals: a 15m bar sweeps a key high, closes back below it, has a big upper wick,
high relative volume, and the last 5m bar's close-position delta is <= -10%.
Exit simulated on 1m bars: stop first, target 1.5R/2.0R, EOD 15:10.
"""
import json, math, os, sys, warnings
from pathlib import Path
warnings.filterwarnings("ignore")
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
from backtest_scalping_5m_100stocks import MIS_COST, CAP_PER_TRADE, TRAIN_CUTOFF, calc_stats
from backtest_15m_sweep_orb_upgrade import simulate_15m_trade


def sim_1m(df_day, entry_ts, side, ep, sl, tgt):
    sub = df_day.loc[df_day.index >= entry_ts]
    if len(sub) == 0:
        return None, "NO_DATA"
    o = sub["open"].to_numpy(float); h = sub["high"].to_numpy(float)
    l = sub["low"].to_numpy(float); c = sub["close"].to_numpy(float)
    ts = sub.index
    ex = None; status = "EOD"
    for j in range(len(sub)):
        if ts[j].strftime("%H:%M") >= "15:10":
            ex = o[j]; status = "EOD"; break
        if side == "SHORT":
            if o[j] >= sl:
                ex = o[j]; status = "SL"; break
            if h[j] >= sl and l[j] <= tgt:
                ex = sl; status = "SL"; break  # stop first on ambiguous bar
            if h[j] >= sl:
                ex = sl; status = "SL"; break
            if o[j] <= tgt:
                ex = o[j]; status = "TARGET"; break
            if l[j] <= tgt:
                ex = tgt; status = "TARGET"; break
        else:
            if o[j] <= sl:
                ex = o[j]; status = "SL"; break
            if l[j] <= sl and h[j] >= tgt:
                ex = sl; status = "SL"; break
            if l[j] <= sl:
                ex = sl; status = "SL"; break
            if o[j] >= tgt:
                ex = o[j]; status = "TARGET"; break
            if h[j] >= tgt:
                ex = tgt; status = "TARGET"; break
    if ex is None:
        ex = c[-1]
    ret = ((ep - ex) / ep if side == "SHORT" else (ex - ep) / ep) - MIS_COST
    return ret, status


def main():
    mode = os.environ.get("UNIVERSE", "fno")
    if mode == "wide":
        u = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
        ul = u.get("stocks", []) if isinstance(u, dict) else u
        syms = []
        for x in ul:
            if isinstance(x, dict):
                syms.append(x.get("symbol") or x.get("sym"))
            else:
                syms.append(str(x))
        syms = sorted(set(s for s in syms if s))
    else:
        fno = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
        d1m = Path("data/ohlcv_1m_full")
        syms = sorted([s for s in fno if (d1m / f"{s}.json").exists()])
    d1m = Path("data/ohlcv_1m_full")
    print(f"Sweep+OF combined study: universe={mode}, symbols={len(syms)}")

    buckets = {
        "PDH_ORB_W70_OF_2R": [],
        "ALL_HIGHS_W70_OF_2R": [],
        "ALL_HIGHS_W70_OF_1.5R": [],
        "ALL_HIGHS_W65_OF_2R": [],
        "ALL_HIGHS_RVOL1.3_W70_OF_2R": [],
        "EQH_3D_W70_OF_2R": [],
    }
    all_dates = set()

    for si, sym in enumerate(syms):
        p = d1m / f"{sym}.json"
        if not p.exists():
            continue
        try:
            raw = json.loads(p.read_text(encoding="utf-8")).get("candles", [])
            if len(raw) < 10000:
                continue
            df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
            df1["dt"] = pd.to_datetime(df1["ts"])
            df1 = df1.set_index("dt").sort_index()
        except Exception:
            continue

        try:
            daily = df1.resample("1D").agg({"high": "max"}).dropna()
            daily["h1"] = daily["high"].shift(1)
            daily["h2"] = daily["high"].shift(2)
            daily["h3"] = daily["high"].shift(3)
            dmap = {}
            for idx, r in daily.iterrows():
                h1, h2, h3 = float(r["h1"]), float(r["h2"]), float(r["h3"])
                if math.isfinite(h1):
                    dmap[idx.strftime("%Y-%m-%d")] = (h1, h2 if math.isfinite(h2) else None, h3 if math.isfinite(h3) else None)

            df15 = df1.resample("15min", label="left", closed="left").agg({
                "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
            }).dropna(subset=["open", "close"])
            pc = df15["close"].shift(1)
            tr = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc).abs(), (df15["low"] - pc).abs()))
            df15["atr14"] = tr.rolling(14).mean()
            df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
            df15["date"] = df15.index.strftime("%Y-%m-%d")
            df15["time"] = df15.index.strftime("%H:%M")

            df5 = df1.resample("5min", label="left", closed="left").agg({
                "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
            }).dropna(subset=["open", "close"])
            rng = (df5["high"] - df5["low"]).replace(0, np.nan)
            d5 = (((2.0 * (df5["close"] - df5["low"]) / rng) - 1.0).fillna(0.0) * 100.0)
            df5_map = d5.to_dict()

            day_1m = {d: g for d, g in df1.groupby(df1.index.strftime("%Y-%m-%d"))}
        except Exception:
            continue

        for d_str, g in df15.groupby("date"):
            if d_str not in dmap or len(g) < 18:
                continue
            h1, h2, h3 = dmap[d_str]
            all_dates.add(d_str)
            hs = [x for x in (h1, h2, h3) if x is not None]
            h3_max = max(hs)
            eqh_lvl = None
            if len(hs) == 3:
                pairs = [(h1, h2), (h1, h3), (h2, h3)]
                eqs = [max(a, b) for a, b in pairs if max(a, b) > 0 and abs(a - b) / max(a, b) <= 0.008]
                eqh_lvl = max(eqs) if eqs else None

            opens = g["open"].to_numpy(float); highs = g["high"].to_numpy(float)
            lows = g["low"].to_numpy(float); closes = g["close"].to_numpy(float)
            vols = g["volume"].to_numpy(float); vol20s = g["vol20"].to_numpy(float)
            atrs = g["atr14"].to_numpy(float); times = g["time"].to_numpy()
            idx_ts = g.index; n_bars = len(g)
            if times[0] != "09:15":
                continue
            orb_hi = highs[0]
            d1day = day_1m.get(d_str)
            if d1day is None:
                continue

            taken = set()
            for i in range(1, n_bars - 1):
                t = times[i]
                if t < "09:30" or t > "11:15":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                d5v = df5_map.get(idx_ts[i] + pd.Timedelta("10min"), 0.0)
                rngb = highs[i] - lows[i]
                if rngb <= 0:
                    continue
                hi_w = (highs[i] - max(opens[i], closes[i])) / rngb
                ep = opens[i + 1]
                sl = highs[i] + 0.5 * atr
                rp = (sl - ep) / ep
                if not (0.003 <= rp <= 0.025):
                    continue
                entry_ts = idx_ts[i + 1] if i + 1 < n_bars else None
                if entry_ts is None:
                    continue

                swept_pdh = highs[i] > h1 and closes[i] < h1
                swept_orb = highs[i] > orb_hi and closes[i] < orb_hi
                swept_3d = highs[i] > h3_max and closes[i] < h3_max
                swept_eqh = (eqh_lvl is not None) and highs[i] > eqh_lvl and closes[i] < eqh_lvl
                swept_all = swept_pdh or swept_orb or swept_3d or swept_eqh
                if not swept_all:
                    continue

                def _try(bname, r_mult, need_vr, need_wick):
                    if bname in taken or vr < need_vr or hi_w < need_wick:
                        return
                    tgt = ep - max(r_mult * (sl - ep), ep * 0.008)
                    ret, status = sim_1m(d1day, entry_ts, "SHORT", ep, sl, tgt)
                    if ret is None:
                        return
                    buckets[bname].append({
                        "date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE,
                        "r": ret / rp, "net": ret, "status": status, "level":
                        ("PDH" if swept_pdh else "") + ("+ORB" if swept_orb else "") + ("+3D" if swept_3d else "") + ("+EQH" if swept_eqh else "")
                    })
                    taken.add(bname)

                if d5v <= -10.0:
                    _try("PDH_ORB_W70_OF_2R", 2.0, 1.5, 0.70)
                    _try("ALL_HIGHS_W70_OF_2R", 2.0, 1.5, 0.70)
                    _try("ALL_HIGHS_W70_OF_1.5R", 1.5, 1.5, 0.70)
                    _try("ALL_HIGHS_W65_OF_2R", 2.0, 1.5, 0.65)
                    _try("ALL_HIGHS_RVOL1.3_W70_OF_2R", 2.0, 1.3, 0.70)
                    if swept_3d or swept_eqh:
                        _try("EQH_3D_W70_OF_2R", 2.0, 1.5, 0.70)
        if (si + 1) % 20 == 0:
            print(f"  ... {si+1}/{len(syms)} symbols", flush=True)

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"Days: {len(all_dates)} (Train: {trn_days}, OOS: {oos_days})")

    out = {}
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        yrs = {}
        for y in ("2024", "2025", "2026"):
            yt = [t for t in tr if t["date"].startswith(y)]
            if yt:
                ys = calc_stats(yt, len(set(t["date"] for t in yt)), y)
                yrs[y] = {"trades": ys["trades"], "pf": ys["pf"]}
        # trade-per-day coverage across ALL trading days in data
        per_day = {}
        for t in tr:
            per_day[t["date"]] = per_day.get(t["date"], 0) + 1
        days_ge1 = len(per_day)
        days_ge2 = sum(1 for v in per_day.values() if v >= 2)
        out[name] = {
            "train": st_tr, "oos": st_os, "all": st_all,
            "yearly_pf": yrs,
            "days_with_1plus": days_ge1, "days_with_2plus": days_ge2,
            "days_2plus_pct": round(100.0 * days_ge2 / max(1, len(all_dates)), 1),
            "trades": tr,
        }
        print(f"\n=== {name} ===")
        print(f"  TRAIN: n={st_tr['trades']} ({st_tr['calls_per_day']}/d) WR={st_tr['wr']}% PF={st_tr['pf']} E(R)={st_tr['exp_r']}")
        print(f"  OOS  : n={st_os['trades']} ({st_os['calls_per_day']}/d) WR={st_os['wr']}% PF={st_os['pf']} E(R)={st_os['exp_r']}")
        print(f"  ALL  : n={st_all['trades']} ({st_all['calls_per_day']}/d) WR={st_all['wr']}% PF={st_all['pf']} E(R)={st_all['exp_r']} CI={st_all['exp_r_ci']} Net=Rs{st_all['total_pnl']:+,.0f}")
        print(f"  yearly PF: {yrs} | days>=2 trades: {days_ge2}/{len(all_dates)} ({out[name]['days_2plus_pct']}%)")

    outp = Path(f"data/sweep_orderflow_combined_{mode}.json")
    outp.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("saved", outp)


if __name__ == "__main__":
    main()
