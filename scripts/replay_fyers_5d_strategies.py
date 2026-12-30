"""
Replay all active intraday strategies on exact Fyers 1m data for the past 5 trading days
(2026-12-22, 2026-12-23, 2026-12-24, 2026-12-28, 2026-12-29) across the 224 F&O universe.
"""

import json
import pickle
import sys
import warnings
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=DeprecationWarning)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend_py.engine.fyers_engine import fyers_engine
from backend_py.engine.market_engine import MarketEngine

CACHE_PATH = ROOT / "data" / "fyers_5d_1m_cache.pkl"
OUT_PATH = ROOT / "data" / "fyers_5d_replay_report.json"
DATES = ["2026-12-22", "2026-12-23", "2026-12-24", "2026-12-28", "2026-12-29"]
CAP = 100000.0
MIS_COST = 0.0006


def load_or_fetch_fyers_1m(syms: List[str]) -> Dict[str, pd.DataFrame]:
    if CACHE_PATH.exists():
        print(f"Loading cached Fyers 5D 1m data from {CACHE_PATH}...")
        with open(CACHE_PATH, "rb") as f:
            return pickle.load(f)

    if not fyers_engine.is_connected():
        raise RuntimeError("Fyers is not connected! Login via http://127.0.0.1:4000/fyers/login first.")

    data: Dict[str, pd.DataFrame] = {}
    print(f"Fetching 5D 1m candles from Fyers for {len(syms)} F&O symbols...")
    for idx, sym in enumerate(syms, 1):
        bars = fyers_engine.get_historical_candles(sym, "2026-12-22", "2026-12-29", "1m")
        if bars and len(bars) >= 50:
            df = pd.DataFrame(bars)
            df["dt"] = pd.to_datetime(df["date"]).dt.tz_localize(None)
            df = df.set_index("dt")[["open", "high", "low", "close", "volume"]].astype(float).sort_index()
            data[sym] = df
        if idx % 50 == 0 or idx == len(syms):
            print(f"  fetched {idx}/{len(syms)} (ok={len(data)})", flush=True)

    with open(CACHE_PATH, "wb") as f:
        pickle.dump(data, f)
    print(f"Saved {len(data)} symbols to {CACHE_PATH}")
    return data


def sim_1m_trade(
    df_day: pd.DataFrame,
    entry_idx: int,
    side: str,
    entry: float,
    sl: float,
    tgt: Optional[float],
    exit_hhmm: str = "15:15",
) -> Tuple[str, float, float]:
    """Walk 1m bars after entry_idx; returns (status, exit_price, net_pnl)."""
    if entry <= 0 or entry_idx >= len(df_day):
        return "NO_BAR", entry, 0.0
    sub = df_day.iloc[entry_idx + 1 :]
    exit_p = float(df_day["close"].iloc[entry_idx])
    status = f"TIME_{exit_hhmm.replace(':', '')}"
    for ts, row in sub.iterrows():
        hhmm = ts.strftime("%H:%M")
        hi = float(row["high"])
        lo = float(row["low"])
        cl = float(row["close"])
        if side == "SHORT":
            if sl > 0 and hi >= sl:
                exit_p, status = sl, "SL"
                break
            if tgt and tgt > 0 and lo <= tgt:
                exit_p, status = tgt, "TARGET"
                break
        else:
            if sl > 0 and lo <= sl:
                exit_p, status = sl, "SL"
                break
            if tgt and tgt > 0 and hi >= tgt:
                exit_p, status = tgt, "TARGET"
                break
        if hhmm >= exit_hhmm:
            exit_p, status = cl, f"TIME_{exit_hhmm.replace(':', '')}"
            break
    else:
        if len(sub) > 0:
            exit_p = float(sub["close"].iloc[-1])

    raw_ret = ((entry - exit_p) / entry) if side == "SHORT" else ((exit_p - entry) / entry)
    net_ret = raw_ret - MIS_COST
    return status, round(exit_p, 2), round(CAP * net_ret, 2)


def build_15m_bars(df_day: pd.DataFrame) -> pd.DataFrame:
    return df_day.resample("15min", label="left", closed="left").agg({
        "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
    }).dropna()


