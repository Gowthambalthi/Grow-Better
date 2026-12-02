"""
backend_py/engine/strategy_live_tracker.py
------------------------------------------
Unified Live Strategy Tracker & 10-Day Evaluation Engine.
Runs Liquidity Sweep Verified (15m PDH Sweep Short) + all verified strategies
from SAVED_CUSTOM_SCANNERS on live market data (09:15 - 15:15 IST), logs every
call into data/strategy_live_history.json, tracks live/EOD PnL, and builds a
10-day Strategy Leaderboard so weak/fake strategies can be pruned.
"""

import asyncio
import datetime
import json
import math
import os
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
import yfinance as yf

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
ROOT_DIR = Path(__file__).resolve().parent.parent.parent
HISTORY_PATH = ROOT_DIR / "data" / "strategy_live_history.json"
FNO_PATH = ROOT_DIR / "data" / "fno_underlyings.json"

MIS_COST = 0.0006       # 0.06% round-trip MIS intraday friction
DELIVERY_COST = 0.0028  # 0.28% round-trip NSE delivery friction
CAP_PER_TRADE = 100000.0

_LOCK = threading.Lock()
_THREAD_STARTED = False
_LAST_SCAN_AT: Optional[str] = None
_LAST_STATUS: str = "idle"


def _now_ist() -> datetime.datetime:
    return datetime.datetime.now(IST)


def _get_telegram_creds() -> tuple[str, str]:
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    cid = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not tok or not cid:
        try:
            from dotenv import load_dotenv
            load_dotenv(ROOT_DIR / ".env")
            tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
            cid = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
        except Exception:
            pass
    return tok, cid


def _send_telegram_message(text: str) -> bool:
    tok, cid = _get_telegram_creds()
    if not tok or not cid:
        return False
    try:
        url = f"https://api.telegram.org/bot{tok}/sendMessage"
        payload = json.dumps({"chat_id": cid, "text": text, "parse_mode": "HTML"}).encode("utf-8")
        req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=8) as resp:
            return 200 <= resp.status < 300
    except Exception as exc:
        print(f"[StrategyLiveTracker] Telegram send error: {exc}")
        return False


