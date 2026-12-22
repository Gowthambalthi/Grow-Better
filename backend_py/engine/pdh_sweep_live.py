"""
backend_py/engine/pdh_sweep_live.py
-----------------------------------
Live Intraday Engine for 15m PDH Sweep Short (09:15 - 15:15 IST):
  - Strategy: 15m candle in 09:15-11:30 Killzone sweeps above Prior Day High (PDH),
              Upper Wick >= 50%, closes < PDH, with RVOL >= 1.5x (F&O) / >= 2.0x (All).
  - Risk: SL = Sweep High + 0.5 * ATR(14), Target = 2.0R, Hard Exit = 15:15 IST.
  - Persistence: data/pdh_sweep_history.json (survives restarts; 09:30 morning & 15:15 EOD reports).
"""

import datetime
import json
import math
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
import yfinance as yf

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
ROOT_DIR = Path(__file__).resolve().parent.parent.parent
HISTORY_PATH = ROOT_DIR / "data" / "pdh_sweep_history.json"
FNO_PATH = ROOT_DIR / "data" / "fno_underlyings.json"
MIS_COST = 0.0006
CAP_PER_TRADE = 100000.0

_LOCK = threading.Lock()
_THREAD_STARTED = False
_LAST_SCAN_AT: Optional[str] = None
_LAST_STATUS: str = "idle"


def _now_ist() -> datetime.datetime:
    return datetime.datetime.now(IST)