def main() -> None:
    fno_raw = json.loads((ROOT / "data" / "fno_underlyings.json").read_text(encoding="utf-8"))
    syms = fno_raw if isinstance(fno_raw, list) else fno_raw.get("symbols", [])
    m1_map = load_or_fetch_fyers_1m(syms)

    hl_data = json.loads((ROOT / "data" / "angel_day_hl.json").read_text(encoding="utf-8")).get("days", {})
    hl_days = sorted(hl_data.keys())
    daily_by_sym: Dict[str, pd.DataFrame] = {}
    for sym, df1 in m1_map.items():
        rows_d = []
        # 1m close map for 2026-12-22..2026-12-28
        m1_days = {
            dt_s: g["close"].iloc[-1]
            for dt_s, g in df1.groupby(df1.index.strftime("%Y-%m-%d"))
        }
        for hd in hl_days:
            if hd >= "2026-12-29":
                continue
            vals = hl_data[hd].get(sym)
            if not isinstance(vals, list) or len(vals) < 2:
                continue
            hi_v, lo_v = float(vals[0]), float(vals[1])
            cl_v = float(m1_days.get(hd) or (hi_v + lo_v) / 2.0)
            rows_d.append({"date_str": hd, "high": hi_v, "low": lo_v, "close": cl_v})
        if rows_d:
            daily_by_sym[sym] = pd.DataFrame(rows_d).sort_values("date_str")

    results: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for sym, df1 in m1_map.items():
        ddf = daily_by_sym.get(sym)
        if ddf is None or len(ddf) < 3:
            continue

        for d in DATES:
            df_day = df1[df1.index.strftime("%Y-%m-%d") == d]
            if len(df_day) < 30:
                continue

            hist_d = ddf[ddf["date_str"] < d]
            if len(hist_d) < 3:
                continue
            pdh = float(hist_d["high"].iloc[-1])
            pdl = float(hist_d["low"].iloc[-1])
            pdc = float(hist_d["close"].iloc[-1])
            h3 = float(hist_d["high"].tail(3).max())
            h5 = float(hist_d["high"].tail(5).max())
            h15 = float(hist_d["high"].tail(15).max())
            h20 = float(hist_d["high"].tail(20).max())
            h45 = float(hist_d["high"].tail(45).max())
            ma20 = float(hist_d["close"].tail(20).mean())

            # EQH helper: >=2 highs within 0.3%
            def eqh_lvl(n_days: int) -> float:
                hs = sorted([float(x) for x in hist_d["high"].tail(n_days)], reverse=True)
                for i in range(len(hs) - 1):
                    if hs[i] > 0 and abs(hs[i] - hs[i + 1]) / hs[i] <= 0.003:
                        return hs[i]
                return 0.0

            eqh2 = eqh_lvl(2)
            eqh3 = eqh_lvl(3)
            eqh15 = eqh_lvl(15)

            day_open = float(df_day["open"].iloc[0])
            gap_pct = (day_open - pdc) / pdc * 100.0 if pdc > 0 else 0.0

            # 1) F&O Gap-Down Bounce & Pre-Open Gap (skip 2026-12-22 if prior close unavailable)
            has_exact_pdc = (hist_d["date_str"].iloc[-1] >= "2026-12-22")
            if has_exact_pdc and gap_pct <= -3.0:
                st_s, ex_p, pnl = sim_1m_trade(df_day, 0, "LONG", day_open, day_open * 0.975, None, "09:40")
                results["intraday_fno_gapdn_bounce"].append({"date": d, "sym": sym, "status": st_s, "pnl": pnl})

            # 2) Pre-Open Gap 9:14 (|gap| 2%-5%, Counter-MA20, 2% SL, 09:30 Exit)
            if has_exact_pdc and 2.0 <= abs(gap_pct) <= 5.0:
                if gap_pct > 0 and day_open < ma20:
                    st_s, ex_p, pnl = sim_1m_trade(df_day, 0, "SHORT", day_open, day_open * 1.02, None, "09:30")
                    results["intraday_preopen_gap_914"].append({"date": d, "sym": sym, "status": st_s, "pnl": pnl})
                elif gap_pct < 0 and day_open > ma20:
                    st_s, ex_p, pnl = sim_1m_trade(df_day, 0, "LONG", day_open, day_open * 0.98, None, "09:30")
                    results["intraday_preopen_gap_914"].append({"date": d, "sym": sym, "status": st_s, "pnl": pnl})

            # Build prior 15m history for ATR(14) & Vol20
            df_prior = df1[df1.index.strftime("%Y-%m-%d") < d]
            b15_prior = build_15m_bars(df_prior)
            b15_day = build_15m_bars(df_day)
            if len(b15_prior) < 20 or len(b15_day) < 2:
                continue

            b15_all = pd.concat([b15_prior.tail(40), b15_day])
            tr = pd.concat([
                b15_all["high"] - b15_all["low"],
                (b15_all["high"] - b15_all["close"].shift(1)).abs(),
                (b15_all["low"] - b15_all["close"].shift(1)).abs(),
            ], axis=1).max(axis=1)
            atr15_s = tr.rolling(14).mean()
            vol20_s = b15_all["volume"].rolling(20).median()

            # Session VWAP on 15m
            tp = (b15_day["high"] + b15_day["low"] + b15_day["close"]) / 3.0
            vwap_s = (tp * b15_day["volume"]).cumsum() / b15_day["volume"].cumsum().replace(0, np.nan)

            # Session CVD proxy on 1m
            m1_sign = np.where(df_day["close"] > df_day["open"], df_day["volume"], np.where(df_day["close"] < df_day["open"], -df_day["volume"], 0.0))
            cvd_1m = pd.Series(m1_sign, index=df_day.index).cumsum()

            orb_row = b15_day.iloc[0]
            orb_hi = float(orb_row["high"])
            pdh_fresh = orb_hi < pdh
            h3_fresh = orb_hi < h3

            # Track fired per day per strategy
            fired = set()
            for ts15, row15 in b15_day.iterrows():
                hhmm15 = ts15.strftime("%H:%M")
                if hhmm15 < "09:30" or hhmm15 > "14:45":
                    continue
                o, h, l, c, v = float(row15["open"]), float(row15["high"]), float(row15["low"]), float(row15["close"]), float(row15["volume"])
                rng = h - l
                if rng <= 0:
                    continue
                hi_w = (h - max(o, c)) / rng
                atr = float(atr15_s.loc[ts15]) if pd.notna(atr15_s.loc[ts15]) else 0.0
                v20 = float(vol20_s.loc[ts15]) if pd.notna(vol20_s.loc[ts15]) else 0.0
                vw = float(vwap_s.loc[ts15]) if pd.notna(vwap_s.loc[ts15]) else 0.0
                if atr <= 0 or v20 <= 0:
                    continue
                vr = v / v20

                # 1m bar at end of 15m bar
                end_ts = ts15 + pd.Timedelta(minutes=15)
                sub1 = df_day[(df_day.index >= ts15) & (df_day.index < end_ts)]
                if sub1.empty:
                    continue
                # last 5m delta proxy from 1m bars
                last5 = sub1.tail(5)
                l5_vol = float(last5["volume"].sum())
                l5_buy = float(last5.loc[last5["close"] > last5["open"], "volume"].sum())
                l5_sell = float(last5.loc[last5["close"] < last5["open"], "volume"].sum())
                d5 = ((l5_buy - l5_sell) / l5_vol * 100.0) if l5_vol > 0 else 0.0

                # 1m confirm bar in next 2 minutes
                conf_sub = df_day[(df_day.index >= end_ts) & (df_day.index <= end_ts + pd.Timedelta(minutes=2))]
                if conf_sub.empty:
                    continue
                entry_idx = df_day.index.get_loc(conf_sub.index[0])
                ep = float(conf_sub["close"].iloc[0])
                cvd_now = float(cvd_1m.loc[sub1.index[-1]])

                def run_short(sid: str, lvl: float, min_w: float, req_fresh: bool, fresh_ok: bool,
                              sl_mult: float, rr: float, exit_t: str, extra_ok: bool = True, min_rp: float = 0.01) -> None:
                    if sid in fired or not extra_ok or lvl <= 0:
                        return
                    if req_fresh and not fresh_ok:
                        return
                    if not (h > lvl and c < lvl and hi_w >= min_w and vr >= 2.0 and d5 <= -10.0):
                        return
                    sl = round(h + sl_mult * atr, 2)
                    rp = abs(sl - ep) / ep if ep > 0 else 0.0
                    if rp < min_rp or sl <= ep:
                        return
                    tgt = round(ep - max(rr * abs(sl - ep), ep * 0.005), 2)
                    st_s, _, pnl = sim_1m_trade(df_day, entry_idx, "SHORT", ep, sl, tgt, exit_t)
                    fired.add(sid)
                    results[sid].append({"date": d, "sym": sym, "status": st_s, "pnl": pnl})

                # C4 & SMC5
                c4_ok = (vw > 0 and c < vw and (h - pdh) >= 0.15 * atr)
                run_short("intraday_15m_c4_pdh_vwap", pdh, 0.70, True, pdh_fresh, 0.5, 0.75, "15:25", c4_ok, 0.003)
                run_short("intraday_15m_smc5_pdh_cvd", pdh, 0.70, True, pdh_fresh, 0.5, 1.50, "15:25", c4_ok and cvd_now < 0, 0.003)
                # V5 (PDH or ORB)
                run_short("intraday_15m_sweep_v5", pdh, 0.70, False, True, 0.5, 2.0, "15:15")
                # V9 (3D High)
                run_short("intraday_15m_sweep_v9", h3, 0.70, False, True, 0.5, 2.0, "15:15")
                if hhmm15 <= "11:30":
                    run_short("intraday_mtf_20d_sweep", h20, 0.65, False, True, 0.5, 2.0, "15:15")
                    run_short("intraday_v1_5d_sweep", h5, 0.70, True, orb_hi < h5, 0.5, 2.0, "15:15")
                    run_short("intraday_v1_15d_sweep", h15, 0.70, True, orb_hi < h15, 0.5, 2.0, "15:15")
                    run_short("intraday_v1_45d_sweep", h45, 0.70, True, orb_hi < h45, 0.5, 2.0, "15:15")
                    run_short("intraday_eqh_2d_sweep", eqh2, 0.70, True, orb_hi < eqh2, 0.75, 2.0, "15:25", (h - eqh2) >= 0.25 * atr)
                    run_short("intraday_eqh_3d_sweep", eqh3, 0.70, True, orb_hi < eqh3, 0.75, 2.0, "15:25", (h - eqh3) >= 0.25 * atr)
                    run_short("intraday_eqh_15d_sweep", eqh15, 0.70, True, orb_hi < eqh15, 0.75, 2.0, "15:25", (h - eqh15) >= 0.25 * atr)
                    all_lvl = max([x for x in (pdh, orb_hi, h3, eqh3) if x > 0], default=0.0)
                    run_short("intraday_15m_sweep_allhighs", all_lvl, 0.65, False, True, 0.5, 2.0, "15:15")

    summary = {}
    print("\n=== FYERS 5-DAY REPLAY (2026-12-22 .. 2026-12-29, 224 F&O) ===")
    all_sids = [
        "intraday_15m_smc5_pdh_cvd", "intraday_15m_c4_pdh_vwap",
        "intraday_15m_sweep_v5", "intraday_15m_sweep_v9",
        "intraday_fno_gapdn_bounce", "intraday_preopen_gap_914",
        "intraday_15m_sweep_allhighs", "intraday_mtf_20d_sweep",
        "intraday_v1_5d_sweep", "intraday_v1_15d_sweep", "intraday_v1_45d_sweep",
        "intraday_eqh_2d_sweep", "intraday_eqh_3d_sweep", "intraday_eqh_15d_sweep",
    ]
    for sid in all_sids:
        trades = results.get(sid, [])
        n = len(trades)
        tgt = sum(1 for t in trades if t["status"] == "TARGET")
        sl = sum(1 for t in trades if t["status"] == "SL")
        time_ex = n - tgt - sl
        wins = sum(1 for t in trades if t["pnl"] > 0)
        losses = sum(1 for t in trades if t["pnl"] < 0)
        gw = sum(t["pnl"] for t in trades if t["pnl"] > 0)
        gl = abs(sum(t["pnl"] for t in trades if t["pnl"] < 0))
        pf = round(gw / gl, 2) if gl > 0 else (99.0 if gw > 0 else 0.0)
        wr = round(wins / n * 100.0, 1) if n else 0.0
        pnl = round(sum(t["pnl"] for t in trades), 2)
        summary[sid] = {"n": n, "tgt": tgt, "sl": sl, "time": time_ex, "wins": wins, "losses": losses, "wr": wr, "pf": pf, "pnl": pnl}
        print(f"{sid:30s} | n={n:3d} | TGT={tgt:2d} | SL={sl:2d} | Time={time_ex:2d} | W={wins:2d} L={losses:2d} | WR={wr:5.1f}% | PF={pf:5.2f} | PnL={pnl:+9.2f}")

    OUT_PATH.write_text(json.dumps({"dates": DATES, "summary": summary, "trades": results}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