def _load_fno_symbols() -> List[str]:
    try:
        syms = json.loads(FNO_PATH.read_text(encoding="utf-8")).get("symbols", [])
        skip = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50", "NIFTYFPI"}
        return [str(s).upper() for s in syms if str(s).upper() not in skip]
    except Exception:
        return ["RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "SBIN", "TCS", "LT", "AXISBANK"]


def _load_universe_symbols() -> List[str]:
    uni_path = ROOT_DIR / "data" / "universe_filtered.json"
    try:
        u = json.loads(uni_path.read_text(encoding="utf-8"))
        stocks = u.get("stocks") or []
        syms = [str(s.get("symbol") or s).upper() if isinstance(s, dict) else str(s).upper() for s in stocks]
        if syms:
            return syms
    except Exception:
        pass
    return _load_fno_symbols()


def _calc_1m_orderflow(sub: pd.DataFrame) -> tuple[float, float, float]:
    if sub.empty:
        return 0.0, 0.0, 0.0
    bv = float(sub.loc[sub["close"] >= sub["open"], "volume"].sum())
    sv = float(sub.loc[sub["close"] < sub["open"], "volume"].sum())
    tv = bv + sv
    return (((bv - sv) / tv * 100.0) if tv > 0 else 0.0), bv, sv


def _get_15m_orderflow_context(df1: pd.DataFrame, df15: pd.DataFrame, ts: pd.Timestamp, lookback: int = 5) -> Dict[str, Any]:
    """Computes 1m Order Flow (Delta %, Buy/Sell Vol) for the 15m candle at ts AND the previous 2-5 15m candles (crossing session boundaries)."""
    td15 = pd.Timedelta(minutes=15)
    cur_sub = df1[(df1.index >= ts) & (df1.index < ts + td15)]
    cur_delta, bv, sv = _calc_1m_orderflow(cur_sub)

    prev_idx = df15[df15.index < ts].tail(lookback).index
    prev_deltas: List[float] = []
    for p_ts in prev_idx:
        p_sub = df1[(df1.index >= p_ts) & (df1.index < p_ts + td15)]
        p_d, _, _ = _calc_1m_orderflow(p_sub)
        prev_deltas.append(round(p_d, 1))

    prev_delta = prev_deltas[-1] if prev_deltas else 0.0
    return {
        "cur_delta": round(cur_delta, 1),
        "prev_delta": round(prev_delta, 1),
        "prev_deltas": prev_deltas,
        "shift": round(cur_delta - prev_delta, 1),
        "buy_vol": round(bv, 0),
        "sell_vol": round(sv, 0),
    }


def _load_history() -> Dict[str, Any]:
    if HISTORY_PATH.exists():
        try:
            data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "calls" in data:
                return data
        except Exception:
            pass
    today_str = _now_ist().strftime("%Y-%m-%d")
    return {
        "tracking_start_date": today_str,
        "calls": [],
        "last_scan_at": None,
        "last_930_report_at": None,
    }


def _save_history(data: Dict[str, Any]) -> None:
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")


class _FakeRequest:
    def __init__(self, payload: Dict[str, Any]):
        self._payload = payload

    async def json(self) -> Dict[str, Any]:
        return self._payload


def _strategy_meta_map() -> Dict[str, Dict[str, Any]]:
    """Canonical display metadata for Liquidity Sweep V1, 1 Hour Breakout V2, and all SAVED_CUSTOM_SCANNERS."""
    meta: Dict[str, Dict[str, Any]] = {
        "intraday_15m_pdh_sweep_short": {
            "id": "intraday_15m_pdh_sweep_short",
            "name": "Liquidity Sweep V1",
            "subtitle": "15m PDH Sweep Short (09:30–11:30, Long Wick >= 70%, 15m Vol >= ₹1Cr, 1.0R Target, 15:00 EOD)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.010,
        },
        "intraday_1h_big_trades_delta": {
            "id": "intraday_1h_big_trades_delta",
            "name": "1 Hour Breakout V2",
            "subtitle": "1H 10-Bar Breakout + Close > EMA20 + RVOL >= 1.8x (F&O, -1.2% SL / +2.2% Target, 15:15 EOD)",
            "category": "Intraday",
            "side": "LONG",
            "friction": MIS_COST,
            "sl_pct": 0.012,
            "tgt_pct": 0.022,
        },
    }
    try:
        from backend_py.engine.full_app_endpoints import SAVED_CUSTOM_SCANNERS, _preset_scanners
        for sc in SAVED_CUSTOM_SCANNERS + _preset_scanners():
            sid = str(sc.get("id") or "")
            if not sid or sid in meta:
                continue
            cat = str(sc.get("category") or "Swing Trade")
            is_intra = cat.lower() in ("intraday", "scalping")
            meta[sid] = {
                "id": sid,
                "name": str(sc.get("name") or sid),
                "subtitle": str(sc.get("description") or ""),
                "category": cat,
                "side": "LONG",
                "friction": MIS_COST if is_intra else DELIVERY_COST,
                "sl_pct": 0.015 if is_intra else 0.050,
                "tgt_pct": 0.030 if is_intra else 0.100,
            }
    except Exception as exc:
        print(f"[StrategyLiveTracker] SAVED_CUSTOM_SCANNERS load warning: {exc}")
    return meta


_1M_CANDLE_CACHE: Dict[str, tuple[float, pd.DataFrame]] = {}
_1M_FAIL_CACHE: Dict[str, float] = {}


def _fetch_angel_1m_df(sym: str, target_d: str) -> Optional[pd.DataFrame]:
    """Fetches exact real-time NSE 1m candles from Angel One SmartAPI with 120s cache & 180s error backoff."""
    now_ts = time.time()
    cache_key = f"{sym}_{target_d}"
    cached = _1M_CANDLE_CACHE.get(cache_key)
    if cached and (now_ts - cached[0]) < 120.0:
        return cached[1]
    fail_ts = _1M_FAIL_CACHE.get(cache_key)
    if fail_ts and (now_ts - fail_ts) < 180.0:
        return None
    try:
        from backend_py.engine.angel_engine import angel_engine
        if not angel_engine.is_connected():
            angel_engine.authenticate()
        if not angel_engine.is_connected():
            return None
        d_end = datetime.date.fromisoformat(target_d)
        d_start = d_end - datetime.timedelta(days=6)
        bars = angel_engine.get_historical_candles(
            sym,
            from_date=f"{d_start.isoformat()} 09:15",
            to_date=f"{target_d} 15:30",
            interval="1m",
        )
        if not bars or len(bars) < 50:
            _1M_FAIL_CACHE[cache_key] = now_ts
            return None
        df1 = pd.DataFrame(bars)
        df1["dt"] = pd.to_datetime(df1["date"])
        if df1["dt"].dt.tz is not None:
            df1["dt"] = df1["dt"].dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
        df1 = df1.set_index("dt")[["open", "high", "low", "close", "volume"]].astype(float).sort_index()
        _1M_CANDLE_CACHE[cache_key] = (now_ts, df1)
        return df1
    except Exception:
        _1M_FAIL_CACHE[cache_key] = now_ts
        return None


def _scan_intraday_15m_strategies(today_str: str, existing_keys: set) -> tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Scans all 1,006 NSE symbols, upgrading candidate & open symbols to exact real-time Angel One 1m NSE candles."""
    uni_syms = _load_universe_symbols()
    fno_set = set(_load_fno_symbols())
    new_calls: List[Dict[str, Any]] = []
    latest_prices: Dict[str, Dict[str, Any]] = {}
    now_iso = _now_ist().isoformat()

    try:
        from backend_py.engine.angel_engine import angel_engine
        angel_ok = angel_engine.is_connected() or angel_engine.authenticate()
    except Exception:
        angel_ok = False

    batch_size = 200
    for b in range(0, len(uni_syms), batch_size):
        chunk = uni_syms[b:b + batch_size]
        tickers = [f"{s}.NS" for s in chunk]
        try:
            raw = yf.download(tickers, period="5d", interval="1m", group_by="ticker", progress=False, threads=True)
        except Exception as exc:
            print(f"[StrategyLiveTracker] 1m yf.download batch error: {exc}")
            continue

        for sym, tkr in zip(chunk, tickers):
            try:
                df1 = raw[tkr].copy() if isinstance(raw.columns, pd.MultiIndex) and tkr in raw.columns.levels[0] else None
                if df1 is None or df1.empty:
                    continue
                df1.columns = [str(c).lower() for c in df1.columns]
                df1 = df1[["open", "high", "low", "close", "volume"]].dropna()
                if df1.index.tz is not None:
                    df1.index = df1.index.tz_convert("Asia/Kolkata").tz_localize(None)

                df = df1.resample("15min", origin="start_day", offset="15min").agg({
                    "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
                }).dropna()
                df["date"] = df.index.strftime("%Y-%m-%d")
                df["time"] = df.index.strftime("%H:%M")
                pc = df["close"].shift(1)
                tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
                df["atr14"] = tr.rolling(14).mean()
                df["vol20"] = df["volume"].rolling(20).mean().shift(1)
                df["high40"] = df["high"].rolling(40).max().shift(1)
                df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()

                df1["date"] = df1.index.strftime("%Y-%m-%d")
                df1["mins"] = df1.index.hour * 60 + df1.index.minute

                avail_dates = sorted(df["date"].unique())
                if len(avail_dates) < 2:
                    continue
                target_d = today_str if today_str in avail_dates else avail_dates[-1]
                prev_idx = avail_dates.index(target_d) - 1
                if prev_idx < 0:
                    continue
                prev_df = df[df["date"] == avail_dates[prev_idx]]
                cur_df = df[df["date"] == target_d]
                d1_cur = df1[df1["date"] == target_d]
                if prev_df.empty or cur_df.empty or d1_cur.empty:
                    continue

                is_fno = sym in fno_set
                pdh = float(prev_df["high"].max())
                pdl = float(prev_df["low"].min())
                data_src = "YAHOO_FALLBACK"

                # Quick pre-check: only upgrade to Angel One 1m NSE candles if this symbol passes the full 15m sweep pre-filter
                # (keeps Angel One API calls to ~10 per scan, avoiding rate-limits across 1,006 stocks)
                kz_chk = cur_df[(cur_df["time"] >= "09:30") & (cur_df["time"] <= "11:30")]
                req_vr_pdh = 1.5 if is_fno else 2.0
                req_vr_pdl = 1.3 if is_fno else 1.8

                has_pdh_cand = False
                cand_h = kz_chk[(kz_chk["high"] > pdh) & (kz_chk["close"] < pdh)]
                if not cand_h.empty:
                    rng_h = (cand_h["high"] - cand_h["low"]).replace(0, np.nan)
                    wick_h = (cand_h["high"] - np.maximum(cand_h["open"], cand_h["close"])) / rng_h
                    rv_h = cand_h["volume"] / cand_h["vol20"].replace(0, np.nan)
                    has_pdh_cand = bool(((wick_h >= 0.65) & (rv_h >= req_vr_pdh * 0.9)).any())

                if angel_ok and has_pdh_cand:
                    a_df1 = _fetch_angel_1m_df(sym, target_d)
                    if a_df1 is not None and not a_df1.empty:
                        df1 = a_df1
                        df = df1.resample("15min", origin="start_day", offset="15min").agg({
                            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
                        }).dropna()
                        df["date"] = df.index.strftime("%Y-%m-%d")
                        df["time"] = df.index.strftime("%H:%M")
                        pc = df["close"].shift(1)
                        tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
                        df["atr14"] = tr.rolling(14).mean()
                        df["vol20"] = df["volume"].rolling(20).mean().shift(1)
                        df["high40"] = df["high"].rolling(40).max().shift(1)
                        df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()
                        df1["date"] = df1.index.strftime("%Y-%m-%d")
                        df1["mins"] = df1.index.hour * 60 + df1.index.minute
                        avail_dates = sorted(df["date"].unique())
                        if len(avail_dates) >= 2 and target_d in avail_dates:
                            p_i = avail_dates.index(target_d) - 1
                            if p_i >= 0:
                                prev_df = df[df["date"] == avail_dates[p_i]]
                                cur_df = df[df["date"] == target_d]
                                d1_cur = df1[df1["date"] == target_d]
                                pdh = float(prev_df["high"].max())
                                pdl = float(prev_df["low"].min())
                                data_src = "ANGEL_ONE"
                        time.sleep(0.35)

                latest_prices[sym] = {
                    "close": float(cur_df["close"].iloc[-1]),
                    "high": float(cur_df["high"].max()),
                    "low": float(cur_df["low"].min()),
                    "date": target_d,
                    "bars": [
                        {
                            "time": str(r["time"]),
                            "high": float(r["high"]),
                            "low": float(r["low"]),
                            "close": float(r["close"]),
                        }
                        for _, r in cur_df.iterrows()
                    ],
                }

                kz = cur_df[(cur_df["time"] >= "09:15") & (cur_df["time"] <= "11:30")]

                # 1) Liquidity Sweep V1 (15m PDH Sweep Short: 09:30-11:30, Wick >= 70%, 1.0R Target, 15:00 EOD)
                kz_v1 = cur_df[(cur_df["time"] >= "09:30") & (cur_df["time"] <= "11:30")]
                req_vr_pdh = 1.5 if is_fno else 2.0
                if (target_d, "intraday_15m_pdh_sweep_short", sym) not in existing_keys:
                    for ts, row in kz_v1.iterrows():
                        o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                        atr = float(row["atr14"]) if math.isfinite(float(row["atr14"])) else 0.0
                        v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                        vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                        rng = h - l
                        if atr <= 0 or vr < req_vr_pdh or rng <= 0 or (c * v) < 10_000_000:
                            continue
                        hi_wick = (h - max(o, c)) / rng
                        if h > pdh and c < pdh and hi_wick >= 0.70:
                            t_str = str(row["time"])
                            of_ctx = _get_15m_orderflow_context(df1, df, ts, lookback=5)
                            cur_delta = of_ctx["cur_delta"]
                            prev_delta = of_ctx["prev_delta"]
                            shift = of_ctx["shift"]
                            ep = c
                            sl = h + 0.5 * atr
                            rp = (sl - ep) / ep
                            if 0.003 <= rp <= 0.025:
                                tgt = ep - 2.0 * (sl - ep)  # 2.0R target
                                seq_str = ", ".join(f"{x:+.0f}%" for x in of_ctx["prev_deltas"][-3:])
                                new_calls.append({
                                    "id": f"{target_d}_intraday_15m_pdh_sweep_short_{sym}",
                                    "date": target_d,
                                    "time": t_str,
                                    "strategy_id": "intraday_15m_pdh_sweep_short",
                                    "strategy_name": "Liquidity Sweep V1",
                                    "category": "Intraday",
                                    "symbol": sym,
                                    "is_fno": is_fno,
                                    "side": "SHORT",
                                    "entry_price": round(ep, 2),
                                    "stop_loss": round(sl, 2),
                                    "target_price": round(tgt, 2),
                                    "rvol": round(vr, 2),
                                    "delta_pct": cur_delta,
                                    "prev_delta_pct": prev_delta,
                                    "prev_deltas": of_ctx["prev_deltas"],
                                    "buy_vol": of_ctx["buy_vol"],
                                    "sell_vol": of_ctx["sell_vol"],
                                    "reason": f"Swept PDH {pdh:.2f} (Wick {hi_wick*100:.0f}%) | Prev3: [{seq_str}] -> Sweep: {cur_delta:+.1f}% | RVOL {vr:.1f}x",
                                    "status": "OPEN",
                                    "ltp": round(ep, 2),
                                    "exit_price": None,
                                    "exit_time": None,
                                    "net_pnl": 0.0,
                                    "return_pct": 0.0,
                                    "friction": MIS_COST,
                                    "data_source": data_src,
                                    "created_at": now_iso,
                                })
                                existing_keys.add((target_d, "intraday_15m_pdh_sweep_short", sym))
                                break

                # 2) 1H Big Trades Breakout (F&O focus to keep signal quality high)
                if is_fno and (target_d, "intraday_1h_big_trades_delta", sym) not in existing_keys:
                    bo_win = cur_df[(cur_df["time"] >= "09:30") & (cur_df["time"] <= "13:30")]
                    for _, row in bo_win.iterrows():
                        c = float(row["close"])
                        v = float(row["volume"])
                        h40 = float(row["high40"]) if math.isfinite(float(row["high40"])) else 0.0
                        ema20 = float(row["ema20"]) if math.isfinite(float(row["ema20"])) else 0.0
                        v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                        vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                        if h40 > 0 and c > h40 and c > ema20 and vr >= 1.8:
                            ep = c
                            sl = round(ep * 0.988, 2)
                            tgt = round(ep * 1.022, 2)
                            new_calls.append({
                                "id": f"{target_d}_intraday_1h_big_trades_delta_{sym}",
                                "date": target_d,
                                "time": str(row["time"]),
                                "strategy_id": "intraday_1h_big_trades_delta",
                                "strategy_name": "1 Hour Breakout V2",
                                "category": "Intraday",
                                "symbol": sym,
                                "is_fno": is_fno,
                                "side": "LONG",
                                "entry_price": round(ep, 2),
                                "stop_loss": sl,
                                "target_price": tgt,
                                "rvol": round(vr, 2),
                                "reason": f"10H High Breakout > {h40:.2f} (RVOL {vr:.1f}x)",
                                "status": "OPEN",
                                "ltp": round(ep, 2),
                                "exit_price": None,
                                "exit_time": None,
                                "net_pnl": 0.0,
                                "return_pct": 0.0,
                                "friction": MIS_COST,
                                "created_at": now_iso,
                            })
                            existing_keys.add((target_d, "intraday_1h_big_trades_delta", sym))
                            break
            except Exception:
                continue

    return new_calls, latest_prices


async def _scan_custom_scanner_strategies_async(today_str: str, existing_keys: set, latest_prices: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Evaluates all remaining SAVED_CUSTOM_SCANNERS strategies on live MarketEngine data."""
    new_calls: List[Dict[str, Any]] = []
    meta_map = _strategy_meta_map()
    skip_ids = {"intraday_15m_pdh_sweep_short", "intraday_1h_big_trades_delta"}
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    now_iso = now.isoformat()

    try:
        from backend_py.engine.full_app_endpoints import SAVED_CUSTOM_SCANNERS, _preset_scanners, api_run_custom_scanner
    except Exception as exc:
        print(f"[StrategyLiveTracker] import full_app_endpoints failed: {exc}")
        return new_calls

    for sc in SAVED_CUSTOM_SCANNERS + _preset_scanners():
        sid = str(sc.get("id"))
        if sid in skip_ids:
            continue
        meta = meta_map.get(sid)
        if not meta:
            continue
        is_intra_cat = str(meta.get("category", "")).lower() in ("intraday", "scalping")
        limit_n = 5 if is_intra_cat else 3
        try:
            res = await api_run_custom_scanner(_FakeRequest({
                "templateId": sid,
                "runMode": "template",
                "page": 1,
                "pageSize": limit_n,
                "sortBy": "volume_ratio",
                "sortDir": "DESC",
            }))
            rows = res.get("results", []) if isinstance(res, dict) else []
            for r in rows[:limit_n]:
                sym = str(r.get("symbol") or "").upper()
                if not sym or (today_str, sid, sym) in existing_keys:
                    continue
                ep = float(r.get("price") or r.get("close") or 0.0)
                if sym in latest_prices and latest_prices[sym].get("close"):
                    ep = float(latest_prices[sym]["close"])
                if ep <= 0:
                    continue
                sl = round(ep * (1.0 - meta["sl_pct"]), 2)
                tgt = round(ep * (1.0 + meta["tgt_pct"]), 2)
                vr = float(r.get("volumeRatio") or r.get("rvol") or 1.0)
                chg = float(r.get("changePercent") or 0.0)
                new_calls.append({
                    "id": f"{today_str}_{sid}_{sym}",
                    "date": today_str,
                    "time": hhmm if hhmm <= "15:30" else "15:15",
                    "strategy_id": sid,
                    "strategy_name": meta["name"],
                    "category": meta["category"],
                    "symbol": sym,
                    "side": meta["side"],
                    "entry_price": round(ep, 2),
                    "stop_loss": sl,
                    "target_price": tgt,
                    "rvol": round(vr, 2),
                    "reason": f"Live Scanner Match (Chg {chg:+.2f}%, RVOL {vr:.1f}x)",
                    "status": "OPEN",
                    "ltp": round(ep, 2),
                    "exit_price": None,
                    "exit_time": None,
                    "net_pnl": 0.0,
                    "return_pct": 0.0,
                    "friction": meta["friction"],
                    "created_at": now_iso,
                })
                existing_keys.add((today_str, sid, sym))
        except Exception as exc:
            print(f"[StrategyLiveTracker] strategy {sid} error: {exc}")
            continue

    return new_calls


def _fetch_missing_ltps(symbols: List[str]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    if not symbols:
        return out
    try:
        from backend_py.engine.angel_engine import angel_engine
        if angel_engine.is_connected() or angel_engine.authenticate():
            aq = angel_engine.get_quotes(symbols)
            for s, q in aq.items():
                if q and q.get("ltp"):
                    out[s] = float(q["ltp"])
    except Exception:
        pass
    try:
        from backend_py.engine.market_engine import market_engine
        angel_pool = getattr(market_engine, "angel_quotes", {})
        for s in symbols:
            if s in out:
                continue
            if s in angel_pool and angel_pool[s].get("ltp"):
                out[s] = float(angel_pool[s]["ltp"])
            elif s in market_engine.stock_metrics and market_engine.stock_metrics[s].get("price"):
                out[s] = float(market_engine.stock_metrics[s]["price"])
    except Exception:
        pass
    missing = [s for s in symbols if s not in out]
    if missing:
        try:
            tkrs = [f"{s}.NS" for s in missing[:60]]
            raw = yf.download(tkrs, period="2d", interval="1d", group_by="ticker", progress=False, threads=True)
            for s, t in zip(missing[:60], tkrs):
                try:
                    df = raw[t] if isinstance(raw.columns, pd.MultiIndex) and t in raw.columns.levels[0] else raw
                    if df is not None and not df.empty:
                        out[s] = float(df["Close"].dropna().iloc[-1])
                except Exception:
                    continue
        except Exception:
            pass
    return out


def scan_all_strategies(force: bool = False) -> Dict[str, Any]:
    """Runs all strategies on live data, updates OPEN calls, and persists 10-day history."""
    global _LAST_SCAN_AT, _LAST_STATUS
    now = _now_ist()
    today_str = now.strftime("%Y-%m-%d")
    hhmm = now.strftime("%H:%M")

    if not force and now.weekday() >= 5:
        _LAST_STATUS = "weekend_paused"
        return get_strategy_history_report()

    with _LOCK:
        hist = _load_history()
        calls: List[Dict[str, Any]] = hist.get("calls", [])
        existing_keys = {(c.get("date"), c.get("strategy_id"), c.get("symbol")) for c in calls}

    # 1) Intraday Liquidity Sweep V1 & 1 Hour Breakout V2 live scan
    intra_calls, latest_prices = _scan_intraday_15m_strategies(today_str, existing_keys)
    # 2) All other SAVED_CUSTOM_SCANNERS strategies on live MarketEngine data
    other_calls: List[Dict[str, Any]] = []
    try:
        other_calls = asyncio.run(_scan_custom_scanner_strategies_async(today_str, existing_keys, latest_prices))
    except RuntimeError:
        _loop = asyncio.new_event_loop()
        try:
            other_calls = _loop.run_until_complete(_scan_custom_scanner_strategies_async(today_str, existing_keys, latest_prices))
        finally:
            _loop.close()
    except Exception as exc:
        print(f"[StrategyLiveTracker] custom scanner scan error: {exc}")
    all_new = intra_calls + other_calls

    with _LOCK:
        hist = _load_history()
        calls = hist.get("calls", [])
        seen_ids = {c.get("id") for c in calls}
        for nc in all_new:
            if nc["id"] not in seen_ids:
                calls.append(nc)
                seen_ids.add(nc["id"])
                # Send live Telegram alert for Liquidity Sweep V1 during market hours
                if nc.get("strategy_id") == "intraday_15m_pdh_sweep_short" and not nc.get("tg_notified") and "09:15" <= hhmm <= "15:25":
                    seg = "F&O" if nc.get("is_fno") else "MIS Cash"
                    msg = (
                        f"🎯 <b>LIQUIDITY SWEEP V1 — LIVE CALL</b>\n"
                        f"<b>{nc['symbol']}</b> ({seg}) | <b>SHORT</b> @ {nc['time']} IST\n"
                        f"Entry: ₹{nc['entry_price']} | SL: ₹{nc['stop_loss']} | Target 2R: ₹{nc['target_price']}\n"
                        f"1m Order Flow: Sweep <b>{nc.get('delta_pct', 0):+.1f}%</b> | Prev1 <b>{nc.get('prev_delta_pct', 0):+.1f}%</b> | RVOL {nc.get('rvol', 0)}x"
                    )
                    if _send_telegram_message(msg):
                        nc["tg_notified"] = True

        # Update OPEN calls with latest LTP & check SL / Target / 15:15 EOD
        open_syms = list({c["symbol"] for c in calls if c.get("status") == "OPEN" and c["symbol"] not in latest_prices})
        extra_ltps = _fetch_missing_ltps(open_syms)

        for c in calls:
            is_today_intraday = (c.get("date") == today_str and c.get("category") == "Intraday")
            if c.get("status") != "OPEN" and not (force and is_today_intraday):
                continue
            sym = c["symbol"]
            lp = latest_prices.get(sym)
            cur_px = lp["close"] if lp else extra_ltps.get(sym)
            if not cur_px or cur_px <= 0:
                continue

            ep = float(c["entry_price"])
            sl = float(c["stop_loss"])
            tgt = float(c["target_price"])
            fric = float(c.get("friction", MIS_COST))
            is_short = c.get("side") == "SHORT"
            is_intraday = c.get("category") == "Intraday"

            ex, st, ex_time = None, None, None

            # Walk actual 15m bars chronologically for intraday calls so intraday SL/Target hits are never missed
            if is_intraday and lp and lp.get("bars"):
                entry_t = str(c.get("time") or "09:15")
                eod_limit = "15:00" if c.get("strategy_id") == "intraday_15m_pdh_sweep_short" else "15:15"
                last_valid_bar = None
                for b in lp["bars"]:
                    if b["time"] <= entry_t:
                        continue
                    if b["time"] > eod_limit:
                        break
                    last_valid_bar = b
                    if is_short:
                        if b["high"] >= sl:
                            ex, st, ex_time = sl, "SL", b["time"]
                            break
                        if b["low"] <= tgt:
                            ex, st, ex_time = tgt, "TARGET", b["time"]
                            break
                    else:
                        if b["low"] <= sl:
                            ex, st, ex_time = sl, "SL", b["time"]
                            break
                        if b["high"] >= tgt:
                            ex, st, ex_time = tgt, "TARGET", b["time"]
                            break
                if st is None and (hhmm >= eod_limit or lp.get("date") != today_str) and last_valid_bar is not None:
                    ex, st, ex_time = float(last_valid_bar["close"]), "EOD_1515", str(last_valid_bar["time"])
            else:
                hit_sl = (cur_px >= sl) if is_short else (cur_px <= sl)
                hit_tgt = (cur_px <= tgt) if is_short else (cur_px >= tgt)
                if hit_sl:
                    ex, st = sl, "SL"
                elif hit_tgt:
                    ex, st = tgt, "TARGET"
                elif is_intraday and (hhmm >= "15:15" or (lp and lp.get("date") != today_str)):
                    ex, st = cur_px, "EOD_1515"

            if st is None:
                c["ltp"] = round(cur_px, 2)
                raw_ret = ((ep - cur_px) / ep) if is_short else ((cur_px - ep) / ep)
                net_ret = raw_ret - (fric if is_intraday else 0.0)
                c["return_pct"] = round(net_ret * 100.0, 2)
                c["net_pnl"] = round(net_ret * CAP_PER_TRADE, 2)
                continue

            raw_ret = ((ep - ex) / ep) if is_short else ((ex - ep) / ep)
            net_ret = raw_ret - fric
            c["ltp"] = round(cur_px, 2)
            c["exit_price"] = round(ex, 2)
            c["exit_time"] = ex_time or (hhmm if (not lp or lp.get("date") == today_str) else "15:15")
            c["status"] = st
            c["return_pct"] = round(net_ret * 100.0, 2)
            c["net_pnl"] = round(net_ret * CAP_PER_TRADE, 2)

        _LAST_SCAN_AT = now.strftime("%Y-%m-%d %H:%M:%S IST")
        _LAST_STATUS = "ok"
        hist["calls"] = calls[-2500:]
        hist["last_scan_at"] = _LAST_SCAN_AT
        if hhmm >= "09:30":
            hist["last_930_report_at"] = f"{today_str} 09:30:00 IST"
        if not hist.get("tracking_start_date"):
            hist["tracking_start_date"] = today_str
        _save_history(hist)

    return get_strategy_history_report()


def _build_leaderboard(calls: List[Dict[str, Any]], today_str: str) -> List[Dict[str, Any]]:
    meta_map = _strategy_meta_map()
    by_sid: Dict[str, List[Dict[str, Any]]] = {sid: [] for sid in meta_map}
    for c in calls:
        sid = str(c.get("strategy_id"))
        by_sid.setdefault(sid, []).append(c)

    board: List[Dict[str, Any]] = []
    for sid, scalls in by_sid.items():
        meta = meta_map.get(sid, {"name": sid, "category": "Intraday", "side": "LONG", "subtitle": ""})
        today_c = [c for c in scalls if c.get("date") == today_str]
        closed = [c for c in scalls if c.get("status") in ("TARGET", "SL", "EOD_1515", "CLOSED")]
        open_c = [c for c in scalls if c.get("status") == "OPEN"]
        eval_pool = scalls
        wins = [c for c in eval_pool if float(c.get("net_pnl", 0)) > 0]
        losses = [c for c in eval_pool if float(c.get("net_pnl", 0)) < 0]
        gw = sum(float(c.get("net_pnl", 0)) for c in wins)
        gl = abs(sum(float(c.get("net_pnl", 0)) for c in losses))
        net_pnl = round(sum(float(c.get("net_pnl", 0)) for c in scalls), 2)
        pf = round((gw / gl) if gl > 0 else (99.0 if gw > 0 else 0.0), 2)
        wr = round((len(wins) / len(eval_pool) * 100.0), 1) if eval_pool else 0.0
        avg_ret = round(sum(float(c.get("return_pct", 0)) for c in eval_pool) / len(eval_pool), 2) if eval_pool else 0.0

        if len(eval_pool) >= 2 and pf >= 1.15 and net_pnl > 0:
            verdict = "ACTING GOOD"
        elif len(closed) >= 3 and pf < 0.90:
            verdict = "UNDERPERFORMING"
        else:
            verdict = "TRACKING"

        try:
            from backend_py.engine.full_app_endpoints import _preset_metrics
            _bt_map = _preset_metrics()
        except Exception:
            _bt_map = {}
        bt = _bt_map.get(sid) or {}

        board.append({
            "strategy_id": sid,
            "strategy_name": meta["name"],
            "subtitle": meta.get("subtitle", ""),
            "category": meta.get("category", "Intraday"),
            "side": meta.get("side", "LONG"),
            "total_calls": len(scalls),
            "today_calls": len(today_c),
            "open_calls": len(open_c),
            "closed_calls": len(closed),
            "wins": len(wins),
            "losses": len(losses),
            "win_rate_pct": wr,
            "profit_factor": pf,
            "total_net_pnl": net_pnl,
            "avg_return_pct": avg_ret,
            "bt_return_pct": bt.get("total_return_pct"),
            "bt_profit_factor": bt.get("profit_factor"),
            "bt_win_rate": bt.get("win_rate"),
            "bt_trades": bt.get("total_trades"),
            "verdict": verdict,
        })

    # Put Liquidity Sweep Verified first, then sort by total_net_pnl desc
    board.sort(key=lambda x: (0 if x["strategy_id"] == "intraday_15m_pdh_sweep_short" else 1, -x["total_net_pnl"], -x["total_calls"]))
    return board


def send_1530_telegram_report(force: bool = False) -> Dict[str, Any]:
    """Sends the 3:30 PM IST daily performance summary for Liquidity Sweep V1 to Telegram."""
    now = _now_ist()
    today_str = now.strftime("%Y-%m-%d")
    with _LOCK:
        hist = _load_history()
        if not force and hist.get("last_1530_report_date") == today_str:
            return {"success": True, "sent": False, "reason": "already_sent_today"}
        calls = [c for c in hist.get("calls", []) if c.get("date") == today_str and c.get("strategy_id") == "intraday_15m_pdh_sweep_short"]

    wins = [c for c in calls if float(c.get("net_pnl", 0)) > 0]
    losses = [c for c in calls if float(c.get("net_pnl", 0)) <= 0]
    net_pnl = sum(float(c.get("net_pnl", 0)) for c in calls)
    wr = round((len(wins) / len(calls) * 100.0), 1) if calls else 0.0

    lines = [
        f"📊 <b>LIQUIDITY SWEEP V1 — 3:30 PM EOD REPORT ({today_str})</b>",
        f"Total Calls: <b>{len(calls)}</b> | Wins: <b>{len(wins)}</b> | Losses: <b>{len(losses)}</b> | WR: <b>{wr}%</b>",
        f"Total Net PnL (₹1L/trade): <b>{'+' if net_pnl >= 0 else '-'}₹{abs(net_pnl):,.2f}</b>",
        "",
    ]
    for c in calls[:15]:
        pnl = float(c.get("net_pnl", 0))
        sign = "+" if pnl >= 0 else "-"
        lines.append(
            f"• <b>{c['symbol']}</b> ({c.get('status')}) {sign}₹{abs(pnl):,.0f} | Sweep {c.get('delta_pct', 0):+.1f}% (Prev1 {c.get('prev_delta_pct', 0):+.1f}%)"
        )
    if not calls:
        lines.append("No Liquidity Sweep V1 setups triggered today.")

    sent = _send_telegram_message("\n".join(lines))
    if sent:
        with _LOCK:
            hist = _load_history()
            hist["last_1530_report_date"] = today_str
            _save_history(hist)
    return {"success": True, "sent": sent, "calls_count": len(calls), "net_pnl": round(net_pnl, 2)}


_LTP_REFRESH_TS: float = 0.0
_LTP_REFRESH_CACHE: Dict[str, float] = {}


def _refresh_open_ltps_live(calls: List[Dict[str, Any]]) -> None:
    """Refreshes OPEN calls from in-memory MarketEngine quotes (<2ms) with a 15s-throttled Angel One fallback."""
    global _LTP_REFRESH_TS, _LTP_REFRESH_CACHE
    open_syms = list({c["symbol"] for c in calls if c.get("status") == "OPEN" and c.get("symbol")})
    if not open_syms:
        return
    quotes: Dict[str, float] = {}
    try:
        from backend_py.engine.market_engine import market_engine
        aq = getattr(market_engine, "angel_quotes", {}) or {}
        sm = getattr(market_engine, "stock_metrics", {}) or {}
        for s in open_syms:
            if s in aq and aq[s].get("ltp"):
                quotes[s] = float(aq[s]["ltp"])
            elif s in sm and sm[s].get("price"):
                quotes[s] = float(sm[s]["price"])
    except Exception:
        pass

    missing = [s for s in open_syms if s not in quotes]
    now_ts = time.time()
    if missing and (now_ts - _LTP_REFRESH_TS) > 15.0:
        _LTP_REFRESH_TS = now_ts
        try:
            from backend_py.engine.angel_engine import angel_engine
            if angel_engine.is_connected() or angel_engine.authenticate():
                fetched = angel_engine.get_quotes(missing[:50], max_age_seconds=15.0)
                for s, q in (fetched or {}).items():
                    if q and q.get("ltp"):
                        _LTP_REFRESH_CACHE[s] = float(q["ltp"])
        except Exception:
            pass
    for s in missing:
        if s in _LTP_REFRESH_CACHE:
            quotes[s] = _LTP_REFRESH_CACHE[s]

    try:
        for c in calls:
            if c.get("status") != "OPEN":
                continue
            cur_px = quotes.get(c["symbol"])
            if not cur_px or cur_px <= 0:
                continue
            ep = float(c["entry_price"])
            fric = float(c.get("friction", MIS_COST))
            is_short = c.get("side") == "SHORT"
            raw_ret = ((ep - cur_px) / ep) if is_short else ((cur_px - ep) / ep)
            net_ret = raw_ret - fric
            c["ltp"] = round(cur_px, 2)
            c["return_pct"] = round(net_ret * 100.0, 2)
            c["net_pnl"] = round(net_ret * CAP_PER_TRADE, 2)
    except Exception:
        pass


def get_strategy_history_report(strategy_id: Optional[str] = None) -> Dict[str, Any]:
    with _LOCK:
        hist = _load_history()
    calls = hist.get("calls", [])
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    if now.weekday() < 5 and "09:15" <= hhmm <= "15:35":
        _refresh_open_ltps_live(calls)
    today_str = now.strftime("%Y-%m-%d")
    start_str = hist.get("tracking_start_date") or today_str
    try:
        d0 = datetime.date.fromisoformat(start_str)
        days_elapsed = max(1, (now.date() - d0).days + 1)
    except Exception:
        days_elapsed = 1

    filtered = [c for c in calls if not strategy_id or c.get("strategy_id") == strategy_id]
    today_calls = [c for c in filtered if c.get("date") == today_str]
    eval_pool = filtered
    wins = [c for c in eval_pool if float(c.get("net_pnl", 0)) > 0]
    losses = [c for c in eval_pool if float(c.get("net_pnl", 0)) < 0]
    gw = sum(float(c.get("net_pnl", 0)) for c in wins)
    gl = abs(sum(float(c.get("net_pnl", 0)) for c in losses))

    tok, cid = _get_telegram_creds()
    return {
        "success": True,
        "status": _LAST_STATUS,
        "telegram_connected": bool(tok and cid),
        "today_date": today_str,
        "tracking_start_date": start_str,
        "evaluation_window_days": 10,
        "days_elapsed": days_elapsed,
        "last_scan_at": hist.get("last_scan_at") or _LAST_SCAN_AT,
        "last_930_report_at": hist.get("last_930_report_at"),
        "last_1530_report_date": hist.get("last_1530_report_date"),
        "summary": {
            "total_calls": len(filtered),
            "today_calls": len(today_calls),
            "open_calls": sum(1 for c in filtered if c.get("status") == "OPEN"),
            "closed_calls": sum(1 for c in filtered if c.get("status") != "OPEN"),
            "win_rate_pct": round(len(wins) / len(eval_pool) * 100.0, 1) if eval_pool else 0.0,
            "profit_factor": round((gw / gl) if gl > 0 else (99.0 if gw > 0 else 0.0), 2),
            "total_net_pnl": round(sum(float(c.get("net_pnl", 0)) for c in filtered), 2),
        },
        "today_calls": list(reversed(today_calls)),
        "history_calls": list(reversed(filtered[-500:])),
        "leaderboard": _build_leaderboard(calls, today_str),
    }


def start_background_loop() -> None:
    global _THREAD_STARTED
    if _THREAD_STARTED:
        return
    _THREAD_STARTED = True

    def _loop():
        # Initial scan after server warms up (~15s) so today's calls & history are ready immediately
        time.sleep(15)
        try:
            scan_all_strategies(force=True)
        except Exception as exc:
            print(f"[StrategyLiveTracker] initial scan error: {exc}")

        while True:
            try:
                now = _now_ist()
                hhmm = now.strftime("%H:%M")
                if now.weekday() < 5 and "09:15" <= hhmm <= "15:35":
                    scan_all_strategies(force=False)
                if now.weekday() < 5 and hhmm >= "15:30":
                    send_1530_telegram_report(force=False)
            except Exception as exc:
                print(f"[StrategyLiveTracker] loop error: {exc}")
            time.sleep(180)

    t = threading.Thread(target=_loop, daemon=True, name="strategy-live-tracker-loop")
    t.start()