def _load_fno_symbols() -> List[str]:
    try:
        syms = json.loads(FNO_PATH.read_text(encoding="utf-8")).get("symbols", [])
        return [str(s).upper() for s in syms if str(s).upper() not in ("NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "NIFTYFPI")]
    except Exception:
        return ["RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "SBIN", "TCS", "LT", "AXISBANK", "KOTAKBANK", "TATAMOTORS"]


def _load_history() -> Dict[str, Any]:
    if HISTORY_PATH.exists():
        try:
            data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "calls" in data:
                return data
        except Exception:
            pass
    return {"calls": [], "last_scan_at": None, "last_930_report_at": None}


def _save_history(data: Dict[str, Any]) -> None:
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _compute_summary(calls: List[Dict[str, Any]]) -> Dict[str, Any]:
    closed = [c for c in calls if c.get("status") in ("TARGET", "SL", "EOD_1515")]
    open_calls = [c for c in calls if c.get("status") == "OPEN"]
    if not closed:
        return {
            "total_calls": len(calls),
            "open_calls": len(open_calls),
            "closed_calls": 0,
            "win_rate_pct": 0.0,
            "profit_factor": 0.0,
            "total_net_pnl": 0.0,
        }
    wins = [c for c in closed if float(c.get("net_pnl", 0)) > 0]
    losses = [c for c in closed if float(c.get("net_pnl", 0)) <= 0]
    gw = sum(float(c["net_pnl"]) for c in wins)
    gl = abs(sum(float(c["net_pnl"]) for c in losses))
    return {
        "total_calls": len(calls),
        "open_calls": len(open_calls),
        "closed_calls": len(closed),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(len(wins) / len(closed) * 100.0, 2),
        "profit_factor": round((gw / gl) if gl > 0 else (99.0 if gw > 0 else 0.0), 2),
        "total_net_pnl": round(gw - gl, 2),
    }


def scan_live_session(force: bool = False, max_symbols: int = 250) -> Dict[str, Any]:
    """
    Runs a live 15m PDH Sweep Short scan across top F&O stocks using Yahoo 5d/15m data.
    Logs new calls during 09:15-11:30 IST and updates open calls up to 15:15 IST.
    """
    global _LAST_SCAN_AT, _LAST_STATUS
    now = _now_ist()
    today_str = now.strftime("%Y-%m-%d")
    hhmm = now.strftime("%H:%M")

    # Skip weekends unless force=True
    if not force and now.weekday() >= 5:
        _LAST_STATUS = "weekend_paused"
        return get_report()

    fno_syms = _load_fno_symbols()[:max_symbols]
    tickers = [f"{s}.NS" for s in fno_syms]

    # Angel-first live screen: live quotes for the F&O list, exact Angel One 1m candles for
    # the names that traded past PDH/PDL (or hold an open call). Yahoo's 15m copy is delayed
    # and can drop bars, so it is only the fallback when Angel One is not connected.
    live_frames: Dict[str, Any] = {}
    live_quotes: Dict[str, Dict[str, Any]] = {}
    used_live = False
    try:
        with _LOCK:
            _h = _load_history()
            _open_syms = {c["symbol"] for c in (_h.get("calls") or []) if c.get("status") == "OPEN"}
        from backend_py.engine.strategy_live_tracker import _angel_live_scan_frames
        used_live, live_frames, live_quotes = _angel_live_scan_frames(
            today_str, fno_syms, open_syms=_open_syms, max_candidates=10,
            deadline=time.time() + 180.0)
    except Exception as exc:
        print(f"[PDHSweepLive] angel live screen error: {exc}")
        used_live = False

    raw = None
    if not used_live:
        try:
            raw = yf.download(tickers, period="5d", interval="15m", group_by="ticker", progress=False, threads=True)
        except Exception as exc:
            _LAST_STATUS = f"fetch_error: {exc}"
            return get_report()

    with _LOCK:
        hist = _load_history()
        calls = hist.get("calls", [])
        existing_today = {(c["date"], c["symbol"]) for c in calls if c.get("date") == today_str}
        latest_prices: Dict[str, Dict[str, float]] = {}

        for sym, tkr in zip(fno_syms, tickers):
            try:
                if used_live:
                    _df1 = live_frames.get(sym)
                    if _df1 is not None and not _df1.empty:
                        df = _df1.resample("15min", origin="start_day", offset="15min").agg({
                            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
                        }).dropna()
                        df["date"] = df.index.strftime("%Y-%m-%d")
                        df["time"] = df.index.strftime("%H:%M")
                    else:
                        _q = live_quotes.get(sym) or {}
                        _ltp = float(_q.get("ltp") or 0.0)
                        if _ltp > 0:
                            latest_prices[sym] = {"close": _ltp, "high": float(_q.get("high") or 0.0),
                                                   "low": float(_q.get("low") or 0.0), "date": today_str}
                        continue
                else:
                    df = raw[tkr].copy() if isinstance(raw.columns, pd.MultiIndex) and tkr in raw.columns.levels[0] else None
                    if df is None or df.empty:
                        continue
                    df.columns = [str(c).lower() for c in df.columns]
                    df = df[["open", "high", "low", "close", "volume"]].dropna()
                    if df.index.tz is not None:
                        df.index = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
                    df["date"] = df.index.strftime("%Y-%m-%d")
                    df["time"] = df.index.strftime("%H:%M")
                pc = df["close"].shift(1)
                tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
                df["atr14"] = tr.rolling(14).mean()
                df["vol20"] = df["volume"].rolling(20).mean().shift(1)

                # Latest session available in data (today if live, or latest trading day if force/after-hours)
                avail_dates = sorted(df["date"].unique())
                if len(avail_dates) < 2:
                    continue
                target_d = today_str if today_str in avail_dates else avail_dates[-1]
                prev_idx = avail_dates.index(target_d) - 1
                if prev_idx < 0:
                    continue
                prev_d = avail_dates[prev_idx]

                prev_df = df[df["date"] == prev_d]
                cur_df = df[df["date"] == target_d]
                if prev_df.empty or cur_df.empty:
                    continue

                pdh = float(prev_df["high"].max())
                latest_prices[sym] = {
                    "close": float(cur_df["close"].iloc[-1]),
                    "high": float(cur_df["high"].max()),
                    "low": float(cur_df["low"].min()),
                    "date": target_d,
                }

                # Look for 15m PDH Sweep Short inside 09:15 - 11:30 Killzone
                if (target_d, sym) in existing_today:
                    continue

                kz = cur_df[(cur_df["time"] >= "09:15") & (cur_df["time"] <= "11:30")]
                for idx, row in kz.iterrows():
                    o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                    atr = float(row["atr14"]) if math.isfinite(float(row["atr14"])) else 0.0
                    v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                    vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                    rng = h - l
                    if atr <= 0 or vr < 1.5 or rng <= 0:
                        continue
                    hi_wick = (h - max(o, c)) / rng
                    if h > pdh and c < pdh and hi_wick >= 0.50:
                        ep = c
                        sl = h + 0.5 * atr
                        risk_pct = (sl - ep) / ep
                        if 0.003 <= risk_pct <= 0.025:
                            tgt = ep - 2.0 * (sl - ep)
                            calls.append({
                                "id": f"{target_d}_{sym}",
                                "date": target_d,
                                "time": str(row["time"]),
                                "symbol": sym,
                                "side": "SHORT",
                                "is_fno": True,
                                "pdh": round(pdh, 2),
                                "sweep_high": round(h, 2),
                                "entry_price": round(ep, 2),
                                "stop_loss": round(sl, 2),
                                "target_2r": round(tgt, 2),
                                "rvol": round(vr, 2),
                                "upper_wick_pct": round(hi_wick * 100.0, 1),
                                "status": "OPEN",
                                "exit_price": None,
                                "exit_time": None,
                                "net_pnl": 0.0,
                                "created_at": now.isoformat(),
                            })
                            existing_today.add((target_d, sym))
                            break
            except Exception:
                continue

        # Update OPEN calls with live prices / 15:15 EOD square-off
        for c in calls:
            if c.get("status") != "OPEN":
                continue
            lp = latest_prices.get(c["symbol"])
            if not lp:
                continue
            ep = float(c["entry_price"])
            sl = float(c["stop_loss"])
            tgt = float(c["target_2r"])
            cur_px = lp["close"]
            if cur_px >= sl:
                ex, st = sl, "SL"
            elif cur_px <= tgt:
                ex, st = tgt, "TARGET"
            elif hhmm >= "15:15" or lp["date"] != today_str:
                ex, st = cur_px, "EOD_1515"
            else:
                c["ltp"] = round(cur_px, 2)
                ret = ((ep - cur_px) / ep) - MIS_COST
                c["net_pnl"] = round(ret * CAP_PER_TRADE, 2)
                continue

            ret = ((ep - ex) / ep) - MIS_COST
            c["exit_price"] = round(ex, 2)
            c["exit_time"] = hhmm if lp["date"] == today_str else "15:15"
            c["status"] = st
            c["net_pnl"] = round(ret * CAP_PER_TRADE, 2)

        _LAST_SCAN_AT = now.strftime("%Y-%m-%d %H:%M:%S IST")
        _LAST_STATUS = "ok"
        hist["calls"] = calls[-500:]  # keep latest 500 records
        hist["last_scan_at"] = _LAST_SCAN_AT
        hist["data_source"] = "ANGEL_ONE" if used_live else "YAHOO_FALLBACK"
        if hhmm >= "09:30":
            hist["last_930_report_at"] = f"{today_str} 09:30:00 IST"
        _save_history(hist)

    return get_report()


def get_report() -> Dict[str, Any]:
    with _LOCK:
        hist = _load_history()
    calls = hist.get("calls", [])
    today_str = _now_ist().strftime("%Y-%m-%d")
    today_calls = [c for c in calls if c.get("date") == today_str]
    return {
        "success": True,
        "strategy": "Liquidity Sweep V1 (15m PDH Sweep Short | 09:15–11:30 Killzone, Exit 15:15 IST / 2.0R)",
        "schedule": "Live 09:15–15:15 IST | Morning & History Report at 09:30 IST",
        "status": _LAST_STATUS,
        "data_source": hist.get("data_source"),
        "last_scan_at": hist.get("last_scan_at") or _LAST_SCAN_AT,
        "last_930_report_at": hist.get("last_930_report_at"),
        "today_date": today_str,
        "today_calls": today_calls,
        "history_calls": list(reversed(calls[-100:])),
        "summary": _compute_summary(calls),
    }


def start_background_loop() -> None:
    global _THREAD_STARTED
    if _THREAD_STARTED:
        return
    _THREAD_STARTED = True

    def _loop():
        while True:
            try:
                now = _now_ist()
                hhmm = now.strftime("%H:%M")
                if now.weekday() < 5 and "09:15" <= hhmm <= "15:20":
                    scan_live_session(force=False)
            except Exception as exc:
                print(f"[PDHSweepLive] loop error: {exc}")
            time.sleep(300)  # every 5 minutes during market hours

    t = threading.Thread(target=_loop, daemon=True, name="pdh-sweep-live-loop")
    t.start()
