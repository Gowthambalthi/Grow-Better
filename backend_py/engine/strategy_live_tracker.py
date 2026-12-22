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
import re
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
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


_TG_TITLES = {
    "intraday_15m_pdh_sweep_short": "LIQUIDITY SWEEP V1",
    "intraday_5m_pdh_sweep_short": "LIQUIDITY SWEEP V1 (5M)",
    "intraday_pdh_pdl_sweep_v3": "LIQUIDITY SWEEP BASE",
    "intraday_15m_pdh_sweep_v2_new": "LIQUIDITY SWEEP V2 NEW",
    "intraday_liquidity_sweep_v2": "LIQUIDITY SWEEP V2",
    "intraday_15m_sweep_v4": "LIQUIDITY SWEEP V4",
    "intraday_15m_sweep_v5": "LIQUIDITY SWEEP V5",
    "intraday_15m_sweep_v6": "LIQUIDITY SWEEP V6",
    "intraday_5m_sweep_v7": "LIQUIDITY SWEEP V7 (5M)",
    "intraday_15m_sweep_v8": "LIQUIDITY SWEEP V8",
    "intraday_15m_sweep_v9": "LIQUIDITY SWEEP V9 (3D)",
    "intraday_15m_sweep_v9_nf": "LIQUIDITY SWEEP V9 (3D NF)",
    "intraday_5m_sweep_v10": "LIQUIDITY SWEEP V10 (5M)",
    "intraday_5m_sweep_v10_nf": "LIQUIDITY SWEEP V10 (5M NF)",
    "intraday_1m_sweep_v11": "LIQUIDITY SWEEP V11 (1M)",
    "ssrn_fake_breakout_v2": "OLD BREAKOUT V2 (FAKE BREAKOUT)",
    "intraday_preopen_dip_buy": "PRE-OPEN DIP BUY",
}


def _notify_call_telegram(nc: Dict[str, Any], hhmm: str) -> bool:
    """Send the live Telegram alert for one new call. Sets tg_notified on success."""
    if nc.get("strategy_id") not in _TG_TITLES or nc.get("tg_notified"):
        return False
    if not ("09:15" <= hhmm <= "15:25"):
        return False
    has_all_vals = (
        bool(nc.get("reason"))
        and nc.get("delta_pct") is not None
        and nc.get("prev_delta_pct") is not None
        and float(nc.get("rvol") or 0) > 0
    )
    if not has_all_vals:
        return False
    seg = "F&O" if nc.get("is_fno") else "MIS Cash"
    side_s = nc.get("side", "SHORT")
    cur_d = float(nc.get("delta_pct", 0.0))
    prev_d = float(nc.get("prev_delta_pct", 0.0))
    d_shift = float(nc.get("delta_shift", round(cur_d - prev_d, 1)))
    bv = int(round(float(nc.get("buy_vol") or 0)))
    sv = int(round(float(nc.get("sell_vol") or 0)))
    is_aligned = (cur_d < 0 or d_shift <= -10.0) if side_s == "SHORT" else (cur_d > 0 or d_shift >= 10.0)
    delta_tag = "\u2705 Delta Confirmed" if is_aligned else "\u26a0\ufe0f Delta Divergent"
    of_src = "SNAP_QUOTE Bid/Ask" if nc.get("orderflow_source") == "GENUINE_BID_ASK_SNAP_QUOTE" else "1m OHLCV Est."
    import html as _html
    title_lbl = _TG_TITLES.get(nc.get("strategy_id"), "LIVE CALL")
    safe_reason = _html.escape(str(nc.get("reason") or ""))
    tgt_txt = (f"\u20b9{nc['target_price']}" if nc.get("target_price") is not None
               else "Exit 15:15 (no fixed target)")
    msg = (
        f"\U0001f3af <b>{title_lbl} \u2014 LIVE CALL</b>\n"
        f"<b>{nc['symbol']}</b> ({seg}) | <b>{side_s}</b> @ {nc['time']} IST\n"
        f"Entry: \u20b9{nc['entry_price']} | SL: \u20b9{nc['stop_loss']} | Target: {tgt_txt}\n"
        f"<b>Delta Check:</b> {delta_tag} (Sweep <b>{cur_d:+.1f}%</b> vs Prev1 <b>{prev_d:+.1f}%</b> | Shift <b>{d_shift:+.1f}%</b>)\n"
        f"<b>Vol &amp; Flow:</b> Buy {bv:,} vs Sell {sv:,} | RVOL <b>{nc.get('rvol', 0)}x</b> [{of_src}]\n"
        f"<b>Reason:</b> {safe_reason}"
    )
    if _send_telegram_message(msg):
        nc["tg_notified"] = True
        return True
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


def _calc_1m_orderflow_with_snap(sub: pd.DataFrame, genuine_bars: Dict[int, Dict[str, Any]]) -> tuple[float, float, float, bool]:
    if sub.empty and not genuine_bars:
        return 0.0, 0.0, 0.0, False
    if genuine_bars and not sub.empty:
        bv, sv = 0.0, 0.0
        matched = 0
        for idx_ts, row in sub.iterrows():
            ts_ms = int(idx_ts.timestamp() * 1000)
            ts_ms = (ts_ms // 60000) * 60000
            gb = genuine_bars.get(ts_ms)
            if gb and int(gb.get("volume") or 0) > 0:
                bv += float(gb.get("buyVolume") or 0.0)
                sv += float(gb.get("sellVolume") or 0.0)
                matched += 1
            else:
                v = float(row["volume"])
                if float(row["close"]) >= float(row["open"]):
                    bv += v
                else:
                    sv += v
        tv = bv + sv
        return (((bv - sv) / tv * 100.0) if tv > 0 else 0.0), bv, sv, (matched > 0)
    d, bv, sv = _calc_1m_orderflow(sub)
    return d, bv, sv, False


_V2_CTX_CACHE: Dict[str, Any] = {"ts": 0.0, "sector_by_sym": None, "news_by_sym": {}}


_UNIV_LIQ_CACHE: Dict[str, Dict[str, float]] = {}


def _get_univ_liq(symbol: str) -> Dict[str, float]:
    if not _UNIV_LIQ_CACHE:
        try:
            u_path = ROOT_DIR / "data" / "universe_filtered.json"
            if u_path.exists():
                raw_u = json.loads(u_path.read_text(encoding="utf-8"))
                for s in (raw_u.get("stocks") or []):
                    sym = str(s.get("symbol") or "").upper()
                    if sym:
                        _UNIV_LIQ_CACHE[sym] = {
                            "avgVol20": float(s.get("avgVol20") or 0.0),
                            "avgTurnoverCr": float(s.get("avgTurnoverCr") or 0.0),
                        }
        except Exception:
            pass
    return _UNIV_LIQ_CACHE.get(symbol.upper(), {})


def _get_v2_market_context(symbol: str, side: str) -> Dict[str, Any]:
    """Check NIFTY trend, Sector breadth, and Overnight News catalyst for Liquidity Sweep V2."""
    now_t = time.time()
    if _V2_CTX_CACHE["sector_by_sym"] is None:
        sec_map: Dict[str, str] = {}
        try:
            sm_path = ROOT_DIR / "config" / "sector_map_v1.json"
            if sm_path.exists():
                raw_sm = json.loads(sm_path.read_text(encoding="utf-8"))
                for sec_name, members in raw_sm.items():
                    if isinstance(members, list):
                        for m in members:
                            s_name = (m.get("symbol") if isinstance(m, dict) else str(m)).strip().upper()
                            if s_name:
                                sec_map[s_name] = sec_name
        except Exception:
            pass
        _V2_CTX_CACHE["sector_by_sym"] = sec_map

    if (now_t - _V2_CTX_CACHE["ts"]) > 60.0:
        news_map: Dict[str, str] = {}
        try:
            cat_path = ROOT_DIR / "data" / "news" / "top5_catalysts_verified.json"
            if cat_path.exists():
                raw_cat = json.loads(cat_path.read_text(encoding="utf-8"))
                items = raw_cat if isinstance(raw_cat, list) else (raw_cat.get("catalysts") or raw_cat.get("items") or [])
                for it in items:
                    if not isinstance(it, dict):
                        continue
                    if it.get("category") == "ROUTINE_DISCLOSURE" or it.get("takeTrade") is False:
                        continue
                    s_name = str(it.get("symbol") or "").strip().upper()
                    bias = str(it.get("sentiment") or it.get("bias") or it.get("direction") or "").upper()
                    if s_name and bias:
                        news_map[s_name] = bias
        except Exception:
            pass
        _V2_CTX_CACHE["news_by_sym"] = news_map
        _V2_CTX_CACHE["ts"] = now_t

    nifty_pct = 0.0
    try:
        from backend_py.engine.angel_engine import angel_engine
        if angel_engine and angel_engine.is_connected():
            nq = angel_engine.get_live_quote("NIFTY") or {}
            nifty_pct = float(nq.get("changePct") or nq.get("pChange") or 0.0)
    except Exception:
        nifty_pct = 0.0

    sector_name = (_V2_CTX_CACHE["sector_by_sym"] or {}).get(symbol.upper(), "OTHER")
    news_bias = _V2_CTX_CACHE["news_by_sym"].get(symbol.upper(), "NONE")

    # Guard: block fighting strong NIFTY trend (>= 0.75% opposite move) or opposing directional catalyst
    blocked = False
    block_reason = ""
    if side == "SHORT" and nifty_pct >= 0.75:
        blocked, block_reason = True, f"NIFTY +{nifty_pct:.2f}% strong bull"
    elif side == "LONG" and nifty_pct <= -0.75:
        blocked, block_reason = True, f"NIFTY {nifty_pct:.2f}% strong bear"
    elif side == "SHORT" and ("BULL" in news_bias or "POS" in news_bias or "UP" in news_bias):
        blocked, block_reason = True, f"Bullish news catalyst ({news_bias})"
    elif side == "LONG" and ("BEAR" in news_bias or "NEG" in news_bias or "DOWN" in news_bias):
        blocked, block_reason = True, f"Bearish news catalyst ({news_bias})"

    nifty_aligned = (side == "SHORT" and nifty_pct <= -0.15) or (side == "LONG" and nifty_pct >= 0.15)
    news_aligned = (side == "SHORT" and ("BEAR" in news_bias or "NEG" in news_bias)) or (side == "LONG" and ("BULL" in news_bias or "POS" in news_bias))
    score = 1 + (1 if nifty_aligned else 0) + (1 if news_aligned else 0)
    return {
        "blocked": blocked,
        "block_reason": block_reason,
        "nifty_pct": round(nifty_pct, 2),
        "nifty_aligned": nifty_aligned,
        "sector": sector_name,
        "news_bias": news_bias,
        "confluence_score": score,
    }


def _confirm_1m_time(df1: pd.DataFrame, ts: pd.Timestamp, bar_minutes: int, fallback_t: str) -> str:
    """Return the exact 1m confirmation/detection minute inside [ts, ts + bar_minutes), or fallback_t."""
    try:
        if df1 is not None and not df1.empty:
            sub = df1[(df1.index >= ts) & (df1.index < ts + pd.Timedelta(minutes=bar_minutes))]
            if not sub.empty:
                return sub.index[-1].strftime("%H:%M")
    except Exception:
        pass
    return str(fallback_t)


def _get_15m_orderflow_context(df1: pd.DataFrame, df15: pd.DataFrame, ts: pd.Timestamp, lookback: int = 5, symbol: str = "") -> Dict[str, Any]:
    """Computes 1m Order Flow (Delta %, Buy/Sell Vol) preferring genuine SNAP_QUOTE Bid/Ask bars when recorded."""
    genuine_bars: Dict[int, Dict[str, Any]] = {}
    if symbol:
        try:
            from backend_py.engine.angel_snap_recorder import angel_snap_recorder
            genuine_bars = angel_snap_recorder.get_genuine_bars(symbol)
        except Exception:
            genuine_bars = {}

    td15 = pd.Timedelta(minutes=15)
    cur_sub = df1[(df1.index >= ts) & (df1.index < ts + td15)]
    cur_delta, bv, sv, used_genuine = _calc_1m_orderflow_with_snap(cur_sub, genuine_bars)

    prev_idx = df15[df15.index < ts].tail(lookback).index
    prev_deltas: List[float] = []
    for p_ts in prev_idx:
        p_sub = df1[(df1.index >= p_ts) & (df1.index < p_ts + td15)]
        p_d, _, _, _ = _calc_1m_orderflow_with_snap(p_sub, genuine_bars)
        prev_deltas.append(round(p_d, 1))

    prev_delta = prev_deltas[-1] if prev_deltas else 0.0

    # Past 9 candles of 1m footprints (up to end of the 15m sweep bar)
    m1_win = df1[df1.index < ts + td15].tail(9)
    m1_footprints: List[Dict[str, Any]] = []
    for idx_1m, r1 in m1_win.iterrows():
        sub1 = m1_win.loc[[idx_1m]]
        d1, bv1, sv1, gen1 = _calc_1m_orderflow_with_snap(sub1, genuine_bars)
        m1_footprints.append({
            "time": idx_1m.strftime("%H:%M"),
            "delta_pct": round(d1, 1),
            "buy_vol": round(bv1, 0),
            "sell_vol": round(sv1, 0),
            "vol": round(bv1 + sv1, 0),
            "source": "SNAP_QUOTE" if gen1 else "OHLCV",
        })

    # Past 3 candles of 5m footprints (the 3 x 5m bars inside/leading to ts + 15m)
    m5_footprints: List[Dict[str, Any]] = []
    m5_window = df1[df1.index < ts + td15].tail(15)
    for k in range(3):
        b_start = ts + pd.Timedelta(minutes=5 * k)
        b_end = b_start + pd.Timedelta(minutes=5)
        sub5 = m5_window[(m5_window.index >= b_start) & (m5_window.index < b_end)]
        if sub5.empty:
            continue
        d5, bv5, sv5, gen5 = _calc_1m_orderflow_with_snap(sub5, genuine_bars)
        m5_footprints.append({
            "time": b_start.strftime("%H:%M"),
            "delta_pct": round(d5, 1),
            "buy_vol": round(bv5, 0),
            "sell_vol": round(sv5, 0),
            "vol": round(bv5 + sv5, 0),
            "source": "SNAP_QUOTE" if gen5 else "OHLCV",
        })

    return {
        "cur_delta": round(cur_delta, 1),
        "prev_delta": round(prev_delta, 1),
        "prev_deltas": prev_deltas,
        "shift": round(cur_delta - prev_delta, 1),
        "buy_vol": round(bv, 0),
        "sell_vol": round(sv, 0),
        "m1_footprints": m1_footprints,
        "m5_footprints": m5_footprints,
        "orderflow_source": "GENUINE_BID_ASK_SNAP_QUOTE" if used_genuine else "OHLCV_ESTIMATED",
    }


_HIST_CACHE: Dict[str, Any] = {"key": None, "data": None}


def _load_history() -> Dict[str, Any]:
    """Parse the history file once per version of it.

    This is called on every live poll. Parsing 870 KB of JSON inside the request took about
    half a second on its own and more under load, which is what made the board arrive late.
    """
    try:
        st = HISTORY_PATH.stat()
        key = (st.st_mtime_ns, st.st_size)
    except Exception:
        key = None
    if key is not None and _HIST_CACHE.get("key") == key and _HIST_CACHE.get("data") is not None:
        return _HIST_CACHE["data"]
    if HISTORY_PATH.exists():
        try:
            data = json.loads(HISTORY_PATH.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict) and "calls" in data:
                _HIST_CACHE["key"] = key
                _HIST_CACHE["data"] = data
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


AUDIT_VERSIONS_PATH = HISTORY_PATH.parent / "live_versions_audit.json"
_AUDIT_VERSION_MAP = {
    "intraday_15m_pdh_sweep_short": "Version 1 (Liquidity Sweep V1)",
    "intraday_ssrn_orb_htf": "Version 2 (SSRN ORB Stocks-in-Play)",
    "intraday_pdh_pdl_sweep_v3": "Version 3 (Liquidity Sweep Base)",
}


def _sync_live_versions_audit(data: Dict[str, Any]) -> None:
    """Writes a clean side-by-side audit ledger for Version 1, Version 2, and Version 3."""
    try:
        calls = data.get("calls", []) if isinstance(data, dict) else []
        out_versions: Dict[str, Any] = {}
        for sid, label in _AUDIT_VERSION_MAP.items():
            v_calls = [c for c in calls if c.get("strategy_id") == sid]
            closed = [c for c in v_calls if c.get("status") not in (None, "OPEN", "ACTIVE")]
            wins = [c for c in closed if float(c.get("net_pnl") or 0.0) > 0]
            losses = [c for c in closed if float(c.get("net_pnl") or 0.0) <= 0]
            gw = sum(float(c.get("net_pnl") or 0.0) for c in closed if float(c.get("net_pnl") or 0.0) > 0)
            gl = abs(sum(float(c.get("net_pnl") or 0.0) for c in closed if float(c.get("net_pnl") or 0.0) < 0))
            pf = round(gw / gl, 2) if gl > 0 else (99.0 if gw > 0 else 0.0)
            wr = round(len(wins) / len(closed) * 100.0, 2) if closed else 0.0
            out_versions[label] = {
                "strategy_id": sid,
                "total_calls": len(v_calls),
                "open_calls": len(v_calls) - len(closed),
                "closed_calls": len(closed),
                "wins": len(wins),
                "losses": len(losses),
                "win_rate_pct": wr,
                "profit_factor": pf,
                "net_pnl": round(sum(float(c.get("net_pnl") or 0.0) for c in closed), 2),
                "trades": [
                    {
                        "date": c.get("date"),
                        "time": c.get("time"),
                        "symbol": c.get("symbol"),
                        "side": c.get("side"),
                        "entry_price": c.get("entry_price"),
                        "stop_loss": c.get("stop_loss"),
                        "target_price": c.get("target_price"),
                        "exit_price": c.get("exit_price"),
                        "exit_time": c.get("exit_time"),
                        "status": c.get("status"),
                        "net_pnl": c.get("net_pnl"),
                        "return_pct": c.get("return_pct"),
                        "rvol": c.get("rvol"),
                        "reason": c.get("reason"),
                    }
                    for c in v_calls
                ],
            }
        payload = {
            "generated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S IST"),
            "versions": out_versions,
        }
        AUDIT_VERSIONS_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    except Exception as exc:
        print(f"[StrategyLiveTracker] live_versions_audit sync error: {exc}")


def _save_history(data: Dict[str, Any]) -> None:
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    # The live delta and the live footprint are rebuilt on every poll. They must not reach the
    # file: a stale copy would be read back after a restart and shown as if it were current.
    # They are stripped from a copy, so the in-memory rows keep them for this poll.
    _out = dict(data)
    if "calls" in _out:
        _out["calls"] = [{k: v for k, v in _c.items()
                          if not (k.startswith("delta_live") or k == "fp_1m")}
                         for _c in data.get("calls", [])]
    HISTORY_PATH.write_text(json.dumps(_out, indent=2), encoding="utf-8")
    try:
        st = HISTORY_PATH.stat()
        _HIST_CACHE["key"] = (st.st_mtime_ns, st.st_size)
        _HIST_CACHE["data"] = data
    except Exception:
        pass
    _sync_live_versions_audit(data)


class _FakeRequest:
    def __init__(self, payload: Dict[str, Any]):
        self._payload = payload

    async def json(self) -> Dict[str, Any]:
        return self._payload


# Switched off on the user's instruction, 12 Dec 2026. Kept in one place so the meta map, the
# leaderboard and the history view all drop them together. Old calls stay in the file as a record.
# The three SSRN v1 detectors were retired on 12 Dec 2026 after the fake-vs-real study
# (15 sessions, 250 symbols): real breakout -0.25%/trade on 317 trades, fake gap fade
# -0.25% on 33, volume churn -0.07% on 20. Their v2 replacements keep the names that
# survived the study.
RETIRED_STRATEGY_IDS = {"momentum_leaders", "delivery_breakout",
                       "ssrn_real_pdh_breakout", "ssrn_fake_gap_fade", "ssrn_fake_volume_churn",
                       "ssrn_fake_volume_churn_v2", "ssrn_material_news_drive", "ssrn_real_inst_big_flow",
                       "tv_ichimoku_kumo_inst", "liq_sweep_10d_low_inst", "hw_sector_pullback_of",
                       "minervini_stage2", "all_factor_confluence_alpha", "swing_lab_vcp", "sniper_vcp",
                       "intraday_5m_pdh_sweep_short",
                       "intraday_15m_pdl_sweep_of", "orderflow_pocket_pivot_swing",
                       "flash_news_catalysts", "intraday_15m_pdh_sweep_v2_new",
                       "intraday_liquidity_sweep_v2", "intraday_1m_sweep_v11",
                       "intraday_15m_pdh_sweep_v3_new",
                       "swing_lab_52w_high", "swing_lab_earnings_gap", "swing_lab_bull_flag",
                       "swing_lab_3_down_days", "swing_lab_adx_dip",
                       "delivery_pullback", "delivery_accumulation", "st_sector_pullback_quality"}


def _strategy_meta_map() -> Dict[str, Dict[str, Any]]:
    """Canonical display metadata for Liquidity Sweep V1, 1 Hour Breakout V2, and all SAVED_CUSTOM_SCANNERS."""
    meta: Dict[str, Dict[str, Any]] = {
        "intraday_15m_pdh_sweep_short": {
            "id": "intraday_15m_pdh_sweep_short",
            "name": "Old Liquidity Sweep V1 (15m)",
            "subtitle": "15m Sector/Index + 5m Delta Aligned Sweep (09:15–14:45, Wick >= 70%, 2.0R Min 1.0%, 15:15 EOD)",
            "category": "Intraday",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.020,
        },
        "intraday_gap_go_aligned": {
            "id": "intraday_gap_go_aligned",
            "name": "Gap",
            "subtitle": "I4 Gap-Go Aligned (09:20–09:45): Overnight Gap +1.5%..+5.5% above Daily MA20 & breaks 09:15-09:20 high (LONG), or Gap -1.5%..-5.5% below Daily MA20 & breaks 09:15-09:20 low (SHORT) | 1.5R Target, 15:15 EOD. Backtest OOS: WR 51.52%, PF 1.37",
            "category": "Intraday",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": 0.015,
            "tgt_pct": 0.0225,
        },
        "intraday_5m_pdh_sweep_short": {
            "id": "intraday_5m_pdh_sweep_short",
            "name": "Liquidity Sweep V1 (5m)",
            "subtitle": "5m Sector/Index + Order-Flow Delta Aligned Sweep (09:30–14:45, Wick >= 55%, RVOL >= 1.2x, 2.0R Min 1.0%, 15:00 EOD)",
            "category": "Intraday",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.020,
        },
        "intraday_pdh_pdl_sweep_v3": {
            "id": "intraday_pdh_pdl_sweep_v3",
            "name": "Old Liquidity Sweep Base",
            "subtitle": "Original Base (09:30–14:45, Wick >= 50%, RVOL >= 1.5x/2.0x, 2.0R Target, 15:15 EOD)",
            "category": "Intraday",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.020,
        },
        "intraday_15m_pdh_sweep_v2_new": {
            "id": "intraday_15m_pdh_sweep_v2_new",
            "name": "Liquidity Sweep V2 New",
            "subtitle": "SSRN Morning PDH/PDL Exhaustion (09:30–11:30): Wick >= 70% + Directional Close + RVOL >= 2.0x + 5m Delta Aligned | 0.5 ATR SL, 1.5R Target",
            "category": "Intraday",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.015,
        },
        "intraday_15m_sweep_v4": {
            "id": "intraday_15m_sweep_v4",
            "name": "Liquidity Sweep V4 (New Filter)",
            "subtitle": "SHORT only (15m, Fresh PDH/ORB): PDH (if untouched in 09:15-09:30) + 15m ORB High sweep, 09:30–14:45, Wick >= 65%, RVOL >= 1.5x F&O / 2.0x Cash, 1m confirm | 0.5 ATR SL, 1.5R Target, 15:15 EOD",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.015,
        },
        "intraday_15m_sweep_v5": {
            "id": "intraday_15m_sweep_v5",
            "name": "Liquidity Sweep V5",
            "subtitle": "SHORT only (15m, Unfiltered): PDH + 15m ORB High sweep, 09:30–14:45, Wick >= 70%, 5m Delta <= -10%, RVOL >= 1.5x F&O / 2.0x Cash, 1m confirm | 0.5 ATR SL, 2.0R Target, 15:15 EOD (577d F&O: PF 1.21)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.020,
        },
        "intraday_15m_sweep_v6": {
            "id": "intraday_15m_sweep_v6",
            "name": "Liquidity Sweep V6 (New Filter)",
            "subtitle": "SHORT only (15m, Fresh PDH/ORB): PDH (if untouched in 09:15-09:30) + 15m ORB High sweep, 09:30–14:45, Wick >= 70%, 5m Delta <= -10%, RVOL >= 1.5x F&O / 2.0x Cash, 1m confirm | 0.5 ATR SL, 1.5R Target, 15:15 EOD",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.015,
        },
        "intraday_5m_sweep_v7": {
            "id": "intraday_5m_sweep_v7",
            "name": "Liquidity Sweep V7 (5m, New Filter)",
            "subtitle": "SHORT only (5m, Fresh PDH/ORB): PDH (if untouched in 09:15-09:30) + 15m ORB High sweep, 09:30–14:45, Wick >= 70%, 5m Delta <= -10%, RVOL >= 1.5x F&O / 2.0x Cash, 1m confirm | 0.5 ATR15 SL, 1.5R Target, 15:15 EOD",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.015,
        },
        "intraday_15m_sweep_v8": {
            "id": "intraday_15m_sweep_v8",
            "name": "Liquidity Sweep V8 (Confluence)",
            "subtitle": "SHORT only (15m): PDH & 15m ORB High within 0.8% Confluence Zone sweep, 09:30–14:45, Wick >= 70%, 5m Delta <= -10%, RVOL >= 1.5x F&O / 2.0x Cash, 1m confirm | 0.5 ATR SL, 2.0R Target, 15:15 EOD (577d F&O: PF 1.46, OOS PF 1.50)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.020,
        },
        "intraday_15m_sweep_v9": {
            "id": "intraday_15m_sweep_v9",
            "name": "Liquidity Sweep V9 (3-Day High)",
            "subtitle": "SHORT only (15m, Unfiltered): 3-Day High (max of D-1, D-2, D-3 highs) sweep, 09:30–14:45, Wick >= 70%, 5m Delta <= -10%, RVOL >= 1.5x F&O / 2.0x Cash, 1m confirm | 0.5 ATR SL, 2.0R Target, 15:15 EOD (575d F&O: WR 50.5%, PF 1.50)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.020,
        },
        "intraday_15m_sweep_v9_nf": {
            "id": "intraday_15m_sweep_v9_nf",
            "name": "Liquidity Sweep V9 (3-Day High, New Filter)",
            "subtitle": "SHORT only (15m, Fresh 3D-High): 3-Day High (if untouched in 09:15-09:30) sweep, 09:30–14:45, Wick >= 70%, 5m Delta <= -10%, RVOL >= 1.5x F&O / 2.0x Cash, 1m confirm | 0.5 ATR SL, 2.0R Target, 15:15 EOD",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.020,
        },
        "intraday_5m_sweep_v10": {
            "id": "intraday_5m_sweep_v10",
            "name": "Liquidity Sweep V10 (5m Full)",
            "subtitle": "SHORT only (5m, Unfiltered): PDH + 3-Day High + 15m ORB High sweep, 09:30–14:45, Wick >= 60%, 5m Delta <= 0%, RVOL >= 1.5x F&O / 2.0x Cash, 1m confirm | 0.5 ATR15 SL, 1.5R Target, 15:15 EOD",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.015,
        },
        "intraday_5m_sweep_v10_nf": {
            "id": "intraday_5m_sweep_v10_nf",
            "name": "Liquidity Sweep V10 (5m Full, New Filter)",
            "subtitle": "SHORT only (5m, Fresh PDH/3D/ORB): Fresh PDH + 3-Day High + 15m ORB High sweep, 09:30–14:45, Wick >= 60%, 5m Delta <= 0%, RVOL >= 1.5x F&O / 2.0x Cash, 1m confirm | 0.5 ATR15 SL, 1.5R Target, 15:15 EOD",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.015,
        },
        "intraday_1m_sweep_v11": {
            "id": "intraday_1m_sweep_v11",
            "name": "Liquidity Sweep V11 (1m, New Filter)",
            "subtitle": "SHORT only (1m, Fresh PDH/3D/ORB): Fresh PDH + 3-Day High + 15m ORB High sweep, Morning 09:30–11:30, Wick >= 65%, 1m RVOL >= 2.0x, 1m Delta <= -15% | 0.5 ATR15 SL, 1.5R Target, 15:15 EOD",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.015,
        },
        "intraday_preopen_dip_buy": {
            "id": "intraday_preopen_dip_buy",
            "name": "Pre-Open 40 Scalping (Reversed)",
            "subtitle": "09:08–09:14 read: 1.5%–10% two-sided gaps with 09:14 Counter-MA20 confirmation (Gap-Up below MA20 -> SHORT, Gap-Down above MA20 -> LONG), 2% stop, strictly 09:30 exit (OOS: WR 52.2%, PF 1.72)",
            "category": "Scalping",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": PREOPEN_STOP_PCT,
            "tgt_pct": 0.0,
        },
        "news_driven_gap_ups": {
            "id": "news_driven_gap_ups",
            "name": "News-Driven Gap-Ups (Reversed)",
            "subtitle": "Material-News Gap-Ups (>= +1.5%): SHORT by default; LONG only if 90%+ positive conviction, 2% SL, 09:30 exit",
            "category": "Intraday",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": PREOPEN_STOP_PCT,
            "tgt_pct": 0.0,
        },
        "flash_news_catalysts": {
            "id": "flash_news_catalysts",
            "name": "Flash News Catalysts",
            "subtitle": "Live Flash News: fast NSE reader (1 s poll); only non-routine filings with a measured price reaction (BUY/SELL, move 0.2%-2% since news), max 8 calls/day (09:15–15:00 IST; 1.5% SL, 3.0% Target, 15:15 EOD)",
            "category": "Intraday",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": 0.015,
            "tgt_pct": 0.030,
        },
        "news_flash_rule_f": {
            "id": "news_flash_rule_f",
            "name": "Flash News — Rule F",
            "subtitle": "Live SHORT from fresh NSE filings: p_move >= 0.93, down-big minus up-big > 0.08, p_big >= 0.50, rvol >= 2.0, day return < 0. Exit: +0.75% take profit or 30 min. Backtest Jun 2025-Oct 2026 (0.06% cost): 178 trades, WR 80.3%, avg +0.188%, PF 1.53, TP hit 77%.",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.0,
            "tgt_pct": 0.0075,
        },
        "news_flash_30m": {
            "id": "news_flash_30m",
            "name": "News Flash 30m",
            "subtitle": "Fast NSE exchange filings (1 s poll): SHORT financial results (cash only) when the stock drops >= 0.3% in 1 min and minute RVOL >= 2x (SL 3%); LONG order wins (cash only) when the 5-min move is -1% to +0.5% and RVOL >= 2x (SL 2%). Entry at news, hard exit after 30 minutes (09:30-14:45 IST). Backtest Jun 2025-Oct 2026 (0.06% cost): 263 trades, WR 51.7%, PF 1.71, avg +0.50%",
            "category": "Intraday",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": 0.030,
            "tgt_pct": 0.0,
        },
        "ssrn_fake_breakout_v2": {
            "id": "ssrn_fake_breakout_v2",
            "name": "Old Breakout V2 (Fake Breakout)",
            "subtitle": "SSRN Real vs Fake: Poke past PDH/PDL and close back inside + Wick >= 70% + RVOL >= 2.5x (09:30–14:45, 0.5 ATR SL, 2.0R Min 1.0%, 15:00 EOD)",
            "category": "Intraday",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.020,
        },
        "ssrn_fake_breakout_v2_new": {
            "id": "ssrn_fake_breakout_v2_new",
            "name": "New Breakout V2 (5m + Order Flow)",
            "subtitle": "5m Real Breakout Continuation: Clean break & hold outside PDH/PDL (Wick < 30%, Body >= 50%) + 5m Order Flow + Sector Aligned (09:30–14:45)",
            "category": "Intraday",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.020,
        },
        "swing_lab_vcp": {
            "id": "swing_lab_vcp",
            "name": "VCP Tightening Break (Swing Lab)",
            "subtitle": "Within 8% of 52W high, 10d range < 3.6×ATR, close > 10d high on 1.3× vol; 3R / 40d (Swing Lab)",
            "category": "Swing Trade",
            "side": "LONG",
            "friction": DELIVERY_COST,
            "sl_pct": 0.050,
            "tgt_pct": 0.100,
        },
        "swing_lab_52w_high": {
            "id": "swing_lab_52w_high",
            "name": "52-Week High + Volume (Swing Lab)",
            "subtitle": "52-week high breakout with volume confirmation; 3R or 40 days (Swing Lab)",
            "category": "Swing Trade",
            "side": "LONG",
            "friction": DELIVERY_COST,
            "sl_pct": 0.050,
            "tgt_pct": 0.100,
        },
        "swing_lab_earnings_gap": {
            "id": "swing_lab_earnings_gap",
            "name": "Earnings-Style Gap & Go (Swing Lab)",
            "subtitle": "Gap & Go momentum continuation; exit on close under 20 EMA (Swing Lab)",
            "category": "Swing Trade",
            "side": "LONG",
            "friction": DELIVERY_COST,
            "sl_pct": 0.050,
            "tgt_pct": 0.100,
        },
        "swing_lab_bull_flag": {
            "id": "swing_lab_bull_flag",
            "name": "Bull Flag (Swing Lab)",
            "subtitle": "Bull flag consolidation breakout in uptrend; exit on close under 20 EMA (Swing Lab)",
            "category": "Swing Trade",
            "side": "LONG",
            "friction": DELIVERY_COST,
            "sl_pct": 0.050,
            "tgt_pct": 0.100,
        },
        "swing_lab_3_down_days": {
            "id": "swing_lab_3_down_days",
            "name": "3 Down Days in Uptrend (Swing Lab)",
            "subtitle": "3 consecutive down days pullback in uptrend; 3-ATR trailing stop (Swing Lab)",
            "category": "Swing Trade",
            "side": "LONG",
            "friction": DELIVERY_COST,
            "sl_pct": 0.050,
            "tgt_pct": 0.100,
        },
        "swing_lab_adx_dip": {
            "id": "swing_lab_adx_dip",
            "name": "ADX Trend Dip-Buy (Swing Lab)",
            "subtitle": "Strong ADX trend pullback dip-buy; 3-ATR trailing stop (Swing Lab)",
            "category": "Swing Trade",
            "side": "LONG",
            "friction": DELIVERY_COST,
            "sl_pct": 0.050,
            "tgt_pct": 0.100,
        },
        "orderflow_pocket_pivot_swing": {
            "id": "orderflow_pocket_pivot_swing",
            "name": "Order Flow Pocket Pivot",
            "subtitle": "Daily Pocket Pivot (up day, volume > every down-day volume of prior 11 sessions) + order-flow delta >= 20% (close near high), liquid universe, top 10 by volume ratio. Entry next open, 20% target, 25% SL, exit after 20 sessions (~28 days). Backtest 2024-2026: 7,171 trades, WR 47.4%, PF 1.15, avg +0.68% after 0.28% cost (2024 PF 1.34, 2025 0.94, 2026 1.18).",
            "category": "Swing Trade",
            "side": "LONG",
            "friction": DELIVERY_COST,
            "sl_pct": 0.25,
            "tgt_pct": 0.20,
        },

    }
    try:
        from backend_py.engine.full_app_endpoints import SAVED_CUSTOM_SCANNERS, _preset_scanners
        _retired = RETIRED_STRATEGY_IDS | {
            "scalping_cup_and_handle",
            "scalping_symmetrical_triangle",
            "intraday_3pm_breakout",
            "intraday_ssrn_orb_htf",
            "panic_dip_15_50dma",
            "panic_dip_15_200dma",
            "vwap_breakout_whale_deliv",
            "vwap_52w_high_avwap_pullback",
        }
        _bt_ranks = {
            "all_factor_confluence_alpha": 1,
            "st_sector_pullback_quality": 2,
            "delivery_pullback": 3,
            "minervini_stage2": 4,
            "delivery_breakout": 5,
            "hw_sector_pullback_of": 6,
            "liq_sweep_10d_low_inst": 7,
            "delivery_accumulation": 8,
            "tv_ichimoku_kumo_inst": 9,
            "sniper_vcp": 10,
            "momentum_leaders": 11,
            "vwap_52w_high_avwap_pullback": 12,
        }
        for sc in SAVED_CUSTOM_SCANNERS + _preset_scanners():
            sid = str(sc.get("id") or "")
            if not sid or sid in meta or sid in _retired:
                continue
            cat = str(sc.get("category") or "Swing Trade")
            is_intra = cat.lower() in ("intraday", "scalping")
            if not is_intra:
                continue
            raw_name = str(sc.get("name") or sid)
            # The rank reads as a word in front of the name - "1st All Factor Confluence" - not
            # "#1". The page used to strip the marker before printing, so the ranking a reader
            # came for was the one thing missing from the table.
            disp_name = f"{_ordinal(_bt_ranks[sid])} {raw_name}" if sid in _bt_ranks else raw_name
            meta[sid] = {
                "id": sid,
                "name": disp_name,
                "subtitle": str(sc.get("description") or ""),
                "category": cat,
                "side": "LONG",
                "friction": MIS_COST if is_intra else DELIVERY_COST,
                "sl_pct": 0.015 if is_intra else 0.050,
                "tgt_pct": 0.030 if is_intra else 0.100,
            }
    except Exception as exc:
        print(f"[StrategyLiveTracker] SAVED_CUSTOM_SCANNERS load warning: {exc}")
    for _rid in RETIRED_STRATEGY_IDS:
        meta.pop(_rid, None)
    return meta


_RANK_PREFIX = re.compile(r"^(?:#\d+|\d+(?:st|nd|rd|th))\s+", re.IGNORECASE)


def _strip_rank(name: str) -> str:
    """Remove an existing "#3 " or "3rd " prefix so a name is never numbered twice."""
    return _RANK_PREFIX.sub("", str(name or "")).strip()


def _ordinal(n) -> str:
    """1 -> 1st, 2 -> 2nd, 3 -> 3rd, 4 -> 4th, 11 -> 11th, 21 -> 21st."""
    n = int(n)
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


_1M_CANDLE_CACHE: Dict[str, tuple[float, pd.DataFrame]] = {}
_1M_FAIL_CACHE: Dict[str, float] = {}
_1M_CANDLE_TTL = 60.0   # exact 1m candles refresh once a minute, not every pass


def _fetch_angel_1m_df(sym: str, target_d: str) -> Optional[pd.DataFrame]:
    """Fetches exact real-time NSE 1m candles from Angel One SmartAPI with 60s cache & 180s error backoff."""
    now_ts = time.time()
    cache_key = f"{sym}_{target_d}"
    cached = _1M_CANDLE_CACHE.get(cache_key)
    if cached and (now_ts - cached[0]) < _1M_CANDLE_TTL:
        return cached[1]
    fail_ts = _1M_FAIL_CACHE.get(cache_key)
    if fail_ts and (now_ts - fail_ts) < 45.0:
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
            # A rate-limit pause is not this symbol's fault: do not park it for 45 s, so the
            # next pass can try again as soon as the broker window reopens.
            try:
                from backend_py.engine.angel_engine import angel_engine as _ae
                if getattr(_ae, "_candle_backoff_until", 0.0) <= time.time():
                    _1M_FAIL_CACHE[cache_key] = now_ts
            except Exception:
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


# ------------------------------------------------------------------ Angel-first live 15m scan
# The 15m sweep scans used a Yahoo 1m/5m batch. Yahoo's NSE intraday copy is delayed and can
# drop bars, so a sweep could be read off an old candle or missed. While the exchange is open
# the scan now screens the liquid universe with Angel One live quotes (50 tokens per call,
# under 1 s for 420 names), and reads exact Angel One 1m candles for every name that traded
# past its prior-day high or low. Those 15m candles are resampled from the broker's own 1m
# prints, so there is no gap. Yahoo stays only as the fallback when Angel One is not connected.
#
# Prior-day high/low is kept in data/angel_day_hl.json: the historical 15m walk fills all
# sessions it returns (one paced pass per day, saved as it goes), and the live quote screen
# writes today's high/low as the day runs. That makes the next morning instant, with no
# historical calls at all.

ANGEL_DAY_HL_PATH = ROOT_DIR / "data" / "angel_day_hl.json"
_ANGEL_HL_LOCK = threading.RLock()
_ANGEL_HL: Dict[str, Any] = {"loaded": False, "days": {}, "checked": {}, "running": False,
                             "saved_at": 0.0, "cand_busy_until": 0.0}


def _liquid_scan_universe() -> List[str]:
    """All NSE names the scans cover (1,006), most-traded first.

    This used to keep only names with avgVol20 >= 500k and turnover >= 25 Cr, which cut the
    universe to 420. The user wants all ~1,000 stocks scanned, so the turnover/volume filter is
    gone; the sort by turnover stays so the most-traded names are still first.
    """
    uni_syms = list(_load_universe_symbols())
    uni_syms.sort(key=lambda s: -float(_get_univ_liq(s).get("avgTurnoverCr") or 0.0))
    return uni_syms


def _angel_hl_ensure_loaded() -> None:
    if _ANGEL_HL.get("loaded"):
        return
    days: Dict[str, Any] = {}
    checked: Dict[str, Any] = {}
    try:
        raw = json.loads(ANGEL_DAY_HL_PATH.read_text(encoding="utf-8"))
        if isinstance(raw.get("days"), dict):
            days = raw["days"]
        if isinstance(raw.get("checked"), dict):
            checked = raw["checked"]
    except Exception:
        pass
    _ANGEL_HL.update({"loaded": True, "days": days, "checked": checked})


def _angel_hl_save(force: bool = False) -> None:
    with _ANGEL_HL_LOCK:
        now_t = time.time()
        if not force and now_t - float(_ANGEL_HL.get("saved_at") or 0.0) < 20.0:
            return
        _ANGEL_HL["saved_at"] = now_t
        days = _ANGEL_HL.get("days") or {}
        keep = sorted(days)[-12:]
        payload = {"updated_at": _now_ist().strftime("%Y-%m-%d %H:%M:%S IST"),
                   "days": {d: days[d] for d in keep},
                   "checked": _ANGEL_HL.get("checked") or {}}
    try:
        tmp = ANGEL_DAY_HL_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, ANGEL_DAY_HL_PATH)
    except Exception:
        pass


def _angel_hl_put_locked(day: str, sym: str, hi: float, lo: float) -> None:
    if not day or hi <= 0 or lo <= 0:
        return
    d = (_ANGEL_HL.setdefault("days", {})).setdefault(day, {})
    cur = d.get(sym)
    if cur is None:
        d[sym] = [round(float(hi), 2), round(float(lo), 2)]
    else:
        cur[0] = round(max(float(cur[0]), float(hi)), 2)
        cur[1] = round(min(float(cur[1]), float(lo)), 2)


def _angel_day_hl_note_quotes(today_d: str, quotes: Dict[str, Dict[str, Any]]) -> None:
    if not quotes:
        return
    with _ANGEL_HL_LOCK:
        _angel_hl_ensure_loaded()
        for sym, q in quotes.items():
            try:
                hi = float(q.get("high") or 0.0)
                lo = float(q.get("low") or 0.0)
            except Exception:
                continue
            if hi > 0 and lo > 0:
                _angel_hl_put_locked(today_d, sym, hi, lo)
        _angel_hl_save()


def _angel_hl_note_historical(sym: str, bars: List[Dict[str, Any]], today_d: str) -> None:
    by_d: Dict[str, List[float]] = {}
    for b in bars:
        d = str(b.get("date") or "")[:10]
        if not d or d > today_d:
            continue
        try:
            hi = float(b.get("high") or 0.0)
            lo = float(b.get("low") or 0.0)
        except Exception:
            continue
        if hi <= 0 or lo <= 0:
            continue
        cur = by_d.get(d)
        if cur is None:
            by_d[d] = [hi, lo]
        else:
            cur[0] = max(cur[0], hi)
            cur[1] = min(cur[1], lo)
    for d, hl in by_d.items():
        _angel_hl_put_locked(d, sym, hl[0], hl[1])


def _angel_ref_days(today_d: str) -> tuple[Optional[str], Dict[str, Any]]:
    with _ANGEL_HL_LOCK:
        _angel_hl_ensure_loaded()
        days = _ANGEL_HL.get("days") or {}
        prev = [d for d in days if d < today_d]
        if not prev:
            return None, {}
        prev_d = max(prev)
        return prev_d, dict(days.get(prev_d) or {})


def _angel_ref_load(today_d: str) -> Dict[str, Any]:
    """Prior-session high/low (+ 3-day high) for the live screen: {prev_date, symbols: {sym: {pdh, pdl, h3_max}}}."""
    prev_d, mem = _angel_ref_days(today_d)
    with _ANGEL_HL_LOCK:
        _angel_hl_ensure_loaded()
        days = _ANGEL_HL.get("days") or {}
        prev3 = sorted([d for d in days if d < today_d])[-3:]
        d_maps = [dict(days.get(d) or {}) for d in prev3]
    syms: Dict[str, Any] = {}
    for s, v in mem.items():
        try:
            if isinstance(v, (list, tuple)) and len(v) >= 2 and float(v[0]) > 0 and float(v[1]) > 0:
                hi_list = [float(dm[s][0]) for dm in d_maps if s in dm and isinstance(dm[s], (list, tuple)) and len(dm[s]) >= 2 and float(dm[s][0]) > 0]
                h3_max = max(hi_list) if hi_list else float(v[0])
                syms[s] = {"prev_date": prev_d, "pdh": float(v[0]), "pdl": float(v[1]), "h3_max": h3_max}
        except Exception:
            continue
    return {"date": today_d, "prev_date": prev_d, "symbols": syms}


def _angel_hist_15m_raw(sym: str, from_date: str, to_date: str) -> List[Dict[str, Any]]:
    """One paced Angel One 15m candle request for the background day-H/L walk.

    It does not use angel_engine.get_historical_candles: a 403 there sets the shared candle
    backoff for 6 s, which would block the live scan's exact-candle fetches and the chart.
    This walk has its own connection and retry, so it can retry slowly in the background
    without poisoning the live path.
    """
    try:
        from backend_py.engine.angel_engine import angel_engine
        if not (angel_engine.is_connected() or angel_engine.authenticate()):
            return []
        clean = sym.strip().upper().replace("-EQ", "")
        token = angel_engine.symbol_to_token.get(clean)
        if not token:
            return []
        url = f"{angel_engine.base_url}/rest/secure/angelbroking/historical/v1/getCandleData"
        payload = {"exchange": "NSE", "symboltoken": token, "interval": "FIFTEEN_MINUTE",
                   "fromdate": from_date, "todate": to_date}
        for attempt in range(4):
            try:
                r = angel_engine._http.post(url, json=payload, headers=angel_engine._get_headers(), timeout=6)
            except Exception:
                time.sleep(0.8 * (attempt + 1))
                continue
            if r.status_code == 200:
                try:
                    res = r.json()
                except Exception:
                    time.sleep(0.8 * (attempt + 1))
                    continue
                if res.get("status") is True:
                    out = []
                    for c in (res.get("data") or []):
                        try:
                            out.append({"date": c[0], "open": float(c[1]), "high": float(c[2]),
                                        "low": float(c[3]), "close": float(c[4]), "volume": int(c[5] or 0)})
                        except Exception:
                            continue
                    return out
                msg = str(res.get("message", ""))
                if res.get("errorcode") in ("AG8001", "AG8002", "AG8003") or "Invalid Token" in msg or "Token Expired" in msg:
                    if angel_engine.authenticate(force=True):
                        continue
                return []
            if r.status_code == 403 and "rate" in (r.text or "").lower():
                time.sleep(1.5 * (attempt + 1))
                continue
            time.sleep(1.0 * (attempt + 1))
        return []
    except Exception:
        return []


def _start_angel_ref_worker(today_d: str, syms: Optional[List[str]] = None) -> None:
    """Fill prior-day high/low for the liquid universe from Angel One 15m candles.

    Runs once per day in the background and saves as it goes. Every fetched series also
    seeds the day-high/low store for all sessions it contains; the live quote screen writes
    today's high/low during the day, so a normal next morning needs no historical calls.
    """
    # The broker allows about one historical candle call every 3 s. During the 09:15-11:35
    # killzone that window belongs to the live scan's exact-candle fetches, so the background
    # walk waits until the window is over. A normal day needs no walk at all: yesterday's
    # high/low was written by the live quote screen.
    _now_hhmm = _now_ist().strftime("%H:%M")
    if _now_ist().weekday() < 5 and "09:15" <= _now_hhmm <= "11:35":
        return
    with _ANGEL_HL_LOCK:
        _angel_hl_ensure_loaded()
        if _ANGEL_HL.get("running"):
            return
        prev_d, prev_map = _angel_ref_days(today_d)
        checked = (_ANGEL_HL.get("checked") or {}).setdefault(today_d, {})
        now_t = time.time()
        todo = [s for s in (syms or _liquid_scan_universe())
                if s not in prev_map and (now_t - float(checked.get(s, 0.0)) > 120.0)]
        if not todo:
            return
        try:
            from backend_py.engine.angel_engine import angel_engine
            if not (angel_engine.is_connected() or angel_engine.authenticate()):
                return
        except Exception:
            return
        _ANGEL_HL["running"] = True

    def _run():
        try:
            from backend_py.engine.angel_engine import angel_engine
            d_end = datetime.date.fromisoformat(today_d)
            d_start = d_end - datetime.timedelta(days=10)
            done = 0
            for i, sym in enumerate(todo):
                if _now_ist().strftime("%Y-%m-%d") != today_d:
                    break
                # The live scan's exact-candle fetches have priority over this background walk.
                _waited = 0.0
                while _waited < 30.0:
                    _busy = float(_ANGEL_HL.get("cand_busy_until") or 0.0) - time.time()
                    if _busy <= 0:
                        break
                    time.sleep(min(_busy, 1.0))
                    _waited += 1.0
                bars = _angel_hist_15m_raw(sym, f"{d_start.isoformat()} 09:15", f"{today_d} 15:30")
                if len(bars) < 5:
                    time.sleep(1.5)
                    bars = _angel_hist_15m_raw(sym, f"{d_start.isoformat()} 09:15", f"{today_d} 15:30")
                # Low duty cycle: the live scan's exact-candle fetches share this broker window.
                time.sleep(2.0 if len(bars) >= 5 else 1.5)
                with _ANGEL_HL_LOCK:
                    if len(bars) >= 5:
                        _angel_hl_note_historical(sym, bars, today_d)
                        done += 1
                    (_ANGEL_HL.get("checked") or {}).setdefault(today_d, {})[sym] = time.time()
                if (i + 1) % 10 == 0:
                    _angel_hl_save(force=True)
                    print(f"[StrategyLiveTracker] angel ref {i + 1}/{len(todo)} (ok {done})")
            _angel_hl_save(force=True)
            print(f"[StrategyLiveTracker] angel ref pass done: {done}/{len(todo)} ok for {today_d}")
        except Exception as exc:
            print(f"[StrategyLiveTracker] angel ref worker error: {exc}")
        finally:
            with _ANGEL_HL_LOCK:
                _ANGEL_HL["running"] = False

    threading.Thread(target=_run, daemon=True, name="angel-ref-worker").start()


def _angel_live_scan_frames(today_str: str, syms: List[str], open_syms: Optional[set] = None,
                            max_candidates: int = 150, deadline: Optional[float] = None
                            ) -> tuple[bool, Dict[str, pd.DataFrame], Dict[str, Dict[str, Any]]]:
    """Angel-first live screen for the 15m scans.

    Returns (used_angel, exact_1m_frames_for_candidates, live_quotes). `used_angel` is True
    when the scan must not touch Yahoo this pass: the liquid universe was screened on Angel
    One live quotes and only names that traded past yesterday's high/low (or have an open
    call) were read from Angel One 1m candles. False means Angel is not ready and the caller
    should use its old Yahoo path for this pass.
    """
    try:
        from backend_py.engine.angel_engine import angel_engine
        if not (angel_engine.is_connected() or angel_engine.authenticate()):
            return False, {}, {}
        _start_angel_ref_worker(today_str, syms)
        ref = _angel_ref_load(today_str).get("symbols") or {}
        if not ref:
            return False, {}, {}
        quotes = angel_engine.get_quotes(syms, max_age_seconds=20.0) or {}
        if not quotes:
            return False, {}, {}
    except Exception as exc:
        print(f"[StrategyLiveTracker] angel live screen error: {exc}")
        return False, {}, {}

    _angel_day_hl_note_quotes(today_str, quotes)
    open_syms = open_syms or set()
    breach_cands: List[str] = []
    open_cands: List[str] = []
    for sym in syms:
        q = quotes.get(sym) or {}
        ltp = float(q.get("ltp") or 0.0)
        if ltp <= 0:
            continue
        r = ref.get(sym)
        if r:
            pdh = float(r.get("pdh") or 0.0)
            pdl = float(r.get("pdl") or 0.0)
            qh = float(q.get("high") or 0.0)
            ql = float(q.get("low") or 0.0)
            if ((pdh > 0 and qh > pdh and ltp <= pdh * 1.01)
                    or (pdl > 0 and ql < pdl and ltp >= pdl * 0.99)):
                breach_cands.append(sym)
                continue
        if sym in open_syms:
            open_cands.append(sym)
    # New breaches first: the broker allows about 20 candle calls per window, so a pass spends
    # them on fresh sweep candidates before refreshing candles for calls that are already open.
    # Already-fresh symbols go last, so one busy name cannot hold the window every pass.
    _now_t = time.time()
    def _stale_rank(_s: str) -> int:
        _c = _1M_CANDLE_CACHE.get(f"{_s}_{today_str}")
        return 1 if (_c and (_now_t - _c[0]) < _1M_CANDLE_TTL) else 0
    breach_cands.sort(key=_stale_rank)
    open_cands.sort(key=_stale_rank)
    cands = breach_cands + open_cands
    _pick = cands[:max(0, int(max_candidates))]
    _has_stale = any(_stale_rank(_s) == 0 for _s in _pick)

    frames: Dict[str, pd.DataFrame] = {}
    if _has_stale:
        with _ANGEL_HL_LOCK:
            _ANGEL_HL["cand_busy_until"] = time.time() + 45.0
    try:
        for sym in _pick:
            if deadline and time.time() > deadline:
                break
            _cached = _1M_CANDLE_CACHE.get(f"{sym}_{today_str}")
            if _cached and (time.time() - _cached[0]) < _1M_CANDLE_TTL:
                frames[sym] = _cached[1]
                continue
            _bo = getattr(angel_engine, "_candle_backoff_until", 0.0) - time.time()
            if _bo > 0:
                if _bo > 10.0:
                    break  # broker window closed for a while: the next pass retries
                time.sleep(_bo + 0.2)  # short pause: keep this pass going
            df1 = _fetch_angel_1m_df(sym, today_str)
            if df1 is not None and not df1.empty:
                frames[sym] = df1
    finally:
        with _ANGEL_HL_LOCK:
            _ANGEL_HL["cand_busy_until"] = 0.0
    print(f"[StrategyLiveTracker] live Angel screen: quotes {len(quotes)}/{len(syms)}, "
          f"breaches {len(breach_cands)}, open {len(open_cands)}, exact 1m candles {len(frames)}")
    return True, frames, quotes


def _yf_download_guarded(tickers, *, period: str, interval: str, timeout: float = 45.0,
                         group_by: Optional[str] = None, threads: bool = False):
    """yfinance hangs for minutes behind a 429. Run it in a daemon thread and stop waiting.

    Returns (download_or_None, reason). The abandoned thread cannot be killed, but it no longer
    holds the scan: the caller falls back to the live Angel One feed instead.
    """
    box: Dict[str, Any] = {}

    def _run():
        try:
            kw: Dict[str, Any] = {"period": period, "interval": interval, "progress": False,
                                 "threads": threads}
            if group_by:
                kw["group_by"] = group_by
            box["raw"] = yf.download(tickers, **kw)
        except Exception as exc:
            box["err"] = exc

    th = threading.Thread(target=_run, daemon=True)
    th.start()
    th.join(timeout)
    if th.is_alive():
        return None, "timeout"
    return box.get("raw"), (str(box.get("err")) if box.get("err") else "")


def _fetch_nifty_vwap_map() -> Dict[tuple[str, str], tuple[float, float]]:
    """Fetches 15m NIFTYBEES.NS intraday bars and returns {(date, HH:MM): (close, vwap)}."""
    out: Dict[tuple[str, str], tuple[float, float]] = {}
    try:
        ndf, _why = _yf_download_guarded("NIFTYBEES.NS", period="2d", interval="15m", timeout=20.0)
        if ndf is None:
            return out
        if ndf is None or ndf.empty:
            return out
        if isinstance(ndf.columns, pd.MultiIndex):
            ndf.columns = [str(c[0]).lower() for c in ndf.columns]
        else:
            ndf.columns = [str(c).lower() for c in ndf.columns]
        if ndf.index.tz is not None:
            ndf.index = ndf.index.tz_convert("Asia/Kolkata").tz_localize(None)
        ndf["date"] = ndf.index.strftime("%Y-%m-%d")
        ndf["time"] = ndf.index.strftime("%H:%M")
        for d, grp in ndf.groupby("date"):
            cum_pv = 0.0
            cum_v = 0.0
            for _, r in grp.sort_index().iterrows():
                v = float(r["volume"])
                tp = (float(r["high"]) + float(r["low"]) + float(r["close"])) / 3.0
                cum_pv += tp * v
                cum_v += v
                vwap = cum_pv / cum_v if cum_v > 0 else float(r["close"])
                out[(str(d), str(r["time"]))] = (float(r["close"]), vwap)
    except Exception:
        pass
    return out


def _build_sweep_call(
    strategy_id: str,
    strategy_name: str,
    target_d: str,
    t_str: str,
    sym: str,
    is_fno: bool,
    side: str,
    ep: float,
    sl: float,
    tgt: Optional[float],
    vr: float,
    of_ctx: Dict[str, Any],
    reason: str,
    data_src: str,
    now_iso: str,
) -> Dict[str, Any]:
    return {
        "id": f"{target_d}_{strategy_id}_{sym}",
        "date": target_d,
        "time": t_str,
        "strategy_id": strategy_id,
        "strategy_name": strategy_name,
        "category": "Intraday",
        "symbol": sym,
        "is_fno": is_fno,
        "side": side,
        "entry_price": round(ep, 2),
        "stop_loss": round(sl, 2),
        "initial_stop_loss": round(sl, 2),
        "be_triggered": False,
        "target_price": round(tgt, 2) if tgt is not None else None,
        "rvol": round(vr, 2),
        "delta_pct": of_ctx["cur_delta"],
        "prev_delta_pct": of_ctx["prev_delta"],
        "delta_shift": of_ctx["shift"],
        "prev_deltas": of_ctx["prev_deltas"],
        "buy_vol": of_ctx["buy_vol"],
        "sell_vol": of_ctx["sell_vol"],
        "m1_footprints": of_ctx.get("m1_footprints", []),
        "m5_footprints": of_ctx.get("m5_footprints", []),
        "orderflow_source": of_ctx.get("orderflow_source", "OHLCV_ESTIMATED"),
        "reason": reason,
        "status": "OPEN",
        "ltp": round(ep, 2),
        "exit_price": None,
        "exit_time": None,
        "net_pnl": 0.0,
        "return_pct": 0.0,
        "friction": MIS_COST,
        "data_source": data_src,
        "created_at": now_iso,
    }


# ------------------------------------------- live 15m bars for the whole 1,006-name universe
# The broker allows about one historical candle call per 3.4 s, so 1,006 names cannot be read
# from the candle API every minute. The quote API returns FULL quotes (ltp, day high/low,
# volume) for 50 tokens per call; polling it for the whole universe and folding the samples
# into 15m bars gives every name a live bar built from the broker's own prices. The sweep scan
# runs on those bars every minute; a name that passes the shape is confirmed with exact
# Angel One 1m candles before a call is written, so a call is never made from a guess.

LIVE_BARS_DIR = ROOT_DIR / "data" / "live_15m"
_LIVE_BARS_LOCK = threading.RLock()
_LIVE_BARS: Dict[str, Any] = {"date": None, "bars": {}, "last": {}, "running": False, "saved_at": 0.0}
_LIVE_EXTRA_SYMBOLS: set = set()
_LIVE_EXTRA_LOCK = threading.Lock()


def _live_bars_add_symbols(syms: List[str]) -> None:
    """Add symbols to the 1m-bar sampler (e.g. fresh filing names outside the universe)."""
    with _LIVE_EXTRA_LOCK:
        for s in syms or []:
            c = str(s or "").strip().upper()
            if c:
                _LIVE_EXTRA_SYMBOLS.add(c)
_LIVE_HIST: Dict[str, Any] = {"date": None, "by_sym": {}}


_0915_BACKFILLED_DATE: str = ""


def _backfill_0915_if_missing(today_d: str, bars: Dict[str, Any]) -> None:
    """If the server starts after 09:30, backfill the 09:15 15m ORB bar via yfinance so V4-V8 never see orb_hi=0."""
    global _0915_BACKFILLED_DATE
    if _0915_BACKFILLED_DATE == today_d:
        return
    now_ist = _now_ist()
    if now_ist.weekday() >= 5 or now_ist.strftime("%H:%M") < "09:31":
        return
    need = [s for s, r in bars.items() if isinstance(r, dict) and "09:15" not in r]
    if len(need) < 20:
        _0915_BACKFILLED_DATE = today_d
        return
    _0915_BACKFILLED_DATE = today_d
    try:
        for i in range(0, len(need), 150):
            chunk = need[i:i + 150]
            raw, _ = _yf_download_guarded([f"{s}.NS" for s in chunk], period="1d", interval="15m",
                                          group_by="ticker", threads=True, timeout=15.0)
            if raw is None or raw.empty:
                continue
            for s in chunk:
                tkr = f"{s}.NS"
                try:
                    sub = raw[tkr] if isinstance(raw.columns, pd.MultiIndex) and tkr in raw.columns.levels[0] else (raw if len(chunk) == 1 else None)
                    if sub is None or sub.empty:
                        continue
                    sub = sub.dropna().copy()
                    sub.columns = [str(col).lower() for col in sub.columns]
                    if sub.index.tz is not None:
                        sub.index = sub.index.tz_convert("Asia/Kolkata").tz_localize(None)
                    b15 = sub[sub.index.strftime("%Y-%m-%d %H:%M") == f"{today_d} 09:15"]
                    if not b15.empty:
                        r0 = b15.iloc[0]
                        bars[s]["09:15"] = [round(float(r0["open"]), 2), round(float(r0["high"]), 2),
                                            round(float(r0["low"]), 2), round(float(r0["close"]), 2), int(r0["volume"])]
                except Exception:
                    pass
    except Exception:
        pass


def _live_bars_ensure(today_d: str) -> None:
    if _LIVE_BARS.get("date") == today_d:
        return
    bars: Dict[str, Any] = {}
    try:
        p = LIVE_BARS_DIR / f"{today_d}.json"
        if p.exists():
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                bars = raw
    except Exception:
        bars = {}
    # 1m bars survive a restart. rvol and jump5 need the last 20-50 minutes; holding them
    # only in memory meant every restart zeroed those features for the next 10-20 minutes.
    m1: Dict[str, Any] = {}
    try:
        p1 = LIVE_BARS_DIR / f"{today_d}_m1.json"
        if p1.exists():
            raw1 = json.loads(p1.read_text(encoding="utf-8"))
            if isinstance(raw1, dict):
                cutoff = (_now_ist() - datetime.timedelta(minutes=50)).strftime("%H:%M")
                for s, mins in raw1.items():
                    if not isinstance(mins, dict):
                        continue
                    kept = {k: v for k, v in mins.items() if str(k) >= cutoff and isinstance(v, list)}
                    if kept:
                        m1[str(s)] = kept
    except Exception:
        m1 = {}
    _backfill_0915_if_missing(today_d, bars)
    _LIVE_BARS.update({"date": today_d, "bars": bars, "last": {}, "saved_at": 0.0, "m1": m1, "m5": {}})


def _live_bars_save(force: bool = False) -> None:
    with _LIVE_BARS_LOCK:
        now_t = time.time()
        if not force and now_t - float(_LIVE_BARS.get("saved_at") or 0.0) < 30.0:
            return
        _LIVE_BARS["saved_at"] = now_t
        day = _LIVE_BARS.get("date")
        bars = _LIVE_BARS.get("bars") or {}
        if not day:
            return
        payload = {s: v for s, v in bars.items() if v}
        m1_payload = {s: v for s, v in (_LIVE_BARS.get("m1") or {}).items() if v}
    try:
        LIVE_BARS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = LIVE_BARS_DIR / f"{day}.json.tmp"
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp, LIVE_BARS_DIR / f"{day}.json")
        if m1_payload:
            tmp1 = LIVE_BARS_DIR / f"{day}_m1.json.tmp"
            tmp1.write_text(json.dumps(m1_payload, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp1, LIVE_BARS_DIR / f"{day}_m1.json")
    except Exception:
        pass


def _live_bars_fold(today_d: str, quotes: Dict[str, Dict[str, Any]]) -> None:
    """Fold one quote sample into today's 15m bars (open/high/low/close/volume)."""
    now_ist = _now_ist()
    bucket = now_ist.replace(minute=(now_ist.minute // 15) * 15, second=0, microsecond=0)
    key = bucket.strftime("%H:%M")
    with _LIVE_BARS_LOCK:
        _live_bars_ensure(today_d)
        bars = _LIVE_BARS["bars"]
        last = _LIVE_BARS["last"]
        m1 = _LIVE_BARS.setdefault("m1", {})
        m5 = _LIVE_BARS.setdefault("m5", {})
        for sym, q in quotes.items():
            try:
                ltp = float(q.get("ltp") or 0.0)
                qh = float(q.get("high") or 0.0)
                ql = float(q.get("low") or 0.0)
                vol = int(q.get("volume") or 0)
            except Exception:
                continue
            if ltp <= 0:
                continue
            rows = bars.setdefault(sym, {})
            row = rows.get(key)
            prev = last.get(sym) or {}
            first = not prev
            if row is None:
                # The 09:15 bar opens at the day's open; every later bar opens at the last
                # sampled price. Using the day open for a mid-day bar made high < open.
                o = float(q.get("open") or ltp) if key == "09:15" else float(prev.get("close") or ltp)
                row = rows[key] = [round(o, 2), round(ltp, 2), round(ltp, 2), round(ltp, 2), 0]
            row[1] = round(max(row[1], ltp), 2)
            row[2] = round(min(row[2], ltp), 2)
            row[3] = round(ltp, 2)
            # A new day high/low between two samples was made in this bar. The first sample of
            # a session is skipped: its day high/low may belong to bars before the poller ran.
            if (not first) or key == "09:15":
                if qh > 0 and qh > float(prev.get("high") or 0.0):
                    row[1] = round(max(row[1], qh), 2)
                if ql > 0 and (float(prev.get("low") or 0.0) <= 0.0 or ql < float(prev.get("low") or 0.0)):
                    row[2] = round(min(row[2], ql), 2)
            pv = int(prev.get("vol") or 0)
            if vol > 0 and vol >= pv and ((not first) or key == "09:15"):
                row[4] = int(row[4]) + (vol - pv)
            # 1-minute bars from the same samples, for the live 1m confirmation (no broker
            # candle call needed). Only the last ~50 minutes are kept in memory.
            mkey = now_ist.strftime("%H:%M")
            m1s = m1.setdefault(sym, {})
            mrow = m1s.get(mkey)
            if mrow is None:
                mo = float(q.get("open") or ltp) if (mkey == "09:15" and first) else float(prev.get("close") or ltp)
                mrow = m1s[mkey] = [round(mo, 2), round(ltp, 2), round(ltp, 2), round(ltp, 2), 0]
            mrow[1] = round(max(mrow[1], ltp), 2)
            mrow[2] = round(min(mrow[2], ltp), 2)
            mrow[3] = round(ltp, 2)
            if vol > 0 and vol >= pv and ((not first) or key == "09:15"):
                mrow[4] = int(mrow[4]) + (vol - pv)
            # 5-minute bars for Liquidity Sweep V1 (5m), same samples, kept for the day.
            k5 = f"{now_ist.hour:02d}:{(now_ist.minute // 5) * 5:02d}"
            m5s = m5.setdefault(sym, {})
            r5 = m5s.get(k5)
            if r5 is None:
                o5 = float(q.get("open") or ltp) if (k5 == "09:15" and first) else float(prev.get("close") or ltp)
                r5 = m5s[k5] = [round(o5, 2), round(ltp, 2), round(ltp, 2), round(ltp, 2), 0]
            r5[1] = round(max(r5[1], ltp), 2)
            r5[2] = round(min(r5[2], ltp), 2)
            r5[3] = round(ltp, 2)
            if vol > 0 and vol >= pv and ((not first) or key == "09:15"):
                r5[4] = int(r5[4]) + (vol - pv)
            last[sym] = {"close": ltp, "vol": vol, "high": qh, "low": ql}
        # Drop 1m bars older than 50 minutes.
        cutoff = (now_ist - datetime.timedelta(minutes=50)).strftime("%H:%M")
        for _s in list(m1):
            _m = m1[_s]
            for _k in [k for k in _m if k < cutoff]:
                _m.pop(_k, None)


def _live_bars_poll(today_d: str, syms: List[str]) -> int:
    try:
        from backend_py.engine.angel_engine import angel_engine
        if not (angel_engine.is_connected() or angel_engine.authenticate()):
            return 0
        quotes = angel_engine.get_quotes(syms, max_age_seconds=10.0) or {}
        missing = [s for s in syms if s not in quotes]
        if missing:
            quotes.update(angel_engine.get_quotes(missing, max_age_seconds=0.0) or {})
    except Exception as exc:
        print(f"[StrategyLiveTracker] live bars poll error: {exc}")
        return 0
    if quotes:
        _live_bars_fold(today_d, quotes)
        _angel_day_hl_note_quotes(today_d, quotes)
        _live_bars_save()
    return len(quotes)


def _live_bars_thread() -> None:
    """Polls the broker's live quotes for the whole universe every 15 s and builds 15m bars."""
    if _LIVE_BARS.get("running"):
        return
    _LIVE_BARS["running"] = True

    def _run():
        while True:
            try:
                now = _now_ist()
                hhmm = now.strftime("%H:%M")
                if now.weekday() < 5 and "09:10" <= hhmm <= "15:35":
                    syms = _load_universe_symbols()
                    with _LIVE_EXTRA_LOCK:
                        extra = [s for s in _LIVE_EXTRA_SYMBOLS if s not in syms]
                    if extra:
                        syms = syms + extra
                    _live_bars_poll(now.strftime("%Y-%m-%d"), syms)
                else:
                    _live_bars_save(force=True)
            except Exception as exc:
                print(f"[StrategyLiveTracker] live bars loop error: {exc}")
            time.sleep(15)

    threading.Thread(target=_run, daemon=True, name="live-15m-bars").start()


def _live_hist_ensure(today_d: str) -> None:
    """Loads prior sessions' 15m bars once per day, for ATR(14) and the 20-bar volume average."""
    if _LIVE_HIST.get("date") == today_d:
        return
    by_sym: Dict[str, List[List[Any]]] = {}
    try:
        files = sorted(LIVE_BARS_DIR.glob("*.json"))[-6:]
    except Exception:
        files = []
    for p in files:
        if p.stem >= today_d:
            continue
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(raw, dict):
            continue
        for sym, rows in raw.items():
            if not isinstance(rows, dict):
                continue
            for t in sorted(rows):
                r = rows[t]
                if isinstance(r, list) and len(r) >= 5:
                    by_sym.setdefault(sym, []).append([t] + [float(x) for x in r[:5]])
    _LIVE_HIST.update({"date": today_d, "by_sym": by_sym})


_LIVE_SWEEP_REJECTED: Dict[str, Any] = {"date": "", "keys": set()}
SWEEP_CONFIRM_MIN = 2
SWEEP_CALL_MAX_AGE_MIN = 30


def _sweep_confirmed_recent(conf_ts) -> bool:
    """A confirmation older than 30 minutes is not a live call. It only happens after a
    restart or a long scan gap: the sweep bar is hours old and the entry price is gone."""
    try:
        age = _now_ist().replace(tzinfo=None) - pd.Timestamp(conf_ts).to_pydatetime()
        return age.total_seconds() <= SWEEP_CALL_MAX_AGE_MIN * 60.0
    except Exception:
        return False


def _sweep_1m_confirm(df1, bar_end_ts, side: str, level: float, max_minutes: int = SWEEP_CONFIRM_MIN):
    """1m confirmation of a 15m sweep: the first 1m bar after the sweep bar that closes beyond
    the sweep extreme (SHORT: close < sweep low; LONG: close > sweep high) within max_minutes.
    Returns (timestamp, close) or None. Tested on 66 sessions: PF 1.02 (instant) -> 1.61."""
    try:
        end = pd.Timestamp(bar_end_ts)
        sub = df1[(df1.index > end) & (df1.index <= end + pd.Timedelta(minutes=max_minutes))]
    except Exception:
        return None
    if sub is None or sub.empty:
        return None
    for ts, r in sub.iterrows():
        try:
            c = float(r["close"])
        except Exception:
            continue
        if side == "SHORT" and c < level:
            return ts, c
        if side == "LONG" and c > level:
            return ts, c
    return None


def _scan_live_quote_sweeps(today_str: str, existing_keys: set) -> List[Dict[str, Any]]:
    """Liquidity Sweep V1 + Base on the live 15m bars of all 1,006 names, every minute 09:25-15:10.

    The shape is screened on the quote-built bars (no broker candle call). A name that passes is
    confirmed with exact Angel One 1m candles; only a confirmed bar becomes a call.
    """
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    if now.weekday() >= 5 or not ("09:25" <= hhmm <= "14:45"):
        return []
    if _LIVE_SWEEP_REJECTED.get("date") != today_str:
        _LIVE_SWEEP_REJECTED.clear()
        _LIVE_SWEEP_REJECTED.update({"date": today_str, "keys": set()})
    rejected = _LIVE_SWEEP_REJECTED["keys"]
    _live_bars_ensure(today_str)
    _live_hist_ensure(today_str)
    with _LIVE_BARS_LOCK:
        bars_snapshot = {s: dict(v) for s, v in (_LIVE_BARS.get("bars") or {}).items() if v}
    if not bars_snapshot:
        return []
    ref = _angel_ref_load(today_str).get("symbols") or {}
    if not ref:
        return []
    fno_set = set(_load_fno_symbols())
    hist_by_sym = _LIVE_HIST.get("by_sym") or {}
    now_min = now.hour * 60 + now.minute
    now_iso = now.isoformat()
    queue: List[Dict[str, Any]] = []

    for sym, rows in bars_snapshot.items():
        r = ref.get(sym)
        if not r:
            continue
        pdh = float(r.get("pdh") or 0.0)
        pdl = float(r.get("pdl") or 0.0)
        h3_max = float(r.get("h3_max") or pdh)
        if pdh <= 0 and pdl <= 0:
            continue
        hist = hist_by_sym.get(sym) or []
        series = list(hist) + [[t] + list(rows[t]) for t in sorted(rows)]
        if not series:
            continue
        vols = [float(x[5]) for x in series]
        trs = []
        for i in range(1, len(series)):
            h_i, l_i, pc_i = float(series[i][2]), float(series[i][3]), float(series[i - 1][4])
            trs.append(max(h_i - l_i, abs(h_i - pc_i), abs(l_i - pc_i)))
        atr = float(np.mean(trs[-14:])) if len(trs) >= 5 else 0.0
        _avg_bar_v = float(_get_univ_liq(sym).get("avgVol20") or 0.0) / 25.0
        _pos_vols = [x for x in vols[-21:-1] if x > 0]
        vol20 = _avg_bar_v if _avg_bar_v > 0 else (float(np.median(_pos_vols)) if len(_pos_vols) >= 6 else 0.0)
        if atr <= 0 and pdh > pdl:
            atr = (pdh - pdl) / 15.0
        if atr <= 0 or vol20 <= 0:
            continue
        is_fno = sym in fno_set
        req_vr = 1.5 if is_fno else 2.0
        for t in sorted(rows):
            if t < "09:15" or t > "14:45":
                continue
            try:
                bh, bm = int(t[:2]), int(t[3:5])
            except Exception:
                continue
            if now_min < bh * 60 + bm + 15:
                continue  # bar still forming
            o, h, l, c, v = [float(x) for x in rows[t][:5]]
            rng = h - l
            if rng <= 0:
                continue
            hi_w = (h - max(o, c)) / rng
            lo_w = (min(o, c) - l) / rng
            vr = v / vol20 if vol20 > 0 else 0.0
            if vr < req_vr:
                continue
            hits = []
            if h > pdh and c < pdh and c < o and hi_w >= 0.70:
                hits.append(("intraday_15m_pdh_sweep_short", "Liquidity Sweep V1", "SHORT", hi_w))
            if pdl > 0 and l < pdl and c > pdl and c > o and lo_w >= 0.70:
                hits.append(("intraday_15m_pdh_sweep_short", "Liquidity Sweep V1", "LONG", lo_w))
            if h > pdh and c < pdh and c < o and hi_w >= 0.50:
                hits.append(("intraday_pdh_pdl_sweep_v3", "Liquidity Sweep Base", "SHORT", hi_w))
            if pdl > 0 and l < pdl and c > pdl and c > o and lo_w >= 0.50:
                hits.append(("intraday_pdh_pdl_sweep_v3", "Liquidity Sweep Base", "LONG", lo_w))
            for sid, name, side, wick in hits:
                if (today_str, sid, sym) in existing_keys:
                    continue
                if (sid, sym, t) in rejected:
                    continue
                # A sweep bar too old to get a recent 1m confirmation (after a restart or a long
                # gap) is dropped here, before any broker candle call.
                if now_min - (bh * 60 + bm + 15) > SWEEP_CONFIRM_MIN + SWEEP_CALL_MAX_AGE_MIN:
                    rejected.add((sid, sym, t))
                    continue
                queue.append({"sym": sym, "sid": sid, "name": name, "side": side, "time": t,
                              "pdh": pdh, "pdl": pdl, "is_fno": is_fno, "wick": wick * 100.0})

    if not queue:
        return []
    # Exact confirmation: one broker candle set per name, newest bar first, at most 10 a pass.
    queue.sort(key=lambda x: x["time"], reverse=True)
    new_calls: List[Dict[str, Any]] = []
    fetched: set = set()
    for item in queue:
        # Cap the broker candle calls per pass (successes and failures) so a long queue cannot
        # stall the whole tracker pass on the candle rate limit.
        if len(fetched) >= 10:
            break
        sym = item["sym"]
        if sym in fetched:
            continue
        fetched.add(sym)
        df1 = _fetch_angel_1m_df(sym, today_str)
        if df1 is None or df1.empty:
            continue
        df = df1.resample("15min", origin="start_day", offset="15min").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna()
        df["date"] = df.index.strftime("%Y-%m-%d")
        df["time"] = df.index.strftime("%H:%M")
        pc = df["close"].shift(1)
        tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
        df["atr14"] = tr.rolling(14).mean()
        df["vol20"] = df["volume"].rolling(20).mean().shift(1)
        sel = df[(df["date"] == today_str) & (df["time"] == item["time"])]
        if sel.empty:
            continue
        row = sel.iloc[0]
        atr_e = float(row["atr14"]) if np.isfinite(row["atr14"]) else 0.0
        v20_e = float(row["vol20"]) if np.isfinite(row["vol20"]) else 0.0
        if atr_e <= 0 or v20_e <= 0:
            continue
        o, h, l, c, v = (float(row[k]) for k in ("open", "high", "low", "close", "volume"))
        rng = h - l
        if rng <= 0:
            continue
        hi_w = (h - max(o, c)) / rng
        lo_w = (min(o, c) - l) / rng
        vr_e = v / v20_e if v20_e > 0 else 0.0
        req_vr = 1.5 if item["is_fno"] else 2.0
        if vr_e < req_vr:
            continue
        side = item["side"]
        if side == "SHORT":
            ok = h > item["pdh"] and c < item["pdh"] and c < o and hi_w >= (0.70 if item["sid"] == "intraday_15m_pdh_sweep_short" else 0.50)
        else:
            ok = item["pdl"] > 0 and l < item["pdl"] and c > item["pdl"] and c > o and lo_w >= (0.70 if item["sid"] == "intraday_15m_pdh_sweep_short" else 0.50)
        if not ok:
            rejected.add((item["sid"], sym, item["time"]))
            continue
        bar_end = sel.index[0] + pd.Timedelta(minutes=15)
        conf = _sweep_1m_confirm(df1, bar_end, side, l if side == "SHORT" else h)
        if conf is None:
            if _now_ist().replace(tzinfo=None) > bar_end + pd.Timedelta(minutes=SWEEP_CONFIRM_MIN):
                rejected.add((item["sid"], sym, item["time"]))
            continue
        conf_ts, ep = conf
        if not _sweep_confirmed_recent(conf_ts):
            rejected.add((item["sid"], sym, item["time"]))
            continue
        sl = (h + 0.5 * atr_e) if side == "SHORT" else (l - 0.5 * atr_e)
        if (side == "SHORT" and sl <= ep) or (side == "LONG" and sl >= ep):
            rejected.add((item["sid"], sym, item["time"]))
            continue
        rp = abs(sl - ep) / ep if ep > 0 else 0.0
        if not (0.003 <= rp <= 0.025):
            rejected.add((item["sid"], sym, item["time"]))
            continue
        tgt_dist = max(2.0 * abs(sl - ep), ep * 0.010)
        tgt = (ep - tgt_dist) if side == "SHORT" else (ep + tgt_dist)
        ts = sel.index[0]
        of_ctx = _get_15m_orderflow_context(df1, df, ts, lookback=5, symbol=sym)
        if item["sid"] == "intraday_15m_pdh_sweep_short":
            m5 = of_ctx.get("m5_footprints") or []
            last_m5 = float(m5[-1]["delta_pct"]) if m5 else 0.0
            if side == "SHORT" and last_m5 > -10.0:
                rejected.add((item["sid"], sym, item["time"]))
                continue
            if side == "LONG" and last_m5 < 10.0:
                rejected.add((item["sid"], sym, item["time"]))
                continue
        wick_pct = (hi_w if side == "SHORT" else lo_w) * 100.0
        lvl = f"PDH {item['pdh']:.2f}" if side == "SHORT" else f"PDL {item['pdl']:.2f}"
        m5_txt = ", ".join("%+.0f%%" % float(x.get("delta_pct") or 0.0)
                          for x in (of_ctx.get("m5_footprints") or []))
        conf_hhmm = conf_ts.strftime("%H:%M")
        reason = (f"LIVE 15m Swept {lvl} (Wick {wick_pct:.0f}%) | 1m confirm {conf_hhmm} "
                  f"(1m close beyond sweep extreme) | RVOL {vr_e:.1f}x | 5m: [{m5_txt}]")
        call = _build_sweep_call(item["sid"], item["name"], today_str, conf_hhmm, sym,
                                 item["is_fno"], side, ep, sl, tgt, vr_e, of_ctx, reason,
                                 "ANGEL_ONE", now_iso)
        call["rvol_basis"] = "bars20"
        new_calls.append(call)
        existing_keys.add((today_str, item["sid"], sym))
    if new_calls:
        print(f"[StrategyLiveTracker] live quote sweep: {len(new_calls)} calls from {len(queue)} candidates")
    return new_calls


_FAST_SWEEP_STATE: Dict[str, Any] = {"running": False}
_FAST_STATE_FILE = ROOT_DIR / "data" / "live_sweep_fast_state.json"
_FAST_STATE_TS = [0.0]


def _fast_state_write(d: Dict[str, Any]) -> None:
    t = time.time()
    if t - _FAST_STATE_TS[0] < 15.0:
        return
    _FAST_STATE_TS[0] = t
    try:
        _FAST_STATE_FILE.write_text(json.dumps(d), encoding="utf-8")
    except Exception:
        pass


def _of_ctx_span(m1: Dict[str, Any], lo: int, hi: int, prev_lo: int, prev_hi: int) -> Dict[str, Any]:
    """Order-flow context from quote-built 1m bars over [lo, hi) minutes vs [prev_lo, prev_hi)."""
    def _hm(lbl):
        return int(lbl[:2]) * 60 + int(lbl[3:5])

    cur, prev = [], []
    for lbl in sorted(m1):
        v = m1[lbl]
        if not isinstance(v, list) or len(v) < 5:
            continue
        lm = _hm(lbl)
        if lo <= lm < hi:
            cur.append((lm, v))
        elif prev_lo <= lm < prev_hi:
            prev.append((lm, v))

    def _delta(rs):
        bv = sum(float(v[4]) for _, v in rs if float(v[3]) >= float(v[0]))
        sv = sum(float(v[4]) for _, v in rs if float(v[3]) < float(v[0]))
        tv = bv + sv
        return ((100.0 * (bv - sv) / tv) if tv > 0 else 0.0), bv, sv

    cur_d, buy_vol, sell_vol = _delta(cur)
    prev_d, _, _ = _delta(prev)
    span = hi - lo
    n_chunks = 3 if span >= 15 else 1
    step = max(1, span // n_chunks)
    m5 = []
    for k in range(n_chunks):
        a, b = lo + step * k, lo + step * (k + 1)
        chunk = [(lm, v) for lm, v in cur if a <= lm < b]
        m5.append({"delta_pct": round(_delta(chunk)[0], 1)})
    m1_fp = [{"delta_pct": 100.0 if float(v[3]) >= float(v[0]) else -100.0} for _, v in cur[-9:]]
    return {
        "cur_delta": round(cur_d, 1),
        "prev_delta": round(prev_d, 1),
        "shift": round(cur_d - prev_d, 1),
        "prev_deltas": [],
        "buy_vol": int(buy_vol),
        "sell_vol": int(sell_vol),
        "m1_footprints": m1_fp,
        "m5_footprints": m5,
        "orderflow_source": "QUOTE_1M_ESTIMATED",
    }


def _quote_of_ctx(m1: Dict[str, Any], bar_lbl: str, sym: str) -> Dict[str, Any]:
    b0 = int(bar_lbl[:2]) * 60 + int(bar_lbl[3:5])
    return _of_ctx_span(m1, b0, b0 + 15, b0 - 15, b0)


def _verify_angel_bar_sweep(sym: str, today_str: str, bar_lbl: str, bar_mins: int,
                            side: str, pdh: float, pdl: float, min_wick: float,
                            require_dir_body: bool = True, m1_fallback: Optional[Dict[str, Any]] = None,
                            quote_bar: Optional[Any] = None):
    """Verify a quote-bar sweep candidate against 10s SnapQuote bars, Angel 1m candles, dense 1m quote bars, or saved bar."""
    try:
        b0 = int(bar_lbl[:2]) * 60 + int(bar_lbl[3:5])
        b1 = b0 + bar_mins
        o = h = l = c = v = 0.0
        have_bar = False

        # 1) In-memory 10s SnapQuote bars (0ms, immune to getCandleData rate limits)
        try:
            b10s = angel_snap_recorder.get_10s_bars(sym) or []
            sub10 = []
            for bx in b10s:
                dt_x = datetime.datetime.fromtimestamp(
                    bx["timestamp"] / 1000.0,
                    tz=datetime.timezone(datetime.timedelta(hours=5, minutes=30)),
                )
                if dt_x.strftime("%Y-%m-%d") == today_str:
                    m_x = dt_x.hour * 60 + dt_x.minute
                    if b0 <= m_x < b1:
                        sub10.append(bx)
            if len(sub10) >= 3:
                o = float(sub10[0].get("open") or 0.0)
                h = max(float(bx.get("high") or 0.0) for bx in sub10)
                lows = [float(bx.get("low") or 0.0) for bx in sub10 if float(bx.get("low") or 0.0) > 0]
                l = min(lows) if lows else 0.0
                c = float(sub10[-1].get("close") or 0.0)
                v = sum(float(bx.get("volume") or 0.0) for bx in sub10)
                if o > 0 and h > 0 and l > 0 and c > 0:
                    have_bar = True
        except Exception:
            pass

        # 2) Real Angel One 1m OHLCV candles (when not rate-limited)
        if not have_bar:
            df1_a = _fetch_angel_1m_df(sym, today_str)
            if df1_a is not None and not df1_a.empty:
                df1_a = df1_a.copy()
                df1_a.columns = [str(c).lower() for c in df1_a.columns]
                if df1_a.index.tz is not None:
                    df1_a.index = df1_a.index.tz_convert("Asia/Kolkata").tz_localize(None)
                t_start = pd.Timestamp(f"{today_str} {b0 // 60:02d}:{b0 % 60:02d}:00")
                t_end = t_start + pd.Timedelta(minutes=bar_mins)
                sub = df1_a[(df1_a.index >= t_start) & (df1_a.index < t_end)]
                if not sub.empty:
                    o = float(sub["open"].iloc[0])
                    h = float(sub["high"].max())
                    l = float(sub["low"].min())
                    c = float(sub["close"].iloc[-1])
                    v = float(sub["volume"].sum())
                    have_bar = True

        # 3) Dense 1m quote bars fallback (require enough 1m points so a mid-bar restart fragment doesn't distort OHLC)
        if not have_bar and m1_fallback:
            pts = []
            for lbl in sorted(m1_fallback):
                vv = m1_fallback[lbl]
                if isinstance(vv, list) and len(vv) >= 5:
                    lm = int(lbl[:2]) * 60 + int(lbl[3:5])
                    if b0 <= lm < b1:
                        pts.append(vv)
            min_pts = 5 if bar_mins >= 15 else 2
            if len(pts) >= min_pts:
                o = float(pts[0][0])
                h = max(float(x[1]) for x in pts)
                l = min(float(x[2]) for x in pts)
                c = float(pts[-1][3])
                v = sum(float(x[4]) for x in pts)
                have_bar = True

        # 4) Saved live_15m/m5 bar fallback when broker 1m is rate-limited after a mid-bar restart
        if not have_bar and quote_bar is not None and isinstance(quote_bar, (list, tuple)) and len(quote_bar) >= 5:
            qo, qh, ql, qc, qv = [float(x) for x in quote_bar[:5]]
            if qo > 0 and qh > ql > 0 and qc > 0 and qv > 0:
                o, h, l, c, v = qo, qh, ql, qc, qv
                have_bar = True

        if not have_bar:
            return None
        rng = h - l
        if rng <= 0:
            return None
        if side == "SHORT":
            w = (h - max(o, c)) / rng
            ok = (pdh > 0 and h > pdh and c < pdh and w >= min_wick and (not require_dir_body or c < o))
            return (o, h, l, c, v, w) if ok else None
        w = (min(o, c) - l) / rng
        ok = (pdl > 0 and l < pdl and c > pdl and w >= min_wick and (not require_dir_body or c > o))
        return (o, h, l, c, v, w) if ok else None
    except Exception:
        return None


def _fast_sweep_tick() -> List[Dict[str, Any]]:
    """Real-time calls from the quote-built bars, ticked every 3 s: Liquidity Sweep V1 (15m),
    Liquidity Sweep V1 (5m), Liquidity Sweep Base (V3) and Old/SSRN Fake Breakout V2 (15m).

    Looks only at the bar that just closed (and the one before it while its 1m confirmation
    window is open). Entry = the confirming 1m quote-bar close. No broker candle call here, so
    the candle rate limit cannot delay a call. All ~1,000 stocks are checked.
    """
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    if now.weekday() >= 5 or not ("09:30" <= hhmm <= "14:45"):
        _fast_state_write({"at": now.isoformat(), "hhmm": hhmm, "window": False})
        return []
    today_str = now.strftime("%Y-%m-%d")
    _live_bars_ensure(today_str)
    if _LIVE_SWEEP_REJECTED.get("date") != today_str:
        _LIVE_SWEEP_REJECTED.clear()
        _LIVE_SWEEP_REJECTED.update({"date": today_str, "keys": set()})
    rejected = _LIVE_SWEEP_REJECTED["keys"]
    _live_hist_ensure(today_str)
    now_min = now.hour * 60 + now.minute

    def _labels(step, min_min):
        b = now_min - (now_min % step)
        out = []
        for back in (step * 2, step):
            mm = b - back
            if mm >= min_min:
                lbl = f"{mm // 60:02d}:{mm % 60:02d}"
                if mm + step <= 14 * 60 + 45:
                    out.append(lbl)
        return out

    labels15 = _labels(15, 9 * 60 + 15)
    labels5 = _labels(5, 9 * 60 + 30)
    if not labels15 and not labels5:
        _fast_state_write({"at": now.isoformat(), "hhmm": hhmm, "window": True, "labels": []})
        return []
    with _LIVE_BARS_LOCK:
        bars_snap = {s: dict(v) for s, v in (_LIVE_BARS.get("bars") or {}).items() if v}
        m1_snap = {s: dict(v) for s, v in (_LIVE_BARS.get("m1") or {}).items() if v}
        m5_snap = {s: dict(v) for s, v in (_LIVE_BARS.get("m5") or {}).items() if v}
    if not bars_snap:
        return []
    ref = _angel_ref_load(today_str).get("symbols") or {}
    if not ref:
        return []
    _fast_state_write({"at": now.isoformat(), "hhmm": hhmm, "window": True,
                       "labels": labels15, "labels5": labels5, "bars": len(bars_snap),
                       "m1": len(m1_snap), "m5": len(m5_snap), "ref": len(ref)})
    fno_set = set(_load_fno_symbols())
    hist_by_sym = _LIVE_HIST.get("by_sym") or {}
    with _LOCK:
        _h = _load_history()
        existing_keys = {(c.get("date"), c.get("strategy_id"), c.get("symbol"))
                         for c in _h.get("calls", [])}
    new_calls: List[Dict[str, Any]] = []
    now_iso = now.isoformat()
    b15_closed = now_min - (now_min % 15) - 15
    last_closed15 = f"{b15_closed // 60:02d}:{b15_closed % 60:02d}"

    def _confirm(m1d, end_min, side, level, max_min=None):
        _lim = SWEEP_CONFIRM_MIN if max_min is None else max_min
        for lbl in sorted(m1d):
            vv = m1d[lbl]
            if not isinstance(vv, list) or len(vv) < 5:
                continue
            lm = int(lbl[:2]) * 60 + int(lbl[3:5])
            if lm < end_min or lm > end_min + _lim:
                continue
            if lbl >= hhmm:
                break  # this minute is still forming
            cl = float(vv[3])
            if (side == "SHORT" and cl < level) or (side == "LONG" and cl > level):
                return lbl, cl
        return None

    def _emit(call):
        new_calls.append(call)
        existing_keys.add((today_str, call["strategy_id"], call["symbol"]))

    for sym, rows in bars_snap.items():
        r = ref.get(sym)
        if not r:
            continue
        pdh = float(r.get("pdh") or 0.0)
        pdl = float(r.get("pdl") or 0.0)
        h3_max = float(r.get("h3_max") or pdh)
        if pdh <= 0 and pdl <= 0:
            continue
        cand15 = [t for t in labels15 if t in rows]
        rows5 = m5_snap.get(sym) or {}
        cand5 = [t for t in labels5 if t in rows5]
        if not cand15 and not cand5:
            continue
        hist_rows = hist_by_sym.get(sym) or []
        series = list(hist_rows) + [[t] + list(rows[t]) for t in sorted(rows) if t <= last_closed15]
        if not series:
            continue
        vols = [float(x[5]) for x in series]
        trs = []
        for i in range(1, len(series)):
            h_i, l_i, pc_i = float(series[i][2]), float(series[i][3]), float(series[i - 1][4])
            trs.append(max(h_i - l_i, abs(h_i - pc_i), abs(l_i - pc_i)))
        atr = float(np.mean(trs[-14:])) if len(trs) >= 5 else 0.0
        _avg_bar_v = float(_get_univ_liq(sym).get("avgVol20") or 0.0) / 25.0
        _pos_vols = [x for x in vols[-21:-1] if x > 0]
        vol20 = _avg_bar_v if _avg_bar_v > 0 else (float(np.median(_pos_vols)) if len(_pos_vols) >= 6 else 0.0)
        if atr <= 0 and pdh > pdl:
            atr = (pdh - pdl) / 15.0
        if atr <= 0 or vol20 <= 0:
            continue
        is_fno = sym in fno_set
        req_vr = 1.5 if is_fno else 2.0
        m1 = m1_snap.get(sym) or {}
        _orb_row = rows.get("09:15")
        orb_hi = float(_orb_row[1]) if (isinstance(_orb_row, (list, tuple)) and len(_orb_row) >= 5 and float(_orb_row[1]) > 0) else 0.0
        orb_lo = float(_orb_row[2]) if (isinstance(_orb_row, (list, tuple)) and len(_orb_row) >= 5 and float(_orb_row[2]) > 0) else 0.0
        # If 09:15-09:30 ORB already touched/broke PDH, PDL, or 3D-High, that level's liquidity is spent
        pdh_fresh = pdh > 0 and (orb_hi <= 0 or orb_hi < pdh)
        pdl_fresh = pdl > 0 and (orb_lo <= 0 or orb_lo > pdl)
        h3_fresh = h3_max > 0 and (orb_hi <= 0 or orb_hi < h3_max)

        # ---- 15m bars: Liquidity Sweep V1, Base (V3), Old/SSRN Fake Breakout V2
        for t in cand15:
            o, h, l, c, v = [float(x) for x in rows[t][:5]]
            rng = h - l
            if rng <= 0:
                continue
            hi_w = (h - max(o, c)) / rng
            lo_w = (min(o, c) - l) / rng
            vr = v / vol20 if vol20 > 0 else 0.0
            hits = []
            if vr >= req_vr:
                if h > pdh and c < pdh and c < o and hi_w >= 0.70:
                    hits.append(("intraday_15m_pdh_sweep_short", "Liquidity Sweep V1", "SHORT", hi_w))
                if pdl > 0 and l < pdl and c > pdl and c > o and lo_w >= 0.70:
                    hits.append(("intraday_15m_pdh_sweep_short", "Liquidity Sweep V1", "LONG", lo_w))
                if h > pdh and c < pdh and c < o and hi_w >= 0.50:
                    hits.append(("intraday_pdh_pdl_sweep_v3", "Liquidity Sweep Base", "SHORT", hi_w))
                if pdl > 0 and l < pdl and c > pdl and c > o and lo_w >= 0.50:
                    hits.append(("intraday_pdh_pdl_sweep_v3", "Liquidity Sweep Base", "LONG", lo_w))
            if vr >= 2.5 and c * v >= 10_000_000:
                if h > pdh and c < pdh and hi_w >= 0.70:
                    hits.append(("ssrn_fake_breakout_v2", "Old Breakout V2 (Fake Breakout)", "SHORT", hi_w))
                if pdl > 0 and l < pdl and c > pdl and lo_w >= 0.70:
                    hits.append(("ssrn_fake_breakout_v2", "Old Breakout V2 (Fake Breakout)", "LONG", lo_w))
            # ---- Liquidity Sweep V2 New (SSRN Morning Exhaustion: 09:30-11:30, Wick >= 70%, Directional Close, RVOL >= 2.0x, 5m Delta Aligned, 1.5R Target) ----
            sid_v2 = "intraday_15m_pdh_sweep_v2_new"
            body_r = abs(c - o) / rng
            b0v = int(t[:2]) * 60 + int(t[3:5])
            end_v = b0v + 15
            v2_side = None
            if "09:30" <= t <= "11:30" and vr >= 2.0:
                if h > pdh and c < pdh and c < o and hi_w >= 0.70:
                    v2_side = "SHORT"
                elif pdl > 0 and l < pdl and c > pdl and c > o and lo_w >= 0.70:
                    v2_side = "LONG"
            if v2_side and t == last_closed15 and now_min - end_v <= 1:
                if not (sid_v2 in RETIRED_STRATEGY_IDS
                        or (today_str, sid_v2, sym) in existing_keys
                        or (sid_v2, sym, t) in rejected):
                    _vr2 = _verify_angel_bar_sweep(
                        sym, today_str, t, 15, v2_side, pdh, pdl, 0.70, True, m1_fallback=m1)
                    if _vr2 is None:
                        rejected.add((sid_v2, sym, t))
                    else:
                        _vo2, h2, _l2, _vc2, _vv2, _w2 = _vr2
                        ep2 = round(_vc2, 2)
                        sl2 = round((h2 + 0.5 * atr) if v2_side == "SHORT" else (_l2 - 0.5 * atr), 2)
                        rp2 = abs(sl2 - ep2) / ep2 if ep2 > 0 else 0.0
                        of_ctx2 = _quote_of_ctx(m1, t, sym)
                        m5_v2 = of_ctx2.get("m5_footprints") or [{}]
                        last_d_v2 = float(m5_v2[-1].get("delta_pct") or 0.0)
                        of_ok_v2 = (last_d_v2 <= -10.0) if v2_side == "SHORT" else (last_d_v2 >= 10.0)
                        if not (0.003 <= rp2 <= 0.025) or not of_ok_v2:
                            rejected.add((sid_v2, sym, t))
                        else:
                            dist2 = 1.5 * abs(sl2 - ep2)
                            tgt2 = round((ep2 - dist2) if v2_side == "SHORT" else (ep2 + dist2), 2)
                            lvl2 = f"PDH {pdh:.2f}" if v2_side == "SHORT" else f"PDL {pdl:.2f}"
                            reason2 = (f"V2 SSRN {v2_side} Swept {lvl2} (Wick {_w2 * 100:.0f}%, 5mD {last_d_v2:+.0f}%) | "
                                       f"RVOL {vr:.1f}x | 0.5 ATR SL, 1.5R Target")
                            close_lbl = f"{end_v // 60:02d}:{end_v % 60:02d}"
                            call2 = _build_sweep_call(sid_v2, "Liquidity Sweep V2 New", today_str, close_lbl,
                                                      sym, is_fno, v2_side, ep2, sl2, tgt2, vr, of_ctx2,
                                                      reason2, "ANGEL_QUOTES", now_iso)
                            call2["rvol_basis"] = "bars20"
                            call2["bar_time"] = t
                            _emit(call2)
            # ---- Liquidity Sweep V3 New (SHORT only, morning bar close 09:30-11:45, RVOL + last-5m delta aligned, 1m confirm within 2 min) ----
            sid_v3 = "intraday_15m_pdh_sweep_v3_new"
            v3_side = None
            if end_v <= 11 * 60 + 45 and vr >= req_vr:
                if h > pdh and c < pdh and (hi_w >= 0.60 or body_r <= 0.25):
                    v3_side = "SHORT"
            if v3_side and 0 <= now_min - end_v <= 3 and not (
                sid_v3 in RETIRED_STRATEGY_IDS
                or (today_str, sid_v3, sym) in existing_keys
                or (sid_v3, sym, t) in rejected
            ):
                conf_v3 = None
                _lvl_v3 = pdh if v3_side == "SHORT" else pdl
                for _lbl3 in sorted(m1):
                    _vv3 = m1[_lbl3]
                    if not isinstance(_vv3, list) or len(_vv3) < 5 or _lbl3 >= hhmm:
                        continue
                    _lm3 = int(_lbl3[:2]) * 60 + int(_lbl3[3:5])
                    if end_v <= _lm3 <= end_v + 1:
                        _o1, _c1 = float(_vv3[0]), float(_vv3[3])
                        if (v3_side == "SHORT" and _c1 < _o1 and _c1 < _lvl_v3) or (v3_side == "LONG" and _c1 > _o1 and _c1 > _lvl_v3):
                            conf_v3 = (_lbl3, _c1)
                            break
                if conf_v3 is not None:
                    of_ctx3 = _quote_of_ctx(m1, t, sym)
                    _m5_v3 = of_ctx3.get("m5_footprints") or [{}]
                    _d5_v3 = float(_m5_v3[-1].get("delta_pct") or 0.0)
                    if _d5_v3 > -10.0:
                        rejected.add((sid_v3, sym, t))
                        _vr3 = None
                    else:
                        _vr3 = _verify_angel_bar_sweep(sym, today_str, t, 15, v3_side, pdh, pdl, 0.0, False, m1_fallback=m1)
                    if _vr3 is None:
                        rejected.add((sid_v3, sym, t))
                    else:
                        _vo3, h3, l3, _vc3, _vv3b, _w3 = _vr3
                        _rng3 = h3 - l3
                        _body3 = abs(_vc3 - _vo3) / _rng3 if _rng3 > 0 else 1.0
                        if _w3 < 0.60 and _body3 > 0.25:
                            rejected.add((sid_v3, sym, t))
                        else:
                            _lbl_c3, ep3 = conf_v3
                            ep3 = round(ep3, 2)
                            sl3 = round((h3 + 0.5 * atr) if v3_side == "SHORT" else (l3 - 0.5 * atr), 2)
                            rp3 = abs(sl3 - ep3) / ep3 if ep3 > 0 else 0.0
                            if 0.003 <= rp3 <= 0.030:
                                dist3 = max(2.0 * abs(sl3 - ep3), ep3 * 0.010)
                                tgt3 = round((ep3 - dist3) if v3_side == "SHORT" else (ep3 + dist3), 2)
                                lvl3_txt = f"PDH {pdh:.2f}" if v3_side == "SHORT" else f"PDL {pdl:.2f}"
                                shape3_txt = (f"Wick {_w3 * 100:.0f}%" if _w3 >= 0.60 else f"Body {_body3 * 100:.0f}%")
                                reason3 = (f"V3 NEW {v3_side} Swept {lvl3_txt} ({shape3_txt}) | RVOL {vr:.1f}x | 5mD {_d5_v3:+.0f}% | "
                                           f"1m confirm {_lbl_c3} | 0.5 ATR SL, 2.0R Target | exit 15:15")
                                call3 = _build_sweep_call(sid_v3, "Liquidity Sweep V3 New", today_str, _lbl_c3,
                                                          sym, is_fno, v3_side, ep3, sl3, tgt3, vr, of_ctx3,
                                                          reason3, "ANGEL_QUOTES", now_iso)
                                call3["rvol_basis"] = "bars20"
                                call3["bar_time"] = t
                                _emit(call3)
                elif now_min > end_v + 2:
                    rejected.add((sid_v3, sym, t))
            # ---- Liquidity Sweep V4 (New Filter), V5 (Unfiltered), V6 (New Filter) ----
            if t >= "09:30" and end_v <= 14 * 60 + 45 and vr >= req_vr and 0 <= now_min - end_v <= 3 and hi_w >= 0.65:
                _v_specs = (
                    ("intraday_15m_sweep_v4", "Liquidity Sweep V4 (New Filter)", 0.65, False, 1.5, 0.008, True),
                    ("intraday_15m_sweep_v5", "Liquidity Sweep V5", 0.70, True, 2.0, 0.010, False),
                    ("intraday_15m_sweep_v6", "Liquidity Sweep V6 (New Filter)", 0.70, True, 1.5, 0.008, True),
                )
                for _sid_o, _name_o, _min_wo, _req_ofo, _rmult_o, _mintgt_o, _use_fresh_o in _v_specs:
                    if (_sid_o in RETIRED_STRATEGY_IDS
                            or (today_str, _sid_o, sym) in existing_keys
                            or (_sid_o, sym, t) in rejected):
                        continue
                    if hi_w < _min_wo:
                        continue
                    _orb_lvl_name, _orb_lvl_val = None, 0.0
                    if (pdh_fresh if _use_fresh_o else pdh > 0) and h > pdh and c < pdh:
                        _orb_lvl_name, _orb_lvl_val = "PDH", pdh
                    elif orb_hi > 0 and h > orb_hi and c < orb_hi:
                        _orb_lvl_name, _orb_lvl_val = "15m ORB High", orb_hi
                    if _orb_lvl_name is None:
                        continue
                    conf_orb = None
                    for _lbl_o in sorted(m1):
                        _vvo = m1[_lbl_o]
                        if not isinstance(_vvo, list) or len(_vvo) < 5 or _lbl_o >= hhmm:
                            continue
                        _lmo = int(_lbl_o[:2]) * 60 + int(_lbl_o[3:5])
                        if end_v <= _lmo <= end_v + 1:
                            _oo1, _co1 = float(_vvo[0]), float(_vvo[3])
                            if _co1 < _oo1 and _co1 < _orb_lvl_val:
                                conf_orb = (_lbl_o, _co1)
                                break
                    if conf_orb is None:
                        if now_min > end_v + 2:
                            rejected.add((_sid_o, sym, t))
                        continue
                    _lbl_co, _epo = conf_orb
                    _epo = round(_epo, 2)
                    _of_ctx_o = _quote_of_ctx(m1, t, sym)
                    _m5_o = _of_ctx_o.get("m5_footprints") or [{}]
                    _d5_o = float(_m5_o[-1].get("delta_pct") or 0.0)
                    if _req_ofo and _d5_o > -10.0:
                        rejected.add((_sid_o, sym, t))
                        continue
                    _vro = _verify_angel_bar_sweep(
                        sym, today_str, t, 15, "SHORT", _orb_lvl_val, 0.0, _min_wo, False, m1_fallback=m1)
                    if _vro is None:
                        rejected.add((_sid_o, sym, t))
                        continue
                    _vo_o, _ho_o, _lo_o, _co_o, _vvo_o, _wo_o = _vro
                    _slo = round(_ho_o + 0.5 * atr, 2)
                    _rpo = abs(_slo - _epo) / _epo if _epo > 0 else 0.0
                    if not (0.003 <= _rpo <= 0.030) or _slo <= _epo:
                        rejected.add((_sid_o, sym, t))
                        continue
                    _dist_o = max(_rmult_o * abs(_slo - _epo), _epo * _mintgt_o)
                    _tgto = round(_epo - _dist_o, 2)
                    _tag_o = _sid_o.split("_")[-1].upper()
                    _reason_o = (
                        f"{_tag_o} SHORT Swept {_orb_lvl_name} {_orb_lvl_val:.2f} (Wick {_wo_o * 100:.0f}%) | "
                        f"RVOL {vr:.1f}x | 5mD {_d5_o:+.0f}% | 1m confirm {_lbl_co} | "
                        f"0.5 ATR SL, {_rmult_o:.1f}R Target | exit 15:15"
                    )
                    _call_o = _build_sweep_call(
                        _sid_o, _name_o, today_str, _lbl_co, sym, is_fno, "SHORT",
                        _epo, _slo, _tgto, vr, _of_ctx_o, _reason_o, "ANGEL_QUOTES", now_iso,
                    )
                    _call_o["rvol_basis"] = "bars20"
                    _call_o["bar_time"] = t
                    _emit(_call_o)
            # ---- Liquidity Sweep V8 (15m Confluence: PDH & 15m ORB High within 0.8%, Wick >= 70%, 5m Delta <= -10%, 2.0R) ----
            sid_v8 = "intraday_15m_sweep_v8"
            if (t >= "09:30" and end_v <= 14 * 60 + 45 and vr >= req_vr and 0 <= now_min - end_v <= 3
                    and pdh > 0 and orb_hi > 0 and abs(pdh - orb_hi) / pdh <= 0.008
                    and not (sid_v8 in RETIRED_STRATEGY_IDS or (today_str, sid_v8, sym) in existing_keys
                             or (sid_v8, sym, t) in rejected)):
                _z_lo = min(pdh, orb_hi)
                _z_hi = max(pdh, orb_hi)
                if h > _z_lo and c < _z_lo and hi_w >= 0.70:
                    conf_v8 = None
                    for _lbl8 in sorted(m1):
                        _vv8 = m1[_lbl8]
                        if not isinstance(_vv8, list) or len(_vv8) < 5 or _lbl8 >= hhmm:
                            continue
                        _lm8 = int(_lbl8[:2]) * 60 + int(_lbl8[3:5])
                        if end_v <= _lm8 <= end_v + 1:
                            _o8_1, _c8_1 = float(_vv8[0]), float(_vv8[3])
                            if _c8_1 < _o8_1 and _c8_1 < _z_lo:
                                conf_v8 = (_lbl8, _c8_1)
                                break
                    if conf_v8 is None:
                        if now_min > end_v + 2:
                            rejected.add((sid_v8, sym, t))
                    else:
                        _lbl_c8, _ep8 = conf_v8
                        _ep8 = round(_ep8, 2)
                        _of_ctx8 = _quote_of_ctx(m1, t, sym)
                        _m5_8 = _of_ctx8.get("m5_footprints") or [{}]
                        _d5_8 = float(_m5_8[-1].get("delta_pct") or 0.0)
                        if _d5_8 > -10.0:
                            rejected.add((sid_v8, sym, t))
                        else:
                            _vr8 = _verify_angel_bar_sweep(
                                sym, today_str, t, 15, "SHORT", _z_lo, 0.0, 0.70, False, m1_fallback=m1)
                            if _vr8 is None:
                                rejected.add((sid_v8, sym, t))
                            else:
                                _vo8, _h8, _l8, _c8, _v8b, _w8 = _vr8
                                _sl8 = round(_h8 + 0.5 * atr, 2)
                                _rp8 = abs(_sl8 - _ep8) / _ep8 if _ep8 > 0 else 0.0
                                if not (0.003 <= _rp8 <= 0.030) or _sl8 <= _ep8:
                                    rejected.add((sid_v8, sym, t))
                                else:
                                    _dist8 = max(2.0 * abs(_sl8 - _ep8), _ep8 * 0.010)
                                    _tgt8 = round(_ep8 - _dist8, 2)
                                    _gap_pct8 = abs(pdh - orb_hi) / pdh * 100.0
                                    _reason8 = (
                                        f"V8 CONFLUENCE SHORT Swept PDH {pdh:.2f} & ORB {orb_hi:.2f} "
                                        f"(Gap {_gap_pct8:.2f}%, Wick {_w8 * 100:.0f}%) | RVOL {vr:.1f}x | "
                                        f"5mD {_d5_8:+.0f}% | 1m confirm {_lbl_c8} | 0.5 ATR SL, 2.0R Target | exit 15:15"
                                    )
                                    _call8 = _build_sweep_call(
                                        sid_v8, "Liquidity Sweep V8 (Confluence)", today_str, _lbl_c8, sym, is_fno, "SHORT",
                                        _ep8, _sl8, _tgt8, vr, _of_ctx8, _reason8, "ANGEL_QUOTES", now_iso,
                                    )
                                    _call8["rvol_basis"] = "bars20"
                                    _call8["bar_time"] = t
                                    _emit(_call8)
            # ---- Liquidity Sweep V9 (Unfiltered) & V9 New Filter (15m 3-Day High) ----
            if (t >= "09:30" and end_v <= 14 * 60 + 45 and vr >= req_vr and 0 <= now_min - end_v <= 3
                    and h3_max > 0 and h > h3_max and c < h3_max and hi_w >= 0.70):
                for sid_v9, name_v9, _req_h3_fresh in (
                    ("intraday_15m_sweep_v9", "Liquidity Sweep V9 (3-Day High)", False),
                    ("intraday_15m_sweep_v9_nf", "Liquidity Sweep V9 (3-Day High, New Filter)", True),
                ):
                    if (_req_h3_fresh and not h3_fresh) or sid_v9 in RETIRED_STRATEGY_IDS or (today_str, sid_v9, sym) in existing_keys or (sid_v9, sym, t) in rejected:
                        continue
                    conf_v9 = None
                    for _lbl9 in sorted(m1):
                        _vv9 = m1[_lbl9]
                        if not isinstance(_vv9, list) or len(_vv9) < 5 or _lbl9 >= hhmm:
                            continue
                        _lm9 = int(_lbl9[:2]) * 60 + int(_lbl9[3:5])
                        if end_v <= _lm9 <= end_v + 1:
                            _o9_1, _c9_1 = float(_vv9[0]), float(_vv9[3])
                            if _c9_1 < _o9_1 and _c9_1 < h3_max:
                                conf_v9 = (_lbl9, _c9_1)
                                break
                    if conf_v9 is None:
                        if now_min > end_v + 2:
                            rejected.add((sid_v9, sym, t))
                    else:
                        _lbl_c9, _ep9 = conf_v9
                        _ep9 = round(_ep9, 2)
                        _of_ctx9 = _quote_of_ctx(m1, t, sym)
                        _m5_9 = _of_ctx9.get("m5_footprints") or [{}]
                        _d5_9 = float(_m5_9[-1].get("delta_pct") or 0.0)
                        if _d5_9 > -10.0:
                            rejected.add((sid_v9, sym, t))
                        else:
                            _vr9 = _verify_angel_bar_sweep(
                                sym, today_str, t, 15, "SHORT", h3_max, 0.0, 0.70, False, m1_fallback=m1)
                            if _vr9 is None:
                                rejected.add((sid_v9, sym, t))
                            else:
                                _vo9, _h9, _l9, _c9, _v9b, _w9 = _vr9
                                _sl9 = round(_h9 + 0.5 * atr, 2)
                                _rp9 = abs(_sl9 - _ep9) / _ep9 if _ep9 > 0 else 0.0
                                if not (0.003 <= _rp9 <= 0.030) or _sl9 <= _ep9:
                                    rejected.add((sid_v9, sym, t))
                                else:
                                    _dist9 = max(2.0 * abs(_sl9 - _ep9), _ep9 * 0.010)
                                    _tgt9 = round(_ep9 - _dist9, 2)
                                    _lvl9_tag = "3D-High (PDH)" if abs(h3_max - pdh) < 1e-6 else f"3D-High (Prev {h3_max:.2f} > PDH {pdh:.2f})"
                                    _nf_tag9 = " NF" if _req_h3_fresh else ""
                                    _reason9 = (
                                        f"V9{_nf_tag9} SHORT Swept {_lvl9_tag} (Wick {_w9 * 100:.0f}%) | RVOL {vr:.1f}x | "
                                        f"5mD {_d5_9:+.0f}% | 1m confirm {_lbl_c9} | 0.5 ATR SL, 2.0R Target | exit 15:15"
                                    )
                                    _call9 = _build_sweep_call(
                                        sid_v9, name_v9, today_str, _lbl_c9, sym, is_fno, "SHORT",
                                        _ep9, _sl9, _tgt9, vr, _of_ctx9, _reason9, "ANGEL_QUOTES", now_iso,
                                    )
                                    _call9["rvol_basis"] = "bars20"
                                    _call9["bar_time"] = t
                                    _emit(_call9)
            if not hits:
                continue
            b0 = int(t[:2]) * 60 + int(t[3:5])
            end_min = b0 + 15
            side_dir = hits[0][2]
            conf = _confirm(m1, end_min, side_dir, l if side_dir == "SHORT" else h)
            if conf is None:
                if now_min > end_min + SWEEP_CONFIRM_MIN:
                    for sid, _n, _s, _w in hits:
                        rejected.add((sid, sym, t))
                continue
            conf_lbl, ep = conf
            _verified_15m: Dict[str, Any] = {}
            for sid, name, side, wick in hits:
                if sid in RETIRED_STRATEGY_IDS or (today_str, sid, sym) in existing_keys or (sid, sym, t) in rejected:
                    continue
                _min_w = 0.50 if sid == "intraday_pdh_pdl_sweep_v3" else 0.70
                _req_body = (sid != "ssrn_fake_breakout_v2")
                _vkey = f"{side}_{_min_w}_{_req_body}"
                if _vkey not in _verified_15m:
                    _verified_15m[_vkey] = _verify_angel_bar_sweep(
                        sym, today_str, t, 15, side, pdh, pdl, _min_w, _req_body,
                        m1_fallback=m1, quote_bar=rows.get(t))
                _vr_bar = _verified_15m[_vkey]
                if _vr_bar is None:
                    rejected.add((sid, sym, t))
                    continue
                _vo, h, l, _vc, _vv, wick = _vr_bar
                sl = (h + 0.5 * atr) if side == "SHORT" else (l - 0.5 * atr)
                if (side == "SHORT" and sl <= ep) or (side == "LONG" and sl >= ep):
                    rejected.add((sid, sym, t))
                    continue
                rp = abs(sl - ep) / ep if ep > 0 else 0.0
                if not (0.003 <= rp <= 0.025):
                    rejected.add((sid, sym, t))
                    continue
                tgt_dist = max(2.0 * abs(sl - ep), ep * 0.010)
                tgt = (ep - tgt_dist) if side == "SHORT" else (ep + tgt_dist)
                of_ctx = _quote_of_ctx(m1, t, sym)
                wick_pct = wick * 100.0
                lvl = f"PDH {pdh:.2f}" if side == "SHORT" else f"PDL {pdl:.2f}"
                if sid == "ssrn_fake_breakout_v2":
                    reason = (f"FAKE_BREAKOUT_V2 Rejected {lvl} (Wick {wick_pct:.0f}%) | "
                              f"1m confirm {conf_lbl} | RVOL {vr:.1f}x | quote bars")
                else:
                    reason = (f"LIVE 15m Swept {lvl} (Wick {wick_pct:.0f}%) | 1m confirm {conf_lbl} "
                              f"(quote bars) | RVOL {vr:.1f}x | 15s quote bars")
                call = _build_sweep_call(sid, name, today_str, conf_lbl, sym, is_fno, side, ep, sl, tgt, vr,
                                         of_ctx, reason, "ANGEL_QUOTES", now_iso)
                call["rvol_basis"] = "bars20"
                call["bar_time"] = t
                _emit(call)

        # ---- 5m bars: Liquidity Sweep V1 (5m)
        atr5 = atr / 3.0
        vol20_5 = vol20 / 3.0
        for t5 in cand5:
            o5, h5, l5, c5, v5 = [float(x) for x in rows5[t5][:5]]
            rng5 = h5 - l5
            if rng5 <= 0:
                continue
            vr5 = v5 / vol20_5 if vol20_5 > 0 else 0.0
            # ---- Liquidity Sweep V10 (Unfiltered) & V10 New Filter (5m Full) ----
            b0_v10 = int(t5[:2]) * 60 + int(t5[3:5])
            end_v10 = b0_v10 + 5
            hiw_v10 = (h5 - max(o5, c5)) / rng5
            if 570 <= end_v10 <= 885 and vr5 >= req_vr and hiw_v10 >= 0.60 and 0 <= now_min - end_v10 <= 3:
                for sid_v10, name_v10, _use_fresh10 in (
                    ("intraday_5m_sweep_v10", "Liquidity Sweep V10 (5m Full)", False),
                    ("intraday_5m_sweep_v10_nf", "Liquidity Sweep V10 (5m Full, New Filter)", True),
                ):
                    if sid_v10 in RETIRED_STRATEGY_IDS or (today_str, sid_v10, sym) in existing_keys or (sid_v10, sym, t5) in rejected:
                        continue
                    _lvl10_name, _lvl10_val = None, 0.0
                    if (pdh_fresh if _use_fresh10 else pdh > 0) and h5 > pdh and c5 < pdh:
                        _lvl10_name, _lvl10_val = "PDH", pdh
                    elif (h3_fresh if _use_fresh10 else h3_max > 0) and h5 > h3_max and c5 < h3_max:
                        _lvl10_name, _lvl10_val = "3D-High", h3_max
                    elif t5 >= "09:30" and orb_hi > 0 and h5 > orb_hi and c5 < orb_hi:
                        _lvl10_name, _lvl10_val = "15m ORB High", orb_hi
                    if _lvl10_name is None:
                        continue
                    conf_v10 = None
                    for _lbl10 in sorted(m1):
                        _vv10 = m1[_lbl10]
                        if not isinstance(_vv10, list) or len(_vv10) < 5 or _lbl10 >= hhmm:
                            continue
                        _lm10 = int(_lbl10[:2]) * 60 + int(_lbl10[3:5])
                        if end_v10 <= _lm10 <= end_v10 + 1:
                            _o10_1, _c10_1 = float(_vv10[0]), float(_vv10[3])
                            if _c10_1 < _o10_1 and _c10_1 < _lvl10_val:
                                conf_v10 = (_lbl10, _c10_1)
                                break
                    if conf_v10 is None:
                        if now_min > end_v10 + 2:
                            rejected.add((sid_v10, sym, t5))
                    else:
                        _lbl_c10, _ep10 = conf_v10
                        _ep10 = round(_ep10, 2)
                        _of_ctx10 = _quote_of_ctx(m1, t5, sym)
                        _m5_10 = _of_ctx10.get("m5_footprints") or [{}]
                        _d5_10 = float(_m5_10[-1].get("delta_pct") or 0.0)
                        if _d5_10 > 0.0:
                            rejected.add((sid_v10, sym, t5))
                        else:
                            _vr10 = _verify_angel_bar_sweep(
                                sym, today_str, t5, 5, "SHORT", _lvl10_val, 0.0, 0.60, False, m1_fallback=m1)
                            if _vr10 is None:
                                rejected.add((sid_v10, sym, t5))
                            else:
                                _vo10, _h10, _l10, _c10, _v10b, _w10 = _vr10
                                _sl10 = round(_h10 + 0.5 * atr, 2)
                                _rp10 = abs(_sl10 - _ep10) / _ep10 if _ep10 > 0 else 0.0
                                if not (0.003 <= _rp10 <= 0.030) or _sl10 <= _ep10:
                                    rejected.add((sid_v10, sym, t5))
                                else:
                                    _dist10 = max(1.5 * abs(_sl10 - _ep10), _ep10 * 0.008)
                                    _tgt10 = round(_ep10 - _dist10, 2)
                                    _nf_tag10 = " NF" if _use_fresh10 else ""
                                    _reason10 = (
                                        f"V10{_nf_tag10} 5M SHORT Swept {_lvl10_name} {_lvl10_val:.2f} (Wick {_w10 * 100:.0f}%) | "
                                        f"RVOL {vr5:.1f}x | 5mD {_d5_10:+.0f}% | 1m confirm {_lbl_c10} | "
                                        f"0.5 ATR15 SL, 1.5R Target | exit 15:15"
                                    )
                                    _call10 = _build_sweep_call(
                                        sid_v10, name_v10, today_str, _lbl_c10, sym, is_fno, "SHORT",
                                        _ep10, _sl10, _tgt10, vr5, _of_ctx10, _reason10, "ANGEL_QUOTES", now_iso,
                                    )
                                    _call10["rvol_basis"] = "bars20"
                                    _call10["bar_time"] = t5
                                    _emit(_call10)
            # ---- Liquidity Sweep V7 (5m SHORT only: PDH + 15m ORB High, Morning 09:30-11:30, Wick >= 70%, 5m Delta <= -10%, 1m confirm, 1.5R Target) ----
            sid_v7 = "intraday_5m_sweep_v7"
            if not (sid_v7 in RETIRED_STRATEGY_IDS or (today_str, sid_v7, sym) in existing_keys
                    or (sid_v7, sym, t5) in rejected):
                b0_v7 = int(t5[:2]) * 60 + int(t5[3:5])
                end_v7 = b0_v7 + 5
                hiw_v7 = (h5 - max(o5, c5)) / rng5
                _lvl7_name, _lvl7_val = None, 0.0
                if pdh_fresh and h5 > pdh and c5 < pdh:
                    _lvl7_name, _lvl7_val = "PDH", pdh
                elif t5 >= "09:30" and orb_hi > 0 and h5 > orb_hi and c5 < orb_hi:
                    _lvl7_name, _lvl7_val = "15m ORB High", orb_hi
                if (_lvl7_name is not None and 570 <= end_v7 <= 885 and vr5 >= req_vr
                        and hiw_v7 >= 0.70 and 0 <= now_min - end_v7 <= 3):
                    conf_v7 = None
                    for _lbl7 in sorted(m1):
                        _vv7 = m1[_lbl7]
                        if not isinstance(_vv7, list) or len(_vv7) < 5 or _lbl7 >= hhmm:
                            continue
                        _lm7 = int(_lbl7[:2]) * 60 + int(_lbl7[3:5])
                        if end_v7 <= _lm7 <= end_v7 + 1:
                            _o7_1, _c7_1 = float(_vv7[0]), float(_vv7[3])
                            if _c7_1 < _o7_1 and _c7_1 < _lvl7_val:
                                conf_v7 = (_lbl7, _c7_1)
                                break
                    if conf_v7 is None:
                        if now_min > end_v7 + 2:
                            rejected.add((sid_v7, sym, t5))
                    else:
                        _lbl_c7, _ep7 = conf_v7
                        _ep7 = round(_ep7, 2)
                        _of_ctx7 = _quote_of_ctx(m1, t5, sym)
                        _m5_7 = _of_ctx7.get("m5_footprints") or [{}]
                        _d5_7 = float(_m5_7[-1].get("delta_pct") or 0.0)
                        if _d5_7 > -10.0:
                            rejected.add((sid_v7, sym, t5))
                        else:
                            _vr7 = _verify_angel_bar_sweep(
                                sym, today_str, t5, 5, "SHORT", _lvl7_val, 0.0, 0.70, False, m1_fallback=m1)
                            if _vr7 is None:
                                rejected.add((sid_v7, sym, t5))
                            else:
                                _vo7, _h7, _l7, _c7, _v7b, _w7 = _vr7
                                _sl7 = round(_h7 + 0.5 * atr, 2)
                                _rp7 = abs(_sl7 - _ep7) / _ep7 if _ep7 > 0 else 0.0
                                if not (0.003 <= _rp7 <= 0.030) or _sl7 <= _ep7:
                                    rejected.add((sid_v7, sym, t5))
                                else:
                                    _dist7 = max(1.5 * abs(_sl7 - _ep7), _ep7 * 0.008)
                                    _tgt7 = round(_ep7 - _dist7, 2)
                                    _reason7 = (
                                        f"V7 5M SHORT Swept {_lvl7_name} {_lvl7_val:.2f} (Wick {_w7 * 100:.0f}%) | "
                                        f"RVOL {vr5:.1f}x | 5mD {_d5_7:+.0f}% | 1m confirm {_lbl_c7} | "
                                        f"0.5 ATR15 SL, 1.5R Target | exit 15:15"
                                    )
                                    _call7 = _build_sweep_call(
                                        sid_v7, "Liquidity Sweep V7 (5m, New Filter)", today_str, _lbl_c7, sym, is_fno, "SHORT",
                                        _ep7, _sl7, _tgt7, vr5, _of_ctx7, _reason7, "ANGEL_QUOTES", now_iso,
                                    )
                                    _call7["rvol_basis"] = "bars20"
                                    _call7["bar_time"] = t5
                                    _emit(_call7)
            # ---- Liquidity Sweep V2: SHORT 5m PDH sweep, wick >= 80% and wick >= 1.0x ATR15,
            # morning (bar close 09:30-11:45), entry at the first 1m red candle within 10 min,
            # SL = sweep high + 0.2 ATR15, hold to 15:15 (no target).
            # Backtest 2024-2026: n 647, WR 40.2%, PF 1.13, avg +0.07% (thin edge).
            sid_lv2 = "intraday_liquidity_sweep_v2"
            if not (sid_lv2 in RETIRED_STRATEGY_IDS or (today_str, sid_lv2, sym) in existing_keys
                    or (sid_lv2, sym, t5) in rejected):
                b0_v2 = int(t5[:2]) * 60 + int(t5[3:5])
                end_v2 = b0_v2 + 5
                if 570 <= end_v2 <= 705:
                    hiw_v2 = (h5 - max(o5, c5)) / rng5
                    watr_v2 = (hiw_v2 * rng5 / atr) if atr > 0 else 0.0
                    if h5 > pdh and c5 < pdh and hiw_v2 >= 0.80 and watr_v2 >= 1.0:
                        conf_v2 = None
                        for _lbl2 in sorted(m1):
                            _vv2 = m1[_lbl2]
                            if not isinstance(_vv2, list) or len(_vv2) < 5:
                                continue
                            try:
                                _lm2 = int(_lbl2[:2]) * 60 + int(_lbl2[3:5])
                            except Exception:
                                continue
                            if _lm2 < end_v2:
                                continue
                            if _lm2 > end_v2 + 10:
                                break
                            if _lbl2 >= hhmm:
                                break
                            if float(_vv2[3]) < float(_vv2[0]):
                                conf_v2 = (_lbl2, float(_vv2[3]))
                                break
                        if conf_v2 is not None:
                            conf_lbl_v2, ep_v2 = conf_v2
                            if ep_v2 > 0 and ep_v2 < h5:
                                sl_v2 = round(h5 + 0.2 * atr, 2)
                                rp_v2 = (sl_v2 - ep_v2) / ep_v2
                                if 0.003 <= rp_v2 <= 0.030:
                                    of_ctx_v2 = _of_ctx_span(m1, b0_v2, end_v2, b0_v2 - 5, b0_v2)
                                    reason_v2 = (f"LV2 SHORT 5m PDH swept {t5}-{end_v2 // 60:02d}:{end_v2 % 60:02d} "
                                                 f"(Wick {hiw_v2 * 100:.0f}%, {watr_v2:.1f}x ATR) | 1m red confirm {conf_lbl_v2} | "
                                                 f"SL sweep high +0.2 ATR | exit 15:15")
                                    call_v2 = _build_sweep_call(sid_lv2, "Liquidity Sweep V2", today_str, conf_lbl_v2,
                                                               sym, is_fno, "SHORT", round(ep_v2, 2), sl_v2, None,
                                                               vr5, of_ctx_v2, reason_v2, "ANGEL_QUOTES", now_iso)
                                    call_v2["rvol_basis"] = "bars20"
                                    call_v2["bar_time"] = t5
                                    _emit(call_v2)
                        elif now_min > end_v2 + 10:
                            rejected.add((sid_lv2, sym, t5))
            if c5 * v5 < 2_000_000:
                continue
            if vr5 < 1.2:
                continue
            hi5 = (h5 - max(o5, c5)) / rng5
            lo5 = (min(o5, c5) - l5) / rng5
            if h5 > pdh and c5 < pdh and c5 < o5 and hi5 >= 0.55:
                side5 = "SHORT"
            elif pdl > 0 and l5 < pdl and c5 > pdl and c5 > o5 and lo5 >= 0.55:
                side5 = "LONG"
            else:
                continue
            sid5 = "intraday_5m_pdh_sweep_short"
            if sid5 in RETIRED_STRATEGY_IDS or (today_str, sid5, sym) in existing_keys or (sid5, sym, t5) in rejected:
                continue
            b0 = int(t5[:2]) * 60 + int(t5[3:5])
            end_min = b0 + 5
            ctx5 = _of_ctx_span(m1, b0, b0 + 5, b0 - 5, b0)
            d5 = float(ctx5.get("cur_delta") or 0.0)
            if side5 == "SHORT" and d5 > -10.0:
                rejected.add((sid5, sym, t5))
                continue
            if side5 == "LONG" and d5 < 10.0:
                rejected.add((sid5, sym, t5))
                continue
            conf = _confirm(m1, end_min, side5, l5 if side5 == "SHORT" else h5)
            if conf is None:
                if now_min > end_min + SWEEP_CONFIRM_MIN:
                    rejected.add((sid5, sym, t5))
                continue
            conf_lbl, ep = conf
            _vr5 = _verify_angel_bar_sweep(sym, today_str, t5, 5, side5, pdh, pdl, 0.55, True, m1_fallback=m1)
            if _vr5 is None:
                rejected.add((sid5, sym, t5))
                continue
            _vo5, h5, l5, _vc5, _vv5, _vw5 = _vr5
            if side5 == "SHORT":
                hi5 = _vw5
            else:
                lo5 = _vw5
            sl5 = (h5 + 0.5 * atr5) if side5 == "SHORT" else (l5 - 0.5 * atr5)
            if (side5 == "SHORT" and sl5 <= ep) or (side5 == "LONG" and sl5 >= ep):
                rejected.add((sid5, sym, t5))
                continue
            rp5 = abs(sl5 - ep) / ep if ep > 0 else 0.0
            if not (0.003 <= rp5 <= 0.025):
                rejected.add((sid5, sym, t5))
                continue
            dist5 = max(2.0 * abs(sl5 - ep), ep * 0.010)
            tgt5 = (ep - dist5) if side5 == "SHORT" else (ep + dist5)
            wick5 = (hi5 if side5 == "SHORT" else lo5) * 100.0
            lvl5 = f"PDH {pdh:.2f}" if side5 == "SHORT" else f"PDL {pdl:.2f}"
            reason5 = (f"V1(5m) Swept {lvl5} (Wick {wick5:.0f}%) | 1m confirm {conf_lbl} | "
                       f"RVOL {vr5:.1f}x | quote 5m bars")
            call5 = _build_sweep_call(sid5, "Liquidity Sweep V1 (5m)", today_str, conf_lbl, sym, is_fno,
                                      side5, ep, sl5, tgt5, vr5, ctx5, reason5, "ANGEL_QUOTES", now_iso)
            call5["rvol_basis"] = "bars20"
            call5["bar_time"] = t5
            _emit(call5)

        # ---- 1m bars: Liquidity Sweep V11 (1m SHORT: PDH + 15m ORB High + 3D-High, Wick >= 65%, 1m RVOL >= 2.0x, 1m Delta <= -15%) ----
        sid_v11 = "intraday_1m_sweep_v11"
        if m1 and not (sid_v11 in RETIRED_STRATEGY_IDS or (today_str, sid_v11, sym) in existing_keys):
            vol20_1 = vol20 / 15.0
            for t1 in sorted(m1)[-3:]:
                if t1 >= hhmm or t1 < "09:30" or t1 >= "11:30" or (sid_v11, sym, t1) in rejected:
                    continue
                _b1 = m1[t1]
                if not isinstance(_b1, (list, tuple)) or len(_b1) < 5:
                    continue
                try:
                    _m1_min = int(t1[:2]) * 60 + int(t1[3:5]) + 1
                except Exception:
                    continue
                if not (0 <= now_min - _m1_min <= 2):
                    continue
                o1, h1, l1, c1, v1 = [float(x) for x in _b1[:5]]
                rng1 = h1 - l1
                if rng1 <= 0 or c1 >= o1:
                    continue
                vr1 = v1 / vol20_1 if vol20_1 > 0 else 0.0
                hiw1 = (h1 - max(o1, c1)) / rng1
                if vr1 < 2.0 or hiw1 < 0.65:
                    continue
                _lvl11_name, _lvl11_val = None, 0.0
                if pdh_fresh and h1 > pdh and c1 < pdh:
                    _lvl11_name, _lvl11_val = "PDH", pdh
                elif h3_fresh and h1 > h3_max and c1 < h3_max:
                    _lvl11_name, _lvl11_val = "3D-High", h3_max
                elif orb_hi > 0 and h1 > orb_hi and c1 < orb_hi:
                    _lvl11_name, _lvl11_val = "15m ORB High", orb_hi
                if _lvl11_name is None:
                    continue
                _d1_pct = ((2.0 * (c1 - l1) / rng1) - 1.0) * 100.0
                if _d1_pct > -15.0:
                    rejected.add((sid_v11, sym, t1))
                    continue
                _ep11 = round(c1, 2)
                _sl11 = round(h1 + 0.5 * atr, 2)
                _rp11 = abs(_sl11 - _ep11) / _ep11 if _ep11 > 0 else 0.0
                if not (0.003 <= _rp11 <= 0.030) or _sl11 <= _ep11:
                    rejected.add((sid_v11, sym, t1))
                    continue
                _dist11 = max(1.5 * abs(_sl11 - _ep11), _ep11 * 0.008)
                _tgt11 = round(_ep11 - _dist11, 2)
                _of_ctx11 = _quote_of_ctx(m1, t1, sym)
                _reason11 = (
                    f"V11 1M SHORT Swept {_lvl11_name} {_lvl11_val:.2f} (Wick {hiw1 * 100:.0f}%) | "
                    f"1m RVOL {vr1:.1f}x | 1mD {_d1_pct:+.0f}% | 0.5 ATR15 SL, 1.5R Target | exit 15:15"
                )
                _call11 = _build_sweep_call(
                    sid_v11, "Liquidity Sweep V11 (1m, New Filter)", today_str, t1, sym, is_fno, "SHORT",
                    _ep11, _sl11, _tgt11, vr1, _of_ctx11, _reason11, "ANGEL_QUOTES", now_iso,
                )
                _call11["rvol_basis"] = "bars20"
                _call11["bar_time"] = t1
                _emit(_call11)
                break

    if not new_calls:
        return []
    added = 0
    with _LOCK:
        hist = _load_history()
        calls = [
        c for c in hist.get("calls", [])
        if str(c.get("category") or "").lower() in ("intraday", "scalping")
        and not str(c.get("strategy_id") or "").startswith("swing_lab_")
    ]
        seen = {c.get("id") for c in calls}
        for nc in new_calls:
            if nc["id"] in seen:
                continue
            calls.append(nc)
            seen.add(nc["id"])
            _notify_call_telegram(nc, now.strftime("%H:%M"))
            added += 1
        if added:
            hist["calls"] = calls
            _save_history(hist)
    if added:
        print(f"[StrategyLiveTracker] fast live sweep: {added} calls at {now.strftime('%H:%M:%S')}")
    return new_calls


def _scan_gap_go_aligned_tick() -> List[Dict[str, Any]]:
    """Live I4 Gap-Go Aligned (name: Gap): 09:20–09:45 IST every 3s.

    Gap >= +1.5%..+5.5% above Daily MA20 & breaks 09:15-09:20 high -> LONG (1.5R).
    Gap <= -1.5%..-5.5% below Daily MA20 & breaks 09:15-09:20 low -> SHORT (1.5R).
    """
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    if now.weekday() >= 5 or not ("09:20" <= hhmm <= "09:45"):
        return []
    today_str = now.strftime("%Y-%m-%d")
    _live_bars_ensure(today_str)
    with _LIVE_BARS_LOCK:
        m5_snap = {s: dict(v) for s, v in (_LIVE_BARS.get("m5") or {}).items() if v}
    if not m5_snap:
        return []
    try:
        from backend_py.engine.market_engine import MarketEngine
        _me = MarketEngine.get_instance()
        metrics = getattr(_me, "stock_metrics", {}) or {}
        quotes = getattr(_me, "angel_quotes", {}) or {}
    except Exception:
        return []

    meta = _strategy_meta_map().get("intraday_gap_go_aligned") or {}
    with _LOCK:
        hist = _load_history()
        calls = [
        c for c in hist.get("calls", [])
        if str(c.get("category") or "").lower() in ("intraday", "scalping")
        and not str(c.get("strategy_id") or "").startswith("swing_lab_")
    ]
        existing_syms = {c.get("symbol") for c in calls if c.get("date") == today_str and c.get("strategy_id") == "intraday_gap_go_aligned"}

    now_iso = now.isoformat()
    new_calls: List[Dict[str, Any]] = []
    for sym, bars5 in m5_snap.items():
        if sym in existing_syms:
            continue
        b0 = bars5.get("09:15")
        if isinstance(b0, (list, tuple)) and len(b0) >= 5:
            o0, h0, l0 = float(b0[0] or 0), float(b0[1] or 0), float(b0[2] or 0)
        elif isinstance(b0, dict):
            h0 = float(b0.get("high") or 0)
            l0 = float(b0.get("low") or 0)
            o0 = float(b0.get("open") or 0)
        else:
            continue
        if h0 <= l0 or l0 <= 0 or o0 <= 0:
            continue
        m = metrics.get(sym) or {}
        q = quotes.get(sym) or {}
        prev_c = float(m.get("prevClose") or m.get("prev_close") or 0)
        ma20 = float(m.get("ma20") or 0)
        ltp = float(q.get("ltp") or 0)
        if prev_c <= 0 or ma20 <= 0 or ltp <= 0:
            continue
        gap = (o0 - prev_c) / prev_c
        if not (0.015 <= abs(gap) <= 0.055):
            continue
        atr15 = max((h0 - l0) * 1.2, ltp * 0.005)
        side = None
        sl = 0.0
        if gap >= 0.015 and prev_c > ma20 and ltp > h0:
            side = "LONG"
            sl = min(l0, float(q.get("low") or l0)) - 0.3 * atr15
        elif gap <= -0.015 and prev_c < ma20 and ltp < l0:
            side = "SHORT"
            sl = max(h0, float(q.get("high") or h0)) + 0.3 * atr15
        if not side:
            continue
        rk = abs(ltp - sl)
        if rk <= 1e-6 or rk / ltp > 0.03:
            continue
        tgt = round(ltp + 1.5 * rk if side == "LONG" else ltp - 1.5 * rk, 2)
        sl = round(sl, 2)
        ep = round(ltp, 2)
        cid = f"{today_str}__intraday_gap_go_aligned__{sym}"
        reason = f"Gap {gap * 100:+.2f}% | PrevClose {prev_c:.2f} {'>' if side == 'LONG' else '<'} MA20 {ma20:.2f} | Broke 09:15-09:20 {'H' if side == 'LONG' else 'L'} {h0 if side == 'LONG' else l0:.2f} | 1.5R Target"
        nc = {
            "id": cid,
            "date": today_str,
            "time": hhmm,
            "strategy_id": "intraday_gap_go_aligned",
            "strategy_name": meta.get("name", "Gap"),
            "category": "Intraday",
            "symbol": sym,
            "index_tag": _get_index_bucket(sym),
            "side": side,
            "entry_price": ep,
            "stop_loss": sl,
            "initial_stop_loss": sl,
            "target_price": tgt,
            "ltp": ep,
            "status": "OPEN",
            "reason": reason,
            "exit_price": None,
            "exit_time": None,
            "net_pnl": 0.0,
            "return_pct": 0.0,
            "friction": MIS_COST,
            "created_at": now_iso,
        }
        new_calls.append(nc)
        existing_syms.add(sym)

    if new_calls:
        added = 0
        with _LOCK:
            hist = _load_history()
            calls = [
        c for c in hist.get("calls", [])
        if str(c.get("category") or "").lower() in ("intraday", "scalping")
        and not str(c.get("strategy_id") or "").startswith("swing_lab_")
    ]
            seen_ids = {c.get("id") for c in calls}
            for nc in new_calls:
                if nc["id"] not in seen_ids:
                    calls.append(nc)
                    seen_ids.add(nc["id"])
                    added += 1
                    try:
                        _notify_call_telegram(nc, hhmm)
                    except Exception:
                        pass
            if added:
                hist["calls"] = calls
                _save_history(hist)
        if added:
            print(f"[StrategyLiveTracker] Gap (I4) added {added} calls at {now.strftime('%H:%M:%S')}")
    return new_calls


def _live_sweep_fast_thread() -> None:
    if _FAST_SWEEP_STATE.get("running"):
        return
    _FAST_SWEEP_STATE["running"] = True

    def _run():
        while True:
            try:
                _fast_sweep_tick()
                _scan_gap_go_aligned_tick()
            except Exception as exc:
                print(f"[StrategyLiveTracker] fast sweep loop error: {exc}")
            time.sleep(3)

    threading.Thread(target=_run, daemon=True, name="live-sweep-fast").start()


def _scan_intraday_15m_strategies(today_str: str, existing_keys: set) -> tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Scans the liquid NSE universe, upgrading candidate & open symbols to live Angel One 1m candles."""
    global _YF_1M_BLOCKED_UNTIL
    # Pre-filter with the exact liquidity gate used inside the loop below. Downloading 1m Yahoo
    # bars for all 1,006 names pushed a pass past ten minutes, so a 15m setup was reported long
    # after its bar (and a restart mid-download meant no calls at all). The illiquid names were
    # thrown away after the download anyway, so skipping them up front halves the batches.
    # Most-traded first: the pass budget and the Angel fallback budget then cover the names a
    # 15m sweep can actually trigger on, instead of spending them on tail symbols.
    uni_syms = _liquid_scan_universe()
    _ref_syms_15m = _angel_ref_load(today_str).get("symbols") or {}
    fno_set = set(_load_fno_symbols())
    nifty_vwap_map = _fetch_nifty_vwap_map()
    material_news_syms: set = set()
    try:
        from backend_py.engine.news_catalyst_service import news_catalyst_service
        material_news_syms = {
            _ns for _ns, _items in (news_catalyst_service.recent_filings_map or {}).items()
            if any(bool(_it.get("takeTrade")) for _it in _items)
        }
    except Exception:
        pass
    # Hard budget: a pass must always finish and write its calls. Anything not reached in this
    # window is picked up by the next pass instead of stalling the whole tracker.
    _scan_deadline = time.time() + 240.0
    new_calls: List[Dict[str, Any]] = []
    latest_prices: Dict[str, Dict[str, Any]] = {}
    now_iso = _now_ist().isoformat()

    try:
        from backend_py.engine.angel_engine import angel_engine
        angel_ok = angel_engine.is_connected() or angel_engine.authenticate()
    except Exception:
        angel_ok = False

    # Angel-first live screen while the exchange is open: live quotes for the whole liquid
    # universe, exact Angel One 1m candles for the names that traded past PDH/PDL. This pass
    # does not download Yahoo candles at all; Yahoo is only the fallback when Angel is down.
    _live_angel_mode = False
    _live_angel_frames: Dict[str, Any] = {}
    if angel_ok:
        _open_call_syms: set = set()
        try:
            _hist_now = _load_history()
            _open_call_syms = {str(c.get("symbol")) for c in (_hist_now.get("calls") or [])
                               if c.get("date") == today_str and c.get("status") == "OPEN" and c.get("symbol")}
        except Exception:
            pass
        _live_angel_mode, _live_angel_frames, _live_quotes = _angel_live_scan_frames(
            today_str, uni_syms, open_syms=_open_call_syms, max_candidates=20, deadline=_scan_deadline)
        for _sym, _q in (_live_quotes or {}).items():
            _ltp = float(_q.get("ltp") or 0.0)
            if _ltp > 0 and _sym not in latest_prices:
                latest_prices[_sym] = {"close": _ltp, "high": float(_q.get("high") or 0.0),
                                       "low": float(_q.get("low") or 0.0), "date": today_str, "bars": []}

    batch_size = 120
    _angel_1m_budget = 100   # paced Angel requests left in this pass if Yahoo refuses a batch
    _saved_ids: set = set()
    print(f"[StrategyLiveTracker] 15m scan start: {len(uni_syms)} liquid symbols "
          f"(source={'ANGEL_LIVE' if _live_angel_mode else 'YAHOO_FALLBACK'})")
    for b in range(0, len(uni_syms), batch_size):
        if time.time() > _scan_deadline:
            print(f"[StrategyLiveTracker] 15m scan budget reached after {b}/{len(uni_syms)} symbols")
            break
        chunk = uni_syms[b:b + batch_size]
        tickers = [f"{s}.NS" for s in chunk]
        _t_batch = time.time()
        frames: Dict[str, Any] = {}
        _angel_syms = set()
        if _live_angel_mode:
            for _sym in chunk:
                _fa = _live_angel_frames.get(_sym)
                if _fa is not None:
                    frames[_sym] = _fa
                    _angel_syms.add(_sym)
            _missing = [f"{s}.NS" for s in chunk if s not in frames]
            if _missing:
                try:
                    raw5, _ = _yf_download_guarded(_missing, period="5d", interval="5m",
                                                   group_by="ticker", threads=True, timeout=30.0)
                    if raw5 is not None and not getattr(raw5, "empty", True):
                        for _sym in chunk:
                            if _sym in frames:
                                continue
                            _tkr = f"{_sym}.NS"
                            _dfx = raw5[_tkr].copy() if isinstance(raw5.columns, pd.MultiIndex) and _tkr in raw5.columns.levels[0] else None
                            if _dfx is not None and not _dfx.empty:
                                frames[_sym] = _dfx
                except Exception:
                    pass
        elif time.time() < _YF_1M_BLOCKED_UNTIL:
            # 1m quarantined briefly: use 5m Yahoo batch so all 420 stocks still scan
            try:
                raw, _why = _yf_download_guarded(tickers, period="5d", interval="5m",
                                                 group_by="ticker", threads=True, timeout=30.0)
                if raw is not None and not getattr(raw, "empty", True):
                    for _sym, _tkr in zip(chunk, tickers):
                        _dfx = raw[_tkr].copy() if isinstance(raw.columns, pd.MultiIndex) and _tkr in raw.columns.levels[0] else None
                        if _dfx is not None and not _dfx.empty:
                            frames[_sym] = _dfx
            except Exception:
                pass
        else:
            try:
                raw, _why = _yf_download_guarded(tickers, period="5d", interval="1m",
                                                 group_by="ticker", threads=True, timeout=45.0)
                if raw is None or getattr(raw, "empty", True):
                    raise RuntimeError(_why or "empty download")
                for _sym, _tkr in zip(chunk, tickers):
                    try:
                        _dfx = raw[_tkr].copy() if isinstance(raw.columns, pd.MultiIndex) and _tkr in raw.columns.levels[0] else None
                    except Exception:
                        _dfx = None
                    if _dfx is not None and not _dfx.empty:
                        frames[_sym] = _dfx
            except Exception as exc:
                print(f"[StrategyLiveTracker] 1m yf.download batch error: {exc}")
            if len(frames) < max(1, len(chunk) // 20):
                _YF_1M_BLOCKED_UNTIL = time.time() + 120.0
                print("[StrategyLiveTracker] Yahoo 1m unavailable (rate limited); falling back to 5m batch for 2 min")
                try:
                    raw5, _ = _yf_download_guarded(tickers, period="5d", interval="5m",
                                                   group_by="ticker", threads=True, timeout=30.0)
                    if raw5 is not None and not getattr(raw5, "empty", True):
                        for _sym, _tkr in zip(chunk, tickers):
                            _dfx = raw5[_tkr].copy() if isinstance(raw5.columns, pd.MultiIndex) and _tkr in raw5.columns.levels[0] else None
                            if _dfx is not None and not _dfx.empty:
                                frames[_sym] = _dfx
                except Exception:
                    pass

        # Yahoo's 1m endpoint answers 429 for whole batches ("Too Many Requests") and every
        # retry costs minutes, which is how a pass could end with no calls at all. Angel One is
        # the broker feed this app is already authenticated to, so a batch Yahoo did not deliver
        # is topped up from Angel 1m candles (paced by AngelEngine, 120 s cache).
        _angel_syms = set(frames) if _live_angel_mode else set()
        if not _live_angel_mode and len(frames) < len(chunk):
            for _sym in chunk:
                if _sym in frames:
                    continue
                if _angel_1m_budget <= 0 or time.time() > _scan_deadline:
                    break
                _angel_1m_budget -= 1
                _a_df = _fetch_angel_1m_df(_sym, today_str)
                if _a_df is not None and not _a_df.empty:
                    frames[_sym] = _a_df
                    _angel_syms.add(_sym)
        print(f"[StrategyLiveTracker] batch {b // batch_size + 1}: data {len(frames)}/{len(chunk)} "
              f"(angel {len(_angel_syms)}) in {time.time() - _t_batch:.0f}s")

        for sym in chunk:
            try:
                df1 = frames.get(sym)
                if df1 is None or df1.empty:
                    continue
                df1 = df1.copy()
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
                _chg = df["close"].diff().fillna(0.0)
                _ag = _chg.clip(lower=0.0).rolling(14).mean()
                _al = (-_chg).clip(lower=0.0).rolling(14).mean()
                df["rsi14"] = np.where(_al > 0, 100.0 - (100.0 / (1.0 + (_ag / _al))), 50.0)

                df1["date"] = df1.index.strftime("%Y-%m-%d")
                df1["mins"] = df1.index.hour * 60 + df1.index.minute

                avail_dates = sorted(df["date"].unique())
                if len(avail_dates) < 2:
                    continue
                # Never stand in yesterday's candles for today's session: before the
                # first today rows arrive it would mint calls dated yesterday during
                # today's scan (and duplicate them into history).
                if today_str not in avail_dates:
                    continue
                target_d = today_str
                prev_idx = avail_dates.index(target_d) - 1
                if prev_idx < 0:
                    continue
                prev_df = df[df["date"] == avail_dates[prev_idx]]
                cur_df = df[df["date"] == target_d]
                d1_cur = df1[df1["date"] == target_d]
                if prev_df.empty or cur_df.empty or d1_cur.empty:
                    continue

                is_fno = sym in fno_set
                liq_info = _get_univ_liq(sym)
                if liq_info and (liq_info.get("avgVol20", 0) < 500_000 or liq_info.get("avgTurnoverCr", 0) < 25.0):
                    continue
                pdh = float(prev_df["high"].max())
                pdl = float(prev_df["low"].min())
                _rsym = _ref_syms_15m.get(sym)
                if _rsym:
                    if float(_rsym.get("pdh") or 0) > 0:
                        pdh = float(_rsym["pdh"])
                    if float(_rsym.get("pdl") or 0) > 0:
                        pdl = float(_rsym["pdl"])
                else:
                    try:
                        _d1_pkl = Path(__file__).resolve().parents[2] / "vendor" / "market-lab" / "data" / "bars" / "1d" / f"{sym}.pkl"
                        if _d1_pkl.exists():
                            _d1_df = pd.read_pickle(_d1_pkl)
                            if _d1_df is not None and not _d1_df.empty:
                                _d1_idx = pd.to_datetime(_d1_df.index, utc=True).tz_convert("Asia/Kolkata").strftime("%Y-%m-%d")
                                _prev_d1 = _d1_df[_d1_idx == avail_dates[prev_idx]]
                                if not _prev_d1.empty:
                                    pdh = max(pdh, float(_prev_d1["high"].max()))
                                    pdl = min(pdl, float(_prev_d1["low"].min()))
                    except Exception:
                        pass
                data_src = "ANGEL_ONE" if sym in _angel_syms else "YAHOO_FALLBACK"

                # Quick pre-check: only upgrade to Angel One 1m NSE candles if this symbol passes the full 15m sweep pre-filter
                # (keeps Angel One API calls to ~10 per scan, avoiding rate-limits across 1,006 stocks)
                kz_chk = cur_df[(cur_df["time"] >= "09:30") & (cur_df["time"] <= "14:45")]
                req_vr_pdh = 1.5 if is_fno else 2.0
                req_vr_pdl = 1.3 if is_fno else 1.8

                has_pdh_cand = False
                cand_h = kz_chk[(kz_chk["high"] > pdh)]
                if not cand_h.empty:
                    rv_h = cand_h["volume"] / cand_h["vol20"].replace(0, np.nan)
                    has_pdh_cand = bool((rv_h >= req_vr_pdh * 0.9).any())
                if not has_pdh_cand and pdl > 0:
                    cand_l = kz_chk[(kz_chk["low"] < pdl)]
                    if not cand_l.empty:
                        rv_l = cand_l["volume"] / cand_l["vol20"].replace(0, np.nan)
                        has_pdh_cand = bool((rv_l >= req_vr_pdl * 0.9).any())

                if angel_ok and has_pdh_cand and data_src != "ANGEL_ONE":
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
                        _chg = df["close"].diff().fillna(0.0)
                        _ag = _chg.clip(lower=0.0).rolling(14).mean()
                        _al = (-_chg).clip(lower=0.0).rolling(14).mean()
                        df["rsi14"] = np.where(_al > 0, 100.0 - (100.0 / (1.0 + (_ag / _al))), 50.0)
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

                # Live sector & index breadth check shared across V1 & SSRN Fake Move detectors
                sec_chg = None
                nifty_chg = None
                try:
                    from backend_py.engine.market_engine import MarketEngine
                    _me = MarketEngine.get_instance()
                    _sm = getattr(_me, "stock_metrics", {}) or {}
                    _aq = getattr(_me, "angel_quotes", {}) or {}
                    _stk_sec = (_sm.get(sym) or {}).get("sector")
                    if _stk_sec:
                        _peers = [float(v.get("todayChangePercent") or 0.0) for v in _sm.values() if v.get("sector") == _stk_sec and v.get("todayChangePercent") is not None]
                        if _peers:
                            sec_chg = sum(_peers) / len(_peers)
                    _nq = _aq.get("NIFTY") or _aq.get("NIFTY 50") or {}
                    if _nq.get("changePercent") is not None:
                        nifty_chg = float(_nq["changePercent"])
                except Exception:
                    pass

                # 1) Liquidity Sweep V1 (Sector/Index + 5m Order-Flow Delta Aligned, Wick >= 70%, 2.0R Min 1.0%, 15:00 EOD)
                kz_v1 = cur_df[(cur_df["time"] >= "09:30") & (cur_df["time"] <= "14:45")]
                # Liquidity Sweep V1 and Base run the whole day: the 66-session study found the
                # afternoon (11:30-15:00) profitable (PF 2.02 and 4.73) and the user sees the
                # same. The other strategies keep the old 09:30-11:30 frame.
                kz_sw_v1 = cur_df[(cur_df["time"] >= "09:15") & (cur_df["time"] <= "14:45")]
                kz_sw_base = cur_df[(cur_df["time"] >= "09:30") & (cur_df["time"] <= "14:45")]
                req_vr_pdh = 1.5 if is_fno else 2.0
                if "intraday_15m_pdh_sweep_short" not in RETIRED_STRATEGY_IDS and (target_d, "intraday_15m_pdh_sweep_short", sym) not in existing_keys:

                    for ts, row in kz_sw_v1.iterrows():
                        o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                        atr = float(row["atr14"]) if math.isfinite(float(row["atr14"])) else 0.0
                        v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                        vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                        rng = h - l
                        if atr <= 0 or vr < req_vr_pdh or rng <= 0 or (c * v) < 10_000_000:
                            continue
                        hi_wick = (h - max(o, c)) / rng
                        lo_wick = (min(o, c) - l) / rng
                        is_v1_short = (h > pdh and c < pdh and c < o and hi_wick >= 0.70)
                        is_v1_long = (pdl > 0 and l < pdl and c > pdl and c > o and lo_wick >= 0.70)
                        if is_v1_short or is_v1_long:
                            side_v1 = "SHORT" if is_v1_short else "LONG"
                            t_str = str(row["time"])
                            of_ctx = _get_15m_orderflow_context(df1, df, ts, lookback=5, symbol=sym)
                            m5_fps = of_ctx.get("m5_footprints") or []
                            conf1 = _sweep_1m_confirm(df1, ts + pd.Timedelta(minutes=15), side_v1,
                                                       l if side_v1 == "SHORT" else h)
                            if conf1 is None:
                                continue
                            cts1, ep = conf1
                            if not _sweep_confirmed_recent(cts1):
                                continue
                            t_str = cts1.strftime("%H:%M")
                            sl = (h + 0.5 * atr) if side_v1 == "SHORT" else (l - 0.5 * atr)
                            rp = abs(sl - ep) / ep if ep > 0 else 0.0
                            if 0.003 <= rp <= 0.025:
                                tgt_dist = max(2.0 * abs(sl - ep), ep * 0.010)
                                tgt = (ep - tgt_dist) if side_v1 == "SHORT" else (ep + tgt_dist)
                                wick_pct = (hi_wick if side_v1 == "SHORT" else lo_wick) * 100.0
                                lvl_lbl = f"PDH {pdh:.2f}" if side_v1 == "SHORT" else f"PDL {pdl:.2f}"
                                sec_txt = f" | Sec {sec_chg:+.2f}%" if sec_chg is not None else ""
                                reason_v1 = f"V1+Sec+OF Swept {lvl_lbl} (Wick {wick_pct:.0f}%){sec_txt} | 1m confirm {t_str} | 5m[3]: [{', '.join(f'{x['delta_pct']:+.0f}%' for x in m5_fps)}] | 1m[9]: [{', '.join(f'{x['delta_pct']:+.0f}%' for x in of_ctx.get('m1_footprints', []))}] | RVOL {vr:.1f}x"
                                new_calls.append(_build_sweep_call(
                                    "intraday_15m_pdh_sweep_short", "Liquidity Sweep V1",
                                    target_d, t_str, sym, is_fno, side_v1, ep, sl, tgt, vr,
                                    of_ctx, reason_v1, data_src, now_iso,
                                ))
                                existing_keys.add((target_d, "intraday_15m_pdh_sweep_short", sym))
                                break

                # 1b) Build 5m bars once for Liquidity Sweep V1 (5m) & New Breakout V2 (5m)
                kz_5m = pd.DataFrame()
                if ((target_d, "intraday_5m_pdh_sweep_short", sym) not in existing_keys
                        or (target_d, "ssrn_fake_breakout_v2_new", sym) not in existing_keys):
                    try:
                        df5 = df1.resample("5min", origin="start_day", offset="15min").agg({
                            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
                        }).dropna()
                        df5["date"] = df5.index.strftime("%Y-%m-%d")
                        df5["time"] = df5.index.strftime("%H:%M")
                        pc5 = df5["close"].shift(1)
                        tr5 = np.maximum(df5["high"] - df5["low"], np.maximum((df5["high"] - pc5).abs(), (df5["low"] - pc5).abs()))
                        df5["atr14"] = tr5.rolling(14).mean()
                        df5["vol20"] = df5["volume"].rolling(20).mean().shift(1)
                        kz_5m = df5[(df5["date"] == target_d) & (df5["time"] >= "09:30") & (df5["time"] <= "14:45")]
                    except Exception:
                        kz_5m = pd.DataFrame()

                # 1b) Liquidity Sweep V1 (5m)
                if "intraday_5m_pdh_sweep_short" not in RETIRED_STRATEGY_IDS and (target_d, "intraday_5m_pdh_sweep_short", sym) not in existing_keys and not kz_5m.empty:
                    for ts5, row5 in kz_5m.iterrows():
                        o5, h5, l5, c5, v5 = float(row5["open"]), float(row5["high"]), float(row5["low"]), float(row5["close"]), float(row5["volume"])
                        atr5 = float(row5["atr14"]) if math.isfinite(float(row5["atr14"])) else 0.0
                        v20_5 = float(row5["vol20"]) if math.isfinite(float(row5["vol20"])) else 0.0
                        vr5 = v5 / max(v20_5, 1.0) if v20_5 > 0 else 0.0
                        rng5 = h5 - l5
                        if atr5 <= 0 or vr5 < 1.2 or rng5 <= 0 or (c5 * v5) < 2_000_000:
                            continue
                        hi_w5 = (h5 - max(o5, c5)) / rng5
                        lo_w5 = (min(o5, c5) - l5) / rng5
                        is_5s = (h5 > pdh and c5 < pdh and c5 < o5 and hi_w5 >= 0.55)
                        is_5l = (pdl > 0 and l5 < pdl and c5 > pdl and c5 > o5 and lo_w5 >= 0.55)
                        if is_5s or is_5l:
                            side5 = "SHORT" if is_5s else "LONG"
                            if side5 == "LONG" and ((sec_chg is not None and sec_chg < -0.35) or (nifty_chg is not None and nifty_chg < -0.30)):
                                continue
                            if side5 == "SHORT" and ((sec_chg is not None and sec_chg > 0.35) or (nifty_chg is not None and nifty_chg > 0.30)):
                                continue
                            t_str5 = _confirm_1m_time(df1, ts5, 5, str(row5["time"]))
                            of_ctx5 = _get_15m_orderflow_context(df1, df, ts5, lookback=5, symbol=sym)
                            m5_fps5 = of_ctx5.get("m5_footprints") or []
                            last_m5_d5 = float(m5_fps5[0]["delta_pct"]) if m5_fps5 else 0.0
                            if side5 == "SHORT" and last_m5_d5 > -10.0:
                                continue
                            if side5 == "LONG" and last_m5_d5 < 10.0:
                                continue
                            ep5 = c5
                            sl5 = (h5 + 0.5 * atr5) if side5 == "SHORT" else (l5 - 0.5 * atr5)
                            rp5 = abs(sl5 - ep5) / ep5 if ep5 > 0 else 0.0
                            if 0.003 <= rp5 <= 0.025:
                                tgt_d5 = max(2.0 * abs(sl5 - ep5), ep5 * 0.010)
                                tgt5 = (ep5 - tgt_d5) if side5 == "SHORT" else (ep5 + tgt_d5)
                                wick_pct5 = (hi_w5 if side5 == "SHORT" else lo_w5) * 100.0
                                lvl_lbl5 = f"PDH {pdh:.2f}" if side5 == "SHORT" else f"PDL {pdl:.2f}"
                                sec_txt5 = f" | Sec {sec_chg:+.2f}%" if sec_chg is not None else ""
                                reason5 = f"V1(5m)+Sec+OF Swept {lvl_lbl5} (Wick {wick_pct5:.0f}%){sec_txt5} | 5m: [{', '.join(f'{x['delta_pct']:+.0f}%' for x in m5_fps5)}] | RVOL {vr5:.1f}x"
                                new_calls.append(_build_sweep_call(
                                    "intraday_5m_pdh_sweep_short", "Liquidity Sweep V1 (5m)",
                                    target_d, t_str5, sym, is_fno, side5, ep5, sl5, tgt5, vr5,
                                    of_ctx5, reason5, data_src, now_iso,
                                ))
                                existing_keys.add((target_d, "intraday_5m_pdh_sweep_short", sym))
                                break

                # 2) Liquidity Sweep Base (Original Base: 09:30-14:45, Wick >= 50%, 2.0R Target, 15:15 EOD)
                if (target_d, "intraday_pdh_pdl_sweep_v3", sym) not in existing_keys:
                    for ts, row in kz_sw_base.iterrows():
                        o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                        atr = float(row["atr14"]) if math.isfinite(float(row["atr14"])) else 0.0
                        v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                        vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                        rng = h - l
                        if atr <= 0 or vr < req_vr_pdh or rng <= 0:
                            continue
                        hi_wick = (h - max(o, c)) / rng
                        lo_wick = (min(o, c) - l) / rng
                        is_v3_short = (h > pdh and c < pdh and c < o and hi_wick >= 0.50)
                        is_v3_long = (pdl > 0 and l < pdl and c > pdl and c > o and lo_wick >= 0.50)
                        if is_v3_short or is_v3_long:
                            side_v3 = "SHORT" if is_v3_short else "LONG"
                            t_str = str(row["time"])
                            of_ctx = _get_15m_orderflow_context(df1, df, ts, lookback=5, symbol=sym)
                            conf3 = _sweep_1m_confirm(df1, ts + pd.Timedelta(minutes=15), side_v3,
                                                       l if side_v3 == "SHORT" else h)
                            if conf3 is None:
                                continue
                            cts3, ep = conf3
                            if not _sweep_confirmed_recent(cts3):
                                continue
                            t_str = cts3.strftime("%H:%M")
                            sl = (h + 0.5 * atr) if side_v3 == "SHORT" else (l - 0.5 * atr)
                            rp = abs(sl - ep) / ep if ep > 0 else 0.0
                            if 0.003 <= rp <= 0.025:
                                tgt = (ep - 2.0 * (sl - ep)) if side_v3 == "SHORT" else (ep + 2.0 * (ep - sl))
                                wick_pct = (hi_wick if side_v3 == "SHORT" else lo_wick) * 100.0
                                lvl_lbl = f"PDH {pdh:.2f}" if side_v3 == "SHORT" else f"PDL {pdl:.2f}"
                                m5_fps_v3 = of_ctx.get("m5_footprints") or []
                                last_m5_v3 = float(m5_fps_v3[-1]["delta_pct"]) if m5_fps_v3 else float(of_ctx.get("cur_delta") or 0.0)
                                stars_v3 = 1
                                if wick_pct >= 70.0:
                                    stars_v3 += 1
                                if vr >= 2.5:
                                    stars_v3 += 1
                                if (side_v3 == "SHORT" and last_m5_v3 <= -10.0) or (side_v3 == "LONG" and last_m5_v3 >= 10.0):
                                    stars_v3 += 1
                                if (side_v3 == "SHORT" and (sec_chg is None or sec_chg <= 0.35) and (nifty_chg is None or nifty_chg <= 0.30)) or (side_v3 == "LONG" and (sec_chg is None or sec_chg >= -0.35) and (nifty_chg is None or nifty_chg >= -0.30)):
                                    stars_v3 += 1
                                star_bar = "★" * stars_v3 + "☆" * (5 - stars_v3)
                                reason_v3 = f"[{star_bar} {stars_v3}/5] Base Swept {lvl_lbl} (Wick {wick_pct:.0f}%) | 1m confirm {t_str} | 5m[3]: [{', '.join(f'{x['delta_pct']:+.0f}%' for x in m5_fps_v3)}] | 1m[9]: [{', '.join(f'{x['delta_pct']:+.0f}%' for x in of_ctx.get('m1_footprints', []))}] | RVOL {vr:.1f}x"
                                c_v3 = _build_sweep_call(
                                    "intraday_pdh_pdl_sweep_v3", "Liquidity Sweep Base",
                                    target_d, t_str, sym, is_fno, side_v3, ep, sl, tgt, vr,
                                    of_ctx, reason_v3, data_src, now_iso,
                                )
                                c_v3["rating_stars"] = stars_v3
                                new_calls.append(c_v3)
                                existing_keys.add((target_d, "intraday_pdh_pdl_sweep_v3", sym))
                                break

                # 2b) SSRN Real Breakout Continuation (filters out Fake Breakouts: requires clean body Wick < 30%, |Delta| >= 35%, RVOL >= 2.0x, Sector/Nifty aligned)
                if ("ssrn_real_pdh_breakout" not in RETIRED_STRATEGY_IDS
                        and (target_d, "ssrn_real_pdh_breakout", sym) not in existing_keys):
                    for ts, row in kz_v1.iterrows():
                        o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                        atr = float(row["atr14"]) if math.isfinite(float(row["atr14"])) else 0.0
                        v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                        vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                        rng = h - l
                        if atr <= 0 or vr < 2.0 or rng <= 0 or (c * v) < 10_000_000:
                            continue
                        hi_wick = (h - max(o, c)) / rng
                        lo_wick = (min(o, c) - l) / rng
                        bd_15 = ((c - l) - (h - c)) / rng * 100.0
                        brk_lg = (
                            c > pdh and o <= pdh * 1.01 and hi_wick < 0.30 and bd_15 >= 35.0
                            and (sec_chg is None or sec_chg >= 0.2) and (nifty_chg is None or nifty_chg >= 0.0)
                        )
                        brk_sh = (
                            pdl > 0 and c < pdl and o >= pdl * 0.99 and lo_wick < 0.30 and bd_15 <= -35.0
                            and (sec_chg is None or sec_chg <= -0.2) and (nifty_chg is None or nifty_chg <= 0.0)
                        )
                        if brk_lg or brk_sh:
                            side_rb = "LONG" if brk_lg else "SHORT"
                            ep = c
                            sl = (l - 0.3 * atr) if brk_lg else (h + 0.3 * atr)
                            rp = abs(ep - sl) / ep if ep > 0 else 0.0
                            if 0.008 <= rp <= 0.018:
                                tgt = (ep + 2.0 * abs(ep - sl)) if brk_lg else (ep - 2.0 * abs(ep - sl))
                                t_str = str(row["time"])
                                of_ctx = _get_15m_orderflow_context(df1, df, ts, lookback=5, symbol=sym)
                                lvl_lbl = f"PDH {pdh:.2f}" if brk_lg else f"PDL {pdl:.2f}"
                                sec_txt = f" | Sec {sec_chg:+.2f}%" if sec_chg is not None else ""
                                reason_rb = f"REAL_BREAKOUT {lvl_lbl} (Wick {(hi_wick if brk_lg else lo_wick)*100:.0f}%, Delta {bd_15:+.0f}%){sec_txt} | RVOL {vr:.1f}x"
                                new_calls.append(_build_sweep_call(
                                    "ssrn_real_pdh_breakout", "SSRN Real PDH/PDL Breakout",
                                    target_d, t_str, sym, is_fno, side_rb, ep, sl, tgt, vr,
                                    of_ctx, reason_rb, data_src, now_iso,
                                ))
                                existing_keys.add((target_d, "ssrn_real_pdh_breakout", sym))
                                break

                # 2c) SSRN Real Institutional Big Flow retired (57 calls, -4374.26 live on 14 Dec)
                if False and (target_d, "ssrn_real_inst_big_flow", sym) not in existing_keys:
                    cur_bf = cur_df.copy()
                    _tp_bf = (cur_bf["high"] + cur_bf["low"] + cur_bf["close"]) / 3.0
                    cur_bf["vwap"] = (_tp_bf * cur_bf["volume"]).cumsum() / cur_bf["volume"].replace(0, np.nan).cumsum()
                    for ts, row in cur_bf[(cur_bf["time"] >= "09:30") & (cur_bf["time"] <= "13:30")].iterrows():
                        o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                        vw = float(row["vwap"]) if math.isfinite(float(row["vwap"])) else 0.0
                        atr = float(row["atr14"]) if math.isfinite(float(row["atr14"])) else 0.0
                        v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                        vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                        rng = h - l
                        if atr <= 0 or vw <= 0 or rng <= 0 or vr < 2.5 or (c * v) < 10_000_000:
                            continue
                        body_r = abs(c - o) / rng
                        hi_w = (h - max(o, c)) / rng
                        lo_w = (min(o, c) - l) / rng
                        vw_dist = (c - vw) / vw * 100.0
                        is_buy_bf = c >= o and c > vw and body_r >= 0.50 and hi_w < 0.35 and vw_dist <= 1.5 and (sec_chg is None or sec_chg >= 0.0)
                        is_sell_bf = c < o and c < vw and body_r >= 0.50 and lo_w < 0.35 and vw_dist >= -1.5 and (sec_chg is None or sec_chg <= 0.0)
                        if is_buy_bf or is_sell_bf:
                            side_bf = "LONG" if is_buy_bf else "SHORT"
                            ep = c
                            sl = c * (0.990 if is_buy_bf else 1.010)
                            tgt = c * (1.020 if is_buy_bf else 0.980)
                            t_str = str(row["time"])
                            of_ctx = _get_15m_orderflow_context(df1, df, ts, lookback=5, symbol=sym)
                            sec_txt = f" | Sec {sec_chg:+.2f}%" if sec_chg is not None else ""
                            reason_bf = f"REAL_INST_BIG_{'BUY' if is_buy_bf else 'SELL'} RVOL {vr:.1f}x | Body {body_r*100:.0f}% | VWAP {vw_dist:+.1f}%{sec_txt}"
                            new_calls.append(_build_sweep_call(
                                "ssrn_real_inst_big_flow", "SSRN Real Inst Big Flow",
                                target_d, t_str, sym, is_fno, side_bf, ep, sl, tgt, vr,
                                of_ctx, reason_bf, data_src, now_iso,
                            ))
                            existing_keys.add((target_d, "ssrn_real_inst_big_flow", sym))
                            break

                # 3) SSRN Fake-Move & Material News Detectors (5m bars resampled from df1):
                #    A) Fake Non-News Gap Fade (SSRN 4605208: 2-5% non-news gap, weak sec/Nifty, VWAP loss + 5m delta <= -20%)
                #    B) Fake Volume Churn Fade (SSRN 1958281/4610162: RVOL >= 3x, >=1.5x ATR, >0.8% above VWAP, >=50% upper wick)
                #    C) Material News Opening Drive (SSRN 4412788/976394: takeTrade=True, gap < 1.5%, > 09:15 ORH & VWAP, Sector/Nifty >= 0%)
                # Fake gap fade retired 12 Dec 2026: -0.25%/trade on 33 trades, and every one of
                # its five variants stayed negative, so no v2 was written.
                need_gap_fade = False
                need_vol_churn = False
                need_news_drive = False
                if need_gap_fade or need_vol_churn or need_news_drive:
                    df5 = df1.resample("5min", origin="start_day", offset="5min").agg({
                        "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
                    }).dropna()
                    if len(df5) >= 10:
                        df5["date"] = df5.index.strftime("%Y-%m-%d")
                        df5["time"] = df5.index.strftime("%H:%M")
                        pc5 = df5["close"].shift(1)
                        tr5 = np.maximum(df5["high"] - df5["low"], np.maximum((df5["high"] - pc5).abs(), (df5["low"] - pc5).abs()))
                        df5["atr14"] = tr5.rolling(14).mean()
                        df5["vol20"] = df5["volume"].rolling(20).mean().shift(1)
                        rng5 = (df5["high"] - df5["low"]).replace(0, np.nan)
                        df5["bdelta"] = ((df5["close"] - df5["low"]) - (df5["high"] - df5["close"])) / rng5 * 100.0
                        cur5 = df5[df5["date"] == target_d].copy()
                        if not cur5.empty:
                            tp5 = (cur5["high"] + cur5["low"] + cur5["close"]) / 3.0
                            cur5["vwap"] = (tp5 * cur5["volume"]).cumsum() / cur5["volume"].replace(0, np.nan).cumsum()
                            prev_close_15 = float(prev_df["close"].iloc[-1])
                            open_p5 = float(cur5["open"].iloc[0])
                            gap_pct5 = ((open_p5 - prev_close_15) / prev_close_15 * 100.0) if prev_close_15 > 0 else 0.0

                            def _ctx5(ts_bar, bd_val):
                                ts_15m = ts_bar.floor("15min")
                                if ts_15m in df.index:
                                    return _get_15m_orderflow_context(df1, df, ts_15m, lookback=5, symbol=sym)
                                return {
                                    "cur_delta": round(bd_val, 1), "prev_delta": 0.0, "shift": round(bd_val, 1),
                                    "prev_deltas": [], "buy_vol": 0.0, "sell_vol": 0.0,
                                    "m1_footprints": [], "m5_footprints": [], "orderflow_source": "OHLCV_5M",
                                }

                            if (
                                need_news_drive
                                and -1.0 <= gap_pct5 < 1.5
                                and (sec_chg is None or sec_chg >= 0.0)
                                and (nifty_chg is None or nifty_chg >= 0.0)
                                and len(cur5) >= 2
                            ):
                                hi1_5 = float(cur5["high"].iloc[0])
                                for ts5, r5 in cur5[(cur5["time"] >= "09:20") & (cur5["time"] <= "09:45")].iterrows():
                                    c5 = float(r5["close"])
                                    vw5 = float(r5["vwap"]) if math.isfinite(float(r5["vwap"])) else 0.0
                                    bd5 = float(r5["bdelta"]) if math.isfinite(float(r5["bdelta"])) else 0.0
                                    v5 = float(r5["volume"])
                                    v20_5 = float(r5["vol20"]) if math.isfinite(float(r5["vol20"])) else 0.0
                                    vr5 = v5 / max(v20_5, 1.0) if v20_5 > 0 else 0.0
                                    if vw5 > 0 and c5 > hi1_5 and c5 > vw5 and vr5 >= 1.5 and bd5 >= 25.0 and (c5 * v5) >= 10_000_000:
                                        sec_txt = f"Sec {sec_chg:+.2f}%" if sec_chg is not None else "Sec>=0%"
                                        reason_nd = f"MATERIAL_NEWS_DRIVE (Gap {gap_pct5:+.1f}%) | > 09:15 ORH {hi1_5:.2f} & VWAP {vw5:.2f} | 5m Delta {bd5:+.0f}% | RVOL {vr5:.1f}x | {sec_txt}"
                                        new_calls.append(_build_sweep_call(
                                            "ssrn_material_news_drive", "SSRN Material News Opening Drive",
                                            target_d, str(r5["time"]), sym, is_fno, "LONG",
                                            c5, c5 * 0.988, c5 * 1.025, vr5,
                                            _ctx5(ts5, bd5), reason_nd, data_src, now_iso,
                                        ))
                                        existing_keys.add((target_d, "ssrn_material_news_drive", sym))
                                        break

                            if (
                                need_gap_fade
                                and 2.0 <= gap_pct5 <= 5.0
                                and sym not in material_news_syms
                                and (sec_chg is None or sec_chg <= 0.2)
                                and (nifty_chg is None or nifty_chg <= 0.2)
                            ):
                                for ts5, r5 in cur5[(cur5["time"] >= "09:45") & (cur5["time"] <= "10:30")].iterrows():
                                    c5 = float(r5["close"])
                                    vw5 = float(r5["vwap"]) if math.isfinite(float(r5["vwap"])) else 0.0
                                    bd5 = float(r5["bdelta"]) if math.isfinite(float(r5["bdelta"])) else 0.0
                                    v5 = float(r5["volume"])
                                    v20_5 = float(r5["vol20"]) if math.isfinite(float(r5["vol20"])) else 0.0
                                    vr5 = v5 / max(v20_5, 1.0) if v20_5 > 0 else 1.0
                                    if vw5 > 0 and c5 < vw5 and bd5 <= -20.0:
                                        ts_15m = ts5.floor("15min")
                                        of_ctx = _get_15m_orderflow_context(df1, df, ts_15m, lookback=5, symbol=sym) if ts_15m in df.index else {
                                            "cur_delta": round(bd5, 1), "prev_delta": 0.0, "shift": round(bd5, 1),
                                            "prev_deltas": [], "buy_vol": 0.0, "sell_vol": 0.0,
                                            "m1_footprints": [], "m5_footprints": [], "orderflow_source": "OHLCV_5M",
                                        }
                                        sec_txt = f"Sec {sec_chg:+.2f}%" if sec_chg is not None else "Sec<=0.2%"
                                        reason_gf = f"FAKE_GAP_UP +{gap_pct5:.1f}% (No Material News) | Lost VWAP {vw5:.2f} | 5m Delta {bd5:+.0f}% | {sec_txt}"
                                        new_calls.append(_build_sweep_call(
                                            "ssrn_fake_gap_fade", "SSRN Fake Non-News Gap Fade",
                                            target_d, str(r5["time"]), sym, is_fno, "SHORT",
                                            c5, c5 * 1.010, c5 * 0.980, vr5,
                                            of_ctx, reason_gf, data_src, now_iso,
                                        ))
                                        existing_keys.add((target_d, "ssrn_fake_gap_fade", sym))
                                        break

                            if need_vol_churn and (sec_chg is None or sec_chg <= 0.2):
                                for ts5, r5 in cur5[(cur5["time"] >= "09:30") & (cur5["time"] <= "14:45")].iterrows():
                                    o5, h5, l5, c5, v5 = float(r5["open"]), float(r5["high"]), float(r5["low"]), float(r5["close"]), float(r5["volume"])
                                    vw5 = float(r5["vwap"]) if math.isfinite(float(r5["vwap"])) else 0.0
                                    atr5 = float(r5["atr14"]) if math.isfinite(float(r5["atr14"])) else 0.0
                                    v20_5 = float(r5["vol20"]) if math.isfinite(float(r5["vol20"])) else 0.0
                                    vr5 = v5 / max(v20_5, 1.0) if v20_5 > 0 else 0.0
                                    rng_val = h5 - l5
                                    if atr5 <= 0 or rng_val <= 0 or vw5 <= 0 or vr5 < 4.0 or (c5 * v5) < 10_000_000:
                                        continue
                                    hi_w5 = (h5 - max(o5, c5)) / rng_val
                                    vw_ext = (c5 - vw5) / vw5 * 100.0
                                    if rng_val >= 1.5 * atr5 and vw_ext > 0.8 and hi_w5 >= 0.50:
                                        sl5 = h5 + 0.2 * atr5
                                        if (sl5 - c5) / c5 <= 0.018:
                                            bd5 = float(r5["bdelta"]) if math.isfinite(float(r5["bdelta"])) else 0.0
                                            ts_15m = ts5.floor("15min")
                                            of_ctx = _get_15m_orderflow_context(df1, df, ts_15m, lookback=5, symbol=sym) if ts_15m in df.index else {
                                                "cur_delta": round(bd5, 1), "prev_delta": 0.0, "shift": round(bd5, 1),
                                                "prev_deltas": [], "buy_vol": 0.0, "sell_vol": 0.0,
                                                "m1_footprints": [], "m5_footprints": [], "orderflow_source": "OHLCV_5M",
                                            }
                                            reason_vc = f"FAKE_VOL_CHURN_V2 RVOL {vr5:.1f}x | +{vw_ext:.1f}% vs VWAP | Upper Wick {hi_w5*100:.0f}% | >=1.5x ATR"
                                            new_calls.append(_build_sweep_call(
                                                "ssrn_fake_volume_churn_v2", "SSRN Fake Volume Churn V2",
                                                target_d, str(r5["time"]), sym, is_fno, "SHORT",
                                                c5, sl5, c5 * 0.985, vr5,
                                                of_ctx, reason_vc, data_src, now_iso,
                                            ))
                                            existing_keys.add((target_d, "ssrn_fake_volume_churn_v2", sym))
                                            break

                # 3b) SSRN Fake Breakout Rejection v2. The study on 12 Dec 2026 (15 sessions,
                # 250 symbols) showed the RVOL floor is what separates a fade from a continuation:
                # RVOL >= 1.5x gave 71 trades at 39.4% win and -0.16% a trade, RVOL >= 2.5x gave
                # 36 trades at 47.2% win and +0.03% a trade. Still a PROXY study - the live rule
                # adds order-flow delta, this block does not filter on it.
                if "ssrn_fake_breakout_v2" not in RETIRED_STRATEGY_IDS and (target_d, "ssrn_fake_breakout_v2", sym) not in existing_keys:
                    for ts, row in kz_v1.iterrows():
                        o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                        atr = float(row["atr14"]) if math.isfinite(float(row["atr14"])) else 0.0
                        v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                        vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                        rng = h - l
                        if atr <= 0 or vr < 2.5 or rng <= 0 or (c * v) < 10_000_000:
                            continue
                        hi_wick = (h - max(o, c)) / rng
                        lo_wick = (min(o, c) - l) / rng
                        if h > pdh and c < pdh and hi_wick >= 0.70:
                            side_fb, sl_fb = "SHORT", h + 0.5 * atr
                        elif pdl > 0 and l < pdl and c > pdl and lo_wick >= 0.70:
                            side_fb, sl_fb = "LONG", l - 0.5 * atr
                        else:
                            continue
                        ep = c
                        rp = abs(sl_fb - ep) / ep if ep > 0 else 0.0
                        if not (0.003 <= rp <= 0.025):
                            continue
                        dist = max(2.0 * abs(sl_fb - ep), ep * 0.010)
                        tgt = (ep - dist) if side_fb == "SHORT" else (ep + dist)
                        wick_pct = (hi_wick if side_fb == "SHORT" else lo_wick) * 100.0
                        lvl_lbl = f"PDH {pdh:.2f}" if side_fb == "SHORT" else f"PDL {pdl:.2f}"
                        of_ctx = _get_15m_orderflow_context(df1, df, ts, lookback=5, symbol=sym)
                        t_fb = _confirm_1m_time(df1, ts, 15, str(row["time"]))
                        reason_fb = f"FAKE_BREAKOUT_V2 Rejected {lvl_lbl} (Wick {wick_pct:.0f}%) | 1m confirm {t_fb} | RVOL {vr:.1f}x"
                        new_calls.append(_build_sweep_call(
                            "ssrn_fake_breakout_v2", "SSRN Fake Breakout Rejection V2",
                            target_d, t_fb, sym, is_fno, side_fb, ep, sl_fb, tgt, vr,
                            of_ctx, reason_fb, data_src, now_iso,
                        ))
                        existing_keys.add((target_d, "ssrn_fake_breakout_v2", sym))
                        break

                # 3b) New Breakout V2 (5m Real Breakout Continuation + Order-Flow Delta + Sector Aligned)
                if "ssrn_fake_breakout_v2_new" not in RETIRED_STRATEGY_IDS and (target_d, "ssrn_fake_breakout_v2_new", sym) not in existing_keys and not kz_5m.empty:
                    for ts5, row5 in kz_5m.iterrows():
                        o5, h5, l5, c5, v5 = float(row5["open"]), float(row5["high"]), float(row5["low"]), float(row5["close"]), float(row5["volume"])
                        atr5 = float(row5["atr14"]) if math.isfinite(float(row5["atr14"])) else 0.0
                        v20_5 = float(row5["vol20"]) if math.isfinite(float(row5["vol20"])) else 0.0
                        vr5 = v5 / max(v20_5, 1.0) if v20_5 > 0 else 0.0
                        rng5 = h5 - l5
                        if atr5 <= 0 or vr5 < 1.5 or rng5 <= 0 or (c5 * v5) < 2_000_000:
                            continue
                        hi_w5 = (h5 - max(o5, c5)) / rng5
                        lo_w5 = (min(o5, c5) - l5) / rng5
                        body5 = abs(c5 - o5) / rng5
                        if pdh > 0 and o5 <= pdh and c5 > pdh and c5 > o5 and hi_w5 < 0.30 and body5 >= 0.50:
                            side_fn, sl_fn = "LONG", l5 - 0.5 * atr5
                        elif pdl > 0 and o5 >= pdl and c5 < pdl and c5 < o5 and lo_w5 < 0.30 and body5 >= 0.50:
                            side_fn, sl_fn = "SHORT", h5 + 0.5 * atr5
                        else:
                            continue
                        if side_fn == "LONG" and ((sec_chg is not None and sec_chg < -0.35) or (nifty_chg is not None and nifty_chg < -0.30)):
                            continue
                        if side_fn == "SHORT" and ((sec_chg is not None and sec_chg > 0.35) or (nifty_chg is not None and nifty_chg > 0.30)):
                            continue
                        of_ctx_fn = _get_15m_orderflow_context(df1, df, ts5, lookback=5, symbol=sym)
                        m5_fps_fn = of_ctx_fn.get("m5_footprints") or []
                        last_d_fn = float(m5_fps_fn[0]["delta_pct"]) if m5_fps_fn else 0.0
                        if side_fn == "SHORT" and last_d_fn > -10.0:
                            continue
                        if side_fn == "LONG" and last_d_fn < 10.0:
                            continue
                        ep_fn = c5
                        rp_fn = abs(sl_fn - ep_fn) / ep_fn if ep_fn > 0 else 0.0
                        if not (0.003 <= rp_fn <= 0.025):
                            continue
                        dist_fn = max(2.0 * abs(sl_fn - ep_fn), ep_fn * 0.010)
                        tgt_fn = (ep_fn - dist_fn) if side_fn == "SHORT" else (ep_fn + dist_fn)
                        lvl_lbl_fn = f"PDH {pdh:.2f}" if side_fn == "LONG" else f"PDL {pdl:.2f}"
                        t_fn = _confirm_1m_time(df1, ts5, 5, str(row5["time"]))
                        reason_fn = f"REAL_BREAKOUT_V2(5m)+OF Broke {lvl_lbl_fn} (Body {body5*100:.0f}%, 5mD {last_d_fn:+.0f}%) | 1m confirm {t_fn} | RVOL {vr5:.1f}x"
                        new_calls.append(_build_sweep_call(
                            "ssrn_fake_breakout_v2_new", "New Breakout V2 (5m + Order Flow)",
                            target_d, t_fn, sym, is_fno, side_fn, ep_fn, sl_fn, tgt_fn, vr5,
                            of_ctx_fn, reason_fn, data_src, now_iso,
                        ))
                        existing_keys.add((target_d, "ssrn_fake_breakout_v2_new", sym))
                        break

                # 3c) Real 15m PDL Liquidity Sweep + Per-Candle Order Flow (replaces daily scanner hijack)
                if "intraday_15m_pdl_sweep_of" not in RETIRED_STRATEGY_IDS and (target_d, "intraday_15m_pdl_sweep_of", sym) not in existing_keys:
                    for ts, row in kz_sw_base.iterrows():
                        o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                        v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                        vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                        rng = h - l
                        if vr < 1.3 or rng <= 0:
                            continue
                        lo_w = (min(o, c) - l) / rng
                        ibs = (c - l) / rng
                        if pdl > 0 and l < pdl and c > pdl and c > o and lo_w >= 0.50 and ibs >= 0.55:
                            of_ctx_pdl = _get_15m_orderflow_context(df1, df, ts, lookback=5, symbol=sym)
                            if float(of_ctx_pdl.get("cur_delta") or 0.0) < 10.0:
                                continue
                            ep_p = c
                            sl_p = round(ep_p * (1.0 - 0.009), 2)
                            tgt_p = round(ep_p * (1.0 + 0.015), 2)
                            t_p = _confirm_1m_time(df1, ts, 15, str(row["time"]))
                            reason_p = f"PDL_SWEEP_OF Swept PDL {pdl:.2f} (Wick {lo_w*100:.0f}%, IBS {ibs:.2f}) | 1m confirm {t_p} | RVOL {vr:.1f}x"
                            new_calls.append(_build_sweep_call(
                                "intraday_15m_pdl_sweep_of", "15m PDL Liquidity Sweep + Per-Candle Order Flow",
                                target_d, t_p, sym, is_fno, "LONG", ep_p, sl_p, tgt_p, vr,
                                of_ctx_pdl, reason_p, data_src, now_iso,
                            ))
                            existing_keys.add((target_d, "intraday_15m_pdl_sweep_of", sym))
                            break

                # 4) SSRN ORB skipped (retired)
                if False and (target_d, "intraday_ssrn_orb_htf", sym) not in existing_keys and len(cur_df) >= 2:
                    cur_orb = cur_df.copy()
                    tp_orb = (cur_orb["high"] + cur_orb["low"] + cur_orb["close"]) / 3.0
                    cv_orb = cur_orb["volume"].cumsum().replace(0, np.nan)
                    cur_orb["vwap"] = (tp_orb * cur_orb["volume"]).cumsum() / cv_orb
                    or_hi = float(cur_orb["high"].iloc[0])
                    or_lo = float(cur_orb["low"].iloc[0])
                    p_close = float(prev_df["close"].iloc[-1])
                    p_ema20 = float(prev_df["ema20"].iloc[-1]) if "ema20" in prev_df and math.isfinite(float(prev_df["ema20"].iloc[-1])) else p_close
                    htf_up = p_close > p_ema20
                    for ts, row in cur_orb.iloc[1:].iterrows():
                        t_str = str(row["time"])
                        if not ("09:30" <= t_str <= "10:30"):
                            continue
                        o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                        atr = float(row["atr14"]) if math.isfinite(float(row["atr14"])) else 0.0
                        v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                        svwap = float(row["vwap"]) if math.isfinite(float(row["vwap"])) else 0.0
                        vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                        rng = h - l
                        if atr <= 0 or svwap <= 0 or vr < 2.0 or rng <= 0 or (c * v) < 10_000_000:
                            continue
                        if abs(c - o) < 0.5 * rng:
                            continue
                        orb_lg = (htf_up and c > or_hi and c > svwap and c > o)
                        orb_sh = ((not htf_up) and c < or_lo and c < svwap and c < o)
                        if orb_lg or orb_sh:
                            side_orb = "LONG" if orb_lg else "SHORT"
                            ep = c
                            sl = (l - 0.2 * atr) if orb_lg else (h + 0.2 * atr)
                            rp = abs(ep - sl) / ep if ep > 0 else 0.0
                            if 0.003 <= rp <= 0.025:
                                tgt = (ep + 1.0 * (ep - sl)) if orb_lg else (ep - 1.0 * (sl - ep))
                                of_ctx = _get_15m_orderflow_context(df1, df, ts, lookback=5, symbol=sym)
                                reason_orb = f"SSRN ORB {'Above ORH' if orb_lg else 'Below ORL'} ({or_hi:.2f}/{or_lo:.2f}) + VWAP + HTF | RVOL {vr:.1f}x"
                                new_calls.append(_build_sweep_call(
                                    "intraday_ssrn_orb_htf", "SSRN ORB Stocks-in-Play",
                                    target_d, t_str, sym, is_fno, side_orb, ep, sl, tgt, vr,
                                    of_ctx, reason_orb, data_src, now_iso,
                                ))
                                existing_keys.add((target_d, "intraday_ssrn_orb_htf", sym))
                                break
            except Exception:
                continue

        # Persist after every batch. A pass over the liquid universe takes minutes, and a 15m
        # setup must not wait for the rest of the scan (or a restart) to be written.
        try:
            # Capped strategies (V1 top-2 per 15m bar, SSRN ORB top-1/day) are written only
            # after the whole pass, where the cap is applied; saving them per batch bypassed it.
            _pending = [c for c in new_calls if c["id"] not in _saved_ids
                        and c.get("strategy_id") not in ("intraday_15m_pdh_sweep_short", "intraday_ssrn_orb_htf", "ssrn_real_inst_big_flow")]
            if _pending:
                with _LOCK:
                    _h = _load_history()
                    _calls = _h.get("calls", [])
                    _have = {c.get("id") for c in _calls}
                    for _nc in _pending:
                        if _nc["id"] not in _have:
                            _calls.append(_nc)
                            _have.add(_nc["id"])
                    _h["calls"] = _calls
                    _h["last_scan_at"] = _now_ist().strftime("%Y-%m-%d %H:%M:%S IST")
                    _save_history(_h)
                _saved_ids.update(c["id"] for c in _pending)
                print(f"[StrategyLiveTracker] wrote {len(_pending)} calls from batch {b // batch_size + 1}")
        except Exception as exc:
            print(f"[StrategyLiveTracker] batch save error: {exc}")

    # Cap V1 to Top 2 per 15m candle AND SSRN ORB to Top-1 per day!
    existing_bar_counts: Dict[tuple, int] = {}
    existing_orb_today = 0
    _capped_lsv_ids = ("intraday_15m_pdh_sweep_short", "intraday_5m_pdh_sweep_short", "ssrn_real_inst_big_flow")
    try:
        with _LOCK:
            _h_cur = _load_history()
            for _ec in _h_cur.get("calls", []):
                if _ec.get("date") == today_str:
                    if _ec.get("strategy_id") in _capped_lsv_ids:
                        _bk = (_ec.get("strategy_id"), _ec.get("date"), _ec.get("time"))
                        existing_bar_counts[_bk] = existing_bar_counts.get(_bk, 0) + 1
                    elif _ec.get("strategy_id") == "intraday_ssrn_orb_htf":
                        existing_orb_today += 1
    except Exception:
        pass
    grouped_lsv: Dict[tuple, List[Dict[str, Any]]] = {}
    orb_cands: List[Dict[str, Any]] = []
    other_new: List[Dict[str, Any]] = []
    for nc in new_calls:
        sid = nc.get("strategy_id")
        if sid in _capped_lsv_ids:
            grouped_lsv.setdefault((sid, nc.get("date"), nc.get("time")), []).append(nc)
        elif sid == "intraday_ssrn_orb_htf":
            orb_cands.append(nc)
        else:
            other_new.append(nc)
    if orb_cands and existing_orb_today == 0:
        orb_cands.sort(key=lambda c: float(c.get("rvol") or 1.0), reverse=True)
        other_new.append(orb_cands[0])
    for b_key, grp in grouped_lsv.items():
        slots_left = max(0, 2 - existing_bar_counts.get(b_key, 0))
        if slots_left <= 0:
            continue
        grp.sort(key=lambda c: float(c.get("rvol") or 1.0) * 10.0 + (
            -float(c.get("delta_pct") or 0.0) if c.get("side") == "SHORT" else float(c.get("delta_pct") or 0.0)
        ) * 0.25, reverse=True)
        other_new.extend(grp[:slots_left])
    return other_new, latest_prices


_CUSTOM_SCAN_POOL = ThreadPoolExecutor(max_workers=3, thread_name_prefix="custom-scanner")
_CUSTOM_SCAN_PARKED: Dict[str, float] = {}
_CUSTOM_SCAN_TIMEOUT = FuturesTimeoutError


def _reset_custom_pool() -> None:
    """A scanner that blew its 55 s cap keeps its pool thread forever. Once a few of those are
    stuck the pool is dead for the rest of the session, so start a fresh one."""
    global _CUSTOM_SCAN_POOL
    try:
        _CUSTOM_SCAN_POOL.shutdown(wait=False)
    except Exception:
        pass
    _CUSTOM_SCAN_POOL = ThreadPoolExecutor(max_workers=6, thread_name_prefix="custom-scanner")


async def _scan_custom_scanner_strategies_async(today_str: str, existing_keys: set, latest_prices: Dict[str, Dict[str, Any]],
                                               flush=None) -> List[Dict[str, Any]]:
    """Evaluates all remaining SAVED_CUSTOM_SCANNERS strategies on live MarketEngine data.

    `flush(chunk)` is called after every scanner finishes, so the calls it found are written to
    the history immediately. The pass runs under a thread timeout; before this, a timeout threw
    away everything the finished scanners had already found (the log said "custom scanner pass
    timed out after 120s" and `other 0` on every pass, so 30+ strategies produced no calls).
    """
    new_calls: List[Dict[str, Any]] = []
    meta_map = _strategy_meta_map()
    skip_ids = RETIRED_STRATEGY_IDS | {
        "intraday_15m_pdh_sweep_short", "intraday_5m_pdh_sweep_short", "intraday_pdh_pdl_sweep_v3",
        "intraday_15m_pdh_sweep_v2_new", "intraday_15m_pdh_sweep_v3_new", "orderflow_pocket_pivot_swing",
        "intraday_15m_pdl_sweep_of", "ssrn_fake_breakout_v2", "ssrn_fake_breakout_v2_new",
        "news_driven_gap_ups", "intraday_ssrn_orb_htf", "intraday_preopen_dip_buy",
        "news_flash_30m", "intraday_liquidity_sweep_v2",
        "intraday_15m_sweep_v4", "intraday_15m_sweep_v5", "intraday_15m_sweep_v6",
        "intraday_5m_sweep_v7", "intraday_15m_sweep_v8", "intraday_15m_sweep_v9",
        "intraday_15m_sweep_v9_nf", "intraday_5m_sweep_v10", "intraday_5m_sweep_v10_nf",
        "intraday_1m_sweep_v11",
    }
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    now_iso = now.isoformat()
    if not ("09:15" <= hhmm <= "15:25"):
        return new_calls

    try:
        from backend_py.engine.full_app_endpoints import SAVED_CUSTOM_SCANNERS, _preset_scanners, api_run_custom_scanner
        try:
            from backend_py.engine.scanner_indicators import ensure_scanner_indicators
            ensure_scanner_indicators()
        except Exception:
            pass
    except Exception as exc:
        print(f"[StrategyLiveTracker] import full_app_endpoints failed: {exc}")
        return new_calls

    _deadline = time.time() + 240.0
    _scan_timeouts = [0]
    # Submit every scanner up front: the 4 pool threads then work in parallel and each result is
    # read as it is needed. Waiting scanner-by-scanner made a parallel pool pointless.
    _SCAN_FUTURES: Dict[str, Any] = {}
    for _sc0 in SAVED_CUSTOM_SCANNERS + _preset_scanners():
        _sid0 = str(_sc0.get("id"))
        if _sid0 in skip_ids or not meta_map.get(_sid0) or _CUSTOM_SCAN_PARKED.get(_sid0, 0.0) > time.time():
            continue
        _i0 = str(meta_map[_sid0].get("category", "")).lower() in ("intraday", "scalping")
        if _i0 and hhmm > "14:45":
            continue
        _n0 = 5 if _i0 else 3
        _SCAN_FUTURES[_sid0] = (time.time(), _CUSTOM_SCAN_POOL.submit(
            lambda _sid=_sid0, _n=_n0: asyncio.run(api_run_custom_scanner(_FakeRequest({
                "templateId": _sid,
                "runMode": "template",
                "page": 1,
                "pageSize": _n,
                "sortBy": "volume_ratio",
                "sortDir": "DESC",
            })))))
    for sc in SAVED_CUSTOM_SCANNERS + _preset_scanners():
        if time.time() > _deadline:
            print("[StrategyLiveTracker] custom scanner budget reached; remaining strategies skipped")
            break
        sid = str(sc.get("id"))
        if sid in skip_ids:
            continue
        meta = meta_map.get(sid)
        if not meta:
            continue
        is_intra_cat = str(meta.get("category", "")).lower() in ("intraday", "scalping")
        if is_intra_cat and hhmm > "14:45":
            continue
        limit_n = 5 if is_intra_cat else 3
        # Every scanner used to run inline and the whole phase had one 120 s budget, so a single
        # slow scanner (the sector/fundamental filters are the expensive ones) starved the other
        # 17 and the pass reported `other 0`. Run each in its own thread with a 45 s cap, log its
        # timing, and park a scanner that blows the cap so it cannot eat every pass.
        if _CUSTOM_SCAN_PARKED.get(sid, 0.0) > time.time():
            continue
        _submitted = _SCAN_FUTURES.pop(sid, None)
        if not _submitted:
            continue
        _t_sc, _fut = _submitted
        try:
            res = _fut.result(timeout=max(1.0, 90.0 - (time.time() - _t_sc)))
            rows = res.get("results", []) if isinstance(res, dict) else []
            print(f"[StrategyLiveTracker] scanner {sid}: {time.time() - _t_sc:.1f}s rows={len(rows)}")
        except _CUSTOM_SCAN_TIMEOUT:
            _CUSTOM_SCAN_PARKED[sid] = time.time() + 1800.0
            _scan_timeouts[0] += 1
            print(f"[StrategyLiveTracker] scanner {sid} >55s; parked for 30 min")
            continue
        except Exception as exc:
            print(f"[StrategyLiveTracker] strategy {sid} error: {exc}")
            continue
        for r in rows[:limit_n]:
            try:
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
                try:
                    from backend_py.engine.market_engine import MarketEngine
                    _me = MarketEngine.get_instance()
                    live_q = (getattr(_me, "angel_quotes", {}) or {}).get(sym) or {}
                    if live_q.get("changePercent") is not None:
                        chg = float(live_q.get("changePercent") or 0.0)
                    if float(live_q.get("ltp") or 0) > 0:
                        ep = float(live_q["ltp"])
                        sl = round(ep * (1.0 - meta["sl_pct"]), 2)
                        tgt = round(ep * (1.0 + meta["tgt_pct"]), 2)
                except Exception:
                    pass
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
                print(f"[StrategyLiveTracker] strategy {sid} row error: {exc}")
                continue
        # Hand this scanner's findings over now instead of at the end of the pass, which the
        # 120 s thread timeout never reached.
        if flush and new_calls:
            try:
                flush(list(new_calls))
            except Exception as exc:
                print(f"[StrategyLiveTracker] custom flush error: {exc}")
            new_calls.clear()

    if _scan_timeouts[0] >= 3:
        _reset_custom_pool()

    # Also scan Cup & Handle and Symmetrical Triangle patterns into Strategy History
    try:
        from backend_py.engine.market_engine import MarketEngine
        _me = MarketEngine.get_instance()
        metrics = getattr(_me, "stock_metrics", {}) or {}
        quotes = getattr(_me, "angel_quotes", {}) or {}

        def _scan_cup_tri(hdf):
            hs = hdf["HIGH"].tolist() if "HIGH" in hdf else hdf["high"].tolist()
            ls = hdf["LOW"].tolist() if "LOW" in hdf else hdf["low"].tolist()
            if len(hs) < 45:
                return False, False
            last_c = float(hdf["CLOSE"].iloc[-1] if "CLOSE" in hdf else hdf["close"].iloc[-1])
            if last_c <= 0:
                return False, False
            def _rp(a, b):
                lo = min(ls[a:b])
                return ((max(hs[a:b]) - lo) / lo * 100.0) if lo > 0 else 0.0
            def _sl(vals):
                n = len(vals)
                mx = (n - 1) / 2.0
                my = sum(vals) / n
                den = sum((i - mx) ** 2 for i in range(n))
                return (sum((i - mx) * (v - my) for i, v in enumerate(vals)) / den) if den > 0 else 0.0
            base_hi = max(hs[-45:])
            trough = min(ls[-45:-4])
            depth = ((base_hi - trough) / trough * 100.0) if trough > 0 else 0.0
            cup = 8.0 <= depth <= 32.0 and last_c >= base_hi * 0.95 and _rp(-5, None) <= 4.5
            high20 = max(hs[-20:])
            tri = _sl(hs[-20:]) < 0 and _sl(ls[-20:]) > 0 and _rp(-6, None) < _rp(-20, -8) and last_c >= high20 * 0.96
            return cup, tri

        for sym, m in list(metrics.items()):
            hist_df = getattr(_me, "daily_frames", {}).get(sym) if hasattr(_me, "daily_frames") else None
            if hist_df is None or len(hist_df) < 45:
                continue
            is_cup, is_tri = _scan_cup_tri(hist_df)
            pats = {"cup_handle": is_cup, "triangle": is_tri}
            q = quotes.get(sym) or {}
            ep = float(q.get("ltp") or m.get("ltp") or m.get("close") or 0)
            vr = float(m.get("rvol") or 1.0)
            if ep <= 0 or vr < 1.2:
                continue
            for pat_flag, sid in (("cup_handle", "scalping_cup_and_handle"), ("triangle", "scalping_symmetrical_triangle")):
                if pats.get(pat_flag) and (today_str, sid, sym) not in existing_keys:
                    p_meta = meta_map.get(sid)
                    if not p_meta:
                        continue
                    new_calls.append({
                        "id": f"{today_str}_{sid}_{sym}",
                        "date": today_str,
                        "time": hhmm if hhmm <= "15:30" else "15:15",
                        "strategy_id": sid,
                        "strategy_name": p_meta["name"],
                        "category": p_meta["category"],
                        "symbol": sym,
                        "side": "LONG",
                        "entry_price": round(ep, 2),
                        "stop_loss": round(ep * (1.0 - p_meta["sl_pct"]), 2),
                        "target_price": round(ep * (1.0 + p_meta["tgt_pct"]), 2),
                        "rvol": round(vr, 2),
                        "reason": f"{p_meta['name']} (RVOL {vr:.1f}x)",
                        "status": "OPEN",
                        "ltp": round(ep, 2),
                        "exit_price": None,
                        "exit_time": None,
                        "net_pnl": 0.0,
                        "return_pct": 0.0,
                        "friction": p_meta["friction"],
                        "created_at": now_iso,
                    })
                    existing_keys.add((today_str, sid, sym))
    except Exception as exc:
        print(f"[StrategyLiveTracker] cup/triangle scan warning: {exc}")

    # 3:00 PM Breakout (15:00 - 15:25 IST late-session institutional momentum breakout)
    try:
        if False and "15:00" <= hhmm <= "15:25":  # disabled: no intraday entries after 14:45 IST
            from backend_py.engine.market_engine import MarketEngine
            _me = MarketEngine.get_instance()
            metrics = getattr(_me, "stock_metrics", {}) or {}
            quotes = getattr(_me, "angel_quotes", {}) or {}
            m_3pm = meta_map.get("intraday_3pm_breakout")
            cands = []
            for sym, m in metrics.items():
                if (today_str, "intraday_3pm_breakout", sym) in existing_keys:
                    continue
                q = quotes.get(sym) or {}
                ep = float(q.get("ltp") or m.get("ltp") or m.get("close") or 0)
                chg = float(q.get("changePct") if q.get("changePct") is not None else (m.get("changePct") or 0))
                vr = float(m.get("rvol") or 1.0)
                hi20 = float(m.get("high20") or m.get("high_20") or 0)
                day_hi = float(q.get("high") or m.get("high") or ep)
                if ep <= 0 or vr < 1.5 or chg < 1.0:
                    continue
                if hi20 > 0 and ep < hi20 * 0.99:
                    continue
                if day_hi > 0 and ep < day_hi * 0.99:
                    continue
                cands.append((vr * chg, sym, ep, chg, vr))
            cands.sort(reverse=True)
            for _, sym, ep, chg, vr in cands[:5]:
                if not m_3pm:
                    continue
                new_calls.append({
                    "id": f"{today_str}_intraday_3pm_breakout_{sym}",
                    "date": today_str,
                    "time": hhmm,
                    "strategy_id": "intraday_3pm_breakout",
                    "strategy_name": m_3pm["name"],
                    "category": m_3pm["category"],
                    "symbol": sym,
                    "side": "LONG",
                    "entry_price": round(ep, 2),
                    "stop_loss": round(ep * (1.0 - m_3pm["sl_pct"]), 2),
                    "target_price": round(ep * (1.0 + m_3pm["tgt_pct"]), 2),
                    "rvol": round(vr, 2),
                    "reason": f"3:00 PM Breakout (+{chg:.2f}%, RVOL {vr:.1f}x)",
                    "status": "OPEN",
                    "ltp": round(ep, 2),
                    "exit_price": None,
                    "exit_time": None,
                    "net_pnl": 0.0,
                    "return_pct": 0.0,
                    "friction": m_3pm["friction"],
                    "created_at": now_iso,
                })
                existing_keys.add((today_str, "intraday_3pm_breakout", sym))
    except Exception as exc:
        print(f"[StrategyLiveTracker] 3pm breakout scan warning: {exc}")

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
        from backend_py.engine.market_engine import MarketEngine
        market_engine = MarketEngine.get_instance()
        angel_pool = getattr(market_engine, "angel_quotes", {})
        for s in symbols:
            if s in out:
                continue
            if s in angel_pool and angel_pool[s].get("ltp"):
                out[s] = float(angel_pool[s]["ltp"])
    except Exception:
        pass
    missing = [s for s in symbols if s not in out]
    if missing:
        try:
            tkrs = [f"{s}.NS" for s in missing[:60]]
            raw, _why = _yf_download_guarded(tkrs, period="2d", interval="1d", group_by="ticker",
                                             threads=True, timeout=25.0)
            if raw is None:
                return out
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


_PREOPEN_CACHE: Dict[str, List[Dict[str, Any]]] = {}
# Yahoo's 1m endpoint rate-limits whole batches (429). Once a pass sees that, stop asking for a
# while and let the Angel One feed carry the scan instead of burning minutes inside yfinance.
_YF_1M_BLOCKED_UNTIL: float = 0.0
_PREOPEN_CACHE_TS: Dict[str, str] = {}
_PREOPEN_CACHE_FETCHED: Dict[str, float] = {}
_PREOPEN_AUTO_TS: float = 0.0
_INDEX_BUCKET_CACHE: Dict[str, str] = {}


def _get_index_bucket(sym: str) -> str:
    """Returns NIFTY 50, NIFTY 100, NIFTY 250, NIFTY 500, or SMALLCAP."""
    global _INDEX_BUCKET_CACHE
    if not _INDEX_BUCKET_CACHE:
        try:
            from backend_py.engine.market_engine import MarketEngine
            me = MarketEngine.get_instance()
            icm = getattr(me, "index_constituents_map", {}) or {}
            n50 = set(icm.get("NIFTY 50", []))
            n100 = set(icm.get("NIFTY 100", []))
            m150 = set(icm.get("NIFTY MIDCAP 150", []))
            n500 = set(icm.get("NIFTY 500", []))
            for s in n500 | n100 | n50 | m150:
                if s in n50:
                    _INDEX_BUCKET_CACHE[s] = "NIFTY 50"
                elif s in n100:
                    _INDEX_BUCKET_CACHE[s] = "NIFTY 100"
                elif s in m150:
                    _INDEX_BUCKET_CACHE[s] = "NIFTY 250"
                else:
                    _INDEX_BUCKET_CACHE[s] = "NIFTY 500"
        except Exception:
            pass
    return _INDEX_BUCKET_CACHE.get(str(sym).strip().upper(), "SMALLCAP")


def _is_etf_symbol(sym: str) -> bool:
    u = sym.upper()
    return any(tok in u for tok in ("ETF", "BEES", "GOLD", "SILVER", "LIQUID", "GILT", "NIFTY"))


def _prepare_preopen_watchlist(today_str: str) -> List[Dict[str, Any]]:
    """09:08-09:14: Fetches Top-30 Gainers + Top-10 Losers (40 stocks), runs 11-thread News, subscribes to 10s SNAP_QUOTE."""
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    cached = _PREOPEN_CACHE.get(today_str)
    if cached:
        # Inside the auction window the book moves; re-read it every 15 s so the 09:14 call
        # is never built from an 09:09 snapshot. After 09:16 NSE's stamp is final.
        if hhmm >= "09:16" or (time.time() - _PREOPEN_CACHE_FETCHED.get(today_str, 0.0)) < 15.0:
            return cached
    gainers: List[Dict[str, Any]] = []
    losers: List[Dict[str, Any]] = []
    try:
        import urllib.request
        from concurrent.futures import ThreadPoolExecutor
        req = urllib.request.Request(
            "https://www.nseindia.com/api/market-data-pre-open?key=ALL",
            headers={
                "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                               "(KHTML, like Gecko) Chrome/124 Safari/537.36"),
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": "https://www.nseindia.com/market-data/pre-open-market-cm-and-emerge-market",
            },
        )
        d = json.loads(urllib.request.urlopen(req, timeout=10).read())
        snap_ts = str(d.get("timestamp") or "").strip()
        snap_date = ""
        if snap_ts:
            try:
                snap_date = datetime.datetime.strptime(snap_ts, "%d-%b-%Y %H:%M:%S").strftime("%Y-%m-%d")
            except Exception:
                snap_date = ""
        # NSE serves the last auction it ran, so a weekend/off-hours request still returns the
        # previous session's rows. Only a snapshot stamped with today's date is today's 40.
        if snap_date and snap_date != today_str:
            print(f"[PreOpen40] NSE snapshot {snap_ts} is not today ({today_str}); skipping")
            return []
        for item in d.get("data", []):
            m = item.get("metadata", {})
            p = item.get("detail", {}).get("preOpenMarket", {})
            sym = str(m.get("symbol") or "").strip().upper()
            if not sym or _is_etf_symbol(sym):
                continue
            iep = float(m.get("iep") or p.get("IEP") or m.get("lastPrice") or 0)
            prev = float(m.get("previousClose") or p.get("prevClose") or 0)
            pchg = float(m.get("pChange") or p.get("perChange") or 0)
            tov = float(m.get("totalTurnover") or 0) / 1e7
            bq = int(p.get("totalBuyQuantity") or 0)
            sq = int(p.get("totalSellQuantity") or 0)
            if iep >= 50 and prev > 0 and tov >= 0.10:
                rec = {"symbol": sym, "iep": iep, "prev_close": prev, "gap_pct": round(pchg, 2), "tov_cr": round(tov, 2), "buy_q": bq, "sell_q": sq}
                if pchg >= 2.0:
                    gainers.append(rec)
                elif pchg <= -2.0:
                    losers.append(rec)
        gainers.sort(key=lambda x: -x["gap_pct"])
        losers.sort(key=lambda x: x["gap_pct"])
        rows = gainers[:30] + losers[:10]
        if rows:
            from backend_py.engine.news_catalyst_service import NewsCatalystService
            ncs = NewsCatalystService.get_instance()
            with ThreadPoolExecutor(max_workers=11) as pool:
                infos = list(pool.map(lambda r: ncs.get_stock_catalyst_info(r["symbol"]), rows))
            for r, info in zip(rows, infos):
                r["catalyst"] = (info or {}).get("catalyst_verdict") or "TECHNICAL_TAPE"
                r["news_note"] = (info or {}).get("latest_news") or ""
            try:
                from backend_py.engine.angel_snap_recorder import angel_snap_recorder
                angel_snap_recorder.set_dynamic_symbols([r["symbol"] for r in rows])
            except Exception:
                pass
            _PREOPEN_CACHE[today_str] = rows
            _PREOPEN_CACHE_TS[today_str] = snap_ts
            _PREOPEN_CACHE_FETCHED[today_str] = time.time()
            return rows
    except Exception:
        pass
    return []


def _preopen_prediction(w: Dict[str, Any]) -> Dict[str, Any]:
    """The 09:14 up/down call for one pre-open row.

    Two things are known before the open: the gap the auction cleared at, and the live bid/sell
    book. The gap says where price settled; the book says whether the side that made the gap is
    still bidding. Agreement continues, disagreement is a fade.

    This is a RULE with declared inputs, not a fitted model - there is no historical pre-open
    snapshot archive here to measure it on, and the row says so. Turnover only scales the
    confidence: a Rs 0.1 Cr auction's imbalance is noise.
    """
    gap = float(w.get("gap_pct") or 0.0)
    bq = float(w.get("buy_q") or 0)
    sq = float(w.get("sell_q") or 0)
    tot = bq + sq
    imb = ((bq - sq) / tot) if tot > 0 else 0.0          # -1 all sell .. +1 all buy
    tov = float(w.get("tov_cr") or 0.0)
    gap_score = (1 if gap > 0 else (-1 if gap < 0 else 0)) * min(abs(gap) / 3.0, 1.0)
    score = 0.45 * gap_score + 0.90 * imb
    weight = min(tov / 2.0, 1.0)
    conf = 50.0 + abs(score) * 32.0 + weight * 8.0
    direction = "FLAT" if abs(score) < 0.03 else ("UP" if score > 0 else "DOWN")
    book_lbl = "balanced" if abs(imb) < 0.02 else ("bid-heavy" if imb > 0 else "offer-heavy")
    why = f"gap {gap:+.2f}%, book {imb * 100:+.0f}% ({book_lbl}), pre-open Rs {tov:.2f} Cr"
    return {"dir": direction, "conf": int(round(min(conf, 92.0))),
            "imbalance_pct": round(imb * 100.0, 0), "gap_pct": round(gap, 2),
            "tov_cr": round(tov, 2), "why": why, "method": "preopen_rule_v1"}


# Rules measured on the 22 cached 1m sessions (03 Nov - 03 Dec) and replayed on the live
# 03/04/07 Dec calls. The old book (40 names, side from the 09:14 bid/ask imbalance, 1% stop,
# 2% target) lost money: 30% win rate, median trade -1.05%, i.e. the 1% stop fired before 09:40
# on most gap names. Gap-direction entries with a 2% catastrophic stop, no target and the 09:40
# time exit, on the 10 widest gaps only, were positive in both windows (+0.57%/trade on 63
# backtest trades, +0.13%/trade on the 30 live-day replayed trades vs -0.13% before).
PREOPEN_TRADES_N = 10
PREOPEN_STOP_PCT = 0.020


def _is_news_tagged(catalyst: Any) -> bool:
    t = str(catalyst or "").upper()
    return "NEWS" in t or "CATALYST" in t


def _select_preopen_trades(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """From the 09:14 40-name read: 1.5%-10% two-sided technical gaps, ranked by proven 09:15->09:30 edges.

    Skips high-continuation traps (Gap Down right at 20d Low support, Gap Down after a Green Day,
    and +7%..+10% Breakout Gap Ups above 20d High). Prioritizes:
      1. GDN_BD20L_5to7 (-5%..-7% below 20d Low: 82.8% rev, PF 6.53)
      2. GDN_BD20L (-3%..-10% below 20d Low: 69.5% rev, PF 3.39)
      3. GDN_AFTER_RED / GDN_BELOW_MA200 (61.4%-63.6% rev, PF 2.05-2.58)
      4. COUNTER_MA20 (Gap-Up < SMA20 or Gap-Dn > SMA20: OOS WR 52.2%, PF 1.72)
      5. GUP_20DH_RESIST / GUP_BO3to5 (63% rev at 20dH / 57.9% rev +3%..+5% BO, PF 1.64-1.75)
    """
    try:
        from backend_py.engine.market_engine import MarketEngine
        metrics = getattr(MarketEngine.get_instance(), "stock_metrics", {}) or {}
    except Exception:
        metrics = {}

    picks = []
    for r in rows:
        if _is_news_tagged(r.get("catalyst")):
            continue
        gp = float(r.get("gap_pct") or 0.0)
        if not (1.5 <= abs(gp) <= 10.0):
            continue
        if float(r.get("buy_q") or 0) <= 0 or float(r.get("sell_q") or 0) <= 0:
            continue
        sym = str(r.get("symbol") or "").strip().upper()
        m = metrics.get(sym) or {}
        sma20 = float(m.get("sma20") or m.get("ma20") or 0.0)
        sma200 = float(m.get("sma200") or 0.0)
        hi20 = float(m.get("high21D") or 0.0)
        lo20 = float(m.get("low21D") or 0.0)
        prev_c = float(r.get("prev_close") or m.get("prevClose") or 0.0)
        prev_o = float(m.get("open") or 0.0)
        iep = float(r.get("iep") or 0.0)

        # Skip high-continuation traps
        if lo20 > 0 and iep > 0 and gp < 0 and lo20 <= iep <= lo20 * 1.015:
            continue  # Gap Down right at 20d Low support (50% continued down)
        if hi20 > 0 and iep > 0 and gp >= 7.0 and iep > hi20:
            continue  # +7%..+10% Breakout Gap Up (43.9% continued up)
        if gp <= -3.0 and prev_o > 0 and prev_c > prev_o:
            continue  # Gap Down after Green Day (47.3% continued down)

        tags = []
        prio = 0
        if gp < 0 and lo20 > 0 and iep > 0 and iep < lo20:
            if -7.0 <= gp <= -5.0:
                tags.append("GDN_BD20L_5to7(82.8%)")
                prio = max(prio, 6)
            elif gp <= -3.0:
                tags.append("GDN_BD20L(69.5%)")
                prio = max(prio, 5)
        if gp <= -3.0 and prev_o > 0 and prev_c < prev_o:
            tags.append("GDN_AFTER_RED(61.4%)")
            prio = max(prio, 4)
        if gp <= -3.0 and sma200 > 0 and prev_c < sma200:
            tags.append("GDN_BELOW_MA200(63.6%)")
            prio = max(prio, 4)
        if sma20 > 0 and prev_c > 0:
            if (gp > 0 and prev_c < sma20) or (gp < 0 and prev_c > sma20):
                tags.append("COUNTER_MA20")
                prio = max(prio, 3)
        if gp > 0 and hi20 > 0 and iep > 0:
            if abs(iep - hi20) / hi20 <= 0.015:
                tags.append("GUP_20DH_RESIST(63%)")
                prio = max(prio, 3)
            elif 3.0 <= gp <= 5.0 and iep > hi20:
                tags.append("GUP_BO3to5(57.9%)")
                prio = max(prio, 3)

        # Require at least one proven edge tag when metrics exist
        if sma20 > 0 and prio == 0:
            continue

        r_copy = dict(r)
        r_copy["_prio"] = prio
        r_copy["_setup_tag"] = " + ".join(tags) if tags else "TECH_GAP"
        picks.append(r_copy)

    picks.sort(key=lambda r: (-int(r.get("_prio") or 0), -abs(float(r.get("gap_pct") or 0.0))))
    return picks[:PREOPEN_TRADES_N]


def _preopen_stop_hit(call: Dict[str, Any], px: float) -> bool:
    sl = float(call.get("stop_loss") or 0.0)
    if sl <= 0 or px <= 0:
        return False
    return px >= sl if call.get("side") == "SHORT" else px <= sl


def _close_preopen_at_stop(call: Dict[str, Any], px: float, hhmm: str) -> None:
    """Close a Pre-Open call at its stop. Until now the 09:15-09:40 window only marked to
    market, so a stop was decorative and every loss ran to the 09:40 close."""
    sl = float(call.get("stop_loss") or 0.0)
    ep = float(call.get("entry_price") or sl or 1.0)
    raw = ((ep - sl) / ep) if call.get("side") == "SHORT" else ((sl - ep) / ep)
    net = raw - float(call.get("friction", MIS_COST))
    call["status"] = "SL_HIT"
    call["ltp"] = round(px, 2)
    call["exit_price"] = sl
    call["exit_time"] = hhmm
    call["return_pct"] = round(net * 100.0, 2)
    call["net_pnl"] = round(net * CAP_PER_TRADE, 2)


def _resolve_preopen_0930_outcomes(target_calls: List[Dict[str, Any]], today_str: str) -> int:
    """Resolve 09:15->09:30 Pre-Open & News Gap-Up calls using exact 1m candles (SL_HIT or 09:30 close/open)."""
    if not target_calls:
        return 0
    syms = list(dict.fromkeys([c["symbol"] for c in target_calls if c.get("symbol")]))
    if not syms:
        return 0
    m1_dfs: Dict[str, pd.DataFrame] = {}
    try:
        raw, _ = _yf_download_guarded([f"{s}.NS" for s in syms], period="1d", interval="1m",
                                      group_by="ticker", threads=True, timeout=14.0)
        if raw is not None and not raw.empty:
            for s in syms:
                tkr = f"{s}.NS"
                try:
                    df1 = raw[tkr] if isinstance(raw.columns, pd.MultiIndex) and tkr in raw.columns.levels[0] else (raw if len(syms) == 1 else None)
                    if df1 is not None and not df1.empty:
                        df1 = df1.dropna().copy()
                        df1.columns = [str(col).lower() for col in df1.columns]
                        if df1.index.tz is not None:
                            df1.index = df1.index.tz_convert("Asia/Kolkata").tz_localize(None)
                        df1 = df1[df1.index.strftime("%Y-%m-%d") == today_str]
                        if not df1.empty:
                            m1_dfs[s] = df1
                except Exception:
                    pass
    except Exception:
        pass
    for s in [x for x in syms if x not in m1_dfs]:
        try:
            a_df1 = _fetch_angel_1m_df(s, today_str)
            if a_df1 is not None and not a_df1.empty:
                m1_dfs[s] = a_df1[a_df1.index.strftime("%Y-%m-%d") == today_str]
        except Exception:
            pass

    updated = 0
    for c in target_calls:
        sym = c.get("symbol")
        df1 = m1_dfs.get(sym)
        if df1 is None or df1.empty:
            continue
        ep = float(c.get("entry_price") or 0.0)
        sl = float(c.get("stop_loss") or 0.0)
        fric = float(c.get("friction", MIS_COST))
        is_short = c.get("side") == "SHORT"
        if ep <= 0:
            continue
        b15 = df1[df1.index.strftime("%H:%M") == "09:15"]
        if not b15.empty:
            r15 = b15.iloc[0]
            o15, c15 = float(r15["open"]), float(r15["close"])
            if o15 > 0 and float(c.get("m15_pct") or 0.0) == 0.0:
                c["m15_pct"] = round((c15 - o15) / o15 * 100.0, 2)
        win = df1[(df1.index.strftime("%H:%M") >= "09:15") & (df1.index.strftime("%H:%M") <= "09:29")]
        sl_hit_time = None
        for ts_b, rb in win.iterrows():
            bh, bl = float(rb["high"]), float(rb["low"])
            if sl > 0 and ((is_short and bh >= sl) or (not is_short and bl <= sl)):
                sl_hit_time = ts_b.strftime("%H:%M")
                break
        last_ltp = float(df1["close"].iloc[-1])
        if sl_hit_time:
            raw_ret = ((ep - sl) / ep) if is_short else ((sl - ep) / ep)
            net_ret = raw_ret - fric
            c["status"] = "SL_HIT"
            c["ltp"] = round(last_ltp, 2)
            c["exit_price"] = round(sl, 2)
            c["exit_time"] = sl_hit_time
            c["return_pct"] = round(net_ret * 100.0, 2)
            c["net_pnl"] = round(net_ret * CAP_PER_TRADE, 2)
            c["move_since_open_pct"] = round((sl - ep) / ep * 100.0, 2)
            updated += 1
        else:
            b30 = df1[df1.index.strftime("%H:%M") == "09:30"]
            if not b30.empty:
                ex_px = float(b30.iloc[0]["open"])
            elif not win.empty:
                ex_px = float(win.iloc[-1]["close"])
            else:
                continue
            if ex_px <= 0:
                continue
            raw_ret = ((ep - ex_px) / ep) if is_short else ((ex_px - ep) / ep)
            net_ret = raw_ret - fric
            c["status"] = "TIME_0930"
            c["ltp"] = round(last_ltp, 2)
            c["exit_price"] = round(ex_px, 2)
            c["exit_time"] = "09:30"
            c["return_pct"] = round(net_ret * 100.0, 2)
            c["net_pnl"] = round(net_ret * CAP_PER_TRADE, 2)
            c["move_since_open_pct"] = round((ex_px - ep) / ep * 100.0, 2)
            updated += 1
    return updated


def _scan_preopen_dip_strategy(today_str: str, existing_keys: set) -> List[Dict[str, Any]]:
    """09:12-09:14: reads Top-30 Gainers + Top-10 Losers, logs the 10 traded gaps; 09:15+ marks them live."""
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    # The 09:14 call is an auction call. Before the window there is nothing to call and after
    # 09:45 a late start must not fabricate a trade out of a finished auction.
    if hhmm < "09:08" or hhmm > "09:45":
        return []
    watch_all = _prepare_preopen_watchlist(today_str)
    if not watch_all:
        return []
    watch = _select_preopen_trades(watch_all)
    if not watch:
        return []

    new_calls: List[Dict[str, Any]] = []
    fno_set = set(_load_fno_symbols())
    now_iso = now.isoformat()
    from backend_py.engine.angel_snap_recorder import angel_snap_recorder

    # 1) Create all 40 Pre-Open Watchlist entries by 09:14 so user sees them in Strategy History
    for w in watch:
        sym = w["symbol"]
        if (today_str, "intraday_preopen_dip_buy", sym) in existing_keys:
            continue
        pred = _preopen_prediction(w)
        # Measured: the gap direction carries the edge into 09:40; the 09:14 book imbalance did
        # not (it was the losing side of the trade in the live rows). The prediction is kept as
        # context on the row, not as the side selector.
        side = "SHORT" if float(w["gap_pct"]) >= 0 else "LONG"
        ep = round(w["iep"], 2)
        sl = round(ep * (1.0 - PREOPEN_STOP_PCT) if side == "LONG" else ep * (1.0 + PREOPEN_STOP_PCT), 2)
        tgt = None  # time exit at 09:30; a 2% target cut the winners short in the replay
        imb = f"Buy {w['buy_q']:,} vs Sell {w['sell_q']:,}"
        stag = w.get("_setup_tag") or "TECH_GAP"
        reason = (f"[{stag}] Gap {w['gap_pct']:+.2f}% reverse fade | "
                  f"09:14 read {pred['dir']} {pred['conf']}% ({pred['why']}) | {w['catalyst']} | "
                  f"PreOpen ₹{w['tov_cr']}Cr | {imb} | 2% stop, exit 09:30")
        cat_lbl = "News" if "NEWS" in str(w["catalyst"]).upper() or "CATALYST" in str(w["catalyst"]).upper() else "Technical"
        new_calls.append({
            "id": f"{today_str}_intraday_preopen_dip_buy_{sym}",
            "date": today_str,
            "time": "09:14",
            "strategy_id": "intraday_preopen_dip_buy",
            "strategy_name": "Pre-Open 40 Scalping",
            "category": "Scalping",
            "symbol": sym,
            "index_tag": _get_index_bucket(sym),
            "catalyst_tag": cat_lbl,
            "pred_dir": pred["dir"],
            "pred_conf": pred["conf"],
            "pred_basis": pred["why"],
            "pred_method": pred["method"],
            "gap_pct": w["gap_pct"],
            "m15_pct": 0.0,
            "move_since_open_pct": 0.0,
            "is_fno": sym in fno_set,
            "side": side,
            "entry_price": ep,
            "stop_loss": sl,
            "initial_stop_loss": sl,
            "target_price": tgt,
            "exit_rule": "TIME_0930",
            "selection": f"TOP_{PREOPEN_TRADES_N}_GAP_CONTINUATION",
            "rvol": 1.0,
            "delta_pct": 0.0,
            "prev_delta_pct": 0.0,
            "prev_deltas": [],
            "buy_vol": w["buy_q"],
            "sell_vol": w["sell_q"],
            "orderflow_source": "PREOPEN_DEPTH",
            "reason": reason,
            "status": "OPEN",
            "ltp": ep,
            "exit_price": None,
            "exit_time": None,
            "net_pnl": 0.0,
            "return_pct": 0.0,
            "friction": MIS_COST,
            "data_source": "NSE_PREOPEN_40",
            "data_timestamp": _PREOPEN_CACHE_TS.get(today_str),
            "created_at": now_iso,
        })
        existing_keys.add((today_str, "intraday_preopen_dip_buy", sym))

    # 1b) News-Driven Gap-Ups Only (Material News + Gap >= +1.5%): SHORT by default; LONG only if too positive (Gap >= +5% & 2x Buy/Sell)
    news_watch = [
        r for r in watch_all
        if ("MATERIAL" in str(r.get("catalyst") or "").upper() or "CATALYST" in str(r.get("catalyst") or "").upper())
        and float(r.get("gap_pct") or 0.0) >= 1.5
    ]
    for w in news_watch:
        sym = w["symbol"]
        if (today_str, "news_driven_gap_ups", sym) in existing_keys:
            continue
        ep = round(w["iep"], 2)
        bq = float(w.get("buy_q") or 0.0)
        sq = float(w.get("sell_q") or 0.0)
        pred_ng = _preopen_prediction(w)
        too_positive = (pred_ng.get("dir") == "UP" and float(pred_ng.get("conf") or 0.0) >= 90.0 and bq > sq)
        side_ng = "LONG" if too_positive else "SHORT"
        sl = round(ep * (1.0 + PREOPEN_STOP_PCT), 2) if side_ng == "SHORT" else round(ep * (1.0 - PREOPEN_STOP_PCT), 2)
        new_calls.append({
            "id": f"{today_str}_news_driven_gap_ups_{sym}",
            "date": today_str,
            "time": "09:14",
            "strategy_id": "news_driven_gap_ups",
            "strategy_name": "News-Driven Gap-Ups (Reversed)",
            "category": "Intraday",
            "symbol": sym,
            "index_tag": _get_index_bucket(sym),
            "catalyst_tag": "News",
            "gap_pct": w["gap_pct"],
            "m15_pct": 0.0,
            "move_since_open_pct": 0.0,
            "is_fno": sym in fno_set,
            "side": side_ng,
            "entry_price": ep,
            "stop_loss": sl,
            "initial_stop_loss": sl,
            "target_price": None,
            "exit_rule": "TIME_0930",
            "rvol": 1.0,
            "delta_pct": 0.0,
            "prev_delta_pct": 0.0,
            "prev_deltas": [],
            "buy_vol": w["buy_q"],
            "sell_vol": w["sell_q"],
            "orderflow_source": "PREOPEN_DEPTH",
            "reason": f"Gap {w['gap_pct']:+.2f}% ({side_ng} Fade) | {w['catalyst']} | PreOpen ₹{w['tov_cr']}Cr",
            "status": "OPEN",
            "ltp": ep,
            "exit_price": None,
            "exit_time": None,
            "net_pnl": 0.0,
            "return_pct": 0.0,
            "friction": MIS_COST,
            "data_source": "NSE_PREOPEN_40",
            "data_timestamp": _PREOPEN_CACHE_TS.get(today_str),
            "created_at": now_iso,
        })
        existing_keys.add((today_str, "news_driven_gap_ups", sym))

    # 2) At/after 09:16 IST, enrich today's Pre-Open & News-Driven Gap-Up records with live LTP, 09:15 Move %, and Bid/Ask Delta
    if hhmm >= "09:16":
        syms = list(dict.fromkeys([w["symbol"] for w in watch] + [w["symbol"] for w in news_watch]))
        m1_map: Dict[str, Any] = {}
        live_px_map: Dict[str, float] = {}
        try:
            from backend_py.engine.market_engine import MarketEngine
            _me = MarketEngine.get_instance()
            _aq = getattr(_me, "angel_quotes", {}) or {}
            for s in syms:
                q = _aq.get(s) or {}
                if q.get("ltp"):
                    live_px_map[s] = float(q["ltp"])
        except Exception:
            pass
        # In-memory 10s SnapQuote bars FIRST (0ms, available immediately at 09:16:00)
        for s in syms:
            try:
                b10s_fast = angel_snap_recorder.get_10s_bars(s)
                b10_15f = [
                    bx for bx in (b10s_fast or [])
                    if datetime.datetime.fromtimestamp(bx["timestamp"] / 1000.0, tz=datetime.timezone(datetime.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d %H:%M") == f"{today_str} 09:15"
                ]
                if b10_15f:
                    o15 = float(b10_15f[0].get("open") or 0.0)
                    h15 = max(float(bx.get("high") or o15) for bx in b10_15f)
                    l15 = min(float(bx.get("low") or o15) for bx in b10_15f if float(bx.get("low") or 0.0) > 0) if any(float(bx.get("low") or 0.0) > 0 for bx in b10_15f) else o15
                    c15 = float(b10_15f[-1].get("close") or 0.0)
                    bv10 = sum(float(bx.get("buyVolume") or 0.0) for bx in b10_15f)
                    sv10 = sum(float(bx.get("sellVolume") or 0.0) for bx in b10_15f)
                    if o15 > 0 and c15 > 0:
                        if (bv10 + sv10) > 0:
                            d15_est = round((bv10 - sv10) / (bv10 + sv10) * 100.0, 1)
                        else:
                            rng15 = max(h15 - l15, 1e-6)
                            d15_est = round(((c15 - l15) - (h15 - c15)) / rng15 * 100.0, 1)
                        m1_map[s] = (o15, h15, l15, c15, d15_est)
            except Exception:
                pass
        # Angel One 1m for any symbols not yet in m1_map
        for s in [x for x in syms if x not in m1_map]:
            try:
                a_df1 = _fetch_angel_1m_df(s, today_str)
                time.sleep(0.15)
                if a_df1 is not None and not a_df1.empty:
                    if s not in live_px_map:
                        last_c = float(a_df1["close"].iloc[-1])
                        if last_c > 0:
                            live_px_map[s] = last_c
                    b15 = a_df1[(a_df1.index.strftime("%Y-%m-%d") == today_str) & (a_df1.index.strftime("%H:%M") == "09:15")]
                    if not b15.empty:
                        r15 = b15.iloc[0]
                        o15, h15, l15, c15 = float(r15["open"]), float(r15["high"]), float(r15["low"]), float(r15["close"])
                        rng15 = max(h15 - l15, 1e-6)
                        d15_est = round(((c15 - l15) - (h15 - c15)) / rng15 * 100.0, 1)
                        m1_map[s] = (o15, h15, l15, c15, d15_est)
            except Exception:
                pass
        missing_yf = [s for s in syms if s not in m1_map]
        if missing_yf:
            try:
                raw, _why = _yf_download_guarded([f"{s}.NS" for s in missing_yf], period="1d", interval="1m",
                                                 group_by="ticker", threads=True, timeout=8.0)
                if raw is None:
                    raise RuntimeError(_why or "empty download")
                for s in missing_yf:
                    tkr = f"{s}.NS"
                    df1 = raw[tkr] if isinstance(raw.columns, pd.MultiIndex) and tkr in raw.columns.levels[0] else (raw if len(missing_yf) == 1 and not raw.empty else None)
                    if df1 is not None and not df1.empty:
                        df1 = df1.dropna().copy()
                        df1.columns = [str(c).lower() for c in df1.columns]
                        if df1.empty:
                            continue
                        if df1.index.tz is not None:
                            df1.index = df1.index.tz_convert("Asia/Kolkata").tz_localize(None)
                        if s not in live_px_map:
                            last_c = float(df1["close"].iloc[-1])
                            if last_c > 0:
                                live_px_map[s] = last_c
                        b15 = df1[(df1.index.strftime("%Y-%m-%d") == today_str) & (df1.index.strftime("%H:%M") == "09:15")]
                        if not b15.empty:
                            r15 = b15.iloc[0]
                            o15, h15, l15, c15 = float(r15["open"]), float(r15["high"]), float(r15["low"]), float(r15["close"])
                            rng15 = max(h15 - l15, 1e-6)
                            d15_est = round(((c15 - l15) - (h15 - c15)) / rng15 * 100.0, 1)
                            m1_map[s] = (o15, h15, l15, c15, d15_est)
            except Exception:
                pass

        wmap = {w["symbol"]: w for w in (watch + news_watch)}
        with _LOCK:
            hist = _load_history()
            changed = False
            for c in hist.get("calls", []):
                if c.get("date") == today_str and c.get("strategy_id") in ("intraday_preopen_dip_buy", "news_driven_gap_ups"):
                    s = c["symbol"]
                    w = wmap.get(s)
                    if not w:
                        continue
                    if c.get("status") != "OPEN":
                        if s in m1_map and (float(c.get("m15_pct") or 0.0) == 0.0 or float(c.get("delta_pct") or 0.0) == 0.0):
                            o15, h15, l15, c15, d15_est = m1_map[s]
                            if float(c.get("m15_pct") or 0.0) == 0.0:
                                c["m15_pct"] = round((c15 - o15) / max(o15, 1.0) * 100.0, 2)
                            if float(c.get("delta_pct") or 0.0) == 0.0:
                                c["delta_pct"] = round(float(d15_est), 1)
                            changed = True
                        continue  # already closed (09:40 time exit): keep the record frozen
                    b10s = angel_snap_recorder.get_10s_bars(s)
                    s10_strs = []
                    deltas_10s = []
                    sum_bv10, sum_sv10 = 0.0, 0.0
                    for bx in b10s:
                        dt_x = datetime.datetime.fromtimestamp(bx["timestamp"] / 1000.0, tz=datetime.timezone(datetime.timedelta(hours=5, minutes=30)))
                        if dt_x.strftime("%Y-%m-%d") == today_str and "09:15:00" <= dt_x.strftime("%H:%M:%S") < "09:16:00":
                            bv_x = float(bx.get("buyVolume") or 0.0)
                            sv_x = float(bx.get("sellVolume") or 0.0)
                            sum_bv10 += bv_x
                            sum_sv10 += sv_x
                            tot_v = max(bv_x + sv_x, 1.0)
                            d_p = round((float(bx.get("delta") or 0.0) / tot_v) * 100.0, 0)
                            roc_p = round((bx["close"] - bx["open"]) / max(bx["open"], 1.0) * 100.0, 2)
                            deltas_10s.append(d_p)
                            s10_strs.append(f"{roc_p:+.2f}%/D{d_p:+.0f}%")
                    m15_txt = ""
                    d15_est = None
                    mv = None
                    if s in m1_map:
                        o15, h15, l15, c15, d15_est = m1_map[s]
                        mv = round((c15 - o15) / max(o15, 1.0) * 100.0, 2)
                        m15_txt = f" | 9:15: {mv:+.2f}% ({o15:.1f}->{c15:.1f})"
                    elif b10s:
                        b10_15 = [
                            bx for bx in b10s
                            if datetime.datetime.fromtimestamp(bx["timestamp"] / 1000.0, tz=datetime.timezone(datetime.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d %H:%M") == f"{today_str} 09:15"
                        ]
                        if b10_15:
                            o15 = float(b10_15[0].get("open") or 0.0)
                            c15 = float(b10_15[-1].get("close") or 0.0)
                            if o15 > 0 and c15 > 0:
                                mv = round((c15 - o15) / o15 * 100.0, 2)
                                m15_txt = f" | 9:15: {mv:+.2f}% ({o15:.1f}->{c15:.1f})"
                    s10_txt = f" | 10s[6]: [{', '.join(s10_strs[:6])}]" if s10_strs else ""
                    new_reason = f"Gap {w['gap_pct']:+.2f}% | {w['catalyst']}{m15_txt}{s10_txt}"
                    ep_v = float(c.get("entry_price") or w["iep"] or 1.0)
                    ltp_v = round(float(live_px_map.get(s) or c.get("ltp") or ep_v), 2)
                    open_v = float(m1_map[s][0]) if (s in m1_map and float(m1_map[s][0] or 0.0) > 0) else (float(c.get("day_open") or 0.0) or ep_v)
                    c["day_open"] = round(open_v, 2)
                    mv_now = round((ltp_v - open_v) / max(open_v, 1.0) * 100.0, 2)
                    is_short = c.get("side") == "SHORT"
                    raw_ret = ((ep_v - ltp_v) / ep_v) if is_short else ((ltp_v - ep_v) / ep_v)
                    net_ret = raw_ret - float(c.get("friction", MIS_COST))

                    if float(c.get("ltp") or 0) != ltp_v:
                        c["ltp"] = ltp_v
                        changed = True
                    c["gap_pct"] = w["gap_pct"]
                    c["index_tag"] = _get_index_bucket(s)
                    c["catalyst_tag"] = "News" if "NEWS" in str(w["catalyst"]).upper() or "CATALYST" in str(w["catalyst"]).upper() else "Technical"
                    c["move_since_open_pct"] = mv_now
                    c["return_pct"] = round(net_ret * 100.0, 2)
                    c["net_pnl"] = round(net_ret * CAP_PER_TRADE, 2)
                    if mv is not None and c.get("m15_pct") != mv:
                        c["m15_pct"] = mv
                        changed = True
                    if deltas_10s and (sum_bv10 + sum_sv10) > 0:
                        c["prev_deltas"] = deltas_10s
                        c["delta_pct"] = round((sum_bv10 - sum_sv10) / (sum_bv10 + sum_sv10) * 100.0, 1)
                        c["orderflow_source"] = "GENUINE_BID_ASK_10S"
                        changed = True
                    elif d15_est is not None and c.get("delta_pct") != d15_est:
                        c["delta_pct"] = d15_est
                        c["orderflow_source"] = "1M_BAR_DELTA_EST"
                        changed = True
                    elif not c.get("delta_pct") and (w.get("buy_q") or w.get("sell_q")):
                        tot_q = max(float(w.get("buy_q", 0)) + float(w.get("sell_q", 0)), 1.0)
                        c["delta_pct"] = round((float(w.get("buy_q", 0)) - float(w.get("sell_q", 0))) / tot_q * 100.0, 1)
                        c["orderflow_source"] = "PREOPEN_DEPTH"
                        changed = True
                    if c.get("reason") != new_reason:
                        c["reason"] = new_reason
                        changed = True
                    # The auction edge is only traded 09:15-09:40. At 09:40 the open call is
                    # closed at the live price and stays closed; the old code re-set every
                    # row to OPEN on every scan and never took a time exit.
                    if hhmm >= "09:15":
                        if _preopen_stop_hit(c, ltp_v):
                            _close_preopen_at_stop(c, ltp_v, hhmm)
                            changed = True
                        elif hhmm >= "09:30":
                            c["status"] = "TIME_0930"
                            c["exit_price"] = ltp_v
                            c["exit_time"] = hhmm
                            changed = True
            if changed:
                _save_history(hist)
    return new_calls


_OFP_CACHE: Dict[str, Any] = {"date": None, "rows": []}


def _ofp_pocket_pivot_signals(daily_by_sym: Dict[str, List[tuple]]) -> List[Dict[str, Any]]:
    """Pocket Pivot + order-flow delta >= 20 on the last completed daily bar.

    daily_by_sym: symbol -> list of (date_int, open, high, low, close, volume), oldest first.
    Returns the top 10 candidates by volume ratio (rvol).
    """
    out: List[Dict[str, Any]] = []
    for sym, bars in daily_by_sym.items():
        if len(bars) < 13:
            continue
        d, o, h, l, c, v = bars[-1]
        pc = bars[-2][4]
        if not (c > pc) or v <= 0 or h <= l:
            continue
        prior11 = bars[-12:-1]
        down_vols = []
        for i in range(len(prior11)):
            if bars[-12 + i][4] < bars[-13 + i][4]:
                down_vols.append(bars[-12 + i][5])
        if not down_vols or v <= max(down_vols):
            continue
        cpos = (c - l) / (h - l)
        delta = round((2.0 * cpos - 1.0) * 100.0, 1)
        if delta < 20.0:
            continue
        vols20 = [b[5] for b in bars[-21:-1] if b[5] > 0]
        if len(vols20) < 5:
            continue
        avg20 = sum(vols20) / len(vols20)
        rvol = (v / avg20) if avg20 > 0 else 0.0
        out.append({"symbol": sym, "date": d, "close": c, "rvol": round(rvol, 2),
                    "delta": round(delta, 1), "vol": v})
    out.sort(key=lambda x: -x["rvol"])
    return out[:10]


def _ofp_load_daily_by_sym(today_str: str) -> Dict[str, List[tuple]]:
    """Daily bars for the liquid universe: bhav panel + recent sessions from data/live_15m."""
    from backend_py.engine import scanner_backtest as _sb
    panel = _sb.load_panel()
    max_d = int(panel["DATE_INT"].max())
    by_sym: Dict[str, List[tuple]] = {}
    cols = ["SYMBOL", "DATE_INT", "OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE", "TTL_TRD_QNTY"]
    for r in panel[cols].itertuples(index=False):
        sym = str(r[0]).upper()
        by_sym.setdefault(sym, []).append((int(r[1]), float(r[2] or 0), float(r[3] or 0),
                                           float(r[4] or 0), float(r[5] or 0), float(r[6] or 0)))
    today_int = int(today_str.replace("-", ""))
    live_dir = ROOT_DIR / "data" / "live_15m"
    if live_dir.exists():
        for p in sorted(live_dir.glob("*.json")):
            try:
                d_int = int(p.stem.replace("-", ""))
            except Exception:
                continue
            if d_int <= max_d or d_int >= today_int:
                continue
            try:
                day_bars = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            for sym, rows in (day_bars or {}).items():
                if not isinstance(rows, dict) or not rows:
                    continue
                vals = [rows[k] for k in sorted(rows)
                        if isinstance(rows[k], list) and len(rows[k]) >= 5 and float(rows[k][4] or 0) > 0]
                if not vals:
                    continue
                o = float(vals[0][0])
                h = max(float(x[1]) for x in vals)
                l = min(float(x[2]) for x in vals)
                c = float(vals[-1][3])
                v = sum(float(x[4]) for x in vals)
                if o > 0 and h > 0 and l > 0 and c > 0:
                    by_sym.setdefault(str(sym).upper(), []).append((d_int, o, h, l, c, v))
    for sym in by_sym:
        by_sym[sym].sort(key=lambda x: x[0])
    return by_sym


def _scan_orderflow_pocket_pivot(today_str: str, existing_keys: set) -> List[Dict[str, Any]]:
    """Order Flow Pocket Pivot (swing): daily signal from the last completed session, entry next open."""
    out: List[Dict[str, Any]] = []
    sid = "orderflow_pocket_pivot_swing"
    if sid in RETIRED_STRATEGY_IDS:
        return out
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    if now.weekday() >= 5 or not ("09:15" <= hhmm <= "09:30"):
        return out
    if any(isinstance(k, tuple) and len(k) >= 2 and k[0] == today_str and k[1] == sid for k in existing_keys):
        return out
    try:
        if _OFP_CACHE.get("date") != today_str:
            uni_path = ROOT_DIR / "data" / "universe_filtered.json"
            uni = set()
            try:
                raw_u = json.loads(uni_path.read_text(encoding="utf-8"))
                uni = {str(x.get("symbol") or "").upper() for x in (raw_u.get("stocks") or [])}
            except Exception:
                uni = set()
            daily = _ofp_load_daily_by_sym(today_str)
            if uni:
                daily = {s: b for s, b in daily.items() if s in uni}
            _OFP_CACHE["date"] = today_str
            _OFP_CACHE["rows"] = _ofp_pocket_pivot_signals(daily)
        rows = _OFP_CACHE.get("rows") or []
    except Exception as exc:
        print(f"[StrategyLiveTracker] order flow pocket pivot scan error: {exc}")
        return out
    if not rows:
        return out
    try:
        from backend_py.engine.market_engine import MarketEngine
        me = MarketEngine.get_instance()
        metrics = getattr(me, "stock_metrics", {}) or {}
        quotes = getattr(me, "angel_quotes", {}) or {}
    except Exception:
        metrics, quotes = {}, {}
    fno_set = set(_load_fno_symbols())
    now_iso = now.isoformat()
    for r in rows:
        sym = r["symbol"]
        if (today_str, sid, sym) in existing_keys:
            continue
        q = quotes.get(sym) or {}
        m = metrics.get(sym) or {}
        ep = q.get("open") or m.get("open") or q.get("ltp") or m.get("currentPrice") or m.get("lastPrice")
        try:
            ep = float(ep or 0.0)
        except Exception:
            ep = 0.0
        if ep <= 0:
            continue
        ep = round(ep, 2)
        sl = round(ep * 0.75, 2)
        tgt = round(ep * 1.20, 2)
        out.append({
            "id": f"{today_str}_{sid}_{sym}",
            "date": today_str,
            "time": hhmm,
            "strategy_id": sid,
            "strategy_name": "Order Flow Pocket Pivot",
            "category": "Swing Trade",
            "symbol": sym,
            "index_tag": _get_index_bucket(sym),
            "catalyst_tag": "OrderFlow",
            "is_fno": sym in fno_set,
            "side": "LONG",
            "entry_price": ep,
            "stop_loss": sl,
            "initial_stop_loss": sl,
            "target_price": tgt,
            "rvol": r["rvol"],
            "delta_pct": r["delta"],
            "prev_delta_pct": 0.0,
            "prev_deltas": [],
            "buy_vol": 0.0,
            "sell_vol": 0.0,
            "orderflow_source": "DAILY_CANDLE_DELTA",
            "reason": (f"Order Flow Pocket Pivot: up day on {r['rvol']:.1f}x vol, delta {r['delta']:+.0f}% "
                       f"(close near high) | entry next open | 20% target, 25% SL, exit after 20 sessions"),
            "status": "OPEN",
            "ltp": ep,
            "exit_price": None,
            "exit_time": None,
            "net_pnl": 0.0,
            "return_pct": 0.0,
            "friction": DELIVERY_COST,
            "data_source": "BHAV_PANEL+LIVE_15M",
            "hold_days": 20,
            "created_at": now_iso,
        })
        existing_keys.add((today_str, sid, sym))
    return out


def _scan_swing_lab_strategies(today_str: str, existing_keys: set) -> List[Dict[str, Any]]:
    """Pulls live Swing Lab signals & open positions into Strategy History."""
    out: List[Dict[str, Any]] = []
    if "swing_lab_vcp" in RETIRED_STRATEGY_IDS or not ("09:15" <= _now_ist().strftime("%H:%M") <= "15:25"):
        return out
    try:
        import urllib.request
        with urllib.request.urlopen("http://127.0.0.1:8810/api/lab/swing", timeout=4) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        live = (data or {}).get("live") or {}
        rows = list(live.get("signals") or []) + list(live.get("open") or [])
        now_t = _now_ist().strftime("%H:%M")
        for r in rows:
            sym = str(r.get("sym") or "").strip().upper()
            if not sym or (today_str, "swing_lab_vcp", sym) in existing_keys:
                continue
            entry = float(r.get("p_in") or 0.0)
            stop = float(r.get("stop") or 0.0)
            tgt = float(r.get("target") or 0.0)
            if entry <= 0:
                continue
            cur = float(r.get("p_out") or entry)
            ret_pct = round(float(r.get("pct") if r.get("pct") is not None else ((cur - entry) / entry * 100.0)), 2)
            net_pnl = round(100000.0 * (ret_pct / 100.0), 2)
            rs63 = r.get("rs63")
            reason = f"Swing Lab VCP · RS63 {rs63}%" if rs63 is not None else "Swing Lab VCP Signal"
            out.append({
                "id": f"{today_str}_swing_lab_vcp_{sym}",
                "date": today_str,
                "time": now_t,
                "strategy_id": "swing_lab_vcp",
                "strategy_name": "VCP Tightening Break (Swing Lab)",
                "category": "Swing Trade",
                "side": "LONG",
                "symbol": sym,
                "entry_price": round(entry, 2),
                "stop_loss": round(max(stop, entry * 0.95), 2) if stop > 0 else round(entry * 0.95, 2),
                "target_price": round(min(tgt, entry * 1.10), 2) if tgt > 0 else round(entry * 1.10, 2),
                "current_price": round(cur, 2),
                "exit_price": None,
                "exit_time": None,
                "status": "OPEN",
                "return_pct": ret_pct,
                "net_pnl": net_pnl,
                "reason": reason,
            })
            existing_keys.add((today_str, "swing_lab_vcp", sym))
    except Exception as exc:
        print(f"[StrategyLiveTracker] swing lab scan skipped: {exc}")
    return out


_FLASH_ROUTINE_TITLE_WORDS = (
    "ALLOTMENT OF", "RECORD DATE", "OUTCOME OF BOARD MEETING",
    "DISCLOSURE UNDER", "DISCLOSURE RECEIVED", "TAKEOVER REGULATION", "REGULATION 30",
    "REGULATION 31", "REGULATION 7", "REGULATION 10", "INVESTOR PRESENTATION",
    "ANNUAL REPORT", "POSTAL BALLOT", "ESOP", "EMPLOYEE STOCK", "RESTRICTED STOCK UNIT",
    "STOCK UNIT PLAN", "COMMERCIAL PAPER", "NON-CONVERTIBLE", "NON CONVERTIBLE",
    "COMPLIANCE CERTIFICATE", "CERTIFICATE UNDER", "FAQS", "INTIMATION",
)
_FLASH_MAX_PER_DAY = 8
_FLASH_MAX_PER_SCAN = 3


def _scan_flash_news_strategy(today_str: str, existing_keys: set) -> List[Dict[str, Any]]:
    """Live Flash News Catalysts: strictly 09:15–15:00 IST only.

    Live calls on 12 Dec 2026 showed the old rule fired 39 calls in one day (19 at 09:23),
    35 of them LONG on routine filings (allotment of shares, general updates, record date).
    The direction was a negative-word check, not a measured move (WR 25.6%, PF 0.42).
    Now: skip routine filing titles, take only items whose price already moved 0.2%-2%
    since the headline in the trade direction (the news service's reaction_bias BUY/SELL),
    and cap the calls per scan (3) and per day (8).
    """
    out: List[Dict[str, Any]] = []
    if "flash_news_catalysts" in RETIRED_STRATEGY_IDS:
        return out
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    if now.weekday() >= 5 or not ("09:15" <= hhmm <= "15:00"):
        return out
    used_today = sum(1 for k in existing_keys
                     if isinstance(k, tuple) and len(k) >= 2
                     and k[0] == today_str and k[1] == "flash_news_catalysts")
    room = _FLASH_MAX_PER_DAY - used_today
    if room <= 0:
        return out
    try:
        from backend_py.engine.news_catalyst_service import news_catalyst_service
        res = news_catalyst_service.get_flash_buy_news(limit=20, refresh=False) or {}
        items = res.get("items") or []
    except Exception as exc:
        print(f"[StrategyLiveTracker] flash news scan error: {exc}")
        return out
    fno_set = set(_load_fno_symbols())
    now_iso = now.isoformat()
    picked = []
    for it in items:
        sym = str(it.get("symbol") or "").strip().upper()
        if not sym or (today_str, "flash_news_catalysts", sym) in existing_keys:
            continue
        bias = str(it.get("reaction_bias") or "").upper()
        if bias not in ("BUY", "SELL") or it.get("entry_completed"):
            continue
        pmv = it.get("post_news_move_pct")
        if pmv is None:
            continue
        try:
            pmv = float(pmv)
        except Exception:
            continue
        side = "SHORT" if bias == "SELL" else "LONG"
        if (side == "LONG" and pmv <= 0) or (side == "SHORT" and pmv >= 0):
            continue
        ep = float(it.get("ltp") or 0.0)
        if ep <= 0:
            continue
        title = str(it.get("title") or "").strip()
        up_title = title.upper()
        if any(w in up_title for w in _FLASH_ROUTINE_TITLE_WORDS):
            continue
        picked.append((abs(pmv), it, sym, side, ep, title))
    if not picked:
        return out
    picked.sort(key=lambda x: -x[0])
    for _, it, sym, side, ep, title in picked[:_FLASH_MAX_PER_SCAN]:
        if room <= 0:
            break
        ep = round(ep, 2)
        kind = str(it.get("kind") or "CATALYST").strip()
        pmv = float(it.get("post_news_move_pct") or 0.0)
        sl = round(ep * (1.0 + 0.015), 2) if side == "SHORT" else round(ep * (1.0 - 0.015), 2)
        tgt = round(ep * (1.0 - 0.030), 2) if side == "SHORT" else round(ep * (1.0 + 0.030), 2)
        out.append({
            "id": f"{today_str}_flash_news_catalysts_{sym}",
            "date": today_str,
            "time": hhmm,
            "strategy_id": "flash_news_catalysts",
            "strategy_name": "Flash News Catalysts",
            "category": "Intraday",
            "symbol": sym,
            "index_tag": _get_index_bucket(sym),
            "catalyst_tag": "News",
            "is_fno": sym in fno_set,
            "side": side,
            "entry_price": ep,
            "stop_loss": sl,
            "initial_stop_loss": sl,
            "target_price": tgt,
            "rvol": round(float(it.get("rvol") or 1.0), 2),
            "delta_pct": 0.0,
            "prev_delta_pct": 0.0,
            "prev_deltas": [],
            "buy_vol": 0.0,
            "sell_vol": 0.0,
            "orderflow_source": "FLASH_NEWS",
            "reason": f"Flash News ({kind}) | Reaction {pmv:+.2f}% since news | {title[:110]}",
            "status": "OPEN",
            "ltp": ep,
            "exit_price": None,
            "exit_time": None,
            "net_pnl": 0.0,
            "return_pct": 0.0,
            "friction": MIS_COST,
            "data_source": str(it.get("source") or "FLASH_NEWS"),
            "created_at": now_iso,
        })
        existing_keys.add((today_str, "flash_news_catalysts", sym))
        room -= 1
    return out


_NEWS_FLASH_SID = "news_flash_30m"
_NEWS_FLASH_MAX_PER_DAY = 12
_NEWS_FLASH_MAX_PER_SCAN = 2
_NEWS_FLASH_HOLD_MIN = 30


def _news_flash_metrics(m1_sym: Dict[str, Any], ltp: float, now) -> Optional[Dict[str, float]]:
    """Live 1m move, 5m move and projected current-minute RVOL from quote-built 1m bars."""
    if ltp <= 0 or not m1_sym:
        return None
    hhmm = now.strftime("%H:%M")
    now_min = now.hour * 60 + now.minute
    labels = [k for k in sorted(m1_sym) if k < hhmm and isinstance(m1_sym.get(k), list) and len(m1_sym[k]) >= 5]
    if not labels:
        return None
    prev_c = float(m1_sym[labels[-1]][3])
    if prev_c <= 0:
        return None
    jump1 = (ltp - prev_c) / prev_c * 100.0
    jump5 = None
    for k in reversed(labels):
        try:
            km = int(k[:2]) * 60 + int(k[3:5])
        except Exception:
            continue
        if km <= now_min - 5:
            c5 = float(m1_sym[k][3])
            if c5 > 0:
                jump5 = (ltp - c5) / c5 * 100.0
            break
    vols = [float(m1_sym[k][4]) for k in labels[-20:] if float(m1_sym[k][4]) > 0]
    rvol = 0.0
    if len(vols) >= 10:
        avg_v = sum(vols) / len(vols)
        cur = m1_sym.get(hhmm)
        v_so_far = float(cur[4]) if (isinstance(cur, list) and len(cur) >= 5) else 0.0
        if avg_v > 0 and v_so_far > 0:
            elapsed = now.second + now.microsecond / 1000000.0
            rvol = (v_so_far * 60.0 / max(elapsed, 15.0)) / avg_v
    return {"jump1": jump1, "jump5": jump5, "rvol": rvol}


def _news_flash_30m_exit(c: Dict[str, Any], cur_px: float, now, hhmm: str, today_str: str):
    """Exit rule for News Flash 30m: hard time exit 30 min after entry, or the stop loss."""
    ep = float(c.get("entry_price") or 0.0)
    if ep <= 0 or not cur_px or cur_px <= 0:
        return None
    if c.get("date") != today_str:
        return cur_px, "TIME_30M", hhmm
    entry_dt = None
    for key in ("entry_at", "created_at"):
        v = c.get(key)
        if not v:
            continue
        try:
            entry_dt = datetime.datetime.fromisoformat(str(v)[:19])
            break
        except Exception:
            continue
    if entry_dt is not None:
        try:
            now_naive = now.replace(tzinfo=None) if getattr(now, "tzinfo", None) else now
        except Exception:
            now_naive = now
        if now_naive >= entry_dt + datetime.timedelta(minutes=_NEWS_FLASH_HOLD_MIN):
            return cur_px, "TIME_30M", hhmm
    sl = float(c.get("stop_loss") or 0.0)
    if sl > 0:
        if (c.get("side") == "SHORT" and cur_px >= sl) or (c.get("side") != "SHORT" and cur_px <= sl):
            return sl, "SL", hhmm
    return None


def _scan_news_flash_30m_strategy(today_str: str, existing_keys: set) -> List[Dict[str, Any]]:
    """News Flash 30m: trade a fresh NSE exchange filing, exit after 30 minutes.

    Backtest Jun 2025-Oct 2026 (13,956 NSE filings with 1m bars, 0.06% cost, 09:30-14:45):
      SHORT financial results (cash): 1m drop >= 0.3% at the news + minute RVOL >= 2x,
        SL 3% -> n 181, WR 53.6%, PF 1.69, avg +0.63%.
      LONG order wins (cash): 5m move -1% to +0.5% + minute RVOL >= 2x,
        SL 2% -> n 82, WR 47.6%, PF 1.93, avg +0.20%.
      Combined: n 263, WR 51.7%, PF 1.71, avg +0.50% (2025 +0.50%, 2026 +0.49%).
      No stop (30 min hold only): PF 2.02, avg +0.61%.
    Old Flash News (reaction-chasing, EOD exit) was retired: 47 calls, avg -0.54%.
    """
    out: List[Dict[str, Any]] = []
    if _NEWS_FLASH_SID in RETIRED_STRATEGY_IDS:
        return out
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    if now.weekday() >= 5 or not ("09:30" <= hhmm <= "14:45"):
        return out
    used_today = sum(1 for k in existing_keys
                     if isinstance(k, tuple) and len(k) >= 2
                     and k[0] == today_str and k[1] == _NEWS_FLASH_SID)
    room = _NEWS_FLASH_MAX_PER_DAY - used_today
    if room <= 0:
        return out
    try:
        from backend_py.engine.news_catalyst_service import news_catalyst_service
        items = news_catalyst_service.get_fresh_news_filings(max_age_sec=240.0, limit=60) or []
    except Exception as exc:
        print(f"[StrategyLiveTracker] news flash scan error: {exc}")
        return out
    if not items:
        return out
    fno_set = set(_load_fno_symbols())
    with _LIVE_BARS_LOCK:
        m1_snap = {s: dict(v) for s, v in (_LIVE_BARS.get("m1") or {}).items() if v}
        last_snap = {s: dict(v) for s, v in (_LIVE_BARS.get("last") or {}).items() if v}
    now_iso = now.isoformat()
    picked = []
    for it in items:
        sym = str(it.get("symbol") or "").strip().upper()
        if not sym or sym in fno_set:
            continue
        if (today_str, _NEWS_FLASH_SID, sym) in existing_keys:
            continue
        kind = str(it.get("kind") or "").upper()
        if kind == "EARNINGS":
            side = "SHORT"
        elif kind == "ORDER_WIN":
            side = "LONG"
        else:
            continue
        title = str(it.get("title") or "").strip()
        if any(w in title.upper() for w in _FLASH_ROUTINE_TITLE_WORDS):
            continue
        m1s = m1_snap.get(sym)
        ltp = float((last_snap.get(sym) or {}).get("close") or 0.0)
        if not m1s or ltp <= 0:
            continue
        met = _news_flash_metrics(m1s, ltp, now)
        if not met:
            continue
        j1, j5, rv = met["jump1"], met["jump5"], met["rvol"]
        if side == "SHORT":
            if j1 is None or j1 > -0.3 or rv < 2.0:
                continue
            score = abs(j1)
        else:
            if j5 is None or not (-1.0 <= j5 <= 0.5) or rv < 2.0:
                continue
            score = rv
        picked.append((score, sym, side, ltp, j1, j5, rv, kind, title))
    if not picked:
        return out
    picked.sort(key=lambda x: -x[0])
    for _, sym, side, ep, j1, j5, rv, kind, title in picked[:_NEWS_FLASH_MAX_PER_SCAN]:
        if room <= 0:
            break
        ep = round(ep, 2)
        sl_pct = 0.03 if side == "SHORT" else 0.02
        sl = round(ep * (1.0 + sl_pct), 2) if side == "SHORT" else round(ep * (1.0 - sl_pct), 2)
        mover = f"1m {j1:+.2f}%" if side == "SHORT" else f"5m {j5:+.2f}%"
        reason = (f"NEWS FLASH {side} ({kind}) | {mover} | RVOL {rv:.1f}x | SL {sl_pct * 100:.0f}% | "
                  f"exit 30 min | {title[:100]}")
        jump_val = j1 if side == "SHORT" else (j5 if j5 is not None else 0.0)
        out.append({
            "id": f"{today_str}_{_NEWS_FLASH_SID}_{sym}",
            "date": today_str,
            "time": hhmm,
            "strategy_id": _NEWS_FLASH_SID,
            "strategy_name": "News Flash 30m",
            "category": "Intraday",
            "symbol": sym,
            "index_tag": _get_index_bucket(sym),
            "catalyst_tag": "News",
            "is_fno": False,
            "side": side,
            "entry_price": ep,
            "stop_loss": sl,
            "initial_stop_loss": sl,
            "target_price": None,
            "rvol": round(rv, 2),
            "delta_pct": round(float(jump_val or 0.0), 2),
            "prev_delta_pct": 0.0,
            "prev_deltas": [],
            "buy_vol": 0.0,
            "sell_vol": 0.0,
            "orderflow_source": "NEWS_FLASH",
            "reason": reason,
            "status": "OPEN",
            "ltp": ep,
            "exit_price": None,
            "exit_time": None,
            "net_pnl": 0.0,
            "return_pct": 0.0,
            "friction": MIS_COST,
            "data_source": "NSE_EXCHANGE",
            "hold_minutes": _NEWS_FLASH_HOLD_MIN,
            "entry_at": now_iso,
            "created_at": now_iso,
        })
        existing_keys.add((today_str, _NEWS_FLASH_SID, sym))
        room -= 1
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

    _t_pass = time.time()
    with _LOCK:
        hist = _load_history()
        calls: List[Dict[str, Any]] = hist.get("calls", [])
        existing_keys = {(c.get("date"), c.get("strategy_id"), c.get("symbol")) for c in calls}

    # 1) Pre-Open 40 Dip/News Buy (09:12+) FIRST and save immediately so today's calls appear in <1s
    preopen_calls = _scan_preopen_dip_strategy(today_str, existing_keys)
    preopen_calls.extend(_scan_flash_news_strategy(today_str, existing_keys))
    preopen_calls.extend(_scan_gap_go_aligned_tick())
    if preopen_calls:
        with _LOCK:
            hist = _load_history()
            calls = [
        c for c in hist.get("calls", [])
        if str(c.get("category") or "").lower() in ("intraday", "scalping")
        and not str(c.get("strategy_id") or "").startswith("swing_lab_")
    ]
            seen_ids = {c.get("id") for c in calls}
            added_po = False
            for nc in preopen_calls:
                if nc["id"] not in seen_ids:
                    calls.append(nc)
                    seen_ids.add(nc["id"])
                    existing_keys.add((nc.get("date"), nc.get("strategy_id"), nc.get("symbol")))
                    added_po = True
            if added_po:
                hist["calls"] = calls
                hist["last_scan_at"] = now.strftime("%Y-%m-%d %H:%M:%S IST")
                _save_history(hist)

    # 2) Live quote-bar sweep scan for all 1,006 names (every minute 09:25-11:30)
    _live_bars_thread()
    # V1/Base live calls now come from the 5 s fast loop (`_fast_sweep_tick`); the old slow
    # quote scan inside the pass called broker candles and could stall the pass by minutes.
    live_sweep_calls = []
    # 2a) Intraday Liquidity Sweep V1, V2, V3 live scan (exact Angel candles for candidates)
    intra_calls, latest_prices = _scan_intraday_15m_strategies(today_str, existing_keys)
    intra_calls = live_sweep_calls + intra_calls
    # 2b) Swing Lab live signals & open positions
    swing_lab_calls = _scan_swing_lab_strategies(today_str, existing_keys)
    intra_calls.extend(swing_lab_calls)
    # 2c) Order Flow Pocket Pivot (new swing strategy, daily signal, entry next open)
    intra_calls.extend(_scan_orderflow_pocket_pivot(today_str, existing_keys))
    # 2) All other SAVED_CUSTOM_SCANNERS + _preset_scanners strategies on live MarketEngine data
    other_calls: List[Dict[str, Any]] = []
    # One slow scanner used to stall the whole tracker (no calls written for the rest of the
    # session). The pass now runs in its own thread and the tracker moves on after 120 s with
    # whatever the 15m phase already wrote.
    try:
        _box: Dict[str, Any] = {}

        def _flush_custom(chunk: List[Dict[str, Any]]) -> None:
            if not chunk:
                return
            with _LOCK:
                _h = _load_history()
                _cs = _h.get("calls", [])
                _ids = {c.get("id") for c in _cs}
                _added = 0
                for nc in chunk:
                    if nc.get("id") in _ids:
                        continue
                    _cs.append(nc)
                    _ids.add(nc.get("id"))
                    _added += 1
                if _added:
                    _h["calls"] = _cs
                    _h["last_scan_at"] = _now_ist().strftime("%Y-%m-%d %H:%M:%S IST")
                    _save_history(_h)
                    print(f"[StrategyLiveTracker] custom scanner wrote {_added} calls")

        def _run_custom() -> None:
            try:
                _box["calls"] = asyncio.run(_scan_custom_scanner_strategies_async(today_str, existing_keys, latest_prices, _flush_custom))
            except RuntimeError:
                _loop = asyncio.new_event_loop()
                try:
                    _box["calls"] = _loop.run_until_complete(_scan_custom_scanner_strategies_async(today_str, existing_keys, latest_prices, _flush_custom))
                finally:
                    _loop.close()
            except Exception as exc:
                _box["err"] = exc

        _th = threading.Thread(target=_run_custom, daemon=True, name="custom-scanner-pass")
        _th.start()
        _th.join(200.0)
        if _th.is_alive():
            print("[StrategyLiveTracker] custom scanner pass still running after 200s; continuing (finished scanners already wrote their calls)")
        other_calls = _box.get("calls") or []
        if _box.get("err"):
            print(f"[StrategyLiveTracker] custom scanner scan error: {_box['err']}")
    except Exception as exc:
        print(f"[StrategyLiveTracker] custom scanner scan error: {exc}")
    all_new = intra_calls + preopen_calls + other_calls

    with _LOCK:
        hist = _load_history()
        calls = [
        c for c in hist.get("calls", [])
        if str(c.get("category") or "").lower() in ("intraday", "scalping")
        and not str(c.get("strategy_id") or "").startswith("swing_lab_")
    ]
        seen_ids = {c.get("id") for c in calls}
        for nc in all_new:
            if nc["id"] not in seen_ids:
                calls.append(nc)
                seen_ids.add(nc["id"])
                # Send live Telegram alert for Liquidity Sweep V1, Base & Pre-Open Dip Buy during market hours
                _notify_call_telegram(nc, hhmm)

        # Refresh current IST clock after the scanner pass so exit_time is never stale
        now = _now_ist()
        hhmm = now.strftime("%H:%M")
        # Update OPEN calls with latest LTP & check SL / Target / 15:15 EOD
        open_syms = list({c["symbol"] for c in calls if c.get("status") == "OPEN" and c["symbol"] not in latest_prices})
        extra_ltps = _fetch_missing_ltps(open_syms)

        # Resolve 09:30 Pre-Open & News Gap-Ups using exact 09:15-09:30 1m candles (handles late starts cleanly)
        if hhmm >= "09:30":
            pre_to_resolve = [
                c for c in calls
                if c.get("strategy_id") in ("intraday_preopen_dip_buy", "news_driven_gap_ups")
                and c.get("date") == today_str
                and (
                    c.get("status") == "OPEN"
                    or (
                        c.get("status") == "TIME_0930"
                        and float(c.get("exit_price") or 0.0) == float(c.get("entry_price") or 0.0)
                        and str(c.get("exit_time") or "") != "09:30"
                    )
                )
            ]
            if pre_to_resolve:
                _resolve_preopen_0930_outcomes(pre_to_resolve, today_str)

        for c in calls:
            is_today_intraday = (c.get("date") == today_str and c.get("category") == "Intraday")
            if c.get("strategy_id") == _NEWS_FLASH_SID:
                if c.get("status") != "OPEN":
                    continue
                sym = c["symbol"]
                lp = latest_prices.get(sym)
                cur_px = lp["close"] if lp else extra_ltps.get(sym)
                if not cur_px or cur_px <= 0:
                    continue
                ep_nf = float(c["entry_price"])
                fric_nf = float(c.get("friction", MIS_COST))
                is_short_nf = c.get("side") == "SHORT"
                dec_nf = _news_flash_30m_exit(c, cur_px, now, hhmm, today_str)
                if dec_nf is None:
                    c["ltp"] = round(cur_px, 2)
                    raw_nf = ((ep_nf - cur_px) / ep_nf) if is_short_nf else ((cur_px - ep_nf) / ep_nf)
                    net_nf = raw_nf - fric_nf
                    c["return_pct"] = round(net_nf * 100.0, 2)
                    c["net_pnl"] = round(net_nf * CAP_PER_TRADE, 2)
                    continue
                ex_nf, st_nf, ex_time_nf = dec_nf
                raw_nf = ((ep_nf - ex_nf) / ep_nf) if is_short_nf else ((ex_nf - ep_nf) / ep_nf)
                net_nf = raw_nf - fric_nf
                c["ltp"] = round(cur_px, 2)
                c["exit_price"] = round(ex_nf, 2)
                c["exit_time"] = ex_time_nf or hhmm
                c["status"] = st_nf
                c["return_pct"] = round(net_nf * 100.0, 2)
                c["net_pnl"] = round(net_nf * CAP_PER_TRADE, 2)
                continue
            if c.get("strategy_id") in ("intraday_preopen_dip_buy", "news_driven_gap_ups") and c.get("date") == today_str:
                if c.get("status") != "OPEN":
                    continue  # 09:30/09:40 time exit: never re-open a finished call
                sym = c["symbol"]
                lp = latest_prices.get(sym)
                cur_px = lp["close"] if lp else extra_ltps.get(sym)
                if cur_px and cur_px > 0:
                    ep = float(c["entry_price"])
                    fric = float(c.get("friction", MIS_COST))
                    is_short = c.get("side") == "SHORT"
                    raw_ret = ((ep - cur_px) / ep) if is_short else ((cur_px - ep) / ep)
                    net_ret = raw_ret - fric
                    c["ltp"] = round(cur_px, 2)
                    c["return_pct"] = round(net_ret * 100.0, 2)
                    c["net_pnl"] = round(net_ret * CAP_PER_TRADE, 2)
                    c["move_since_open_pct"] = round((cur_px - ep) / ep * 100.0, 2) if ep > 0 else 0.0
                    _ex_t = "09:30"
                    if _preopen_stop_hit(c, c["ltp"]):
                        _close_preopen_at_stop(c, c["ltp"], hhmm)
                    elif hhmm >= _ex_t:
                        c["status"] = "TIME_0930"
                        c["exit_price"] = round(cur_px, 2)
                        c["exit_time"] = hhmm
                continue
            if c.get("status") != "OPEN" and not (force and is_today_intraday):
                continue
            sym = c["symbol"]
            lp = latest_prices.get(sym)
            cur_px = lp["close"] if lp else extra_ltps.get(sym)
            if not cur_px or cur_px <= 0:
                continue

            ep = float(c["entry_price"])
            sl = float(c["stop_loss"])
            tgt = float(c["target_price"]) if c.get("target_price") is not None else None
            fric = float(c.get("friction", MIS_COST))
            is_short = c.get("side") == "SHORT"
            is_intraday = c.get("category") == "Intraday"

            ex, st, ex_time = None, None, None

            # Walk actual 15m bars chronologically for intraday calls so intraday SL/Target hits are never missed
            if is_intraday and lp and lp.get("bars"):
                entry_t = str(c.get("time") or "09:15")
                eod_limit = "15:00" if c.get("strategy_id") in (
                    "intraday_5m_pdh_sweep_short", "intraday_pdh_pdl_sweep_v2",
                    "ssrn_fake_volume_churn_v2", "ssrn_material_news_drive", "ssrn_fake_breakout_v2", "ssrn_fake_breakout_v2_new", "ssrn_real_inst_big_flow",
                ) else "15:15"
                walk_sl = float(c.get("initial_stop_loss") or sl)
                walk_be = False
                last_valid_bar = None
                for b in lp["bars"]:
                    if b["time"] <= entry_t:
                        continue
                    if b["time"] > eod_limit:
                        break
                    last_valid_bar = b
                    if is_short:
                        if b["high"] >= walk_sl:
                            ex, st, ex_time = walk_sl, "SL", b["time"]
                            break
                        if tgt is not None and b["low"] <= tgt:
                            ex, st, ex_time = tgt, "TARGET", b["time"]
                            break
                    else:
                        if b["low"] <= walk_sl:
                            ex, st, ex_time = walk_sl, "SL", b["time"]
                            break
                        if tgt is not None and b["high"] >= tgt:
                            ex, st, ex_time = tgt, "TARGET", b["time"]
                            break
                if st is None and (hhmm >= eod_limit or lp.get("date") != today_str) and last_valid_bar is not None:
                    ex, st, ex_time = float(last_valid_bar["close"]), "EOD_1515", str(last_valid_bar["time"])
            else:
                if _evaluate_breakeven_lsv1(c, cur_px):
                    sl = float(c["stop_loss"])
                hit_sl = (cur_px >= sl) if is_short else (cur_px <= sl)
                hit_tgt = (tgt is not None) and ((cur_px <= tgt) if is_short else (cur_px >= tgt))
                if hit_sl:
                    ex, st = sl, "SL"
                elif hit_tgt:
                    ex, st = tgt, "TARGET"
                elif is_intraday and (hhmm >= "15:15" or (lp and lp.get("date") != today_str)):
                    ex, st = cur_px, "EOD_1515"

            if st is None and c.get("strategy_id") == "orderflow_pocket_pivot_swing":
                try:
                    _d0 = datetime.datetime.strptime(str(c.get("date") or ""), "%Y-%m-%d").date()
                    if (now.date() - _d0).days >= 28:
                        ex, st, ex_time = cur_px, "CLOSED", hhmm
                except Exception:
                    pass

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
        print(f"[StrategyLiveTracker] scan done in {time.time() - _t_pass:.0f}s: "
              f"intraday {len(intra_calls)} + preopen {len(preopen_calls)} + other {len(other_calls)}")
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
        if sid in RETIRED_STRATEGY_IDS:
            continue
        by_sid.setdefault(sid, []).append(c)

    board: List[Dict[str, Any]] = []
    for sid, scalls in by_sid.items():
        meta = meta_map.get(sid, {"name": sid, "category": "Intraday", "side": "LONG", "subtitle": ""})
        today_c = [c for c in scalls if c.get("date") == today_str]
        # The live leaderboard is ranked on TODAY's calls (user request): a strategy with no
        # call today shows zeros; the all-time net PnL stays in `all_time_net_pnl`.
        closed = [c for c in today_c if c.get("status") in ("TARGET", "SL", "EOD_1515", "CLOSED", "TIME_0930", "TIME_0940", "TIME_30M", "SL_HIT")]
        open_c = [c for c in today_c if c.get("status") == "OPEN"]
        eval_pool = today_c
        wins = [c for c in eval_pool if float(c.get("return_pct", 0)) > 0.25]
        losses = [c for c in eval_pool if float(c.get("return_pct", 0)) <= 0.25]
        gw = sum(float(c.get("net_pnl", 0)) for c in wins)
        gl = abs(sum(float(c.get("net_pnl", 0)) for c in losses))
        net_pnl = round(sum(float(c.get("net_pnl", 0)) for c in today_c), 2)
        all_time_net_pnl = round(sum(float(c.get("net_pnl", 0)) for c in scalls), 2)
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
        _pat_bt_defaults = {
            # Rule F OOS (Jun 2025-Oct 2026, 0.06% cost): 178 trades, avg net +0.188%,
            # WR 80.3%, PF 1.53. Total is the sum of per-trade net % (additive).
            "news_flash_rule_f": {"total_return_pct": 33.46, "profit_factor": 1.53, "win_rate": 80.3, "total_trades": 178},
            "scalping_cup_and_handle": {"total_return_pct": -0.95, "profit_factor": 0.64, "win_rate": 36.7, "total_trades": 713},
            "scalping_symmetrical_triangle": {"total_return_pct": -0.58, "profit_factor": 0.81, "win_rate": 34.7, "total_trades": 245},
            "swing_lab_vcp": {"total_return_pct": 33.9, "profit_factor": 1.78, "win_rate": 52.2, "total_trades": 2705},
            "swing_lab_52w_high": {"total_return_pct": 2.88, "profit_factor": 1.32, "win_rate": 46.3, "total_trades": 2654},
            "swing_lab_earnings_gap": {"total_return_pct": 2.20, "profit_factor": 1.88, "win_rate": 34.2, "total_trades": 708},
            "swing_lab_bull_flag": {"total_return_pct": 1.95, "profit_factor": 1.61, "win_rate": 33.3, "total_trades": 972},
            "swing_lab_3_down_days": {"total_return_pct": 2.57, "profit_factor": 1.32, "win_rate": 39.9, "total_trades": 5317},
            "swing_lab_adx_dip": {"total_return_pct": 2.42, "profit_factor": 1.29, "win_rate": 33.1, "total_trades": 2692},
        }
        try:
            _sw_p = Path(__file__).resolve().parents[2] / "vendor" / "market-lab" / "data" / "swing_summary.json"
            if _sw_p.exists():
                _sw_d = json.loads(_sw_p.read_text(encoding="utf-8"))
                _sw_strats = _sw_d.get("strategies") or {}
                _sw_map = {
                    "swing_lab_vcp": "VCP tightening break",
                    "swing_lab_52w_high": "52-week high + volume",
                    "swing_lab_earnings_gap": "Earnings-style gap & go",
                    "swing_lab_bull_flag": "Bull flag",
                    "swing_lab_3_down_days": "3 down days in uptrend",
                    "swing_lab_adx_dip": "ADX trend dip-buy",
                }
                for _sid, _sname in _sw_map.items():
                    _row = _sw_strats.get(_sname)
                    if isinstance(_row, dict) and _row.get("n"):
                        _pat_bt_defaults[_sid] = {
                            "total_return_pct": _row.get("net"),
                            "profit_factor": None,
                            "win_rate": _row.get("win"),
                            "total_trades": _row.get("n"),
                        }
        except Exception:
            pass
        bt = _bt_map.get(sid) or _pat_bt_defaults.get(sid) or {}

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
            "all_time_net_pnl": all_time_net_pnl,
            "avg_return_pct": avg_ret,
            "bt_return_pct": bt.get("total_return_pct"),
            "bt_profit_factor": bt.get("profit_factor"),
            "bt_win_rate": bt.get("win_rate"),
            "bt_trades": bt.get("total_trades"),
            "verdict": verdict,
        })

    # Put Liquidity Sweep Verified first, then sort Swing strategies by Backtest-Verified Rank (#1..#12)
    _bt_order = {
        "all_factor_confluence_alpha": 1, "st_sector_pullback_quality": 2, "delivery_pullback": 3,
        "minervini_stage2": 4, "delivery_breakout": 5, "hw_sector_pullback_of": 6,
        "liq_sweep_10d_low_inst": 7, "delivery_accumulation": 8, "tv_ichimoku_kumo_inst": 9,
        "sniper_vcp": 10, "momentum_leaders": 11, "vwap_52w_high_avwap_pullback": 12,
    }
    board.sort(key=lambda x: (
        0 if x["strategy_id"] == "intraday_15m_pdh_sweep_short" else (1 if x["strategy_id"] in ("intraday_pdh_pdl_sweep_v3", "intraday_15m_pdh_sweep_v2_new") else 2),
        _bt_order.get(x["strategy_id"], 99),
        -x["total_net_pnl"],
    ))
    # THE NUMBER ON THE ROW IS THE ROW'S RANK. The engine carried a static 1..12 map on some
    # names and nothing on the rest, so the two Liquidity Sweep strategies sat above "1st" with
    # no number at all and the ranking could not be read top to bottom. Now every row is
    # numbered by where it actually is, and any pre-existing prefix is replaced rather than
    # stacked ("1st 3rd Delivery" is not a rank).
    for i, row in enumerate(board, 1):
        bare = _strip_rank(row["strategy_name"])
        row["rank"] = i
        row["strategy_name"] = f"{_ordinal(i)} {bare}"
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
_LTP_REFRESH_CACHE_TS: Dict[str, float] = {}
# The real 09:15 open of the day, per symbol. "9:15 -> Now %" must start at this price, not
# at the pre-open IEP estimate that the call was booked on: for REGAAL on 14 Dec 2026 the IEP
# was 105.10 and the real open was 104.32, so the column read half the true move.
_DAY_OPEN_CACHE: Dict[str, float] = {}


def _evaluate_breakeven_lsv1(c: Dict[str, Any], favorable_px: float) -> bool:
    """Auto-BE is currently disabled so trades wait for initial SL or Target."""
    return False
    try:
        ep = float(c["entry_price"])
        init_sl = float(c.get("initial_stop_loss") or c["stop_loss"])
        fric = float(c.get("friction", MIS_COST))
        is_short = c.get("side") == "SHORT"
        if ep <= 0 or favorable_px <= 0:
            return False
        r_dist = abs(ep - init_sl)
        be_trig = min(0.8 * r_dist, 0.0075 * ep) if r_dist > 0 else (0.0075 * ep)
        fav_move = (ep - favorable_px) if is_short else (favorable_px - ep)
        if fav_move >= be_trig:
            be_sl = round(ep * (1.0 - fric), 2) if is_short else round(ep * (1.0 + fric), 2)
            c["initial_stop_loss"] = round(init_sl, 2)
            c["be_triggered"] = True
            c["be_price"] = be_sl
            cur_sl = float(c["stop_loss"])
            if (is_short and be_sl < cur_sl) or (not is_short and be_sl > cur_sl):
                c["stop_loss"] = be_sl
            return True
    except Exception:
        pass
    return False

_DAY_OPEN_TS: float = 0.0
_DAY_OPEN_RUNNING = False
_DAY_OPEN_DATE: str = ""


def _bg_load_day_opens(missing: List[str]) -> None:
    global _DAY_OPEN_RUNNING
    try:
        try:
            from backend_py.engine.angel_engine import angel_engine
            if angel_engine.is_connected() or angel_engine.authenticate():
                q = angel_engine.get_quotes(missing, max_age_seconds=60.0) or {}
                for s, v in q.items():
                    if v and v.get("open"):
                        _DAY_OPEN_CACHE[s] = float(v["open"])
        except Exception:
            pass
        # Angel cannot quote a few small names (BI, SHALPAINTS). The first 1-minute bar
        # of Yahoo is the only other open available; it is used only when Angel is silent.
        still = [s for s in missing if s not in _DAY_OPEN_CACHE]
        if still:
            today_str_d = _now_ist().strftime("%Y-%m-%d")
            try:
                for s in list(still):
                    b10s = angel_snap_recorder.get_10s_bars(s) or []
                    b15 = [
                        bx for bx in b10s
                        if datetime.datetime.fromtimestamp(bx["timestamp"] / 1000.0, tz=datetime.timezone(datetime.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d %H:%M") == f"{today_str_d} 09:15"
                    ]
                    if b15 and float(b15[0].get("open") or 0.0) > 0:
                        _DAY_OPEN_CACHE[s] = float(b15[0]["open"])
            except Exception:
                pass
            still = [s for s in still if s not in _DAY_OPEN_CACHE]
        if still:
            today_str_d = _now_ist().strftime("%Y-%m-%d")
            try:
                raw, _why = _yf_download_guarded([f"{s}.NS" for s in still], period="1d",
                                                 interval="1m", group_by="ticker",
                                                 threads=True, timeout=10.0)
                for s in still:
                    tkr = f"{s}.NS"
                    df = raw[tkr] if isinstance(getattr(raw, "columns", None), pd.MultiIndex) and tkr in raw.columns.levels[0] else (raw if len(still) == 1 else None)
                    if df is not None and not df.empty:
                        if df.index.tz is not None:
                            df_d = df[df.index.tz_convert("Asia/Kolkata").strftime("%Y-%m-%d") == today_str_d]
                        else:
                            df_d = df[df.index.strftime("%Y-%m-%d") == today_str_d]
                        if not df_d.empty:
                            op_col = df_d["Open"].dropna()
                            if not op_col.empty:
                                _DAY_OPEN_CACHE[s] = float(op_col.iloc[0])
            except Exception:
                pass
    finally:
        _DAY_OPEN_RUNNING = False


def _refresh_day_opens(syms: List[str]) -> None:
    """Read the real 09:15 open for the Pre-Open names, at most once every 30 s.

    The tracker used to start "9:15 -> Now %" at the pre-open IEP estimate, which is not
    the price the stock opened at. Angel's quote carries the exchange's own day open.

    The fetch runs in a thread: this function is reached from the HTTP request path, and a
    blocking quote call there would stall every page the server serves. The cache is wiped
    when the date changes, so tomorrow never reuses yesterday's open.
    """
    global _DAY_OPEN_TS, _DAY_OPEN_RUNNING, _DAY_OPEN_DATE
    today = _now_ist().strftime("%Y-%m-%d")
    if today != _DAY_OPEN_DATE:
        _DAY_OPEN_CACHE.clear()
        _DAY_OPEN_DATE = today
    missing = [s for s in syms if s and s not in _DAY_OPEN_CACHE]
    if not missing or _DAY_OPEN_RUNNING or (time.time() - _DAY_OPEN_TS) < 30.0:
        return
    _DAY_OPEN_TS = time.time()
    _DAY_OPEN_RUNNING = True
    threading.Thread(target=_bg_load_day_opens, args=(missing,), daemon=True).start()


_LTP_REFRESH_RUNNING = False

# Live order flow for the open calls, built from the SNAP_QUOTE stream (real trade price against
# the real best bid/ask), never from a bar's open/close. The scan-time delta is a setup fact and
# does not move; this is the number the tape is printing now.
_LIVE_FP_TTL = 10.0
_LIVE_FP_CACHE: Dict[str, Any] = {}  # symbol -> (built_at, payload)
_SUB_SYMS_TS = 0.0


def _subscribe_open_symbols(syms: List[str]) -> None:
    """Put every open call on the SNAP_QUOTE feed, so it has genuine bid/ask ticks.

    The feed used to carry 44 index names and whatever the trade page opened, so 8 of the 63
    open calls had a real footprint and the rest fell back to an open/close guess. The
    recorder subscribes new tokens within 5 s and merges the list, so this is cheap.
    """
    global _SUB_SYMS_TS
    if not syms or (time.time() - _SUB_SYMS_TS) < 30.0:
        return
    _SUB_SYMS_TS = time.time()
    try:
        from backend_py.engine.angel_snap_recorder import angel_snap_recorder
        angel_snap_recorder.set_dynamic_symbols(list(syms))
    except Exception:
        pass


def _live_fp_for(symbol: str) -> Optional[Dict[str, Any]]:
    """Genuine buy/sell over the last 15 minutes plus the last 5 one-minute footprint bars."""
    hit = _LIVE_FP_CACHE.get(symbol)
    if hit and (time.time() - hit[0]) < _LIVE_FP_TTL:
        return hit[1]
    try:
        from backend_py.engine.angel_snap_recorder import angel_snap_recorder
        bars = angel_snap_recorder.get_genuine_bars(symbol) or {}
    except Exception:
        bars = {}
    now = _now_ist()
    today_str = now.strftime("%Y-%m-%d")
    start = now - datetime.timedelta(minutes=15)
    rows: List[Dict[str, Any]] = []
    for ts in sorted(bars):
        try:
            dt = datetime.datetime.fromtimestamp(ts / 1000.0, tz=now.tzinfo)
        except Exception:
            continue
        if dt.strftime("%Y-%m-%d") != today_str:
            continue
        b = bars[ts]
        vol = float(b.get("volume") or 0.0)
        bv = float(b.get("buyVolume") or 0.0)
        sv = float(b.get("sellVolume") or 0.0)
        rows.append({"dt": dt, "buy": bv, "sell": sv, "vol": vol,
                     "delta_pct": round((bv - sv) / vol * 100.0, 1) if vol > 0 else 0.0})
    payload: Optional[Dict[str, Any]] = None
    if rows:
        win = [r for r in rows if r["dt"] >= start]
        bv = sum(r["buy"] for r in win)
        sv = sum(r["sell"] for r in win)
        tv = bv + sv
        # One bar of 1 share is not a delta, it is 100% of nothing. The number is withheld until
        # there are 3 bars and 50 traded shares in the window; the footprint still shows.
        usable = len(win) >= 3 and tv >= 50
        payload = {
            "delta_pct": (round((bv - sv) / tv * 100.0, 1) if tv > 0 else 0.0) if usable else None,
            "usable": usable,
            "buy": round(bv, 0),
            "sell": round(sv, 0),
            "bars": len(win),
            "from": win[0]["dt"].strftime("%H:%M") if win else None,
            "to": win[-1]["dt"].strftime("%H:%M") if win else None,
            "as_of": now.strftime("%H:%M:%S"),
            "src": "SNAP_QUOTE",
            "fp": [{"time": r["dt"].strftime("%H:%M"), "buy": round(r["buy"], 0),
                    "sell": round(r["sell"], 0), "vol": round(r["vol"], 0),
                    "delta_pct": r["delta_pct"]} for r in rows[-5:]],
        }
    _LIVE_FP_CACHE[symbol] = (time.time(), payload)
    return payload


def _attach_live_footprint(calls: List[Dict[str, Any]]) -> None:
    """Stamp each today-OPEN call with the live delta/footprint, or null when there is none.

    A symbol with no genuine ticks keeps `delta_live_pct = None`, so the page shows "-" and
    says why. It never shows the scan-time estimate dressed up as a live number.
    """
    open_syms = list({c["symbol"] for c in calls
                      if c.get("symbol") and c.get("status") == "OPEN"})
    if not open_syms:
        return
    _subscribe_open_symbols(open_syms)
    for c in calls:
        if c.get("status") != "OPEN":
            c["delta_live_pct"] = None
            c["delta_live_src"] = None
            c.pop("fp_1m", None)
            continue
        fp = _live_fp_for(c["symbol"])
        if not fp or not fp.get("bars"):
            c["delta_live_pct"] = None
            c["delta_live_buy"] = None
            c["delta_live_sell"] = None
            c["delta_live_as_of"] = None
            c["delta_live_src"] = None
            c.pop("fp_1m", None)
            continue
        c["delta_live_pct"] = fp["delta_pct"]
        c["delta_live_buy"] = fp["buy"]
        c["delta_live_sell"] = fp["sell"]
        c["delta_live_bars"] = fp["bars"]
        c["delta_live_from"] = fp["from"]
        c["delta_live_to"] = fp["to"]
        c["delta_live_as_of"] = fp["as_of"]
        c["delta_live_src"] = fp["src"]
        c["fp_1m"] = fp["fp"]


def _bg_fetch_missing_ltps(syms: List[str]) -> None:
    global _LTP_REFRESH_RUNNING
    try:
        rem = list(syms)
        try:
            from backend_py.engine.angel_engine import angel_engine
            if angel_engine.is_connected() or angel_engine.authenticate():
                got = []
                for i in range(0, len(rem), 50):
                    fetched = angel_engine.get_quotes(rem[i:i + 50], max_age_seconds=1.5)
                    for s, q in (fetched or {}).items():
                        if q and q.get("ltp"):
                            _LTP_REFRESH_CACHE[s] = float(q["ltp"])
                            _LTP_REFRESH_CACHE_TS[s] = time.time()
                            if q.get("open"):
                                _DAY_OPEN_CACHE[s] = float(q["open"])
                            got.append(s)
                rem = [s for s in rem if s not in got]
        except Exception:
            pass
        if rem:
            try:
                raw, _why = _yf_download_guarded([f"{s}.NS" for s in rem], period="1d", interval="1m",
                                                 group_by="ticker", threads=True, timeout=30.0)
                if raw is None:
                    return
                for s in rem:
                    tkr = f"{s}.NS"
                    df = raw[tkr] if isinstance(raw.columns, pd.MultiIndex) and tkr in raw.columns.levels[0] else (raw if len(rem) == 1 else None)
                    if df is not None and not df.empty:
                        cl = df["Close"].dropna()
                        if not cl.empty:
                            _LTP_REFRESH_CACHE[s] = float(cl.iloc[-1])
                            _LTP_REFRESH_CACHE_TS[s] = time.time()
                        # Yahoo's first 1-minute bar is not the exchange open (REGAAL read
                        # 104.32 while Angel and the tape said 105.10), so it must never
                        # fill the open cache. Only Angel's quote does.
            except Exception:
                pass
    finally:
        _LTP_REFRESH_RUNNING = False


def _refresh_open_ltps_live(calls: List[Dict[str, Any]]) -> None:
    """Refreshes OPEN calls from live SNAP_QUOTE ticks (<1ms) + MarketEngine + 3s-throttled Angel One batch quotes."""
    global _LTP_REFRESH_TS, _LTP_REFRESH_RUNNING
    today_str = _now_ist().strftime("%Y-%m-%d")
    open_syms = list({
        c["symbol"] for c in calls
        if c.get("symbol") and (
            c.get("status") == "OPEN"
            or (c.get("strategy_id") == "intraday_preopen_dip_buy" and c.get("date") == today_str)
        )
    })
    if not open_syms:
        return
    pre40_syms = list({c["symbol"] for c in calls
                       if c.get("symbol") and c.get("strategy_id") == "intraday_preopen_dip_buy"
                       and c.get("date") == today_str})
    _refresh_day_opens(pre40_syms)
    quotes: Dict[str, float] = {}
    vwaps: Dict[str, float] = {}
    opens: Dict[str, float] = {}
    try:
        from backend_py.engine.angel_snap_recorder import angel_snap_recorder
        snap_state = getattr(angel_snap_recorder, "_prev_state", {}) or {}
        for s in open_syms:
            st = snap_state.get(s)
            if st and st.get("ltp"):
                quotes[s] = float(st["ltp"])
    except Exception:
        pass
    try:
        from backend_py.engine.market_engine import MarketEngine
        me = MarketEngine.get_instance()
        aq = getattr(me, "angel_quotes", {}) or {}
        for s in open_syms:
            if s not in quotes and s in aq and aq[s].get("ltp"):
                quotes[s] = float(aq[s]["ltp"])
            if s in aq and aq[s].get("vwap"):
                vwaps[s] = float(aq[s]["vwap"])
            # Only quotes built from Angel's FULL quote carry "open"; the movers-seeded
            # entries have no such key, so a present value here is the real day open.
            if s in aq and aq[s].get("open"):
                opens[s] = float(aq[s]["open"])
    except Exception:
        pass
    try:
        from backend_py.engine.angel_engine import angel_engine
        _qcache = getattr(angel_engine, "_quote_cache", {}) or {}
        for s in open_syms:
            if s not in vwaps and s in _qcache and _qcache[s].get("vwap"):
                vwaps[s] = float(_qcache[s]["vwap"])
    except Exception:
        pass

    missing = [s for s in open_syms if s not in quotes]
    now_ts = time.time()
    if missing and not _LTP_REFRESH_RUNNING and (now_ts - _LTP_REFRESH_TS) > 1.5:
        _LTP_REFRESH_TS = now_ts
        _LTP_REFRESH_RUNNING = True
        threading.Thread(target=_bg_fetch_missing_ltps, args=(missing,), daemon=True).start()
    # A cached fallback price is used only while it is fresh. A delayed Yahoo close sat in
    # this cache forever and showed up as a price minutes old, so it is dropped after 30 s
    # and the row falls back to its last real tick (and dims).
    for s in missing:
        if s in _LTP_REFRESH_CACHE and (now_ts - _LTP_REFRESH_CACHE_TS.get(s, 0.0)) < 30.0:
            quotes[s] = _LTP_REFRESH_CACHE[s]
    # Angel's quote is the source of truth for the day open; the engine pool can hold a
    # synthetic open (the price at first sight), so the cache wins.
    for s in open_syms:
        if s in _DAY_OPEN_CACHE:
            opens[s] = _DAY_OPEN_CACHE[s]

    try:
        be_updated = False
        # Resolve 09:30 Pre-Open & News Gap-Ups using exact 09:15-09:30 1m candles (handles late starts cleanly)
        if hhmm >= "09:30":
            pre_to_resolve = [
                c for c in calls
                if c.get("strategy_id") in ("intraday_preopen_dip_buy", "news_driven_gap_ups")
                and c.get("date") == today_str
                and (
                    c.get("status") == "OPEN"
                    or (
                        c.get("status") == "TIME_0930"
                        and float(c.get("exit_price") or 0.0) == float(c.get("entry_price") or 0.0)
                        and str(c.get("exit_time") or "") != "09:30"
                    )
                )
            ]
            if pre_to_resolve:
                _resolve_preopen_0930_outcomes(pre_to_resolve, today_str)

        for c in calls:
            is_pre40_today = (c.get("strategy_id") in ("intraday_preopen_dip_buy", "news_driven_gap_ups") and c.get("date") == today_str)
            if c.get("status") != "OPEN" and not is_pre40_today:
                continue
            cur_px = quotes.get(c["symbol"])
            if not cur_px or cur_px <= 0:
                continue
            ep = float(c["entry_price"])
            fric = float(c.get("friction", MIS_COST))
            is_short = c.get("side") == "SHORT"
            raw_ret = ((ep - cur_px) / ep) if is_short else ((cur_px - ep) / ep)
            net_ret = raw_ret - fric
            if is_pre40_today:
                # "9:15 -> Now %" is a live measurement of the day, not part of the trade. It
                # keeps updating after the 09:40 exit; only the booked PnL stays frozen.
                c["ltp"] = round(cur_px, 2)
                c["ltp_source"] = "angelone"
                c["last_ltp_at"] = _now_ist().isoformat(timespec="seconds")
                # Start the column at the real 09:15 open. The booked entry is the pre-open IEP
                # estimate and sits away from the open on many names, which made the column wrong.
                op = opens.get(c["symbol"]) or float(c.get("day_open") or 0.0)
                if op > 0:
                    c["day_open"] = round(op, 2)
                    c["move_since_open_pct"] = round((cur_px - op) / op * 100.0, 2)
                else:
                    c["move_since_open_pct"] = round((cur_px - ep) / ep * 100.0, 2) if ep > 0 else 0.0
                if c.get("status") == "OPEN":
                    hhmm_now = _now_ist().strftime("%H:%M")
                    if _preopen_stop_hit(c, cur_px):
                        _close_preopen_at_stop(c, cur_px, hhmm_now)
                    else:
                        if hhmm_now >= "09:30":
                            c["status"] = "TIME_0930"
                            c["exit_price"] = round(cur_px, 2)
                            c["exit_time"] = hhmm_now
                        c["return_pct"] = round(net_ret * 100.0, 2)
                        c["net_pnl"] = round(net_ret * CAP_PER_TRADE, 2)
                continue
            c["ltp"] = round(cur_px, 2)
            c["ltp_source"] = "angelone"
            c["last_ltp_at"] = _now_ist().isoformat(timespec="seconds")
            c["return_pct"] = round(net_ret * 100.0, 2)
            c["net_pnl"] = round(net_ret * CAP_PER_TRADE, 2)
            _vw = vwaps.get(c["symbol"], 0.0)
            if _vw > 0:
                c["vwap"] = round(_vw, 2)
                if not c.get("vwap_touched"):
                    _hit_vw = (cur_px <= _vw) if is_short else (cur_px >= _vw)
                    if _hit_vw:
                        _hhmm_vw = _now_ist().strftime("%H:%M")
                        c["vwap_touched"] = True
                        c["vwap_touch_time"] = _hhmm_vw
                        if not c.get("vwap_tg_sent"):
                            c["vwap_tg_sent"] = True
                            _send_telegram_message(
                                f"🎯 <b>VWAP TOUCHED</b>\n"
                                f"<b>{c['symbol']}</b> | {c.get('strategy_name', c.get('strategy_id'))} ({c.get('side')})\n"
                                f"Entry: ₹{ep:.2f} | LTP: <b>₹{cur_px:.2f}</b> | VWAP: <b>₹{_vw:.2f}</b> ({_hhmm_vw} IST)"
                            )
                        be_updated = True
        if be_updated:
            with _LOCK:
                hist = _load_history()
                by_id = {x.get("id"): x for x in calls if x.get("be_triggered")}
                for hc in hist.get("calls", []):
                    src = by_id.get(hc.get("id"))
                    if src and src.get("be_triggered") and not hc.get("be_triggered"):
                        hc["initial_stop_loss"] = src.get("initial_stop_loss")
                        hc["be_triggered"] = True
                        hc["be_price"] = src.get("be_price")
                        hc["stop_loss"] = src.get("stop_loss")
                _save_history(hist)
    except Exception:
        pass


def _maybe_seed_preopen_today(today_str: str, hhmm: str) -> None:
    """The open page is itself the watchdog for today's 40.

    The 09:12-09:14 fast loop normally writes the calls. If the server was started late, the
    loop thread died, or the 09:14 fetch failed, an open Strategy History tab would sit on
    yesterday's rows until someone pressed Update. One poll inside the window now seeds them.
    """
    global _PREOPEN_AUTO_TS
    if not ("09:12" <= hhmm <= "09:25"):
        return
    # At 09:16+, immediately enrich any 09:15%/Delta still at 0 from in-memory 10s bars (<5ms)
    if hhmm >= "09:16":
        try:
            with _LOCK:
                hist = _load_history()
                calls = [
        c for c in hist.get("calls", [])
        if str(c.get("category") or "").lower() in ("intraday", "scalping")
        and not str(c.get("strategy_id") or "").startswith("swing_lab_")
    ]
                need = [c for c in calls if c.get("date") == today_str
                        and c.get("strategy_id") in ("intraday_preopen_dip_buy", "news_driven_gap_ups")
                        and float(c.get("m15_pct") or 0.0) == 0.0 and float(c.get("delta_pct") or 0.0) == 0.0]
                if need:
                    upd = False
                    for c in need:
                        b10s = angel_snap_recorder.get_10s_bars(c["symbol"]) or []
                        b15 = [
                            bx for bx in b10s
                            if datetime.datetime.fromtimestamp(bx["timestamp"] / 1000.0, tz=datetime.timezone(datetime.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d %H:%M") == f"{today_str} 09:15"
                        ]
                        if b15:
                            o15 = float(b15[0].get("open") or 0.0)
                            c15 = float(b15[-1].get("close") or 0.0)
                            bv10 = sum(float(bx.get("buyVolume") or 0.0) for bx in b15)
                            sv10 = sum(float(bx.get("sellVolume") or 0.0) for bx in b15)
                            if o15 > 0 and c15 > 0:
                                c["m15_pct"] = round((c15 - o15) / o15 * 100.0, 2)
                                if (bv10 + sv10) > 0:
                                    c["delta_pct"] = round((bv10 - sv10) / (bv10 + sv10) * 100.0, 1)
                                upd = True
                    if upd:
                        _save_history(hist)
        except Exception:
            pass
    if time.time() - _PREOPEN_AUTO_TS < 30.0:
        return
    try:
        with _LOCK:
            hist = _load_history()
            calls = [
        c for c in hist.get("calls", [])
        if str(c.get("category") or "").lower() in ("intraday", "scalping")
        and not str(c.get("strategy_id") or "").startswith("swing_lab_")
    ]
        if any(c.get("strategy_id") == "intraday_preopen_dip_buy" and c.get("date") == today_str for c in calls):
            return
        _PREOPEN_AUTO_TS = time.time()
        existing_keys = {(c.get("date"), c.get("strategy_id"), c.get("symbol")) for c in calls}
        new_calls = _scan_preopen_dip_strategy(today_str, existing_keys)
        if not new_calls:
            return
        with _LOCK:
            hist = _load_history()
            calls = [
        c for c in hist.get("calls", [])
        if str(c.get("category") or "").lower() in ("intraday", "scalping")
        and not str(c.get("strategy_id") or "").startswith("swing_lab_")
    ]
            seen = {c.get("id") for c in calls}
            for nc in new_calls:
                if nc["id"] not in seen:
                    calls.append(nc)
                    seen.add(nc["id"])
            hist["calls"] = calls
            hist["last_scan_at"] = _now_ist().strftime("%Y-%m-%d %H:%M:%S IST")
            _save_history(hist)
        print(f"[StrategyLiveTracker] auto-seeded {len(new_calls)} Pre-Open 40 calls for {today_str}")
    except Exception as exc:
        print(f"[StrategyLiveTracker] preopen auto-seed error: {exc}")


_TAKEN_TRADES_PATH = HISTORY_PATH.parent / "angel_taken_trades.json"
_TAKEN_TRADES_CACHE: Dict[str, Any] = {"ts": 0.0, "date": "", "trades": []}


def _get_angel_taken_trades(today_str: str, hhmm: str) -> List[Dict[str, Any]]:
    """Collect live taken trades from Angel One positions, track VWAP touch, and alert on Telegram."""
    now_t = time.time()
    if _TAKEN_TRADES_CACHE["date"] == today_str and (now_t - _TAKEN_TRADES_CACHE["ts"]) < 6.0:
        return list(_TAKEN_TRADES_CACHE["trades"])

    saved: Dict[str, Dict[str, Any]] = {}
    if _TAKEN_TRADES_PATH.exists():
        try:
            raw_s = json.loads(_TAKEN_TRADES_PATH.read_text(encoding="utf-8"))
            if raw_s.get("date") == today_str:
                for row in raw_s.get("trades", []):
                    if row.get("symbol"):
                        saved[row["symbol"]] = row
        except Exception:
            pass

    trades: List[Dict[str, Any]] = []
    pos_fetch_ok = False
    try:
        from backend_py.engine.angel_engine import angel_engine
        res = angel_engine.get_positions()
        if res.get("success"):
            pos_fetch_ok = True
            pos_list = res.get("positions") or []
            parsed = []
            for p in pos_list:
                tsym = str(p.get("tradingsymbol") or "").upper()
                sym = tsym.replace("-EQ", "")
                if not sym:
                    continue
                net_qty = int(float(p.get("netqty") or 0))
                buy_qty = int(float(p.get("buyqty") or 0))
                sell_qty = int(float(p.get("sellqty") or 0))
                if net_qty == 0 and buy_qty == 0 and sell_qty == 0:
                    continue
                if net_qty < 0 or (net_qty == 0 and sell_qty >= buy_qty and float(p.get("sellavgprice") or 0) > 0):
                    side = "SHORT"
                    ep = float(p.get("sellavgprice") or p.get("buyavgprice") or 0.0)
                    qty = abs(net_qty) if net_qty != 0 else sell_qty
                else:
                    side = "LONG"
                    ep = float(p.get("buyavgprice") or p.get("sellavgprice") or 0.0)
                    qty = abs(net_qty) if net_qty != 0 else buy_qty
                ltp = float(p.get("ltp") or 0.0)
                pnl = float(p.get("pnl") or p.get("unrealised") or 0.0)
                parsed.append({
                    "symbol": sym,
                    "tradingsymbol": tsym,
                    "side": side,
                    "qty": qty,
                    "entry_price": round(ep, 2),
                    "ltp": round(ltp, 2),
                    "pnl": round(pnl, 2),
                    "status": "OPEN" if net_qty != 0 else "CLOSED",
                })
            if parsed:
                q_map = angel_engine.get_quotes([x["symbol"] for x in parsed], max_age_seconds=5.0)
                for row in parsed:
                    sym = row["symbol"]
                    q = q_map.get(sym) or {}
                    ltp = float(q.get("ltp") or row["ltp"] or 0.0)
                    vwap = float(q.get("vwap") or 0.0)
                    row["ltp"] = round(ltp, 2)
                    row["vwap"] = round(vwap, 2) if vwap > 0 else None
                    prev = saved.get(sym, {})
                    vwap_touched = bool(prev.get("vwap_touched"))
                    vwap_touch_time = prev.get("vwap_touch_time")
                    vwap_tg_sent = bool(prev.get("vwap_tg_sent"))
                    entry_above_vwap = prev.get("entry_above_vwap")
                    if entry_above_vwap is None and vwap > 0 and row["entry_price"] > 0:
                        if row["entry_price"] > vwap * 1.0005:
                            entry_above_vwap = True
                        elif row["entry_price"] < vwap * 0.9995:
                            entry_above_vwap = False
                    if not vwap_touched and vwap > 0 and ltp > 0:
                        near_vwap = abs(ltp - vwap) / vwap <= 0.0005
                        if near_vwap:
                            hit = True
                        elif entry_above_vwap is True:
                            hit = ltp <= vwap
                        elif entry_above_vwap is False:
                            hit = ltp >= vwap
                        else:
                            hit = (ltp <= vwap) if row["side"] == "SHORT" else (ltp >= vwap)
                        if hit:
                            vwap_touched = True
                            vwap_touch_time = hhmm
                    if vwap_touched and not vwap_tg_sent and vwap > 0:
                        sent_ok = _send_telegram_message(
                            f"🎯 <b>VWAP TOUCHED (ANGEL TRADE)</b>\n"
                            f"<b>{sym}</b> | {row['side']} x{row['qty']} | Entry ₹{row['entry_price']:.2f}\n"
                            f"LTP: <b>₹{ltp:.2f}</b> | VWAP: <b>₹{vwap:.2f}</b> ({vwap_touch_time or hhmm} IST)"
                        )
                        vwap_tg_sent = bool(sent_ok) or True
                    row["entry_above_vwap"] = entry_above_vwap
                    row["vwap_touched"] = vwap_touched
                    row["vwap_touch_time"] = vwap_touch_time
                    row["vwap_tg_sent"] = vwap_tg_sent
                    if vwap_touched and vwap > 0:
                        row["vwap_alert_msg"] = f"{sym} ({row['side']}) touched VWAP ₹{vwap:.2f} at {vwap_touch_time or hhmm} IST"
                    trades.append(row)
    except Exception:
        trades = list(saved.values())

    if not pos_fetch_ok and not trades and saved:
        trades = list(saved.values())
    _TAKEN_TRADES_CACHE.update({"ts": now_t, "date": today_str, "trades": trades})
    try:
        _TAKEN_TRADES_PATH.write_text(json.dumps({"date": today_str, "trades": trades}, indent=2), encoding="utf-8")
    except Exception:
        pass
    return trades


def _rule_f_rows(today_only: Optional[str] = None) -> List[Dict[str, Any]]:
    """Flash News Rule F calls as Strategy History rows.

    Rule F keeps its own call book in data/news/flash_rule_f_state.json and its own
    scanner loop. It was never written into the tracker history file, so the strategy
    had no row in Strategy History, no filter pill and no leaderboard entry.
    """
    try:
        from backend_py.engine import news_flash_rule_f as _rf
        snap = _rf.get_state_snapshot()
    except Exception:
        return []
    rows: List[Dict[str, Any]] = []
    snap_at = snap.get("updatedAt")
    for c in snap.get("calls") or []:
        sym = str(c.get("symbol") or "").strip().upper()
        try:
            entry = float(c.get("entry") or 0.0)
        except Exception:
            entry = 0.0
        if not sym or entry <= 0:
            continue
        date_s = str(c.get("date") or "")
        if today_only and date_s != today_only:
            continue
        raw_status = str(c.get("status") or "OPEN").upper()
        exit_reason = str(c.get("exitReason") or "")
        if raw_status == "TP_HIT" and exit_reason.startswith("TP"):
            # Tracker closed-status vocabulary uses TARGET for a take-profit exit.
            status = "TARGET"
        elif raw_status == "OPEN":
            status = "OPEN"
        else:
            status = "CLOSED"
        ret = float(c.get("returnPct") or 0.0)
        ltp = float(c.get("ltp") or entry)
        title = str(c.get("title") or "")
        reason = (f"{c.get('kind') or 'CORPORATE_FILING'}: {title[:170]} | "
                  f"pMove {c.get('pMove')} bear {c.get('bear')} pBig {c.get('pBig')} "
                  f"rvol {c.get('rvol')} dayRet {c.get('dayRet')}")
        if exit_reason:
            reason += f" | exit {exit_reason}"
        rows.append({
            "id": c.get("id") or f"{date_s}_rule_f_{sym}",
            "date": date_s,
            "time": c.get("time") or str(c.get("entryAt") or "")[11:16],
            "created_at": c.get("entryAt") or c.get("createdAt"),
            "symbol": sym,
            "strategy_id": "news_flash_rule_f",
            "strategy_name": "Flash News — Rule F",
            "category": "Intraday",
            "side": "SHORT",
            "entry_price": round(entry, 2),
            "stop_loss": None,
            "target_price": round(float(c.get("target") or 0.0), 2) or None,
            "exit_price": c.get("exitPrice"),
            "exit_time": c.get("exitTime"),
            "status": status,
            "ltp": round(ltp, 2),
            "ltp_source": "angelone",
            "last_ltp_at": snap_at if status == "OPEN" else None,
            "return_pct": round(ret, 3),
            "net_pnl": round(ret * 1000.0, 2),
            "reason": reason,
            "catalyst_tag": "News",
            "rvol": c.get("rvol"),
            "is_fno": False,
            "source": "NSE_EXCHANGE",
        })
    return rows


def get_strategy_history_report(strategy_id: Optional[str] = None) -> Dict[str, Any]:
    with _LOCK:
        hist = _load_history()
    calls = [
        c for c in hist.get("calls", [])
        if str(c.get("category") or "").lower() in ("intraday", "scalping")
        and not str(c.get("strategy_id") or "").startswith("swing_lab_")
    ]
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    if now.weekday() < 5 and "09:08" <= hhmm <= "09:25":
        _maybe_seed_preopen_today(now.strftime("%Y-%m-%d"), hhmm)
        with _LOCK:
            calls = _load_history().get("calls", [])
    calls.extend(_rule_f_rows())
    if now.weekday() < 5 and "09:15" <= hhmm <= "15:35":
        # Today only. Refreshing every OPEN row ever stored meant hundreds of symbols on
        # each poll, which took seconds and is why the page felt minutes behind.
        _today_rows = [c for c in calls if c.get("date") == now.strftime("%Y-%m-%d")]
        _refresh_open_ltps_live(_today_rows)
        _attach_live_footprint(_today_rows)
    today_str = now.strftime("%Y-%m-%d")
    start_str = hist.get("tracking_start_date") or today_str
    try:
        d0 = datetime.date.fromisoformat(start_str)
        days_elapsed = max(1, (now.date() - d0).days + 1)
    except Exception:
        days_elapsed = 1

    filtered = [c for c in calls if not strategy_id or c.get("strategy_id") == strategy_id]
    for c in filtered:
        if not c.get("index_tag") and c.get("symbol"):
            c["index_tag"] = _get_index_bucket(c["symbol"])
        if c.get("strategy_id") == "intraday_preopen_dip_buy":
            ep_v = float(c.get("entry_price") or 0.0)
            ltp_v = float(c.get("ltp") or ep_v)
            base_v = float(c.get("day_open") or 0.0) or ep_v
            if base_v > 0:
                c["move_since_open_pct"] = round((ltp_v - base_v) / base_v * 100.0, 2)
    today_calls = [c for c in filtered if c.get("date") == today_str]
    eval_pool = filtered
    wins = [c for c in eval_pool if float(c.get("return_pct", 0)) > 0.25]
    losses = [c for c in eval_pool if float(c.get("return_pct", 0)) <= 0.25]
    gw = sum(float(c.get("net_pnl", 0)) for c in wins)
    gl = abs(sum(float(c.get("net_pnl", 0)) for c in losses))

    # THE CALLS CARRY THE SAME RANK AS THE BOARD. A call row reading "1st Multi-Factor" while
    # the leaderboard numbers that same strategy 3rd is two answers to one question.
    board = _build_leaderboard(calls, today_str)
    _ranked_names = {r["strategy_id"]: r["strategy_name"] for r in board}
    for _c in filtered:
        _nm = _ranked_names.get(str(_c.get("strategy_id")))
        if _nm:
            _c["strategy_name"] = _nm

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
        "leaderboard": board,
        "taken_trades": _get_angel_taken_trades(today_str, hhmm),
    }


def get_live_snapshot(strategy_id: Optional[str] = None) -> Dict[str, Any]:
    """Today's calls only, re-priced now. The page polls this every second.

    The full report carries 500 history rows and a leaderboard, ~700 KB; at 1 s that is
    bandwidth, not liveness. This returns today's rows (a few KB) and the same summary.
    """
    now = _now_ist()
    today_str = now.strftime("%Y-%m-%d")
    hhmm = now.strftime("%H:%M")
    with _LOCK:
        hist = _load_history()
    calls = [c for c in hist.get("calls", [])
             if c.get("date") == today_str
             and str(c.get("category") or "").lower() in ("intraday", "scalping")
             and not str(c.get("strategy_id") or "").startswith("swing_lab_")
             and (not strategy_id or c.get("strategy_id") == strategy_id)]
    calls.extend(r for r in _rule_f_rows(today_only=today_str)
                 if not strategy_id or strategy_id == "news_flash_rule_f")
    if now.weekday() < 5 and "09:15" <= hhmm <= "15:35":
        _refresh_open_ltps_live(calls)
        _attach_live_footprint(calls)
    for c in calls:
        if not c.get("index_tag") and c.get("symbol"):
            c["index_tag"] = _get_index_bucket(c["symbol"])
        if c.get("strategy_id") == "intraday_preopen_dip_buy":
            ep_v = float(c.get("entry_price") or 0.0)
            ltp_v = float(c.get("ltp") or ep_v)
            base_v = float(c.get("day_open") or 0.0) or ep_v
            if base_v > 0:
                c["move_since_open_pct"] = round((ltp_v - base_v) / base_v * 100.0, 2)

    # Only the fields the table draws. The stored rows carry footprints and long scan
    # notes that tripled the payload for nothing.
    # Every field the table draws must be here. `prev_delta_pct` was missing, so the Delta
    # column read "+36.5% / -" on every 1 s poll while the full report had both numbers.
    live_fields = ("id", "date", "time", "symbol", "strategy_id", "strategy_name", "category",
                   "side", "entry_price", "stop_loss", "initial_stop_loss", "be_triggered",
                   "target_price", "exit_price", "exit_time", "friction", "is_fno", "ltp",
                   "ltp_source", "last_ltp_at", "status", "net_pnl", "return_pct",
                   "move_since_open_pct", "day_open", "gap_pct", "m15_pct", "rvol",
                   "delta_pct", "prev_delta_pct", "delta_shift", "prev_deltas",
                   "buy_vol", "sell_vol", "orderflow_source", "reason",
                   "delta_live_pct", "delta_live_buy", "delta_live_sell", "delta_live_bars",
                   "delta_live_from", "delta_live_to", "delta_live_as_of", "delta_live_src",
                   "fp_1m", "index_tag", "catalyst_tag", "pred_dir", "pred_conf",
                   "vwap", "vwap_touched", "vwap_touch_time")
    slim = [{k: c.get(k) for k in live_fields} for c in calls]
    for c in slim:
        if isinstance(c.get("prev_deltas"), list):
            c["prev_deltas"] = c["prev_deltas"][-6:]
        if isinstance(c.get("reason"), str) and len(c["reason"]) > 400:
            c["reason"] = c["reason"][:400]

    all_calls = [
        c for c in hist.get("calls", [])
        if str(c.get("category") or "").lower() in ("intraday", "scalping")
        and not str(c.get("strategy_id") or "").startswith("swing_lab_")
    ]
    all_calls.extend(_rule_f_rows())
    all_today = [c for c in all_calls if c.get("date") == today_str]
    # The tiles must not move when the page swaps the fast snapshot for the full report. This
    # path used to compute the win rate and profit factor from today's rows only, so the same
    # board read 48.8% / 1.19 on the 1 s poll and 47.5% / 1.0 every 30th tick.
    eval_calls = [c for c in all_calls if not strategy_id or c.get("strategy_id") == strategy_id]
    wins = [c for c in eval_calls if float(c.get("net_pnl", 0)) > 0]
    losses = [c for c in eval_calls if float(c.get("net_pnl", 0)) < 0]
    gw = sum(float(c.get("net_pnl", 0)) for c in wins)
    gl = abs(sum(float(c.get("net_pnl", 0)) for c in losses))
    return {
        "success": True,
        "today_date": today_str,
        "last_scan_at": hist.get("last_scan_at") or _LAST_SCAN_AT,
        "today_calls": list(reversed(slim)),
        "taken_trades": _get_angel_taken_trades(today_str, hhmm),
        "summary": {
            "total_calls": len(all_calls),
            "today_calls": len(all_today),
            "open_calls": sum(1 for c in all_calls if c.get("status") == "OPEN"),
            "closed_calls": sum(1 for c in all_calls if c.get("status") != "OPEN"),
            "win_rate_pct": round(len(wins) / len(eval_calls) * 100.0, 1) if eval_calls else 0.0,
            "profit_factor": round((gw / gl) if gl > 0 else (99.0 if gw > 0 else 0.0), 2),
            "total_net_pnl": round(sum(float(c.get("net_pnl", 0)) for c in all_calls), 2),
        },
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
            _live_bars_thread()
        except Exception:
            pass
        try:
            _live_sweep_fast_thread()
        except Exception:
            pass
        try:
            scan_all_strategies(force=True)
        except Exception as exc:
            print(f"[StrategyLiveTracker] initial scan error: {exc}")

        while True:
            wait = 180
            try:
                now = _now_ist()
                hhmm = now.strftime("%H:%M")
                if now.weekday() < 5 and "09:08" <= hhmm <= "15:35":
                    scan_all_strategies(force=False)
                if now.weekday() < 5 and hhmm >= "09:30" and callable(globals().get("send_930_telegram_report")):
                    globals()["send_930_telegram_report"](force=False)
                if now.weekday() < 5 and hhmm >= "15:30":
                    send_1530_telegram_report(force=False)
                now = _now_ist()
                hhmm = now.strftime("%H:%M")
                if now.weekday() < 5 and ("09:08" <= hhmm < "09:25"):
                    wait = 20
                elif now.weekday() < 5 and ("09:25" <= hhmm <= "15:15"):
                    wait = 30  # a pass every minute through the whole session
                elif now.weekday() < 5 and ("08:40" <= hhmm < "09:45" or "14:58" <= hhmm <= "15:25"):
                    wait = 60
            except Exception as exc:
                print(f"[StrategyLiveTracker] loop error: {exc}")
            time.sleep(wait)

    def _preopen_fast_loop():
        time.sleep(10)
        while True:
            try:
                now = _now_ist()
                hhmm = now.strftime("%H:%M")
                if now.weekday() < 5 and "09:08" <= hhmm <= "15:30":
                    today_str = now.strftime("%Y-%m-%d")
                    with _LOCK:
                        hist = _load_history()
                        calls = [
        c for c in hist.get("calls", [])
        if str(c.get("category") or "").lower() in ("intraday", "scalping")
        and not str(c.get("strategy_id") or "").startswith("swing_lab_")
    ]
                        existing_keys = {(c.get("date"), c.get("strategy_id"), c.get("symbol")) for c in calls}
                    po_calls = _scan_preopen_dip_strategy(today_str, existing_keys)
                    if po_calls:
                        with _LOCK:
                            hist = _load_history()
                            calls = [
        c for c in hist.get("calls", [])
        if str(c.get("category") or "").lower() in ("intraday", "scalping")
        and not str(c.get("strategy_id") or "").startswith("swing_lab_")
    ]
                            seen_ids = {c.get("id") for c in calls}
                            added = False
                            for nc in po_calls:
                                if nc["id"] not in seen_ids:
                                    calls.append(nc)
                                    seen_ids.add(nc["id"])
                                    added = True
                            if added:
                                hist["calls"] = calls
                                hist["last_scan_at"] = now.strftime("%Y-%m-%d %H:%M:%S IST")
                                _save_history(hist)
            except Exception as exc:
                print(f"[StrategyLiveTracker] preopen fast loop error: {exc}")
            time.sleep(20 if "09:12" <= _now_ist().strftime("%H:%M") <= "09:45" else 60)

    def _flash_news_fast_loop():
        # News Flash 30m needs the filing when it lands, not on the 30 s scan pass. The news
        # service's fast reader (1 s NSE poll) keeps live_wire_items fresh; this loop scans
        # every 1 s during 09:30-14:45 IST and saves a call within ~1 s of the headline.
        time.sleep(12)
        day = None
        keys = set()
        while True:
            try:
                now = _now_ist()
                hhmm = now.strftime("%H:%M")
                today_str = now.strftime("%Y-%m-%d")
                if now.weekday() < 5 and "09:30" <= hhmm <= "14:45":
                    if day != today_str:
                        day = today_str
                        with _LOCK:
                            hist = _load_history()
                            keys = {(c.get("date"), c.get("strategy_id"), c.get("symbol"))
                                    for c in hist.get("calls", [])
                                    if c.get("strategy_id") == _NEWS_FLASH_SID}
                    new_calls = _scan_news_flash_30m_strategy(today_str, keys)
                    if new_calls:
                        with _LOCK:
                            hist = _load_history()
                            calls = [
        c for c in hist.get("calls", [])
        if str(c.get("category") or "").lower() in ("intraday", "scalping")
        and not str(c.get("strategy_id") or "").startswith("swing_lab_")
    ]
                            seen_ids = {c.get("id") for c in calls}
                            added = False
                            for nc in new_calls:
                                if nc["id"] not in seen_ids:
                                    calls.append(nc)
                                    seen_ids.add(nc["id"])
                                    added = True
                            if added:
                                hist["calls"] = calls
                                hist["last_scan_at"] = now.strftime("%Y-%m-%d %H:%M:%S IST")
                                _save_history(hist)
                    time.sleep(1.0)
                else:
                    time.sleep(10.0)
            except Exception as exc:
                print(f"[StrategyLiveTracker] news flash fast loop error: {exc}")
                time.sleep(2.0)

    t = threading.Thread(target=_loop, daemon=True, name="strategy-live-tracker-loop")
    t.start()
    t_po = threading.Thread(target=_preopen_fast_loop, daemon=True, name="strategy-preopen-fast-loop")
    t_po.start()
    t_fn = threading.Thread(target=_flash_news_fast_loop, daemon=True, name="strategy-flash-news-fast-loop")
    t_fn.start()
    try:
        from backend_py.engine import news_flash_rule_f
        news_flash_rule_f.start_background()
    except Exception as exc:
        print(f"[StrategyLiveTracker] flash rule F start error: {exc}")
