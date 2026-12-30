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
import heapq
import json
import math
import os
import random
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
PAUSE_FLAG_PATH = ROOT_DIR / "data" / "strategies_paused.flag"
SWING_PAUSE_FLAG_PATH = ROOT_DIR / "data" / "swing_paused.flag"


def is_strategies_paused() -> bool:
    return PAUSE_FLAG_PATH.exists()


def is_swing_paused() -> bool:
    return SWING_PAUSE_FLAG_PATH.exists()


def _is_swing_strategy_id(strategy_id: str, category: str = "") -> bool:
    sid = str(strategy_id or "")
    cat = str(category or "").lower()
    return (
        sid.startswith("swing_")
        or sid in LIVE_SWING_IDS
        or sid == "orderflow_pocket_pivot_swing"
        or "swing" in cat
    )


def set_strategies_paused(paused: bool) -> Dict[str, Any]:
    global _LAST_STATUS
    if paused:
        PAUSE_FLAG_PATH.parent.mkdir(parents=True, exist_ok=True)
        PAUSE_FLAG_PATH.write_text(f"paused_at={_now_ist().isoformat()}\n", encoding="utf-8")
        _LAST_STATUS = "paused"
    else:
        if PAUSE_FLAG_PATH.exists():
            PAUSE_FLAG_PATH.unlink()
        _LAST_STATUS = "idle"
    return {"success": True, "paused": is_strategies_paused(), "status": _LAST_STATUS}

MIS_COST = 0.0006       # 0.06% round-trip MIS intraday friction
DELIVERY_COST = 0.0028  # 0.28% round-trip NSE delivery friction
CAP_PER_TRADE = 100000.0
LIVE_SWING_IDS = ("swing_chartink_bo_hold15", "swing_chartink_bo_hold20",
                  "swing_52w_low_spring_h15_rv15", "swing_52w_low_spring_h20")

# NIFTY expiry-day long ATM straddle (paper trade on real NSE option-chain quotes).
EXPIRY_STRADDLE_ID = "intraday_nifty_expiry_straddle"
EXPIRY_STRADDLE_SYMBOL = "NIFTY-STRADDLE"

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
    "intraday_5m_sweep_reclaim_125r": "5M LIQUIDITY SWEEP (70%W · 2xRVOL · 1.25R)",
    "intraday_15m_ssrn_climax_exhaust": "SSRN CLIMAX EXHAUSTION (3xRVOL · 2G · 1.5R)",
    "intraday_15m_pure_gapup_sweep": "PURE + GAP-UP FADE (70%W · 2xRVOL · 2.0R)",
    "intraday_15m_tlq_sweep_short": "TLQ TRENDLINE SWEEP (65%W · 2xRVOL · 1.5R)",
    "intraday_15m_insideday_sweep": "INSIDE-DAY SWEEP (65%W · 2xRVOL · 1.5R)",
    "intraday_15m_roundnum_sweep": "ROUND-NUMBER SWEEP (65%W · 2xRVOL · 1.5R)",
    "intraday_15m_orb15_sweep": "ORB15 HIGH SWEEP (65%W · 2xRVOL · 1.5R)",
    "big_trader_connors_rsi2_le2": "BIG TRADER · CONNORS RSI-2 ≤ 2 (ULTRA-STRICT)",
    "big_trader_connors_rsi2_le5_sma50": "BIG TRADER · CONNORS RSI-2 ≤ 5 + >SMA50 (STRICT)",
    "t5_0945_redbar_sl25": "BOOM · TOP 5 GAINERS RED BAR FADE (09:45 · SL 2.5%)",
    "t10_0945_below_vwap_sl25": "BOOM · TOP 10 GAINERS <VWAP FADE (09:45 · SL 2.5%)",
    "t10_0945_redbar_sl20": "BOOM · TOP 10 GAINERS RED BAR FADE (09:45 · SL 2.0%)",
    "top10_gain_redbar_s": "TOP 10 GAINERS RED BAR FADE (09:45)",
    "t10_1000_redbar_sl25": "BOOM · TOP 10 GAINERS RED BAR FADE (10:00 · SL 2.5%)",
    "t15_0945_redbar_sl25": "BOOM · TOP 15 GAINERS RED BAR FADE (09:45 · SL 2.5%)",
    "top5_gain_0930_fade_s": "TOP 5 GAINERS FADE (09:30)",
    "intraday_15m_sweep_v9": "LIQUIDITY SWEEP V9 (3D)",
    "intraday_fno_gapdn_bounce": "F&O GAP-DOWN BOUNCE",
    "intraday_gappey_5m_orb": "GAPPEY (5M ORB)",
    "intraday_nifty_expiry_straddle": "NIFTY EXPIRY STRADDLE",
    "swing_chartink_bo_hold15": "CHARTINK BO (15D HOLD)",
    "swing_chartink_bo_hold20": "CHARTINK BO (20D HOLD)",
    "swing_52w_low_spring_h15_rv15": "52W LOW SPRING (15D · RV1.5)",
    "swing_52w_low_spring_h20": "52W LOW SPRING (20D HOLD)",
    "ssrn_fake_breakout_v2": "OLD BREAKOUT V2 (FAKE BREAKOUT)",
    "ssrn_fake_breakout_v2_new": "FAKE BREAKOUT V2 NEW",
    "intraday_15m_ssrn_delta_flip_pdh": "SSRN DELTA-FLIP PDH",
    "intraday_preopen_gap_914": "PRE-OPEN GAP 9:14",
    "pre40_top10_base_fade": "PRE40 TOP-10 FADE (2-10%)",
    "pre40_top10_gap_gt35_fade": "PRE40 GAP >=3.5% FADE",
    "pre40_top10_c2_counter_ma20": "PRE40 COUNTER-MA20 FADE",
    "pre40_top10_c1_2day_exhaust": "PRE40 2-DAY EXHAUST FADE",
    "pre40_top10_c3_rsi3_extreme": "PRE40 RSI(3) EXTREME FADE",
    "intraday_gap_go_aligned": "GAP-GO ALIGNED",
    "news_live": "NEWS LIVE",
    "news_live_mid": "NEWS RVOL 2.0",
    "news_live_strict": "NEWS STRICT",
    "news_driven_gap_ups": "NEWS GAP-UPS (REV)",
}


TG_PREFS_PATH = HISTORY_PATH.parent / "strategy_tg_prefs.json"


def get_strategy_tg_prefs() -> Dict[str, bool]:
    """Return {strategy_id: enabled} for Telegram alerts (default True)."""
    try:
        if TG_PREFS_PATH.exists():
            raw = json.loads(TG_PREFS_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return {str(k): bool(v) for k, v in raw.items()}
    except Exception:
        pass
    return {}


def is_strategy_tg_enabled(strategy_id: Optional[str]) -> bool:
    if not strategy_id:
        return True
    return bool(get_strategy_tg_prefs().get(str(strategy_id), True))


def set_strategy_tg_pref(strategy_id: str, enabled: bool) -> Dict[str, Any]:
    prefs = get_strategy_tg_prefs()
    prefs[str(strategy_id)] = bool(enabled)
    try:
        TG_PREFS_PATH.parent.mkdir(parents=True, exist_ok=True)
        TG_PREFS_PATH.write_text(json.dumps(prefs, indent=2), encoding="utf-8")
    except Exception as exc:
        print(f"[StrategyLiveTracker] tg_prefs save error: {exc}")
    return {"success": True, "strategy_id": str(strategy_id), "enabled": bool(enabled), "tg_prefs": prefs}


def _notify_call_telegram(nc: Dict[str, Any], hhmm: str) -> bool:
    """Send the live Telegram alert for one new call. Sets tg_notified on success."""
    if nc.get("strategy_id") not in _TG_TITLES or nc.get("tg_notified"):
        return False
    if not is_strategy_tg_enabled(nc.get("strategy_id")):
        return False
    if not ("09:15" <= hhmm <= "15:25"):
        return False
    sid = str(nc.get("strategy_id") or "")
    is_swing_or_news = (
        sid.startswith("swing_")
        or sid.startswith("news_")
        or str(nc.get("category") or "").lower() == "swing"
    )
    has_all_vals = bool(nc.get("reason")) and (
        is_swing_or_news
        or (
            nc.get("delta_pct") is not None
            and nc.get("prev_delta_pct") is not None
            and float(nc.get("rvol") or 0) > 0
        )
    )
    if not has_all_vals:
        return False
    seg = "Swing Delivery" if str(nc.get("category") or "").lower() == "swing" else ("F&O" if nc.get("is_fno") else "MIS Cash")
    side_s = nc.get("side", "SHORT")
    cur_d = float(nc.get("delta_pct") or 0.0)
    prev_d = float(nc.get("prev_delta_pct") or 0.0)
    d_shift = float(nc.get("delta_shift", round(cur_d - prev_d, 1)))
    bv = int(round(float(nc.get("buy_vol") or 0)))
    sv = int(round(float(nc.get("sell_vol") or 0)))
    is_aligned = (cur_d < 0 or d_shift <= -10.0) if side_s == "SHORT" else (cur_d > 0 or d_shift >= 10.0)
    delta_tag = "\u2705 Delta Confirmed" if is_aligned else "\u26a0\ufe0f Delta Divergent"
    of_src = "SNAP_QUOTE Bid/Ask" if nc.get("orderflow_source") == "GENUINE_BID_ASK_SNAP_QUOTE" else "1m OHLCV Est."
    import html as _html
    title_lbl = _TG_TITLES.get(sid, "LIVE CALL")
    safe_reason = _html.escape(str(nc.get("reason") or ""))
    tgt_txt = (f"\u20b9{nc['target_price']}" if nc.get("target_price") is not None
               else "Exit 15:15 (no fixed target)")
    extra_lines = ""
    if nc.get("delta_pct") is not None and nc.get("prev_delta_pct") is not None:
        extra_lines = (
            f"<b>Delta Check:</b> {delta_tag} (Sweep <b>{cur_d:+.1f}%</b> vs Prev1 <b>{prev_d:+.1f}%</b> | Shift <b>{d_shift:+.1f}%</b>)\n"
            f"<b>Vol &amp; Flow:</b> Buy {bv:,} vs Sell {sv:,} | RVOL <b>{nc.get('rvol', 0)}x</b> [{of_src}]\n"
        )
    elif float(nc.get("rvol") or 0) > 0:
        extra_lines = f"<b>RVOL:</b> <b>{nc.get('rvol', 0)}x</b>\n"
    msg = (
        f"\U0001f3af <b>{title_lbl} \u2014 LIVE CALL</b>\n"
        f"<b>{nc['symbol']}</b> ({seg}) | <b>{side_s}</b> @ {nc['time']} IST\n"
        f"Entry: \u20b9{nc['entry_price']} | SL: \u20b9{nc['stop_loss']} | Target: {tgt_txt}\n"
        f"{extra_lines}"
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
        from backend_py.engine.live_data_router import get_live_quote as _router_live_quote
        nq = _router_live_quote("NIFTY") or {}
        nifty_pct = float(nq.get("changePct") or nq.get("pChange") or nq.get("changePercent") or 0.0)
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
    # Atomic write: a kill during a plain write_text() left the file empty and wiped
    # all history on the next restart. Write a temp file, then replace the target.
    _tmp = HISTORY_PATH.with_suffix(".json.tmp")
    _tmp.write_text(json.dumps(_out, indent=2), encoding="utf-8")
    import os as _os
    _os.replace(_tmp, HISTORY_PATH)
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
# 29 Dec 2026 (user request): ONLY the strategy cards shown on the Strategy History strip are
# live. Everything else stays off, including Liquidity Sweep V8 and the old sweep/SSRN rows.
WANTED_LIVE_STRATEGY_IDS = frozenset({
    # Pre-open
    "intraday_preopen_gap_914", "intraday_fno_gapdn_bounce", "intraday_gappey_5m_orb",
    "pre40_top10_base_fade", "pre40_top10_gap_gt35_fade",
    "pre40_top10_c2_counter_ma20",
    "intraday_15m_pdh_red_sweep", "intraday_15m_ssrn_delta_flip_pdh", "intraday_15m_sweep_v6",
    "ssrn_fake_breakout_v2",
    "intraday_nifty_expiry_straddle", "news_driven_gap_ups",
    # Liquidity sweeps shown on the strip (all marginal/failed 580d strategies retired)
    "intraday_15m_insideday_sweep", "intraday_15m_roundnum_sweep", "intraday_15m_orb15_sweep",
    "intraday_15m_ssrn_climax_exhaust", "intraday_15m_pure_gapup_sweep",
    "intraday_15m_tlq_sweep_short", "intraday_5m_sweep_reclaim_125r", "intraday_15m_sweep_v9",
    # Others
    "news_live", "news_live_mid", "news_live_strict",
    # Swing
    "swing_52w_low_spring_h15_rv15", "swing_52w_low_spring_h20", "swing_chartink_bo_hold20",
    # Big Trader Swing (Ultra-Strict / Strict only)
    "big_trader_connors_rsi2_le2", "big_trader_connors_rsi2_le5_sma50",
    # Top Gainers Fade (Verified High-Volume Intraday BOOM Winners)
    "t5_0945_redbar_sl25", "t10_0945_below_vwap_sl25", "t10_0945_redbar_sl20",
    "top10_gain_redbar_s", "t10_1000_redbar_sl25", "t15_0945_redbar_sl25",
    "top5_gain_0930_fade_s",
})
RETIRED_STRATEGY_IDS: set = {
    "intraday_15m_pdh_sweep_short", "intraday_pdh_pdl_sweep_v3", "intraday_15m_pdh_sweep_v2_new",
    "intraday_15m_pdh_sweep_v3_new", "intraday_liquidity_sweep_v2",
    "pre40_top10_c1_2day_exhaust", "pre40_top10_c3_rsi3_extreme",
    "intraday_gap_go_aligned", "intraday_5m_pdh_sweep_short", "intraday_15m_sweep_v4",
    "intraday_5m_sweep_v7", "intraday_15m_sweep_v8",
    "intraday_15m_sweep_v9_nf", "intraday_5m_sweep_v10", "intraday_5m_sweep_v10_nf",
    "intraday_1m_sweep_v11", "intraday_v1_3d_sweep", "intraday_v1_5d_sweep", "intraday_v1_7d_sweep",
    "intraday_v1_10d_sweep", "intraday_v1_14d_sweep", "intraday_v1_15d_sweep", "intraday_v1_20d_sweep",
    "intraday_v1_22d_sweep", "intraday_v1_30d_sweep", "intraday_v1_60d_sweep",
    "intraday_v3_3d_delta_flip", "intraday_v3_5d_delta_flip", "intraday_v3_20d_delta_flip",
    "intraday_eql_30d_sweep", "intraday_eql_60d_sweep", "intraday_ict_rvol_delta_15m",
    "intraday_eqh_2d_sweep", "intraday_eqh_3d_sweep",
    "intraday_eqh_15d_sweep", "intraday_eqh_10d_unbroken_sweep", "intraday_pdh_orb_ds_1000",
    "intraday_mtf_20d_sweep", "intraday_fvg_morning_short", "intraday_15m_smc5_pdh_cvd",
    "intraday_15m_pure_liq_sweep", "intraday_pdh_orb_ds_0930",
    "intraday_15m_c3_pdh_vwap_d10", "intraday_15m_c4_pdh_vwap", "intraday_15m_c5_pdh_red_vwap",
    "intraday_15m_c7_pdh_h3_vwap", "intraday_of2_pdh_vah_vwap",
    "swing_chartink_short_term_breakout", "swing_chartink_bo_hold15", "news_flash_rule_f",
    "news_flash_30m", "flash_news_catalysts", "ssrn_fake_breakout_v2_new",
    "intraday_15m_pdl_sweep_of", "orderflow_pocket_pivot_swing",
    "swing_lab_vcp", "swing_lab_52w_high", "swing_lab_earnings_gap", "swing_lab_bull_flag",
    "swing_lab_3_down_days", "swing_lab_adx_dip",
}

# Paper-only rows (27 Dec 2026): shown in Strategy History with their backtest numbers only.
# No live scanner emits calls for these ids. They are kept for study, not for live trading.
PAPER_ONLY_STRATEGY_IDS = set()


def _strategy_meta_map() -> Dict[str, Dict[str, Any]]:
    """Canonical display metadata for Liquidity Sweep V1, 1 Hour Breakout V2, and all SAVED_CUSTOM_SCANNERS."""
    meta: Dict[str, Dict[str, Any]] = {
        "intraday_15m_pdh_sweep_short": {
            "id": "intraday_15m_pdh_sweep_short",
            "name": "Old Liquidity Sweep V1 (15m)",
            "subtitle": "15m Sector/Index + 5m Delta Aligned Sweep (09:15–14:45, Wick >= 70%, RVOL >= 2.0x, stop risk >= 1.0%, 2.0R Min 1.0%, 15:15 EOD)",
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
            "subtitle": "5m Sector/Index + Order-Flow Delta Aligned Sweep (09:30–14:45, Wick >= 55%, RVOL >= 2.0x, stop risk >= 1.0%, 2.0R Min 1.0%, 15:00 EOD)",
            "category": "Intraday",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.020,
        },
        "intraday_pdh_pdl_sweep_v3": {
            "id": "intraday_pdh_pdl_sweep_v3",
            "name": "Old Liquidity Sweep Base",
            "subtitle": "Original Base (09:30–14:45, Wick >= 50%, RVOL >= 2.0x, stop risk >= 1.0%, 2.0R Target, 15:15 EOD)",
            "category": "Intraday",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.020,
        },
        "intraday_15m_pdh_sweep_v2_new": {
            "id": "intraday_15m_pdh_sweep_v2_new",
            "name": "Liquidity Sweep V2 New",
            "subtitle": "SSRN Morning PDH/PDL Exhaustion (09:30–11:30): Wick >= 70% + Directional Close + RVOL >= 2.0x + stop risk >= 1.0% + 5m Delta Aligned | 0.5 ATR SL, 1.5R Target",
            "category": "Intraday",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.015,
        },
        "intraday_15m_sweep_v4": {
            "id": "intraday_15m_sweep_v4",
            "name": "Liquidity Sweep V4 (New Filter)",
            "subtitle": "SHORT only (15m, Fresh PDH/ORB): PDH (if untouched in 09:15-09:30) + 15m ORB High sweep, 09:30–14:45, Wick >= 65%, RVOL >= 2.0x, stop risk >= 1.0%, 1m confirm | 0.5 ATR SL, 1.5R Target, 15:15 EOD",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.015,
        },
        "intraday_5m_sweep_reclaim_125r": {
            "id": "intraday_5m_sweep_reclaim_125r",
            "name": "5m Liquidity Sweep (70%W · 2xRVOL · 1.25R)",
            "subtitle": "SHORT only (5m, 09:30–11:30, 3-bar reclaim): Fresh poke above PDH reclaimed red (< PDH) within <= 3 bars, combined wick >= 70%, pierce >= 0.15 ATR5, max bar RVOL 2.0x–20.0x, Breadth <= 55% UP, Prior Day <= +1.5% | 0.75 ATR5 SL, 1.25R Target, 15:25 EOD (Fyers 30D 220 F&O: n=24, 1.20/d, WR 58.3%, PF 1.28, E(R) +0.174)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.0125,
        },
        "intraday_15m_ssrn_climax_exhaust": {
            "id": "intraday_15m_ssrn_climax_exhaust",
            "name": "SSRN Climax Exhaustion (3xRVOL · 2G · 1.5R)",
            "subtitle": "SHORT only (15m, 09:30–11:30, 998 NSE): Fresh PDH sweep after >= 2 consecutive prior green 15m bars, Volume Climax RVOL 3.0x–20.0x, Wick >= 65%, Pierce >= 0.25 ATR15, Breadth <= 55% UP, Prior Day <= +1.5%, 1m red confirm | 0.5 ATR15 SL, 1.50R Target, 15:25 EOD (138d: n=77, 0.56/d, WR 61.0%, PF 1.75, TR 2.25, OOS 1.53, DD 4.4R)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.015,
        },
        "intraday_15m_pure_gapup_sweep": {
            "id": "intraday_15m_pure_gapup_sweep",
            "name": "Pure + Gap-Up Fade (70%W · 2xRVOL · 2.0R)",
            "subtitle": "SHORT only (15m, 09:30–11:30, 1031 NSE): Gap-Up Open (> Prior Close) + Fresh PDH sweep, Wick >= 70%, Pierce >= 0.15 ATR15, RVOL 2.0x–20.0x, Breadth <= 55% UP, Prior Day <= +1.5%, 1m red confirm | 0.5 ATR15 SL, 2.00R Target, 15:25 EOD (704d: n=358, 0.51/d, WR 57.5%, PF 1.46, stress 1.27, TR 1.54, OOS 1.39, +58.2R)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.020,
        },
        "intraday_15m_tlq_sweep_short": {
            "id": "intraday_15m_tlq_sweep_short",
            "name": "TLQ Trendline Sweep (65%W · 2xRVOL · 1.5R)",
            "subtitle": "SHORT only (15m, 09:30–11:15, 1031 NSE): Smooth descending lower-highs trendline (D-3 > D-2 > D-1, drop <= 6%), Fresh sweep above D-1 high closing back below, Wick >= 65%, RVOL 2.0x–20.0x, Breadth <= 55% UP, Prior Day <= +1.5%, 1m red confirm | 0.5 ATR15 SL, 1.50R Target, 15:25 EOD (704d: n=292, 0.41/d, WR 55.5%, PF 1.46, stress 1.25, TR 1.57, OOS 1.35, +47.8R)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.015,
        },
        "intraday_15m_insideday_sweep": {
            "id": "intraday_15m_insideday_sweep",
            "name": "Inside-Day Sweep (65%W · 2xRVOL · 1.5R)",
            "subtitle": "SHORT only (15m, 09:30–11:30, 1031 NSE): Prior day was an Inside Day (D-1H < D-2H & D-1L > D-2L), Fresh sweep above PDH closing back below, Wick >= 65%, Pierce >= 0.15 ATR15, RVOL 2.0x–20.0x, Breadth <= 55% UP, Prior Day <= +1.5%, 1m red confirm | 0.5 ATR15 SL, 1.50R Target, 15:25 EOD (704d: n=175, 0.25/d, WR 58.3%, PF 1.63, stress 1.40, TR 1.65, OOS 1.60, +36.6R, DD 6.3R)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.015,
        },
        "intraday_15m_roundnum_sweep": {
            "id": "intraday_15m_roundnum_sweep",
            "name": "Round-Number Sweep (65%W · 2xRVOL · 1.5R)",
            "subtitle": "SHORT only (15m, 09:30–11:30, 1031 NSE): Psychological round-number sweep (Rs 10/50/100/500/1000 step), Fresh sweep above level closing back below, Wick >= 65%, Pierce >= 0.15 ATR15, RVOL 2.0x–20.0x, Breadth <= 55% UP, Prior Day <= +1.5%, 1m red confirm | 0.5 ATR15 SL, 1.50R Target, 15:25 EOD (704d: n=257, 0.37/d, WR 58.0%, PF 1.55, stress 1.35, TR 1.29, OOS 1.82, +47.8R, DD 7.4R)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.015,
        },
        "intraday_15m_orb15_sweep": {
            "id": "intraday_15m_orb15_sweep",
            "name": "ORB15 High Sweep (65%W · 2xRVOL · 1.5R)",
            "subtitle": "SHORT only (15m, 09:45–11:30, 1031 NSE): Standalone 15m Opening Range High sweep (no PDH required), Fresh sweep above ORB15 High closing back below, Wick >= 65%, Pierce >= 0.15 ATR15, RVOL 2.0x–20.0x, Breadth <= 55% UP, Prior Day <= +1.5%, 1m red confirm | 0.5 ATR15 SL, 1.50R Target, 15:25 EOD (704d: n=1137, 1.62/d, WR 57.3%, PF 1.51, stress 1.28, TR 1.50, OOS 1.52, +205.2R, DD 11.7R)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.015,
        },
        "big_trader_connors_rsi2_le2": {
            "id": "big_trader_connors_rsi2_le2",
            "name": "Big Trader · Connors RSI-2 ≤ 2 (Ultra-Strict)",
            "subtitle": "LONG Swing (Daily, 770 NSE): Close > SMA200 + Wilder RSI(2) <= 2.0 -> Buy next-day open, exit Close > SMA5 or 10d time stop | 0.28% delivery cost (579d: n=448, ~3.9/wk, WR 67.0%, PF 2.11, TR 1.27, OOS 2.19, Avg +0.974%/trade)",
            "category": "Swing",
            "side": "LONG",
            "friction": 0.0028,
            "sl_pct": 0.08,
            "tgt_pct": 0.0,
        },
        "big_trader_connors_rsi2_le5_sma50": {
            "id": "big_trader_connors_rsi2_le5_sma50",
            "name": "Big Trader · Connors RSI-2 ≤ 5 + >SMA50 (Strict)",
            "subtitle": "LONG Swing (Daily, 770 NSE): Close > SMA50 > SMA200 + Wilder RSI(2) <= 5.0 -> Buy next-day open, exit Close > SMA5 or 10d time stop | 0.28% delivery cost (579d: n=605, ~5.2/wk, WR 67.1%, PF 1.96, TR 1.68, OOS 1.99, Avg +0.941%/trade)",
            "category": "Swing",
            "side": "LONG",
            "friction": 0.0028,
            "sl_pct": 0.08,
            "tgt_pct": 0.0,
        },
        "t5_0945_redbar_sl25": {
            "id": "t5_0945_redbar_sl25",
            "name": "BOOM · Top 5 Gainers Red Bar Fade (09:45)",
            "subtitle": "SHORT Intraday (15m, 995 NSE): At 09:45 IST SHORT Top 5 gainers whose 09:30–09:45 bar closed RED | 2.5% SL, 15:15 EOD, 0.12% cost (578d: n=375, 0.65/d, WR 51.7%, PF 1.53, TR 1.69, OOS 1.49, Avg +0.584%, +87.6R, DD 14.9R)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": 0.0012,
            "sl_pct": 0.025,
            "tgt_pct": 0.0,
        },
        "t10_0945_below_vwap_sl25": {
            "id": "t10_0945_below_vwap_sl25",
            "name": "BOOM · Top 10 Gainers <VWAP Fade (09:45)",
            "subtitle": "SHORT Intraday (15m, 995 NSE): At 09:45 IST SHORT Top 10 gainers closing BELOW VWAP | 2.5% SL, 15:15 EOD, 0.12% cost (578d: n=620, 1.07/d, WR 50.2%, PF 1.39, TR 1.63, OOS 1.35, Avg +0.421%, +104.4R, DD 15.7R)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": 0.0012,
            "sl_pct": 0.025,
            "tgt_pct": 0.0,
        },
        "t10_0945_redbar_sl20": {
            "id": "t10_0945_redbar_sl20",
            "name": "BOOM · Top 10 Gainers Red Bar Fade (09:45 · SL 2.0%)",
            "subtitle": "SHORT Intraday (15m, 995 NSE): At 09:45 IST SHORT Top 10 gainers whose 09:30–09:45 bar closed RED | 2.0% SL, 15:15 EOD, 0.12% cost (578d: n=747, 1.29/d, WR 45.1%, PF 1.29, TR 1.28, OOS 1.30, Avg +0.302%, +112.8R, DD 25.7R)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": 0.0012,
            "sl_pct": 0.020,
            "tgt_pct": 0.0,
        },
        "t10_1000_redbar_sl25": {
            "id": "t10_1000_redbar_sl25",
            "name": "BOOM · Top 10 Gainers Red Bar Fade (10:00)",
            "subtitle": "SHORT Intraday (15m, 995 NSE): At 10:00 IST SHORT Top 10 gainers whose 09:45–10:00 bar closed RED | 2.5% SL, 15:15 EOD, 0.12% cost (578d: n=909, 1.57/d, WR 50.1%, PF 1.25, TR 1.74, OOS 1.17, Avg +0.266%, +96.6R, DD 19.5R)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": 0.0012,
            "sl_pct": 0.025,
            "tgt_pct": 0.0,
        },
        "t15_0945_redbar_sl25": {
            "id": "t15_0945_redbar_sl25",
            "name": "BOOM · Top 15 Gainers Red Bar Fade (09:45)",
            "subtitle": "SHORT Intraday (15m, 995 NSE): At 09:45 IST SHORT Top 15 gainers whose 09:30–09:45 bar closed RED | 2.5% SL, 15:15 EOD, 0.12% cost (578d: n=1,136, 1.97/d, WR 48.2%, PF 1.17, TR 1.16, OOS 1.17, Avg +0.175%, +79.3R, DD 28.2R)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": 0.0012,
            "sl_pct": 0.025,
            "tgt_pct": 0.0,
        },
        "top10_gain_redbar_s": {
            "id": "top10_gain_redbar_s",
            "name": "Top 10 Gainers Red Bar Fade (09:45)",
            "subtitle": "SHORT Intraday (15m, 995 NSE): At 09:45 IST rank active stocks by % gain vs prior close; SHORT Top 10 gainers whose 09:30–09:45 bar closed RED | 2.5% hard SL, 15:15 EOD, 0.12% cost (578d: n=747, 1.29/d, WR 48.2%, PF 1.26, TR 1.31, OOS 1.25, Avg +0.291%, +86.8R, DD 24.1R)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": 0.0012,
            "sl_pct": 0.025,
            "tgt_pct": 0.0,
        },
        "top5_gain_0930_fade_s": {
            "id": "top5_gain_0930_fade_s",
            "name": "Top 5 Gainers Fade (09:30)",
            "subtitle": "SHORT Intraday (15m, 995 NSE): At 09:30 IST rank active stocks by % gain vs prior close; SHORT Top 5 gainers at 09:30 open | 2.5% hard SL, 15:15 EOD, 0.12% cost (578d: n=1,500, 2.60/d, WR 42.1%, PF 1.14, TR 1.19, OOS 1.14, Avg +0.183%, +109.5R, DD 24.1R)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": 0.0012,
            "sl_pct": 0.025,
            "tgt_pct": 0.0,
        },
        "intraday_15m_sweep_v6": {
            "id": "intraday_15m_sweep_v6",
            "name": "Liquidity Sweep V6 (New Filter)",
            "subtitle": "SHORT only (15m, Fresh PDH/ORB): PDH (if untouched in 09:15-09:30) + 15m ORB High sweep, 09:30–14:45, Wick >= 70%, 5m Delta <= -10%, RVOL >= 2.0x, stop risk >= 1.0%, 1m confirm | 0.5 ATR SL, 1.5R Target, 15:15 EOD",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.015,
        },
        "intraday_5m_sweep_v7": {
            "id": "intraday_5m_sweep_v7",
            "name": "Liquidity Sweep V7 (5m, New Filter)",
            "subtitle": "SHORT only (5m, Fresh PDH/ORB): PDH (if untouched in 09:15-09:30) + 15m ORB High sweep, 09:30–14:45, Wick >= 70%, 5m Delta <= -10%, RVOL >= 2.0x, stop risk >= 1.0%, 1m confirm | 0.5 ATR15 SL, 1.5R Target, 15:15 EOD",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.015,
        },
        "intraday_15m_sweep_v8": {
            "id": "intraday_15m_sweep_v8",
            "name": "Liquidity Sweep V8 (Confluence)",
            "subtitle": "SHORT only (15m): PDH & 15m ORB High within 0.8% Confluence Zone sweep, 09:30–14:45, Wick >= 70%, 5m Delta <= -10%, RVOL >= 2.0x, stop risk >= 1.0%, 1m confirm | 0.5 ATR SL, 2.0R Target, 15:15 EOD (577d F&O: PF 1.46, OOS PF 1.50)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.020,
        },
        "intraday_15m_sweep_v9": {
            "id": "intraday_15m_sweep_v9",
            "name": "Liquidity Sweep V9 (3-Day High)",
            "subtitle": "SHORT only (15m, Unfiltered): 3-Day High (max of D-1, D-2, D-3 highs) sweep, 09:30–14:45, Wick >= 70%, Pierce >= 0.25 ATR, 5m Delta <= -30%, RVOL >= 2.0x, stop risk >= 1.0%, 1m confirm | 0.5 ATR SL, 2.0R Target, 15:25 EOD (575d F&O: WR 50.5%, PF 1.50)",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.010,
            "tgt_pct": 0.020,
        },
        "intraday_fno_gapdn_bounce": {
            "id": "intraday_fno_gapdn_bounce",
            "name": "F&O Gap-Down Bounce (WR 60.6%)",
            "subtitle": "LONG at 09:15 Open (205 F&O): Overnight Gap <= -3.0%, 2.5% SL, 09:40 IST Exit (577d: WR 60.6%, PF 2.23 | Train PF 2.56, OOS PF 2.16)",
            "category": "Intraday",
            "side": "LONG",
            "friction": MIS_COST,
            "sl_pct": 0.025,
            "tgt_pct": 0.0,
        },
        "intraday_gappey_5m_orb": {
            "id": "intraday_gappey_5m_orb",
            "name": "gappey",
            "subtitle": "LONG (5m, 205 F&O, 09:20–09:35): Gap +1.5%..+4.0%, breaks 09:15-09:20 ORB High, RVOL >= 3.0x, Above VWAP, Body >= 50%, Wick <= 25%, Delta >= +10% | 1.2x ATR5 SL, 1.1R Target, 15:15 EOD (577d: WR 61.6%, PF 1.80)",
            "category": "Intraday",
            "side": "LONG",
            "friction": MIS_COST,
            "sl_pct": 0.012,
            "tgt_pct": 0.013,
        },
        "intraday_nifty_expiry_straddle": {
            "id": "intraday_nifty_expiry_straddle",
            "name": "NIFTY Expiry Straddle (09:21)",
            "subtitle": "LONG (NIFTY expiry day only): buy ATM CE + PE at 09:21; exit when the combined premium falls to 50% (SL) or rises to 150% (target), else 15:28. Paper trade on real NSE option-chain quotes. Backtest (scripts/backtest_nifty_expiry_daily.py, 57 usable expiry sessions, modelled Black-Scholes premiums at IV = 20d RV x 1.15, full costs, lot 65): 57 trades (1 per expiry day), WR 75.4%, PF 2.00, avg +Rs698, OOS PF 1.42, PF without top 5 = 1.56. Sensitive to option price: PF 1.30 at IV x 1.30.",
            "category": "Intraday",
            "side": "LONG",
            "friction": MIS_COST,
            "sl_pct": 0.50,
            "tgt_pct": 0.50,
        },
        "swing_chartink_bo_hold15": {
            "id": "swing_chartink_bo_hold15",
            "name": "Chartink Breakout (15D Hold)",
            "subtitle": "SWING LONG (Daily, 969 NSE): Close > PrevClose, Max(5,Close) > 6d-ago Max(120,Close)*1.05, Vol > SMA5 | Entry next open, Hold 15 sessions, no SL/TP cap, 0.28% delivery cost (WR 50.68%, PF 1.399 | Tr 1.456, OOS 1.344, t=3.26)",
            "category": "Swing",
            "side": "LONG",
            "friction": 0.0028,
            "sl_pct": 0.0,
            "tgt_pct": 0.0,
        },
        "swing_chartink_bo_hold20": {
            "id": "swing_chartink_bo_hold20",
            "name": "Chartink Breakout (20D Hold)",
            "subtitle": "SWING LONG (Daily, 969 NSE): Close > PrevClose, Max(5,Close) > 6d-ago Max(120,Close)*1.05, Vol > SMA5 | Entry next open, Hold 20 sessions, no SL/TP cap, 0.28% delivery cost (WR 50.93%, PF 1.480 | Tr 1.624, OOS 1.350, t=3.54)",
            "category": "Swing",
            "side": "LONG",
            "friction": 0.0028,
            "sl_pct": 0.0,
            "tgt_pct": 0.0,
        },
        "swing_52w_low_spring_h15_rv15": {
            "id": "swing_52w_low_spring_h15_rv15",
            "name": "52W Low Spring (15D · RVOL>=1.5x)",
            "subtitle": "SWING LONG (Daily, 1006 NSE): Low < 252D Low, Close > 252D Low, Lower Wick >= 50%, Vol >= 1.5x SMA20 | Entry next open, Hold 15 sessions, 0.28% delivery cost (n=339, WR 51.6%, PF 1.44, noT5 1.27 | IS 1.20, OOS 1.58 | 2024:1.49 / 2025:1.02 / 2026:1.93)",
            "category": "Swing",
            "side": "LONG",
            "friction": 0.0028,
            "sl_pct": 0.0,
            "tgt_pct": 0.0,
        },
        "swing_52w_low_spring_h20": {
            "id": "swing_52w_low_spring_h20",
            "name": "52W Low Spring (20D Hold)",
            "subtitle": "SWING LONG (Daily, 1006 NSE): Low < 252D Low, Close > 252D Low, Lower Wick >= 50% | Entry next open, Hold 20 sessions, 0.28% delivery cost (n=1145, WR 52.9%, PF 1.42, noT5 1.37 | IS 1.26, OOS 1.53)",
            "category": "Swing",
            "side": "LONG",
            "friction": 0.0028,
            "sl_pct": 0.0,
            "tgt_pct": 0.0,
        },
        "intraday_preopen_gap_914": {
            "id": "intraday_preopen_gap_914",
            "name": "Pre-Open Gap (09:14)",
            "subtitle": "09:12-09:18 (IEP): full 1,006 NSE universe, |gap| 2.0%-5.0%, Counter-MA20 (Gap-Up below MA20 -> SHORT, Gap-Down above MA20 -> LONG), 2% stop, exit 09:30. Fyers N=1,254: WR 54.6%, PF 1.61, E(R) +0.188 [+0.132,+0.244].",
            "category": "Scalping",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": PREOPEN_STOP_PCT,
            "tgt_pct": 0.0,
        },
        "pre40_top10_base_fade": {
            "id": "pre40_top10_base_fade",
            "name": "Pre-Open 40 Top-10 Fade (2-10%)",
            "subtitle": "09:12-09:18 (IEP): Top-10 widest gaps (2-10%) in 1,006 NSE universe, fade at IEP, 2% stop, exit 09:30. Fyers N=300: WR 48.3%, PF 1.45, E(R) +0.161.",
            "category": "Scalping",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": PREOPEN_STOP_PCT,
            "tgt_pct": 0.0,
        },
        "pre40_top10_gap_gt35_fade": {
            "id": "pre40_top10_gap_gt35_fade",
            "name": "Pre-Open 40 Gap >=3.5% Fade",
            "subtitle": "09:12-09:18 (IEP): Top-10 pool with |gap| >= 3.5%, fade at IEP, 2% stop, exit 09:30. Fyers N=300: WR 41.3%, PF 1.37, E(R) +0.145.",
            "category": "Scalping",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": PREOPEN_STOP_PCT,
            "tgt_pct": 0.0,
        },
        "pre40_top10_c2_counter_ma20": {
            "id": "pre40_top10_c2_counter_ma20",
            "name": "Pre-Open 40 Counter-MA20 Fade",
            "subtitle": "09:12-09:18 (IEP): Top-10 pool, Counter-MA20 (Gap-Up prev < MA20 / Gap-Down prev > MA20), fade at IEP, 2% stop, exit 09:30. Fyers N=300: WR 48.0%, PF 1.40, E(R) +0.157.",
            "category": "Scalping",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": PREOPEN_STOP_PCT,
            "tgt_pct": 0.0,
        },
        "pre40_top10_c1_2day_exhaust": {
            "id": "pre40_top10_c1_2day_exhaust",
            "name": "Pre-Open 40 2-Day Exhaustion Fade",
            "subtitle": "09:12-09:18 (IEP): Top-10 pool after prior day >= +1% (gap-up) or <= -1% (gap-down), fade at IEP, 2% stop, exit 09:30. Fyers N=300: WR 42.0%, PF 1.46, E(R) +0.166.",
            "category": "Scalping",
            "side": "BOTH",
            "friction": MIS_COST,
            "sl_pct": PREOPEN_STOP_PCT,
            "tgt_pct": 0.0,
        },
        "pre40_top10_c3_rsi3_extreme": {
            "id": "pre40_top10_c3_rsi3_extreme",
            "name": "Pre-Open 40 RSI(3) Extreme Fade",
            "subtitle": "09:12-09:18 (IEP): Top-10 pool when prior RSI(3) >= 80 (gap-up) or <= 20 (gap-down), fade at IEP, 2% stop, exit 09:30. Fyers N=300: WR 42.3%, PF 1.48, E(R) +0.166.",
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
        "news_live": {
            "id": "news_live",
            "name": "News",
            "subtitle": "News 1-2/day (loose): live SHORT calls from fresh non-routine NSE filings scored by the saved news models (exact Angel One 1m candles, 09:30–14:45 IST, cash only): pMove >= 0.90, down-big minus up-big > 0.02, pBig >= 0.40, RVOL >= 1.5x, day return < 0. Target -1.5%, stop +5%, else exit after 30 min. Backtest 2026 walk-forward OOS (0.06% cost, 218 sessions): cash-only 301 trades (~1.4 calls/day), WR 68.4%, PF 1.22, avg +0.141%/trade (all 364: WR 65.4%, PF 1.09). Gates loosened on 25 Dec 2026 to give 1-2 calls/day.",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.05,
            "tgt_pct": 0.015,
        },
        "news_live_mid": {
            "id": "news_live_mid",
            "name": "News RVOL 2.0",
            "subtitle": "Middle News rule: live SHORT calls from fresh non-routine NSE filings scored by the saved news models (exact Angel One 1m candles, 09:30–14:45 IST, cash only): pMove >= 0.95, down-big minus up-big > 0.14, pBig >= 0.50, RVOL >= 2.0x, day return < 0. Target -1.5%, stop +5%, else exit after 30 min. Backtest 2026 walk-forward OOS (0.06% cost): cash-only 52 trades, WR 76.9%, PF 2.22, avg +0.529%/trade (all 62: WR 74.2%, PF 1.71).",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.05,
            "tgt_pct": 0.015,
        },
        "news_live_strict": {
            "id": "news_live_strict",
            "name": "News Strict",
            "subtitle": "Old strict News rule: live SHORT calls from fresh non-routine NSE filings scored by the saved news models (exact Angel One 1m candles, 09:30–14:45 IST, cash only): pMove >= 0.95, down-big minus up-big > 0.14, pBig >= 0.50, RVOL >= 2.5x, day return < 0. Target -1.5%, stop +5%, else exit after 30 min. Backtest 2026 walk-forward OOS (0.06% cost): cash-only 44 trades, WR 81.8%, PF 3.59, avg +0.740%/trade (all 52: WR 78.8%, PF 2.59).",
            "category": "Intraday",
            "side": "SHORT",
            "friction": MIS_COST,
            "sl_pct": 0.05,
            "tgt_pct": 0.015,
        },
        "swing_chartink_short_term_breakout": {
            "id": "swing_chartink_short_term_breakout",
            "name": "Chartink Short Term Breakout",
            "subtitle": "LONG (daily, Chartink 'Short term breakouts' rules): close > yesterday close; highest close of last 5 days > highest close of 6-125 days ago * 1.05; volume > 5-day average volume. Entry at next day open, hold 20 trading days, no stop. Backtest 2023-09 to 2026-09, 969 NSE stocks, 0.28% cost: 3006 trades, WR 50.9%, PF 1.48 (train 1.62, OOS 1.35), avg +1.92%/trade; beats same-day average stock by +0.89%/trade (t 3.54). Portfolio 20 slots: +32.4%, max drawdown 30.2%.",
            "category": "Swing Trade",
            "side": "LONG",
            "friction": DELIVERY_COST,
            "sl_pct": 0.0,
            "tgt_pct": 0.0,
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
    hide_swing = is_swing_paused()
    return {
        k: v for k, v in meta.items()
        if k not in RETIRED_STRATEGY_IDS
        and not (hide_swing and _is_swing_strategy_id(k, v.get("category", "")))
    }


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


def _fetch_angel_1m_df(sym: str, target_d: str, max_age: Optional[float] = None) -> Optional[pd.DataFrame]:
    """Fetches exact real-time NSE 1m candles from Angel One SmartAPI with 60s cache & 180s error backoff."""
    now_ts = time.time()
    cache_key = f"{sym}_{target_d}"
    _ttl = _1M_CANDLE_TTL if max_age is None else float(max_age)
    cached = _1M_CANDLE_CACHE.get(cache_key)
    if cached and (now_ts - cached[0]) < _ttl:
        return cached[1]
    fail_ts = _1M_FAIL_CACHE.get(cache_key)
    if fail_ts and (now_ts - fail_ts) < 45.0:
        return None
    try:
        d_end = datetime.date.fromisoformat(target_d)
        d_start = d_end - datetime.timedelta(days=6)
        from backend_py.engine.live_data_router import get_historical_candles as _router_candles
        bars = _router_candles(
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
        _1M_FAIL_CACHE.pop(cache_key, None)
        return df1
    except Exception:
        _1M_FAIL_CACHE[cache_key] = now_ts
        return None


# ---- Exact-candle fetcher: one background worker, one paced request at a time ---------------
# Angel's historical candle endpoint allows about one call per 3.4 s. A synchronous fetch inside
# the 3-second sweep loop stalled the loop, and an uncapped burst of candidate fetches got a 403
# "exceeding access rate" that lasted for minutes. The sweep loop now only enqueues candidates
# here; one worker fetches them one at a time and the loop reads the cache on a later tick.
_EXACT_Q: List[Any] = []
_EXACT_Q_LOCK = threading.Lock()
_EXACT_PENDING: Dict[str, float] = {}
_EXACT_WORKERS_ACTIVE = [0]
EXACT_WORKERS_MAX = 3        # Fyers history answers in ~1 s and allows ~10 calls/s; 3 workers drain the queue
EXACT_FRESH_SEC = 25.0       # a candidate inside its confirm window refreshes after this many seconds
EXACT_MAX_STALE_SEC = 180.0  # a context older than this is not used for a call
EXACT_QUEUE_MAX = 300
EXACT_DROP_AGE_SEC = 420.0   # keep a queued request for the full 15m confirmation window (8 min)


def _exact_df_fresh(sym: str, target_d: str) -> Optional[pd.DataFrame]:
    """Exact 1m df from cache only; asks the worker to refresh it. Never blocks on the broker."""
    key = f"{sym}_{target_d}"
    now_t = time.time()
    cached = _1M_CANDLE_CACHE.get(key)
    age = (now_t - cached[0]) if cached else 1e9
    if age > EXACT_FRESH_SEC:
        _request_exact_1m(sym, target_d)
    if cached is None or cached[1] is None or cached[1].empty or age > EXACT_MAX_STALE_SEC:
        return None
    return cached[1]


def _request_exact_1m(sym: str, target_d: str) -> None:
    if not sym:
        return
    key = f"{sym}_{target_d}"
    now_t = time.time()
    cached = _1M_CANDLE_CACHE.get(key)
    if cached and (now_t - cached[0]) < 20.0:
        return
    fail_ts = _1M_FAIL_CACHE.get(key)
    if fail_ts and (now_t - fail_ts) < 45.0:
        return
    with _EXACT_Q_LOCK:
        if now_t - _EXACT_PENDING.get(key, 0.0) < 30.0:
            return
        if len(_EXACT_Q) >= EXACT_QUEUE_MAX:
            return
        _EXACT_PENDING[key] = now_t
        heapq.heappush(_EXACT_Q, (now_t, sym, target_d))
    _start_exact_worker()


def _exact_worker_loop() -> None:
    while True:
        with _EXACT_Q_LOCK:
            if not _EXACT_Q:
                _EXACT_WORKERS_ACTIVE[0] = max(0, _EXACT_WORKERS_ACTIVE[0] - 1)
                return
            _ts, sym, target_d = heapq.heappop(_EXACT_Q)
            key = f"{sym}_{target_d}"
        try:
            _c = _1M_CANDLE_CACHE.get(key)
            # A request older than the confirmation window is dropped: the sweep bar
            # it was for can no longer produce a call.
            if _ts and (time.time() - _ts) > EXACT_DROP_AGE_SEC and not (_c and (time.time() - _c[0]) < 20.0):
                pass
            elif not (_c and (time.time() - _c[0]) < 20.0):
                df1 = _fetch_angel_1m_df(sym, target_d, max_age=0.0)
                if df1 is None or df1.empty:
                    _1M_FAIL_CACHE[key] = time.time()
                    print(f"[StrategyLiveTracker] exact 1m fetch FAILED: {sym} (queue {len(_EXACT_Q)})", flush=True)
                else:
                    _1M_FAIL_CACHE.pop(key, None)
                    _last = str(df1.index[-1])[11:16] if len(df1) else "-"
                    print(f"[StrategyLiveTracker] exact 1m OK: {sym} rows={len(df1)} last={_last} (queue {len(_EXACT_Q)})", flush=True)
        except Exception:
            pass
        finally:
            with _EXACT_Q_LOCK:
                _EXACT_PENDING.pop(key, None)
        time.sleep(0.05)


def _start_exact_worker() -> None:
    with _EXACT_Q_LOCK:
        while _EXACT_WORKERS_ACTIVE[0] < EXACT_WORKERS_MAX and _EXACT_Q:
            _EXACT_WORKERS_ACTIVE[0] += 1
            threading.Thread(target=_exact_worker_loop, daemon=True, name="exact-1m-worker").start()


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
    # Sanitize: drop weekend dates and consecutive duplicate-holiday days (>=60% identical H/L)
    clean_days: Dict[str, Any] = {}
    for _dk in sorted(days.keys()):
        try:
            if datetime.datetime.strptime(_dk[:10], "%Y-%m-%d").weekday() >= 5:
                continue
        except Exception:
            continue
        _dm = days.get(_dk)
        if not isinstance(_dm, dict) or not _dm:
            continue
        if clean_days:
            _prev_k = next(reversed(clean_days))
            _pm = clean_days[_prev_k]
            _same = 0
            _tot = 0
            for _s, _v in _dm.items():
                _pv = _pm.get(_s)
                if isinstance(_v, (list, tuple)) and len(_v) >= 2 and isinstance(_pv, (list, tuple)) and len(_pv) >= 2:
                    _tot += 1
                    if float(_v[0]) == float(_pv[0]) and float(_v[1]) == float(_pv[1]):
                        _same += 1
            if _tot >= 50 and (_same / _tot) >= 0.60:
                continue
        clean_days[_dk] = _dm
    days = clean_days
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
    if not quotes or not today_d:
        return
    try:
        if datetime.datetime.strptime(today_d[:10], "%Y-%m-%d").weekday() >= 5:
            return
    except Exception:
        pass
    with _ANGEL_HL_LOCK:
        _angel_hl_ensure_loaded()
        days = _ANGEL_HL.get("days") or {}
        # Holiday immunity: skip storing if today's quotes are mostly identical to the prior day's H/L
        prev_keys = sorted([d for d in days if d < today_d])
        if prev_keys:
            prev_map = days.get(prev_keys[-1]) or {}
            same = 0
            tot = 0
            for sym, q in quotes.items():
                pv = prev_map.get(sym)
                if not (isinstance(pv, (list, tuple)) and len(pv) >= 2):
                    continue
                try:
                    hi = float(q.get("high") or 0.0)
                    lo = float(q.get("low") or 0.0)
                except Exception:
                    continue
                if hi > 0 and lo > 0:
                    tot += 1
                    if hi == float(pv[0]) and lo == float(pv[1]):
                        same += 1
            if tot >= 50 and (same / tot) >= 0.60:
                return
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
    _HOLIDAYS = {"2026-12-25"}
    with _ANGEL_HL_LOCK:
        _angel_hl_ensure_loaded()
        days = _ANGEL_HL.get("days") or {}
        prev = []
        for d in days:
            if d >= today_d or d in _HOLIDAYS:
                continue
            try:
                if datetime.datetime.strptime(d[:10], "%Y-%m-%d").weekday() >= 5:
                    continue
            except Exception:
                continue
            prev.append(d)
        if not prev:
            return None, {}
        prev_d = max(prev)
        return prev_d, dict(days.get(prev_d) or {})


_OHLCV_ANGEL_HIGHS_CACHE: Dict[str, List[tuple]] = {}
_OHLCV_ANGEL_LOWS_CACHE: Dict[str, List[tuple]] = {}
_OHLCV_ANGEL_HIGHS_LOADED = False


def _load_ohlcv_angel_highs() -> Dict[str, List[tuple]]:
    """One-time lazy loader for daily (date, high) & (date, low) pairs from data/ohlcv_angel/*.json."""
    global _OHLCV_ANGEL_HIGHS_LOADED
    if _OHLCV_ANGEL_HIGHS_LOADED:
        return _OHLCV_ANGEL_HIGHS_CACHE
    _OHLCV_ANGEL_HIGHS_LOADED = True
    try:
        ang_dir = ROOT_DIR / "data" / "ohlcv_angel"
        if ang_dir.exists():
            for fp in ang_dir.glob("*.json"):
                try:
                    raw = json.loads(fp.read_text(encoding="utf-8"))
                    cands = raw.get("candles") if isinstance(raw, dict) else raw
                    if not isinstance(cands, list):
                        continue
                    pairs: List[tuple] = []
                    lpairs: List[tuple] = []
                    for r in cands[-80:]:
                        if isinstance(r, (list, tuple)) and len(r) >= 4:
                            ds = str(r[0])[:10]
                            hv = float(r[2])
                            lv = float(r[3])
                            if len(ds) == 10 and hv > 0:
                                pairs.append((ds, hv))
                            if len(ds) == 10 and lv > 0:
                                lpairs.append((ds, lv))
                    if pairs:
                        _OHLCV_ANGEL_HIGHS_CACHE[fp.stem.upper()] = pairs
                    if lpairs:
                        _OHLCV_ANGEL_LOWS_CACHE[fp.stem.upper()] = lpairs
                except Exception:
                    continue
    except Exception:
        pass
    return _OHLCV_ANGEL_HIGHS_CACHE


def _best_eq_low(vals: List[float], tol: float = 0.003) -> float:
    s = sorted([float(x) for x in vals if x > 0])
    for i in range(len(s) - 1):
        lo, hi = s[i], s[i + 1]
        if hi > 0 and (hi - lo) / hi <= tol:
            return lo
    return 0.0


def _angel_ref_load(today_d: str) -> Dict[str, Any]:
    """Prior-session high/low (+ 3-day, 10-day, 20-day & all V1 3..60D highs) for the live screen."""
    prev_d, mem = _angel_ref_days(today_d)
    _HOLIDAYS = {"2026-12-25"}
    with _ANGEL_HL_LOCK:
        _angel_hl_ensure_loaded()
        days = _ANGEL_HL.get("days") or {}
        prev_all = []
        for d in days:
            if d >= today_d or d in _HOLIDAYS:
                continue
            try:
                if datetime.datetime.strptime(d[:10], "%Y-%m-%d").weekday() >= 5:
                    continue
            except Exception:
                continue
            prev_all.append(d)
        prev_all.sort()
        prev3 = prev_all[-3:]
        prev20 = prev_all[-20:]
        prev60 = prev_all[-60:]
        d_maps = [dict(days.get(d) or {}) for d in prev3]
        d20_maps = [dict(days.get(d) or {}) for d in prev20]
        d60_maps = [(d, dict(days.get(d) or {})) for d in prev60]
    _me_metrics: Dict[str, Any] = {}
    try:
        from backend_py.engine.market_engine import MarketEngine
        _me_metrics = getattr(MarketEngine.get_instance(), "stock_metrics", {}) or {}
    except Exception:
        pass
    _ang_hi = _load_ohlcv_angel_highs()
    syms: Dict[str, Any] = {}
    for s, v in mem.items():
        try:
            if isinstance(v, (list, tuple)) and len(v) >= 2 and float(v[0]) > 0 and float(v[1]) > 0:
                hi_list = [float(dm[s][0]) for dm in d_maps if s in dm and isinstance(dm[s], (list, tuple)) and len(dm[s]) >= 2 and float(dm[s][0]) > 0]
                hi20_list = [float(dm[s][0]) for dm in d20_maps if s in dm and isinstance(dm[s], (list, tuple)) and len(dm[s]) >= 2 and float(dm[s][0]) > 0]
                # Merge data/ohlcv_angel daily highs with live data/angel_day_hl.json (live takes precedence)
                _merged_hi: Dict[str, float] = {}
                for _ds, _hv in _ang_hi.get(s.upper(), []):
                    if _ds < today_d and _hv > 0:
                        _merged_hi[_ds] = _hv
                for _ds, _dm in d60_maps:
                    if s in _dm and isinstance(_dm[s], (list, tuple)) and len(_dm[s]) >= 2 and float(_dm[s][0]) > 0:
                        _merged_hi[_ds] = float(_dm[s][0])
                def _contig_tail(_m: Dict[str, float], _max_n: int = 60, _max_gap_days: int = 10) -> List[float]:
                    _ks = sorted(_m.keys())
                    if not _ks:
                        return []
                    _kept = [_ks[-1]]
                    for _i in range(len(_ks) - 2, -1, -1):
                        try:
                            _d_hi = datetime.date.fromisoformat(_kept[-1][:10])
                            _d_lo = datetime.date.fromisoformat(_ks[_i][:10])
                            if (_d_hi - _d_lo).days > _max_gap_days:
                                break
                        except Exception:
                            break
                        _kept.append(_ks[_i])
                        if len(_kept) >= _max_n:
                            break
                    _kept.reverse()
                    return [_m[k] for k in _kept]

                # Keep only the contiguous recent trading window so missing-data holes
                # (e.g. a gap between ohlcv_angel and angel_day_hl) never fabricate fake
                # 15D/20D/45D/60D highs or equal-high clusters.
                hi60_list = _contig_tail(_merged_hi, 60)
                # Merge daily lows for EQL 30D / 60D
                _merged_lo: Dict[str, float] = {}
                for _ds, _lv in _OHLCV_ANGEL_LOWS_CACHE.get(s.upper(), []):
                    if _ds < today_d and _lv > 0:
                        _merged_lo[_ds] = _lv
                for _ds, _dm in d60_maps:
                    if s in _dm and isinstance(_dm[s], (list, tuple)) and len(_dm[s]) >= 2 and float(_dm[s][1]) > 0:
                        _merged_lo[_ds] = float(_dm[s][1])
                lo60_list = _contig_tail(_merged_lo, 60)
                eqh_2d = 0.0
                if len(hi60_list) >= 2:
                    _h1, _h2 = hi60_list[-1], hi60_list[-2]
                    _hm = max(_h1, _h2)
                    if _hm > 0 and abs(_h1 - _h2) / _hm <= 0.003:
                        eqh_2d = _hm
                def _best_eq_high(_vals, _tol=0.003, _mt=2):
                    # Exact match to scripts/backtest_eqh_multitouch_340d.py find_eqh_cluster:
                    # find the highest cluster of >= _mt daily highs within _tol of each other.
                    _pos = [_x for _x in _vals if _x > 0]
                    if len(_pos) < _mt:
                        return 0.0
                    _best = 0.0
                    for _anchor in _pos:
                        _grp = [_x for _x in _pos if abs(_x - _anchor) / max(_x, _anchor) <= _tol]
                        if len(_grp) >= _mt:
                            _lvl = max(_grp)
                            if _lvl > _best:
                                _best = _lvl
                    return _best
                eqh_3d = _best_eq_high(hi60_list[-3:], 0.003, 2) if len(hi60_list) >= 3 else 0.0
                eqh_10d_unb = 0.0
                if len(hi60_list) >= 10:
                    _w10 = hi60_list[-10:]
                    _c10 = _best_eq_high(_w10, 0.003, 2)
                    # Strictly unbroken: no high in the 10-day window exceeded the ceiling beyond 0.3%
                    if _c10 > 0 and max(_w10) <= _c10 * 1.003:
                        eqh_10d_unb = _c10
                eqh_15d = _best_eq_high(hi60_list[-15:], 0.003, 2) if len(hi60_list) >= 15 else 0.0
                tlq_hi = 0.0
                if len(hi60_list) >= 3:
                    _dh1, _dh2, _dh3 = hi60_list[-1], hi60_list[-2], hi60_list[-3]
                    if _dh3 > _dh2 > _dh1 and _dh3 > 0 and (_dh3 - _dh1) / _dh3 <= 0.06:
                        tlq_hi = _dh1
                is_inside_day = bool(len(hi60_list) >= 2 and len(lo60_list) >= 2 and hi60_list[-1] < hi60_list[-2] and lo60_list[-1] > lo60_list[-2])
                eqh_3d_08 = _best_eq_high(hi_list[-3:], 0.008, 2) if len(hi_list) >= 3 else 0.0
                eql_30d = _best_eq_low(lo60_list[-30:], 0.003) if len(lo60_list) >= 30 else 0.0
                eql_60d = _best_eq_low(lo60_list[-60:], 0.003) if len(lo60_list) >= 60 else 0.0
                h3_max = max(hi_list) if hi_list else float(v[0])
                h10_max = max(hi20_list[-10:]) if hi20_list else h3_max
                h20_max = max(hi20_list) if len(hi20_list) >= 10 else (max(hi60_list[-20:]) if len(hi60_list) >= 20 else float((_me_metrics.get(s) or {}).get("high20") or (_me_metrics.get(s) or {}).get("high_20d") or (max(hi20_list) if hi20_list else h3_max)))
                v1_levels = {lb: max(hi60_list[-lb:]) for lb in (3, 5, 7, 10, 14, 15, 20, 22, 30, 45, 60) if len(hi60_list) >= lb}
                syms[s] = {"prev_date": prev_d, "pdh": float(v[0]), "pdl": float(v[1]), "h3_max": h3_max, "h10_max": h10_max, "h20_max": h20_max, "v1_levels": v1_levels, "eqh_2d": eqh_2d, "eqh_3d": eqh_3d, "eqh_10d": eqh_10d_unb, "eqh_15d": eqh_15d, "tlq_hi": tlq_hi, "is_inside_day": is_inside_day, "eqh_3d_08": eqh_3d_08, "eql_30d": eql_30d, "eql_60d": eql_60d}
        except Exception:
            continue
    return {"date": today_d, "prev_date": prev_d, "symbols": syms}


def _angel_hist_15m_raw(sym: str, from_date: str, to_date: str) -> List[Dict[str, Any]]:
    """One paced Angel One 15m candle request for the background day-H/L walk.

    It goes through angel_engine.get_historical_candles so it shares the one broker candle
    queue (3.35 s gap, 403 backoff). An unpaced retry loop here tripped the broker's
    "exceeding access rate" 403 and blocked the live exact-candle worker for minutes.
    """
    try:
        from backend_py.engine.live_data_router import get_historical_candles as _router_candles
        return _router_candles(sym, from_date, to_date, interval="15m", alternate=True) or []
    except Exception:
        return []


def _start_angel_ref_worker(today_d: str, syms: Optional[List[str]] = None) -> None:
    """Fill prior-day high/low for the liquid universe from Angel One 15m candles.

    Runs once per day in the background and saves as it goes. Every fetched series also
    seeds the day-high/low store for all sessions it contains; the live quote screen writes
    today's high/low during the day, so a normal next morning needs no historical calls.
    """
    # The broker allows about one historical candle call every 3.4 s. During market hours
    # that window belongs to the live exact-candle worker, so this background walk only runs
    # after the close. A normal day needs no walk at all: yesterday's high/low was written
    # by the live quote screen.
    _now_hhmm = _now_ist().strftime("%H:%M")
    if _now_ist().weekday() < 5 and "09:15" <= _now_hhmm <= "15:35":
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
            from backend_py.engine.live_data_router import provider_status
            _ps = provider_status()
            if not (_ps.get("fyers") or _ps.get("angel")):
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
                _now_w = _now_ist()
                if _now_w.strftime("%Y-%m-%d") != today_d:
                    break
                # Never compete with exact-1m-worker for Angel One's 3.35s getCandleData window during market hours
                if _now_w.weekday() < 5 and "09:15" <= _now_w.strftime("%H:%M") <= "15:30":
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
        from backend_py.engine.live_data_router import get_quotes as _router_quotes
        _start_angel_ref_worker(today_str, syms)
        ref = _angel_ref_load(today_str).get("symbols") or {}
        if not ref:
            return False, {}, {}
        quotes = _router_quotes(syms, max_age_seconds=20.0) or {}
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
    def _breach_rank(_s: str):
        _q = quotes.get(_s) or {}
        _r = ref.get(_s) or {}
        _ltp = float(_q.get("ltp") or 0.0)
        _qh = float(_q.get("high") or 0.0)
        _ql = float(_q.get("low") or 0.0)
        _pdh = float(_r.get("pdh") or 0.0)
        _pdl = float(_r.get("pdl") or 0.0)
        # Names back inside the swept level first: they already show the sweep shape.
        _back_in = 0 if ((_pdh > 0 and _qh > _pdh and _ltp < _pdh)
                         or (_pdl > 0 and _ql < _pdl and _ltp > _pdl)) else 1
        return (_back_in, _stale_rank(_s))
    # New breaches first: the broker allows about 20 candle calls per window, so a pass spends
    # them on fresh sweep candidates before refreshing candles for calls that are already open.
    # Already-fresh symbols go last, so one busy name cannot hold the window every pass.
    breach_cands.sort(key=_breach_rank)
    open_cands.sort(key=_stale_rank)
    cands = breach_cands + open_cands
    _pick = cands[:max(0, int(max_candidates))]

    frames: Dict[str, pd.DataFrame] = {}
    _need: List[str] = []
    for sym in _pick:
        _cached = _1M_CANDLE_CACHE.get(f"{sym}_{today_str}")
        if _cached and _cached[1] is not None and not _cached[1].empty and (time.time() - _cached[0]) < _1M_CANDLE_TTL:
            frames[sym] = _cached[1]
        else:
            _need.append(sym)
    if _need:
        # Fetch a bounded slice in parallel (Fyers answers in ~1 s) so this pass can decide on
        # exact broker 1m candles; the rest go to the background exact-candle queue.
        _budget_cap = min(len(_need), 20)
        _sync = _need[:_budget_cap]
        with _ANGEL_HL_LOCK:
            _ANGEL_HL["cand_busy_until"] = time.time() + 45.0
        try:
            from concurrent.futures import ThreadPoolExecutor
            def _prefetch(_s: str):
                if deadline and time.time() > deadline:
                    return _s, None
                return _s, _fetch_angel_1m_df(_s, today_str, max_age=0.0)
            with ThreadPoolExecutor(max_workers=3) as ex:
                for _s, _df in ex.map(_prefetch, _sync):
                    if _df is not None and not _df.empty:
                        frames[_s] = _df
        except Exception:
            pass
        finally:
            with _ANGEL_HL_LOCK:
                _ANGEL_HL["cand_busy_until"] = 0.0
        for sym in _need[_budget_cap:]:
            _request_exact_1m(sym, today_str)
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
        "m5_delta_pct": float(((of_ctx.get("m5_footprints") or [{}])[-1]).get("delta_pct") or 0.0),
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
_LIVE_BARS: Dict[str, Any] = {"date": None, "bars": {}, "last": {}, "running": False, "saved_at": 0.0,
                             "dayhl": {}}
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
    _LIVE_BARS.update({"date": today_d, "bars": bars, "last": {}, "saved_at": 0.0, "m1": m1, "m5": {},
                       "dayhl": {}})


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
            # A new day high/low between two samples was made in this bar. Never use day high/low
            # when prev had no valid high/low (e.g. first sample after restart or empty poll).
            _prev_h = float(prev.get("high") or 0.0)
            _prev_l = float(prev.get("low") or 0.0)
            if (not first and _prev_h > 0.0) or key == "09:15":
                if qh > 0 and qh > _prev_h:
                    row[1] = round(max(row[1], qh), 2)
            if (not first and _prev_l > 0.0) or key == "09:15":
                if ql > 0 and ql < _prev_l:
                    row[2] = round(min(row[2], ql), 2)
            pv = int(prev.get("vol") or 0)
            # Never dump cumulative day volume into a mid-day bar when prev volume was 0
            if vol > 0 and vol >= pv and ((not first and pv > 0) or key == "09:15"):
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
            if vol > 0 and vol >= pv and ((not first and pv > 0) or key == "09:15"):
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
            if vol > 0 and vol >= pv and ((not first and pv > 0) or key == "09:15"):
                r5[4] = int(r5[4]) + (vol - pv)
            last[sym] = {"close": ltp, "vol": vol, "high": qh, "low": ql}
            if qh > 0 and ql > 0:
                # Broker day high/low are exact prints (not 15s samples): used to screen for a
                # wick the samples missed; the exact 1m candle still decides the call.
                _LIVE_BARS.setdefault("dayhl", {})[sym] = [qh, ql]
        # Drop 1m bars older than 50 minutes.
        cutoff = (now_ist - datetime.timedelta(minutes=50)).strftime("%H:%M")
        for _s in list(m1):
            _m = m1[_s]
            for _k in [k for k in _m if k < cutoff]:
                _m.pop(_k, None)


_YF_FALLBACK_STATE: Dict[str, Any] = {"last_ts": 0.0}


def _yf_poll_1m_fallback(today_d: str, syms: List[str]) -> Dict[str, Dict[str, Any]]:
    """Automatic Yahoo Finance 1m fallback when Angel One get_quotes returns HTTP 403 / empty.

    Downloads today's 1m NSE candles in batches of 100, fills _LIVE_BARS['m1'] (last 50m)
    and _LIVE_BARS['bars'] (true 15m OHLCV aggregated strictly from 1m bars — zero cumulative
    DayHigh/DayLow pollution), and returns a quote map {sym: {ltp, open, high, low, volume}}.
    """
    now_t = time.time()
    if now_t - float(_YF_FALLBACK_STATE.get("last_ts") or 0.0) < 45.0:
        return {}
    _YF_FALLBACK_STATE["last_ts"] = now_t
    try:
        import yfinance as yf
    except Exception:
        return {}
    out_q: Dict[str, Dict[str, Any]] = {}
    now_ist = _now_ist()
    cutoff_m1 = (now_ist - datetime.timedelta(minutes=50)).strftime("%H:%M")
    t0 = time.time()
    batch_sz = 100
    for i in range(0, len(syms), batch_sz):
        chunk = [s for s in syms[i:i + batch_sz] if s]
        tickers = [f"{s}.NS" for s in chunk]
        try:
            df = yf.download(tickers, period="1d", interval="1m", progress=False, group_by="ticker", threads=True)
        except Exception:
            continue
        if df is None or getattr(df, "empty", True):
            continue
        multi = isinstance(df.columns, pd.MultiIndex)
        lvl0 = set(df.columns.get_level_values(0)) if multi else set()
        with _LIVE_BARS_LOCK:
            m1_all = _LIVE_BARS.setdefault("m1", {})
            b15_all = _LIVE_BARS.setdefault("bars", {})
            for sym, tk in zip(chunk, tickers):
                try:
                    sub = df[tk] if (multi and tk in lvl0) else (df if (not multi and len(chunk) == 1) else None)
                    if sub is None or sub.empty:
                        continue
                    sub = sub.dropna(subset=["Close"])
                    if sub.empty:
                        continue
                    idx = sub.index
                    if idx.tz is not None:
                        idx = idx.tz_convert("Asia/Kolkata")
                    else:
                        idx = idx.tz_localize("UTC").tz_convert("Asia/Kolkata")
                    # keep only today's session bars 09:15..15:30
                    m1_sym = m1_all.setdefault(sym, {})
                    b15_buckets: Dict[str, List[List[float]]] = {}
                    day_o = day_h = day_l = day_c = day_v = 0.0
                    for ts, row in zip(idx, sub.itertuples(index=False)):
                        if ts.strftime("%Y-%m-%d") != today_d:
                            continue
                        hm = ts.strftime("%H:%M")
                        if hm < "09:15" or hm > "15:30":
                            continue
                        o = float(row.Open); h = float(row.High); l = float(row.Low); c = float(row.Close); v = float(row.Volume or 0.0)
                        if not (o > 0 and h > 0 and l > 0 and c > 0):
                            continue
                        if day_o == 0.0:
                            day_o = o; day_h = h; day_l = l
                        else:
                            if h > day_h: day_h = h
                            if l < day_l: day_l = l
                        day_c = c; day_v += v
                        if hm >= cutoff_m1:
                            m1_sym[hm] = [round(o, 2), round(h, 2), round(l, 2), round(c, 2), int(round(v))]
                        mm = ts.hour * 60 + ts.minute
                        b0 = ((mm - 555) // 15) * 15 + 555
                        blbl = f"{b0 // 60:02d}:{b0 % 60:02d}"
                        b15_buckets.setdefault(blbl, []).append([o, h, l, c, v])
                    if day_c > 0:
                        b15_sym = b15_all.setdefault(sym, {})
                        for blbl, rows_b in b15_buckets.items():
                            b15_sym[blbl] = [
                                round(rows_b[0][0], 2),
                                round(max(x[1] for x in rows_b), 2),
                                round(min(x[2] for x in rows_b), 2),
                                round(rows_b[-1][3], 2),
                                int(round(sum(x[4] for x in rows_b))),
                            ]
                        out_q[sym] = {
                            "ltp": round(day_c, 2),
                            "open": round(day_o, 2),
                            "high": round(day_h, 2),
                            "low": round(day_l, 2),
                            "volume": int(round(day_v)),
                            "source": "YAHOO_1M_FALLBACK",
                        }
                except Exception:
                    continue
    if out_q:
        print(f"[StrategyLiveTracker] Yahoo Finance 1m fallback filled {len(out_q)}/{len(syms)} stocks in {time.time() - t0:.1f}s (Angel 403 backup)")
    return out_q


def _live_bars_poll(today_d: str, syms: List[str]) -> int:
    quotes: Dict[str, Dict[str, Any]] = {}
    try:
        from backend_py.engine.live_data_router import get_quotes as _router_quotes
        quotes = _router_quotes(syms, max_age_seconds=10.0) or {}
        if quotes:
            missing = [s for s in syms if s not in quotes]
            if missing and len(missing) < len(syms) // 2:
                quotes.update(_router_quotes(missing, max_age_seconds=2.0) or {})
    except Exception as exc:
        print(f"[StrategyLiveTracker] live bars poll error: {exc}")
    if len(quotes) < max(50, len(syms) // 5):
        yf_q = _yf_poll_1m_fallback(today_d, syms)
        if yf_q:
            for s, q in yf_q.items():
                quotes.setdefault(s, q)
            _live_bars_save(force=True)
            _angel_day_hl_note_quotes(today_d, yf_q)
            return len(quotes)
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
        h10_max = float(r.get("h10_max") or h3_max)
        h20_max = float(r.get("h20_max") or h3_max)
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
        req_vr = 2.0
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
        req_vr = 2.0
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
        if not (0.010 <= rp <= 0.025):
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


def _of_ctx_span(m1: Dict[str, Any], lo: int, hi: int, prev_lo: int, prev_hi: int,
                 source: str = "QUOTE_1M_ESTIMATED") -> Dict[str, Any]:
    """Order-flow context from 1m bars (exact broker candles in the live sweep path) over [lo, hi) vs [prev_lo, prev_hi)."""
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
        "orderflow_source": source,
    }


def _quote_of_ctx(m1: Dict[str, Any], bar_lbl: str, sym: str,
                  source: str = "QUOTE_1M_ESTIMATED") -> Dict[str, Any]:
    b0 = int(bar_lbl[:2]) * 60 + int(bar_lbl[3:5])
    ctx = _of_ctx_span(m1, b0, b0 + 15, b0 - 15, b0, source=f"{source}_OHLC_PROXY")
    # Compute session CVD proxy up to end of the 15m bar as fallback
    end_lbl = f"{(b0 + 15) // 60:02d}:{(b0 + 15) % 60:02d}"
    sess_cvd = 0.0
    for _mk, _mv in sorted(m1.items()):
        if _mk < end_lbl and isinstance(_mv, list) and len(_mv) >= 5:
            _mo, _mc, _mvol = float(_mv[0]), float(_mv[3]), float(_mv[4] or 0.0)
            sess_cvd += _mvol if _mc > _mo else (-_mvol if _mc < _mo else 0.0)
    ctx["session_cvd"] = round(sess_cvd, 1)
    # Upgrade to real orderflow_engine delta/CVD if live footprint data exists for this bar
    try:
        from backend_py.engine.orderflow_engine import orderflow_engine
        _target_end = f"{(b0 + 10) // 60:02d}:{(b0 + 10) % 60:02d}"
        _res = orderflow_engine.get_deltas(sym, interval=300000)
        _deltas = _res.get("deltas") or [] if isinstance(_res, dict) else []
        for _row in reversed(_deltas):
            _tstr = str(_row.get("time") or "")
            if _target_end in _tstr or bar_lbl in _tstr:
                _bv = float(_row.get("buyVolume") or 0.0)
                _sv = float(_row.get("sellVolume") or 0.0)
                _tv = _bv + _sv
                if _tv > 0:
                    _real_d = round(100.0 * (_bv - _sv) / _tv, 1)
                    if ctx.get("m5_footprints"):
                        ctx["m5_footprints"][-1]["delta_pct"] = _real_d
                    if _row.get("cvd") is not None:
                        ctx["session_cvd"] = float(_row.get("cvd"))
                    ctx["orderflow_source"] = "LIVE_ORDERFLOW_DELTA"
                break
    except Exception:
        pass
    return ctx


_EXACT_CTX_CACHE: Dict[str, Any] = {}


_LOCAL_HIST_META_CACHE: Dict[str, Any] = {}
_LOCAL_HIST_META_LOADED = False


def _get_local_hist_meta(sym: str) -> Optional[Dict[str, Any]]:
    """Fast local fallback for ATR(14), vol20 median, and prior_red from data/ohlcv_15m & data/ohlcv_angel."""
    global _LOCAL_HIST_META_LOADED
    if not _LOCAL_HIST_META_LOADED:
        _LOCAL_HIST_META_LOADED = True
        try:
            d15 = ROOT_DIR / "data" / "ohlcv_15m"
            if d15.exists():
                for fp in d15.glob("*.json"):
                    try:
                        cands = json.loads(fp.read_text(encoding="utf-8")).get("candles") or []
                        sub = cands[-30:]
                        if len(sub) >= 15:
                            trs = []
                            for _ti in range(len(sub) - 14, len(sub)):
                                _hi_t = float(sub[_ti][2])
                                _lo_t = float(sub[_ti][3])
                                _pc_t = float(sub[_ti - 1][4]) if _ti > 0 else _lo_t
                                trs.append(max(_hi_t - _lo_t, abs(_hi_t - _pc_t), abs(_lo_t - _pc_t)))
                            vs = [float(x[5] or 0) for x in sub[-20:] if float(x[5] or 0) > 0]
                            atr_v = float(np.mean(trs))
                            v20_v = float(np.median(vs)) if vs else 0.0
                            if atr_v > 0 and v20_v > 0:
                                _LOCAL_HIST_META_CACHE[fp.stem.upper()] = {"atr14": atr_v, "vol20": v20_v, "prior_red": False}
                    except Exception:
                        continue
            da = ROOT_DIR / "data" / "ohlcv_angel"
            if da.exists():
                for sym_k, meta in list(_LOCAL_HIST_META_CACHE.items()):
                    fp_a = da / f"{sym_k}.json"
                    if fp_a.exists():
                        try:
                            ca = json.loads(fp_a.read_text(encoding="utf-8")).get("candles") or []
                            if ca:
                                meta["prior_red"] = float(ca[-1][4]) < float(ca[-1][1])
                        except Exception:
                            pass
        except Exception:
            pass
    return _LOCAL_HIST_META_CACHE.get(sym.upper())


def _exact_ctx_from_live_bars(sym: str, today_str: str) -> Optional[Dict[str, Any]]:
    """Priority-2 fallback when Angel One getCandleData 1m is queued or HTTP 403 rate-limited.

    Builds the same context shape as _exact_ctx from live quote-built _LIVE_BARS (1m/5m/15m)
    plus cached ATR(14), vol20 median, and prior_red from _get_local_hist_meta.
    """
    meta = _get_local_hist_meta(sym)
    with _LIVE_BARS_LOCK:
        _b15 = dict((_LIVE_BARS.get("bars") or {}).get(sym) or {})
        _b5 = dict((_LIVE_BARS.get("m5") or {}).get(sym) or {})
        _m1 = dict((_LIVE_BARS.get("m1") or {}).get(sym) or {})
    if not _b15 and not _b5:
        return None
    if meta:
        atr_fb = float(meta.get("atr14") or 0.0)
        vol20_fb = float(meta.get("vol20") or 0.0)
        prior_red_fb = bool(meta.get("prior_red", False))
    else:
        # Fallback for liquid names absent from data/ohlcv_15m (e.g. SUZLON, YESBANK, GMRAIRPORT, INOXWIND)
        _src = _b15 if len(_b15) >= 3 else _b5
        _vals = [rv for rv in _src.values() if isinstance(rv, (list, tuple)) and len(rv) >= 5 and float(rv[3]) > 0]
        if len(_vals) < 3:
            return None
        atr_fb = float(np.mean([max(float(rv[1]) - float(rv[2]), 0.0) for rv in _vals]))
        _vs = [float(rv[4]) for rv in _vals if float(rv[4]) > 0]
        vol20_fb = float(np.median(_vs)) if _vs else 0.0
        prior_red_fb = False
    if atr_fb <= 0 or vol20_fb <= 0:
        return None
    out: Dict[str, Any] = {
        "m1": _m1,
        "prior_red": prior_red_fb,
        "prev_day_avg_v": 0.0,
        "p_vah": 0.0,
        "source": "LIVE_BARS_FALLBACK",
    }
    for tag, src_rows, v_scale in (("15", _b15, 1.0), ("5", _b5, 1.0 / 3.0)):
        rows: Dict[str, List[float]] = {}
        atr_by: Dict[str, float] = {}
        vol20_by: Dict[str, float] = {}
        vwap_by: Dict[str, float] = {}
        ema50_by: Dict[str, float] = {}
        _cpv = 0.0
        _cv = 0.0
        for lbl in sorted(src_rows.keys()):
            rv = src_rows[lbl]
            if not isinstance(rv, (list, tuple)) or len(rv) < 5:
                continue
            _ro, _rh, _rl, _rc, _rv = float(rv[0]), float(rv[1]), float(rv[2]), float(rv[3]), float(rv[4])
            if _rc <= 0:
                continue
            rows[lbl] = [_ro, _rh, _rl, _rc, _rv]
            _cpv += ((_rh + _rl + _rc) / 3.0) * _rv
            _cv += _rv
            if _cv > 0:
                vwap_by[lbl] = _cpv / _cv
            atr_by[lbl] = atr_fb
            vol20_by[lbl] = vol20_fb * v_scale
        out[f"rows{tag}"] = rows
        out[f"atr_by{tag}"] = atr_by
        out[f"vol20_by{tag}"] = vol20_by
        out[f"vwap_by{tag}"] = vwap_by
        out[f"ema50_by{tag}"] = ema50_by
    return out


def _exact_ctx(sym: str, today_str: str) -> Optional[Dict[str, Any]]:
    """Exact broker-candle context for one live sweep candidate.

    Priority 1: Angel One 1m OHLCV candles (exact broker prints).
    Priority 2 (when getCandleData is HTTP 403 rate-limited / still queued): instant live
      Angel One quote-built 1m/5m/15m bars (_LIVE_BARS) + cached ATR(14) & vol20 median
      from data/ohlcv_15m so valid sweeps are never dropped due to 403 starvation.
    """
    key = f"{sym}_{today_str}"
    df1 = _exact_df_fresh(sym, today_str)
    if df1 is None or df1.empty:
        return _exact_ctx_from_live_bars(sym, today_str)
    ck = f"{key}_{len(df1)}_{df1.index[-1]}"
    hit = _EXACT_CTX_CACHE.get(key)
    if hit and hit[0] == ck:
        return hit[1]
    try:
        d = df1.copy()
        d.columns = [str(c).lower() for c in d.columns]
        if d.index.tz is not None:
            d.index = d.index.tz_convert("Asia/Kolkata").tz_localize(None)
        tday = d[d.index.strftime("%Y-%m-%d") == today_str]
        if tday.empty or len(tday) < 2:
            return None
        m1: Dict[str, List[float]] = {}
        for ts, r in tday.iterrows():
            m1[ts.strftime("%H:%M")] = [float(r["open"]), float(r["high"]), float(r["low"]),
                                       float(r["close"]), float(r["volume"])]
        pdays = d[d.index.strftime("%Y-%m-%d") < today_str]
        prior_red = False
        prior_day_ret_pct = 0.0
        _prior_day_close = 0.0
        _prev_day_avg_v = 0.0
        _p_vah = 0.0
        if not pdays.empty:
            _last_pd = pdays.index[-1].strftime("%Y-%m-%d")
            _pday_df = pdays[pdays.index.strftime("%Y-%m-%d") == _last_pd]
            if not _pday_df.empty:
                _p_o0 = float(_pday_df["open"].iloc[0])
                _p_c1 = float(_pday_df["close"].iloc[-1])
                _prior_day_close = _p_c1
                prior_red = _p_c1 < _p_o0
                prior_day_ret_pct = ((_p_c1 - _p_o0) / _p_o0 * 100.0) if _p_o0 > 0 else 0.0
                try:
                    _pd15 = _pday_df.resample("15min", origin="start_day", offset="15min").agg({"volume": "sum"}).dropna()
                    _pd15 = _pd15[(_pd15.index.strftime("%H:%M") >= "09:15") & (_pd15.index.strftime("%H:%M") < "15:15")]
                    if not _pd15.empty:
                        _prev_day_avg_v = float(_pd15["volume"].mean())
                except Exception:
                    _prev_day_avg_v = 0.0
                try:
                    # Prior-day VAH from the same 24-bin volume profile used by the OF2 study.
                    _plo = float(_pday_df["low"].min())
                    _phi = float(_pday_df["high"].max())
                    if _phi > _plo:
                        _step = (_phi - _plo) / 24.0
                        _hist = np.zeros(24, dtype=float)
                        for _, _pr in _pday_df.iterrows():
                            _pv = float(_pr["volume"] or 0.0)
                            if _pv <= 0:
                                continue
                            _tp = (float(_pr["high"]) + float(_pr["low"]) + float(_pr["close"])) / 3.0
                            _bi = int((_tp - _plo) / _step)
                            _bi = 23 if _bi >= 24 else (0 if _bi < 0 else _bi)
                            _hist[_bi] += _pv
                        _tot = float(_hist.sum())
                        if _tot > 0:
                            _pi = int(np.argmax(_hist))
                            _acc = _hist[_pi]
                            _li = _ri = _pi
                            while _acc < 0.70 * _tot and (_li > 0 or _ri < 23):
                                _lv = _hist[_li - 1] if _li > 0 else -1.0
                                _rv = _hist[_ri + 1] if _ri < 23 else -1.0
                                if _rv >= _lv and _ri < 23:
                                    _ri += 1
                                    _acc += _hist[_ri]
                                elif _li > 0:
                                    _li -= 1
                                    _acc += _hist[_li]
                                else:
                                    break
                            _p_vah = _plo + (_ri + 1) * _step
                except Exception:
                    _p_vah = 0.0
        out: Dict[str, Any] = {"m1": m1, "prior_red": prior_red,
                              "prior_day_ret_pct": prior_day_ret_pct,
                              "prior_day_close": _prior_day_close,
                              "day_open": float(tday["open"].iloc[0]),
                              "prev_day_avg_v": _prev_day_avg_v, "p_vah": _p_vah}
        for tag, rule in (("15", "15min"), ("5", "5min")):
            df = d.resample(rule, origin="start_day", offset="15min").agg({
                "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
            }).dropna(subset=["open", "high", "low", "close"])
            rows: Dict[str, List[float]] = {}
            atr_by: Dict[str, float] = {}
            vol20_by: Dict[str, float] = {}
            vwap_by: Dict[str, float] = {}
            ema50_by: Dict[str, float] = {}
            if not df.empty:
                pc = df["close"].shift(1)
                tr = np.maximum(df["high"] - df["low"],
                                np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
                df["atr14"] = tr.rolling(14).mean()
                df["vol20"] = df["volume"].rolling(20).mean().shift(1)
                df["ema50"] = df["close"].ewm(span=50, adjust=False).mean()
                tdf = df[df.index.strftime("%Y-%m-%d") == today_str]
                _cpv = 0.0
                _cv = 0.0
                for ts, r in tdf.iterrows():
                    lbl = ts.strftime("%H:%M")
                    _ro, _rh, _rl, _rc, _rv = float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]), float(r["volume"])
                    rows[lbl] = [_ro, _rh, _rl, _rc, _rv]
                    _cpv += ((_rh + _rl + _rc) / 3.0) * _rv
                    _cv += _rv
                    if _cv > 0:
                        vwap_by[lbl] = _cpv / _cv
                    if pd.notna(r["atr14"]):
                        atr_by[lbl] = float(r["atr14"])
                    if pd.notna(r["vol20"]):
                        vol20_by[lbl] = float(r["vol20"])
                    if pd.notna(r["ema50"]):
                        ema50_by[lbl] = float(r["ema50"])
            out[f"rows{tag}"] = rows
            out[f"atr_by{tag}"] = atr_by
            out[f"vol20_by{tag}"] = vol20_by
            out[f"vwap_by{tag}"] = vwap_by
            out[f"ema50_by{tag}"] = ema50_by
        if len(_EXACT_CTX_CACHE) > 3000:
            _EXACT_CTX_CACHE.clear()
        _EXACT_CTX_CACHE[key] = (ck, out)
        return out
    except Exception:
        return None


def _is_top_sweep_or_doji(o: float, h: float, l: float, c: float, lvl: float, min_wick: float, near_pct: float = 0.0) -> bool:
    """True only if bar truly sweeps above lvl (h > lvl), closes back below (c < lvl), with >= min_wick upper wick."""
    if lvl <= 0:
        return False
    rng = h - l
    if rng <= 0:
        return False
    hi_w = (h - max(o, c)) / rng
    return h > lvl and c < lvl and hi_w >= min_wick


def _fvg_short_live_check(rows5: Dict[str, Any], latest_t: str,
                          vwap5: Optional[Dict[str, float]] = None,
                          ema5: Optional[Dict[str, float]] = None,
                          vol5: Optional[Dict[str, float]] = None,
                          atr5: Optional[Dict[str, float]] = None,
                          require_filters: bool = True) -> Optional[Dict[str, Any]]:
    """Return a live SHORT FVG-retest signal on the latest closed 5m bar, or None.

    With require_filters=True the four feature maps are required and the finalist
    filters apply: stock up on the day, displacement volume >= 1.0x, and price NOT
    below both VWAP and EMA50 at the retest bar. With require_filters=False the maps
    are not needed (cheap screen only).
    """
    if require_filters and (vwap5 is None or ema5 is None or vol5 is None or atr5 is None):
        return None
    try:
        times = sorted(str(t) for t in rows5.keys() if "09:15" <= str(t) <= str(latest_t))
        if len(times) < 11 or times[-1] != str(latest_t) or times[0] != "09:15":
            return None
        rows = [rows5[t] for t in times]
        o, h, l, c = [[float(r[k]) for r in rows] for k in range(4)]
        v = [float(r[4]) for r in rows]
        if any(x <= 0 for x in c):
            return None
        zone: Optional[Dict[str, Any]] = None
        idx = len(times) - 1
        day_open = o[0]
        for i in range(2, idx + 1):
            t_i = times[i]
            minute = int(t_i[:2]) * 60 + int(t_i[3:5])
            if i >= 10 and zone is not None:
                z = zone
                if i - z["i"] > 12 or minute > 14 * 60 + 30:
                    zone = None
                elif h[i] >= z["lo"]:
                    if c[i] > z["hi"]:
                        zone = None
                    elif c[i] < o[i] and c[i] < z["mid"]:
                        zone = None
                        if i == idx:
                            day_ret = ((c[i] - day_open) / day_open * 100.0) if day_open > 0 else 0.0
                            if not (570 <= minute <= 690) or day_ret <= 0:
                                return None
                            if require_filters:
                                _vw = float(vwap5.get(t_i) or 0.0)
                                _em = float(ema5.get(t_i) or 0.0)
                                if z["rvol"] < 1.0 or _vw <= 0 or _em <= 0 or (c[i] < _vw and c[i] < _em):
                                    return None
                            return {
                                "bar_time": t_i, "entry": float(c[i]),
                                "stop": float(z["hi"] + 0.2 * z["atr"]),
                                "zone_lo": float(z["lo"]), "zone_hi": float(z["hi"]),
                                "rvol": float(z["rvol"]), "day_ret": float(day_ret),
                            }
            if i >= 2 and minute <= 14 * 60 + 30 and l[i - 2] > h[i] and c[i - 1] < o[i - 1]:
                lo_z, hi_z = float(h[i]), float(l[i - 2])
                if hi_z > lo_z:
                    _atr_i = float(atr5.get(t_i) or 0.0) if atr5 else 0.0
                    if require_filters and (_atr_i <= 0 or float(ema5.get(t_i) or 0.0) <= 0):
                        continue
                    _rv = 0.0
                    if vol5:
                        _v20 = float(vol5.get(times[i - 1]) or 0.0)
                        _rv = (v[i - 1] / _v20) if _v20 > 0 else 0.0
                    zone = {"i": i, "lo": lo_z, "hi": hi_z, "mid": 0.5 * (lo_z + hi_z),
                            "atr": _atr_i, "rvol": _rv}
        return None
    except Exception:
        return None


def _has_active_5m_tape(df1_a: Optional[Any], m1_fallback: Optional[Dict[str, Any]],
                        today_str: str, b0: int, bar_mins: int,
                        bar_close: float, bar_vol: float) -> bool:
    """Block dead/illiquid/empty 5m charts (e.g. INDOBORAX flat dashes & missing 5m bars).

    Requires:
      1. Sweep bar turnover >= Rs 5,00,000 (real participation, not dust prints).
      2. Every 5m sub-bar inside the sweep bar has volume > 0 and high > low.
      3. Across the last 30 min (6 x 5m slots ending at b0 + bar_mins):
         - at least 5 of 6 slots have volume > 0 (no empty/frozen 5m gaps)
         - at least 4 of 6 slots have high > low (not flat single-price dashes).
    """
    try:
        if bar_close <= 0 or bar_vol <= 0 or (bar_close * bar_vol) < 500_000.0:
            return False
        end_m = b0 + bar_mins
        # Check last 6 five-minute slots ending at end_m (clamped to 09:15)
        open_m = 9 * 60 + 15
        slots = [m for m in range(end_m - 30, end_m, 5) if m >= open_m]
        if not slots:
            return False

        def _slot_hv(sm: int):
            if df1_a is not None and not df1_a.empty:
                ts = pd.Timestamp(f"{today_str} {sm // 60:02d}:{sm % 60:02d}:00")
                te = ts + pd.Timedelta(minutes=5)
                sub = df1_a[(df1_a.index >= ts) & (df1_a.index < te)]
                if sub.empty:
                    return 0.0, 0.0, 0.0
                return float(sub["high"].max()), float(sub["low"].min()), float(sub["volume"].sum())
            if m1_fallback:
                hs, ls, vs = [], [], 0.0
                for lm in range(sm, sm + 5):
                    lbl = f"{lm // 60:02d}:{lm % 60:02d}"
                    vv = m1_fallback.get(lbl)
                    if isinstance(vv, (list, tuple)) and len(vv) >= 5:
                        hs.append(float(vv[1]))
                        ls.append(float(vv[2]))
                        vs += float(vv[4])
                if not hs:
                    return 0.0, 0.0, 0.0
                return max(hs), min(ls), vs
            return 0.0, 0.0, 0.0

        active_v = 0
        active_r = 0
        for sm in slots:
            sh, sl, sv = _slot_hv(sm)
            in_sweep = (b0 <= sm < end_m)
            if in_sweep and (sv <= 0 or sh <= sl):
                return False
            if sv > 0:
                active_v += 1
            if sh > sl:
                active_r += 1
        need_v = max(1, len(slots) - 1)   # e.g. 5 of 6
        need_r = max(1, len(slots) - 2)   # e.g. 4 of 6
        return active_v >= need_v and active_r >= need_r
    except Exception:
        return True


def _verify_angel_bar_sweep(sym: str, today_str: str, bar_lbl: str, bar_mins: int,
                            side: str, pdh: float, pdl: float, min_wick: float,
                            require_dir_body: bool = True, m1_fallback: Optional[Dict[str, Any]] = None,
                            quote_bar: Optional[Any] = None, min_vol: float = 0.0,
                            allow_doji_near: bool = False):
    """Verify a sweep candidate on EXACT Angel One 1m candles only.

    Quote-built 15s sample bars and 10s LTP snapshots are not exact: they miss wicks
    between samples and understate volume. They are never accepted here and never used
    as a fallback. When exact candles are not available the candidate is skipped and
    retried on the next 3-second tick (it is not rejected).
    """
    try:
        b0 = int(bar_lbl[:2]) * 60 + int(bar_lbl[3:5])
        if bar_mins not in (5, 15):
            return None
        df1_a = _exact_df_fresh(sym, today_str)
        if df1_a is not None and not df1_a.empty:
            df1_a = df1_a.copy()
            df1_a.columns = [str(c).lower() for c in df1_a.columns]
            if df1_a.index.tz is not None:
                df1_a.index = df1_a.index.tz_convert("Asia/Kolkata").tz_localize(None)
            t_start = pd.Timestamp(f"{today_str} {b0 // 60:02d}:{b0 % 60:02d}:00")
            t_end = t_start + pd.Timedelta(minutes=bar_mins)
            sub = df1_a[(df1_a.index >= t_start) & (df1_a.index < t_end)]
            if sub.empty:
                return None
            o = float(sub["open"].iloc[0])
            h = float(sub["high"].max())
            l = float(sub["low"].min())
            c = float(sub["close"].iloc[-1])
            v = float(sub["volume"].sum())
        elif m1_fallback:
            # Priority-2 fallback when Angel One getCandleData is queued / HTTP 403 rate-limited:
            # Aggregate STRICTLY from per-minute live bars (NEVER from quote_bar / cumulative DayHigh).
            # Require near-complete bar coverage so partial bars after a restart can't fake wicks/RVOL.
            sub_m = []
            for _lm in range(b0, b0 + bar_mins):
                _lbl = f"{_lm // 60:02d}:{_lm % 60:02d}"
                _mv = m1_fallback.get(_lbl)
                if isinstance(_mv, (list, tuple)) and len(_mv) >= 5 and float(_mv[3]) > 0:
                    sub_m.append((_lbl, [float(x) for x in _mv[:5]]))
            need_m = 12 if bar_mins == 15 else 4
            if len(sub_m) < need_m:
                return None
            sub_m.sort(key=lambda x: x[0])
            o = sub_m[0][1][0]
            h = max(x[1][1] for x in sub_m)
            l = min(x[1][2] for x in sub_m)
            c = sub_m[-1][1][3]
            v = sum(x[1][4] for x in sub_m)
        else:
            return None
        if not (o > 0 and h > 0 and l > 0 and c > 0):
            return None
        if min_vol > 0 and v < min_vol:
            return None
        if not _has_active_5m_tape(df1_a if (df1_a is not None and not df1_a.empty) else None,
                                   m1_fallback, today_str, b0, bar_mins, c, v):
            return None
        rng = h - l
        if rng <= 0:
            return None
        if side == "SHORT":
            w = (h - max(o, c)) / rng
            if allow_doji_near:
                ok = _is_top_sweep_or_doji(o, h, l, c, pdh, min_wick) and (not require_dir_body or c < o or abs(c - o) / rng <= 0.25)
            else:
                ok = (pdh > 0 and h > pdh and c < pdh and w >= min_wick and (not require_dir_body or c < o))
            return (o, h, l, c, v, w) if ok else None
        w = (min(o, c) - l) / rng
        ok = (pdl > 0 and l < pdl and c > pdl and w >= min_wick and (not require_dir_body or c > o))
        return (o, h, l, c, v, w) if ok else None
    except Exception:
        return None


def _fast_sweep_tick() -> List[Dict[str, Any]]:
    """Real-time sweep calls, ticked every 3 s, decided on EXACT Angel One 1m candles.

    The 15s quote-built bars only choose which symbols to look at. For each candidate the
    exact broker 1m candles supply the sweep bar (wick, close-back-inside, body), ATR(14),
    the prior-20-bar volume (RVOL), the 5m delta and the 1m confirmation entry. No call is
    made when exact candles are not available. All ~1,000 stocks are screened.
    """
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    if is_strategies_paused():
        _fast_state_write({"at": now.isoformat(), "hhmm": hhmm, "window": False, "paused": True})
        return []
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
        dayhl_snap = dict(_LIVE_BARS.get("dayhl") or {})
    if not bars_snap:
        return []
    ref = _angel_ref_load(today_str).get("symbols") or {}
    if not ref:
        return []
    _fast_state_write({"at": now.isoformat(), "hhmm": hhmm, "window": True,
                       "labels": labels15, "labels5": labels5, "bars": len(bars_snap),
                       "m1": len(m1_snap), "m5": len(m5_snap), "ref": len(ref)})
    fno_set = set(_load_fno_symbols())
    with _LOCK:
        _h = _load_history()
        existing_keys = {(c.get("date"), c.get("strategy_id"), c.get("symbol"))
                         for c in _h.get("calls", [])}
    new_calls: List[Dict[str, Any]] = []
    _diag = {"screened": 0, "window": 0, "ctx": 0}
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
        _sid = call.get("strategy_id")
        if _sid in RETIRED_STRATEGY_IDS or _sid not in WANTED_LIVE_STRATEGY_IDS:
            return
        new_calls.append(call)
        existing_keys.add((today_str, _sid, call["symbol"]))

    # Live intraday breadth across bars_snap: 1,006-stock study showed SHORT sweeps
    # lose badly on strong bull days (>55% UP: ALL PF 0.69, OOS PF 0.73).
    _b_up = 0
    _b_tot = 0
    for _bs_rows in bars_snap.values():
        _b915 = _bs_rows.get("09:15")
        if isinstance(_b915, (list, tuple)) and len(_b915) >= 4 and float(_b915[0]) > 0:
            _b_last_k = max(_bs_rows.keys())
            _b_last = _bs_rows.get(_b_last_k)
            if isinstance(_b_last, (list, tuple)) and len(_b_last) >= 4 and float(_b_last[3]) > 0:
                _b_tot += 1
                if float(_b_last[3]) > float(_b915[0]):
                    _b_up += 1
    _mkt_up_pct = (_b_up / _b_tot * 100.0) if _b_tot >= 100 else 50.0
    _mkt_bull_day = (_b_tot >= 100 and _mkt_up_pct > 55.0)

    for sym, rows in bars_snap.items():
        r = ref.get(sym)
        if not r:
            continue
        pdh = float(r.get("pdh") or 0.0)
        pdl = float(r.get("pdl") or 0.0)
        h3_max = float(r.get("h3_max") or pdh)
        h10_max = float(r.get("h10_max") or h3_max)
        h20_max = float(r.get("h20_max") or h3_max)
        v1_levels = r.get("v1_levels") or {}
        eqh_2d = float(r.get("eqh_2d") or 0.0)
        eqh_3d = float(r.get("eqh_3d") or 0.0)
        eqh_10d = float(r.get("eqh_10d") or 0.0)
        eqh_15d = float(r.get("eqh_15d") or 0.0)
        tlq_hi = float(r.get("tlq_hi") or 0.0)
        is_inside_day = bool(r.get("is_inside_day", False))
        eqh_3d_08 = float(r.get("eqh_3d_08") or 0.0)
        eql_30d = float(r.get("eql_30d") or 0.0)
        eql_60d = float(r.get("eql_60d") or 0.0)
        if pdh <= 0 and pdl <= 0:
            continue
        cand15 = [t for t in labels15 if t in rows]
        rows5 = m5_snap.get(sym) or {}
        cand5 = [t for t in labels5 if t in rows5]
        if not cand15 and not cand5:
            continue
        # ---- Step 1: cheap screen on the 15s quote bars (screen only, never a decision) ----
        # Only a pierce that CLOSES BACK INSIDE the level with a visible wick is a sweep
        # candidate; a breakout close is not. This keeps broker-candle fetches small so the
        # exact-candle rate limit is not burned on hundreds of breakout names.
        _orb_q = rows.get("09:15")
        _orb_hi_q = float(_orb_q[1]) if (isinstance(_orb_q, (list, tuple)) and len(_orb_q) >= 5 and float(_orb_q[1]) > 0) else 0.0
        _hi_levels = [v for v in (pdh, h3_max, h10_max, h20_max, _orb_hi_q, eqh_2d, eqh_3d, eqh_10d, eqh_15d, tlq_hi, eqh_3d_08, *list(v1_levels.values())) if v > 0]
        _lo_levels = [v for v in (pdl, eql_30d, eql_60d) if v > 0]
        _cand_screen = False
        _v20_cs = float((_get_local_hist_meta(sym) or {}).get("vol20") or 0.0)
        for _src, _labs, _vmult in ((rows, cand15, 1.2), (rows5, cand5, 0.4)):
            for _t in _labs:
                _q = _src.get(_t)
                if not (isinstance(_q, (list, tuple)) and len(_q) >= 5):
                    continue
                _qo, _qh, _ql, _qc, _qv = float(_q[0]), float(_q[1]), float(_q[2]), float(_q[3]), float(_q[4])
                if _v20_cs > 0 and _qv < _v20_cs * _vmult:
                    continue
                _rng = _qh - _ql
                if _rng <= 0:
                    continue
                _hi_w = (_qh - max(_qo, _qc)) / _rng
                _lo_w = (min(_qo, _qc) - _ql) / _rng
                _rn_step_q = 10.0 if _qc < 100 else (50.0 if _qc < 500 else (100.0 if _qc < 2000 else (500.0 if _qc < 5000 else 1000.0)))
                _rn_q = (math.ceil(_qo / _rn_step_q) * _rn_step_q) if _qo > 0 else 0.0
                if (_rn_q > 0 and _qh > _rn_q and _qc <= _rn_q * 1.0015 and _hi_w >= 0.50) or any(_qh > v and _qc <= v * 1.0015 and _hi_w >= 0.50 for v in _hi_levels):
                    _cand_screen = True
                    break
                if any(_ql < v and _qc >= v * 0.9985 and _lo_w >= 0.50 for v in _lo_levels):
                    _cand_screen = True
                    break
            if _cand_screen:
                break
        if (not _cand_screen and "intraday_fvg_morning_short" not in RETIRED_STRATEGY_IDS
                and (today_str, "intraday_fvg_morning_short", sym) not in existing_keys
                and "09:30" <= hhmm <= "14:45" and labels5):
            _ft5 = labels5[-1]
            _fe5 = int(_ft5[:2]) * 60 + int(_ft5[3:5]) + 5
            if 0 <= now_min - _fe5 <= 2 and _ft5 in rows5:
                _cand_screen = _fvg_short_live_check(rows5, _ft5, require_filters=False) is not None
        if not _cand_screen:
            continue
        _diag["screened"] += 1
        # Only ask for exact candles when a candidate bar is still inside its confirmation
        # window (0..3 min after the bar close). An older bar can no longer produce a call, and
        # its fetch would waste the one-call-per-3.4s broker candle window.
        _win_ok = False
        for _t in cand15:
            _e = int(_t[:2]) * 60 + int(_t[3:5]) + 15
            if 0 <= now_min - _e <= 8:
                _win_ok = True
                break
        if not _win_ok:
            for _t in cand5:
                _e = int(_t[:2]) * 60 + int(_t[3:5]) + 5
                if 0 <= now_min - _e <= 6:
                    _win_ok = True
                    break
        if not _win_ok:
            continue
        _diag["window"] += 1
        # ---- Step 2: exact broker 1m candles decide shape, ATR, stop, RVOL, delta, entry ----
        ectx = _exact_ctx(sym, today_str)
        if ectx is None:
            continue  # exact 1m candles not cached yet: worker is fetching, retry in 3 s
        _diag["ctx"] += 1
        rows = ectx.get("rows15") or {}
        rows5 = ectx.get("rows5") or {}
        m1 = ectx.get("m1") or {}
        cand15 = [t for t in labels15 if t in rows]
        cand5 = [t for t in labels5 if t in rows5]
        if not cand15 and not cand5:
            continue
        _atr15 = ectx.get("atr_by15") or {}
        _vol15 = ectx.get("vol20_by15") or {}
        _vol5 = ectx.get("vol20_by5") or {}
        _lc = last_closed15 if last_closed15 in _atr15 else (cand15[-1] if cand15 else None)
        atr = float(_atr15.get(_lc) or 0.0) if _lc else 0.0
        vol20 = float(_vol15.get(_lc) or 0.0) if _lc else 0.0
        if atr <= 0 or vol20 <= 0:
            continue
        is_fno = sym in fno_set
        req_vr = 2.0
        _orb_row = rows.get("09:15")
        orb_hi = float(_orb_row[1]) if (isinstance(_orb_row, (list, tuple)) and len(_orb_row) >= 5 and float(_orb_row[1]) > 0) else 0.0
        orb_lo = float(_orb_row[2]) if (isinstance(_orb_row, (list, tuple)) and len(_orb_row) >= 5 and float(_orb_row[2]) > 0) else 0.0
        # If 09:15-09:30 ORB already touched/broke PDH, PDL, or 3D-High, that level's liquidity is spent
        _orb_pdh_fresh = pdh > 0 and (orb_hi <= 0 or orb_hi < pdh)
        _orb_pdl_fresh = pdl > 0 and (orb_lo <= 0 or orb_lo > pdl)
        _orb_h3_fresh = h3_max > 0 and (orb_hi <= 0 or orb_hi < h3_max)
        pdh_fresh, pdl_fresh, h3_fresh = _orb_pdh_fresh, _orb_pdl_fresh, _orb_h3_fresh

        _prior_red = bool(ectx.get("prior_red", False))
        _prior_day_ret_pct = float(ectx.get("prior_day_ret_pct", 0.0) or 0.0)
        _prior_day_close = float(ectx.get("prior_day_close", 0.0) or 0.0)
        _day_open = float(ectx.get("day_open", 0.0) or 0.0)
        _is_gap_up = (_prior_day_close > 0 and _day_open > _prior_day_close)
        # 1,006-stock study: shorting prior-day >+1.5% leaders loses (ALL PF 0.89, OOS PF 0.79).
        _not_strong_leader = (_prior_day_ret_pct <= 1.5)
        _vwap15 = ectx.get("vwap_by15") or {}
        # ---- 15m bars: Liquidity Sweep V1, Base (V3), Old/SSRN Fake Breakout V2
        for t in cand15:
            o, h, l, c, v = [float(x) for x in rows[t][:5]]
            # True per-bar freshness: ALL prior 15m bars strictly before t (not just 09:15-09:30)
            _prior_bars_t = [
                rows[_pt] for _pt in rows
                if "09:15" <= _pt < t and isinstance(rows[_pt], (list, tuple)) and len(rows[_pt]) >= 5
            ]
            _prior_hi_t = max((float(_pb[1]) for _pb in _prior_bars_t if float(_pb[1]) > 0), default=0.0)
            _prior_lo_t = min((float(_pb[2]) for _pb in _prior_bars_t if float(_pb[2]) > 0), default=0.0)
            pdh_fresh = pdh > 0 and (_prior_hi_t <= 0 or _prior_hi_t < pdh)
            pdl_fresh = pdl > 0 and (_prior_lo_t <= 0 or _prior_lo_t > pdl)
            h3_fresh = h3_max > 0 and (_prior_hi_t <= 0 or _prior_hi_t < h3_max)
            rng = h - l
            if rng <= 0:
                continue
            hi_w = (h - max(o, c)) / rng
            lo_w = (min(o, c) - l) / rng
            _v20_t = float(_vol15.get(t) or vol20)
            vr = v / _v20_t if _v20_t > 0 else 0.0
            # Reject corrupt/cumulative-volume RVOL spikes (e.g. 248x DRREDDY, 52.8x NAVINFLUOR)
            if vr > 20.0:
                continue
            hits = []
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
            if "09:30" <= t <= "14:45" and vr >= 2.0:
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
                        of_ctx2 = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                        m5_v2 = of_ctx2.get("m5_footprints") or [{}]
                        last_d_v2 = float(m5_v2[-1].get("delta_pct") or 0.0)
                        of_ok_v2 = (last_d_v2 <= -10.0) if v2_side == "SHORT" else (last_d_v2 >= 10.0)
                        if not (0.010 <= rp2 <= 0.025) or not of_ok_v2:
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
                                                      reason2, "ANGEL_1M_EXACT", now_iso)
                            call2["rvol_basis"] = "bars20"
                            call2["bar_time"] = t
                            _emit(call2)
            # ---- Liquidity Sweep V3 New (SHORT only, morning bar close 09:30-11:45, RVOL + last-5m delta aligned, 1m confirm within 2 min) ----
            sid_v3 = "intraday_15m_pdh_sweep_v3_new"
            v3_side = None
            if end_v <= 11 * 60 + 45 and vr >= req_vr:
                if h > pdh and c < pdh and (hi_w >= 0.60 or body_r <= 0.25):
                    v3_side = "SHORT"
            if v3_side and 0 <= now_min - end_v <= 6 and not (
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
                    of_ctx3 = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                    _m5_v3 = of_ctx3.get("m5_footprints") or [{}]
                    _d5_v3 = float(_m5_v3[-1].get("delta_pct") or 0.0)
                    _d5_ok_v3 = (_d5_v3 <= -10.0) if v3_side == "SHORT" else (_d5_v3 >= 10.0)
                    if not _d5_ok_v3:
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
                            if 0.010 <= rp3 <= 0.030:
                                dist3 = max(2.0 * abs(sl3 - ep3), ep3 * 0.010)
                                tgt3 = round((ep3 - dist3) if v3_side == "SHORT" else (ep3 + dist3), 2)
                                lvl3_txt = f"PDH {pdh:.2f}" if v3_side == "SHORT" else f"PDL {pdl:.2f}"
                                shape3_txt = (f"Wick {_w3 * 100:.0f}%" if _w3 >= 0.60 else f"Body {_body3 * 100:.0f}%")
                                reason3 = (f"V3 NEW {v3_side} Swept {lvl3_txt} ({shape3_txt}) | RVOL {vr:.1f}x | 5mD {_d5_v3:+.0f}% | "
                                           f"1m confirm {_lbl_c3} | 0.5 ATR SL, 2.0R Target | exit 15:15")
                                call3 = _build_sweep_call(sid_v3, "Liquidity Sweep V3 New", today_str, _lbl_c3,
                                                          sym, is_fno, v3_side, ep3, sl3, tgt3, vr, of_ctx3,
                                                          reason3, "ANGEL_1M_EXACT", now_iso)
                                call3["rvol_basis"] = "bars20"
                                call3["bar_time"] = t
                                _emit(call3)
                elif now_min > end_v + 2:
                    rejected.add((sid_v3, sym, t))
            # ---- Liquidity Sweep V6 (New Filter) ----
            if t >= "09:30" and end_v <= 14 * 60 + 45 and vr >= req_vr and 0 <= now_min - end_v <= 6 and hi_w >= 0.70:
                _v_specs = (
                    ("intraday_15m_sweep_v6", "Liquidity Sweep V6 (New Filter)", 0.70, True, 1.5, 0.008, True, False),
                )
                for _sid_o, _name_o, _min_wo, _req_ofo, _rmult_o, _mintgt_o, _use_fresh_o, _strict_morn_o in _v_specs:
                    if _strict_morn_o and end_v > 14 * 60 + 45:
                        continue
                    if (_sid_o in RETIRED_STRATEGY_IDS
                            or (today_str, _sid_o, sym) in existing_keys
                            or (_sid_o, sym, t) in rejected):
                        continue
                    _orb_lvl_name, _orb_lvl_val = None, 0.0
                    _v5_strict = _strict_morn_o
                    if (pdh_fresh if _use_fresh_o else pdh > 0) and (
                        (h > pdh and c < pdh and hi_w >= _min_wo) if _v5_strict else _is_top_sweep_or_doji(o, h, l, c, pdh, _min_wo)
                    ):
                        _orb_lvl_name, _orb_lvl_val = "PDH", pdh
                    elif t >= "09:45" and orb_hi > 0 and (
                        (h > orb_hi and c < orb_hi and hi_w >= _min_wo) if _v5_strict else _is_top_sweep_or_doji(o, h, l, c, orb_hi, _min_wo)
                    ):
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
                    _of_ctx_o = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                    _m5_o = _of_ctx_o.get("m5_footprints") or [{}]
                    _d5_o = float(_m5_o[-1].get("delta_pct") or 0.0)
                    if _req_ofo and _d5_o > -10.0:
                        rejected.add((_sid_o, sym, t))
                        continue
                    _vro = _verify_angel_bar_sweep(
                        sym, today_str, t, 15, "SHORT", _orb_lvl_val, 0.0, _min_wo, False,
                        m1_fallback=m1, quote_bar=rows.get(t), allow_doji_near=(not _v5_strict))
                    if _vro is None:
                        rejected.add((_sid_o, sym, t))
                        continue
                    _vo_o, _ho_o, _lo_o, _co_o, _vvo_o, _wo_o = _vro
                    _slo = round(_ho_o + 0.5 * atr, 2)
                    _rpo = abs(_slo - _epo) / _epo if _epo > 0 else 0.0
                    if not (0.010 <= _rpo <= 0.030) or _slo <= _epo:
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
                        _epo, _slo, _tgto, vr, _of_ctx_o, _reason_o, "ANGEL_1M_EXACT", now_iso,
                    )
                    _call_o["rvol_basis"] = "bars20"
                    _call_o["bar_time"] = t
                    _emit(_call_o)
            # ---- Top 3 Popular 704d Sweeps: Inside-Day (PF 1.63), Round-Number (PF 1.55), Standalone ORB15 (PF 1.51) ----
            if ("09:30" <= t <= "11:30" and not _mkt_bull_day and _not_strong_leader
                    and 2.0 <= vr <= 20.0 and 0 <= now_min - end_v <= 6 and hi_w >= 0.65):
                _rn_step = 10.0 if c < 100 else (50.0 if c < 500 else (100.0 if c < 2000 else (500.0 if c < 5000 else 1000.0)))
                _rn_lvl = (math.ceil(o / _rn_step) * _rn_step) if o > 0 else 0.0
                _pop_cands = []
                if is_inside_day and pdh > 0 and (_prior_hi_t <= 0 or _prior_hi_t < pdh) and h > pdh and c < pdh and (h - pdh) >= 0.15 * atr:
                    _pop_cands.append(("intraday_15m_insideday_sweep", "Inside-Day Sweep (65%W · 2xRVOL · 1.5R)", pdh, "INSIDE-DAY PDH"))
                if _rn_lvl > 0 and (_prior_hi_t <= 0 or _prior_hi_t < _rn_lvl) and h > _rn_lvl and c < _rn_lvl and (h - _rn_lvl) >= 0.15 * atr:
                    _pop_cands.append(("intraday_15m_roundnum_sweep", "Round-Number Sweep (65%W · 2xRVOL · 1.5R)", _rn_lvl, "ROUND-NUM"))
                if orb_hi > 0 and t >= "09:45" and (_prior_hi_t <= 0 or _prior_hi_t <= orb_hi) and h > orb_hi and c < orb_hi and (h - orb_hi) >= 0.15 * atr:
                    _pop_cands.append(("intraday_15m_orb15_sweep", "ORB15 High Sweep (65%W · 2xRVOL · 1.5R)", orb_hi, "ORB15 HIGH"))
                for _sid_p, _nm_p, _lvl_p, _tag_p in _pop_cands:
                    if _sid_p in RETIRED_STRATEGY_IDS or (today_str, _sid_p, sym) in existing_keys or (_sid_p, sym, t) in rejected:
                        continue
                    _conf_p = None
                    for _lbl_p in sorted(m1):
                        _vv_p = m1[_lbl_p]
                        if not isinstance(_vv_p, list) or len(_vv_p) < 5 or _lbl_p >= hhmm:
                            continue
                        _lm_p = int(_lbl_p[:2]) * 60 + int(_lbl_p[3:5])
                        if end_v <= _lm_p <= end_v + 1:
                            _o_p, _c_p = float(_vv_p[0]), float(_vv_p[3])
                            if _c_p < _o_p and _c_p < _lvl_p:
                                _conf_p = (_lbl_p, _c_p)
                                break
                    if _conf_p is None:
                        if now_min > end_v + 2:
                            rejected.add((_sid_p, sym, t))
                        continue
                    _lbl_cp, _ep_p = _conf_p
                    _ep_p = round(_ep_p, 2)
                    _sl_p = round(h + 0.5 * atr, 2)
                    _rp_p = ((_sl_p - _ep_p) / _ep_p) if _ep_p > 0 else 0.0
                    if _sl_p <= _ep_p or not (0.005 <= _rp_p <= 0.035):
                        rejected.add((_sid_p, sym, t))
                        continue
                    _tgt_p = round(_ep_p - max(1.5 * (_sl_p - _ep_p), _ep_p * 0.008), 2)
                    _of_ctx_p = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                    _reason_p = (
                        f"{_tag_p} SWEEP SHORT {_lvl_p:.2f} (Wick {hi_w * 100:.0f}%, Pierce {(h - _lvl_p) / atr:.2f}ATR) | "
                        f"RVOL {vr:.1f}x | Breadth {_mkt_up_pct:.0f}%UP | PrevDay {_prior_day_ret_pct:+.2f}% | "
                        f"1m confirm {_lbl_cp} | 0.5 ATR SL, 1.50R Target | exit 15:25"
                    )
                    _call_p = _build_sweep_call(
                        _sid_p, _nm_p, today_str, _lbl_cp, sym, is_fno, "SHORT",
                        _ep_p, _sl_p, _tgt_p, vr, _of_ctx_p, _reason_p, "ANGEL_1M_EXACT", now_iso,
                    )
                    _call_p["rvol_basis"] = "bars20"
                    _call_p["bar_time"] = t
                    _call_p["wick_pct"] = round(hi_w * 100.0, 1)
                    _call_p["pierce_atr"] = round((h - _lvl_p) / atr, 2)
                    _emit(_call_p)
            # ---- TLQ Trendline Liquidity Sweep (D-3>D-2>D-1 drop<=6% · 65%W · 2xRVOL · 1.50R) ----
            # 1,031 NSE, 704d: n=292 (0.41/d), WR 55.5%, PF 1.46 (stress 1.25), TR 1.57 / OOS 1.35, +47.8R, DD 7.8R
            sid_tlq = "intraday_15m_tlq_sweep_short"
            if (tlq_hi > 0 and (_prior_hi_t <= 0 or _prior_hi_t < tlq_hi)
                    and "09:30" <= t <= "11:15" and not _mkt_bull_day and _not_strong_leader
                    and 2.0 <= vr <= 20.0 and 0 <= now_min - end_v <= 6
                    and h > tlq_hi and c < tlq_hi and hi_w >= 0.65
                    and not (sid_tlq in RETIRED_STRATEGY_IDS or (today_str, sid_tlq, sym) in existing_keys
                             or (sid_tlq, sym, t) in rejected)):
                _conf_tlq = None
                for _lbl_tlq in sorted(m1):
                    _vv_tlq = m1[_lbl_tlq]
                    if not isinstance(_vv_tlq, list) or len(_vv_tlq) < 5 or _lbl_tlq >= hhmm:
                        continue
                    _lm_tlq = int(_lbl_tlq[:2]) * 60 + int(_lbl_tlq[3:5])
                    if end_v <= _lm_tlq <= end_v + 1:
                        _o_t1, _c_t1 = float(_vv_tlq[0]), float(_vv_tlq[3])
                        if _c_t1 < _o_t1 and _c_t1 < tlq_hi:
                            _conf_tlq = (_lbl_tlq, _c_t1)
                            break
                if _conf_tlq is None:
                    if now_min > end_v + 2:
                        rejected.add((sid_tlq, sym, t))
                else:
                    _lbl_ctlq, _ep_tlq = _conf_tlq
                    _ep_tlq = round(_ep_tlq, 2)
                    _sl_tlq = round(h + 0.5 * atr, 2)
                    _rp_tlq = ((_sl_tlq - _ep_tlq) / _ep_tlq) if _ep_tlq > 0 else 0.0
                    if _sl_tlq > _ep_tlq and 0.005 <= _rp_tlq <= 0.035:
                        _dist_tlq = max(1.5 * (_sl_tlq - _ep_tlq), _ep_tlq * 0.008)
                        _tgt_tlq = round(_ep_tlq - _dist_tlq, 2)
                        _of_ctx_tlq = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                        _reason_tlq = (
                            f"TLQ TRENDLINE SWEEP SHORT D-1 High {tlq_hi:.2f} (D-3>D-2>D-1, Wick {hi_w * 100:.0f}%) | "
                            f"RVOL {vr:.1f}x | Breadth {_mkt_up_pct:.0f}%UP | PrevDay {_prior_day_ret_pct:+.2f}% | "
                            f"1m confirm {_lbl_ctlq} | 0.5 ATR SL, 1.50R Target | exit 15:25"
                        )
                        _call_tlq = _build_sweep_call(
                            sid_tlq, "TLQ Trendline Sweep (65%W · 2xRVOL · 1.5R)", today_str, _lbl_ctlq,
                            sym, is_fno, "SHORT", _ep_tlq, _sl_tlq, _tgt_tlq, vr,
                            _of_ctx_tlq, _reason_tlq, "ANGEL_1M_EXACT", now_iso,
                        )
                        _call_tlq["rvol_basis"] = "bars20"
                        _call_tlq["bar_time"] = t
                        _call_tlq["wick_pct"] = round(hi_w * 100.0, 1)
                        _emit(_call_tlq)
                    else:
                        rejected.add((sid_tlq, sym, t))
            # ---- SSRN Volume Climax + Rally Exhaustion (3x RVOL · >=2 prior green 15m bars · 65%W · 0.25 ATR · 1.50R) ----
            # 998 NSE, 138d: n=77 (0.56/d), WR 61.0% [49.9-71.2], PF 1.75 (TR 2.25 / OOS 1.53), DD 4.4R, +16.5R
            sid_sce = "intraday_15m_ssrn_climax_exhaust"
            if (pdh_fresh and t >= "09:30" and end_v <= 11 * 60 + 30
                    and not _mkt_bull_day and _not_strong_leader
                    and 3.0 <= vr <= 20.0 and 0 <= now_min - end_v <= 6
                    and h > pdh and c < pdh and hi_w >= 0.65 and (h - pdh) >= 0.25 * atr
                    and not (sid_sce in RETIRED_STRATEGY_IDS or (today_str, sid_sce, sym) in existing_keys
                             or (sid_sce, sym, t) in rejected)):
                _bm_cur = int(t[:2]) * 60 + int(t[3:5])
                _p1_k = f"{(_bm_cur - 15) // 60:02d}:{(_bm_cur - 15) % 60:02d}"
                _p2_k = f"{(_bm_cur - 30) // 60:02d}:{(_bm_cur - 30) % 60:02d}"
                _b1_sce = rows.get(_p1_k)
                _b2_sce = rows.get(_p2_k)
                _two_greens = (
                    isinstance(_b1_sce, (list, tuple)) and len(_b1_sce) >= 4 and float(_b1_sce[3]) > float(_b1_sce[0])
                    and isinstance(_b2_sce, (list, tuple)) and len(_b2_sce) >= 4 and float(_b2_sce[3]) > float(_b2_sce[0])
                )
                if _two_greens:
                    _conf_sce = None
                    for _lbl_sce in sorted(m1):
                        _vv_sce = m1[_lbl_sce]
                        if not isinstance(_vv_sce, list) or len(_vv_sce) < 5 or _lbl_sce >= hhmm:
                            continue
                        _lm_sce = int(_lbl_sce[:2]) * 60 + int(_lbl_sce[3:5])
                        if end_v <= _lm_sce <= end_v + 1:
                            _o_s1, _c_s1 = float(_vv_sce[0]), float(_vv_sce[3])
                            if _c_s1 < _o_s1 and _c_s1 < pdh:
                                _conf_sce = (_lbl_sce, _c_s1)
                                break
                    if _conf_sce is None:
                        if now_min > end_v + 2:
                            rejected.add((sid_sce, sym, t))
                    else:
                        _lbl_csce, _ep_sce = _conf_sce
                        _ep_sce = round(_ep_sce, 2)
                        _sl_sce = round(h + 0.5 * atr, 2)
                        _rp_sce = ((_sl_sce - _ep_sce) / _ep_sce) if _ep_sce > 0 else 0.0
                        if _sl_sce > _ep_sce and 0.005 <= _rp_sce <= 0.035:
                            _dist_sce = max(1.5 * (_sl_sce - _ep_sce), _ep_sce * 0.008)
                            _tgt_sce = round(_ep_sce - _dist_sce, 2)
                            _of_ctx_sce = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                            _reason_sce = (
                                f"SSRN CLIMAX EXHAUSTION SHORT PDH {pdh:.2f} (2G prior, Wick {hi_w * 100:.0f}%, "
                                f"Pierce {(h - pdh) / atr:.2f}ATR) | RVOL {vr:.1f}x | "
                                f"Breadth {_mkt_up_pct:.0f}%UP | PrevDay {_prior_day_ret_pct:+.2f}% | "
                                f"1m confirm {_lbl_csce} | 0.5 ATR SL, 1.50R Target | exit 15:25"
                            )
                            _call_sce = _build_sweep_call(
                                sid_sce, "SSRN Climax Exhaustion (3xRVOL · 2G · 1.5R)", today_str, _lbl_csce,
                                sym, is_fno, "SHORT", _ep_sce, _sl_sce, _tgt_sce, vr,
                                _of_ctx_sce, _reason_sce, "ANGEL_1M_EXACT", now_iso,
                            )
                            _call_sce["rvol_basis"] = "bars20"
                            _call_sce["bar_time"] = t
                            _call_sce["wick_pct"] = round(hi_w * 100.0, 1)
                            _call_sce["pierce_atr"] = round((h - pdh) / atr, 2)
                            _emit(_call_sce)
                        else:
                            rejected.add((sid_sce, sym, t))
            # ---- Pure Liquidity Sweep (70% Wick · 2.0x RVOL · Morning 09:30-11:30 · Breadth<=55% · PriorDay<=+1.5%) ----
            # 1,006 NSE, 138d: n=355 (2.57/d), WR 54.9%, PF 1.54, OOS PF 1.52, OOS E(R) +0.187, Avg +Rs260/trade
            sid_pls = "intraday_15m_pure_liq_sweep"
            sid_gu = "intraday_15m_pure_gapup_sweep"
            _want_pls = not (sid_pls in RETIRED_STRATEGY_IDS or (today_str, sid_pls, sym) in existing_keys
                             or (sid_pls, sym, t) in rejected)
            _want_gu = _is_gap_up and not (sid_gu in RETIRED_STRATEGY_IDS or (today_str, sid_gu, sym) in existing_keys
                                           or (sid_gu, sym, t) in rejected)
            if (pdh_fresh and t >= "09:30" and end_v <= 11 * 60 + 30
                    and not _mkt_bull_day and _not_strong_leader
                    and vr >= 2.0 and 0 <= now_min - end_v <= 6
                    and h > pdh and c < pdh and hi_w >= 0.70 and (h - pdh) >= 0.15 * atr
                    and (_want_pls or _want_gu)):
                conf_pls = None
                for _lbl_pls in sorted(m1):
                    _vv_pls = m1[_lbl_pls]
                    if not isinstance(_vv_pls, list) or len(_vv_pls) < 5 or _lbl_pls >= hhmm:
                        continue
                    _lm_pls = int(_lbl_pls[:2]) * 60 + int(_lbl_pls[3:5])
                    if end_v <= _lm_pls <= end_v + 1:
                        _o_p1, _c_p1 = float(_vv_pls[0]), float(_vv_pls[3])
                        if _c_p1 < _o_p1 and _c_p1 < pdh:
                            conf_pls = (_lbl_pls, _c_p1)
                            break
                if conf_pls is None:
                    if now_min > end_v + 2:
                        rejected.add((sid_pls, sym, t))
                else:
                    _lbl_cpls, _ep_pls = conf_pls
                    _ep_pls = round(_ep_pls, 2)
                    _vr_pls = _verify_angel_bar_sweep(
                        sym, today_str, t, 15, "SHORT", pdh, 0.0, 0.70, False,
                        m1_fallback=m1, quote_bar=rows.get(t), allow_doji_near=False)
                    if _vr_pls is None:
                        if _exact_df_fresh(sym, today_str) is not None:
                            rejected.add((sid_pls, sym, t))
                    else:
                        _vo_pls, _h_pls, _l_pls, _c_pls, _v_plsb, _w_pls = _vr_pls
                        if (_h_pls - pdh) < 0.15 * atr:
                            rejected.add((sid_pls, sym, t))
                        else:
                            _sl_pls = round(_h_pls + 0.5 * atr, 2)
                            _rp_pls = abs(_sl_pls - _ep_pls) / _ep_pls if _ep_pls > 0 else 0.0
                            if not (0.005 <= _rp_pls <= 0.035) or _sl_pls <= _ep_pls:
                                rejected.add((sid_pls, sym, t))
                            else:
                                _dist_pls = max(2.0 * abs(_sl_pls - _ep_pls), _ep_pls * 0.008)
                                _tgt_pls = round(_ep_pls - _dist_pls, 2)
                                _of_ctx_pls = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                                _reason_pls = (
                                    f"PURE SWEEP SHORT Fresh PDH {pdh:.2f} (Wick {_w_pls * 100:.0f}%, "
                                    f"Pierce {(_h_pls - pdh) / atr:.2f}ATR) | RVOL {vr:.1f}x | "
                                    f"Breadth {_mkt_up_pct:.0f}%UP | PrevDay {_prior_day_ret_pct:+.2f}% | "
                                    f"1m confirm {_lbl_cpls} | 0.5 ATR SL, 2.0R Target | exit 15:25"
                                )
                                if _want_pls:
                                    _call_pls = _build_sweep_call(
                                        sid_pls, "Pure Liquidity Sweep (70%W · 2xRVOL)", today_str, _lbl_cpls,
                                        sym, is_fno, "SHORT", _ep_pls, _sl_pls, _tgt_pls, vr,
                                        _of_ctx_pls, _reason_pls, "ANGEL_1M_EXACT", now_iso,
                                    )
                                    _call_pls["rvol_basis"] = "bars20"
                                    _call_pls["bar_time"] = t
                                    _call_pls["wick_pct"] = round(_w_pls * 100.0, 1)
                                    _call_pls["pierce_atr"] = round((_h_pls - pdh) / atr, 2)
                                    _emit(_call_pls)
                                # ---- S6: Pure + Gap-Up Fade (Open > Prior Close, 2.0R) ----
                                if _want_gu:
                                    _gap_pct = ((_day_open - _prior_day_close) / _prior_day_close * 100.0) if _prior_day_close > 0 else 0.0
                                    _reason_gu = (
                                        f"PURE+GAP-UP FADE SHORT (+{_gap_pct:.2f}% gap) Fresh PDH {pdh:.2f} "
                                        f"(Wick {_w_pls * 100:.0f}%, Pierce {(_h_pls - pdh) / atr:.2f}ATR) | "
                                        f"RVOL {vr:.1f}x | Breadth {_mkt_up_pct:.0f}%UP | "
                                        f"PrevDay {_prior_day_ret_pct:+.2f}% | 1m confirm {_lbl_cpls} | "
                                        f"0.5 ATR SL, 2.0R Target | exit 15:25"
                                    )
                                    _call_gu = _build_sweep_call(
                                        sid_gu, "Pure + Gap-Up Fade (70%W · 2xRVOL · 2.0R)", today_str, _lbl_cpls,
                                        sym, is_fno, "SHORT", _ep_pls, _sl_pls, _tgt_pls, vr,
                                        _of_ctx_pls, _reason_gu, "ANGEL_1M_EXACT", now_iso,
                                    )
                                    _call_gu["rvol_basis"] = "bars20"
                                    _call_gu["bar_time"] = t
                                    _call_gu["wick_pct"] = round(_w_pls * 100.0, 1)
                                    _call_gu["pierce_atr"] = round((_h_pls - pdh) / atr, 2)
                                    _emit(_call_gu)
            # ---- EQH 10D Unbroken (70% Wick · 1.5x RVOL · Morning 09:30-11:30 · Breadth<=55% · PriorDay<=+1.5%) ----
            sid_e10 = "intraday_eqh_10d_unbroken_sweep"
            if (eqh_10d > 0 and (_prior_hi_t <= 0 or _prior_hi_t < eqh_10d)
                    and t >= "09:30" and end_v <= 11 * 60 + 30
                    and not _mkt_bull_day and _not_strong_leader
                    and vr >= 1.5 and 0 <= now_min - end_v <= 6
                    and h > eqh_10d and c < eqh_10d and hi_w >= 0.70 and (h - eqh_10d) >= 0.15 * atr
                    and not (sid_e10 in RETIRED_STRATEGY_IDS or (today_str, sid_e10, sym) in existing_keys
                             or (sid_e10, sym, t) in rejected)):
                conf_e10 = None
                for _lbl_e10 in sorted(m1):
                    _vv_e10 = m1[_lbl_e10]
                    if not isinstance(_vv_e10, list) or len(_vv_e10) < 5 or _lbl_e10 >= hhmm:
                        continue
                    _lm_e10 = int(_lbl_e10[:2]) * 60 + int(_lbl_e10[3:5])
                    if end_v <= _lm_e10 <= end_v + 1:
                        _o_e1, _c_e1 = float(_vv_e10[0]), float(_vv_e10[3])
                        if _c_e1 < _o_e1 and _c_e1 < eqh_10d:
                            conf_e10 = (_lbl_e10, _c_e1)
                            break
                if conf_e10 is None:
                    if now_min > end_v + 2:
                        rejected.add((sid_e10, sym, t))
                else:
                    _lbl_ce10, _ep_e10 = conf_e10
                    _ep_e10 = round(_ep_e10, 2)
                    _vr_e10 = _verify_angel_bar_sweep(
                        sym, today_str, t, 15, "SHORT", eqh_10d, 0.0, 0.70, False,
                        m1_fallback=m1, quote_bar=rows.get(t), allow_doji_near=False)
                    if _vr_e10 is None:
                        if _exact_df_fresh(sym, today_str) is not None:
                            rejected.add((sid_e10, sym, t))
                    else:
                        _vo_e10, _h_e10, _l_e10, _c_e10, _v_e10b, _w_e10 = _vr_e10
                        if (_h_e10 - eqh_10d) < 0.15 * atr:
                            rejected.add((sid_e10, sym, t))
                        else:
                            _sl_e10 = round(_h_e10 + 0.5 * atr, 2)
                            _rp_e10 = abs(_sl_e10 - _ep_e10) / _ep_e10 if _ep_e10 > 0 else 0.0
                            if not (0.005 <= _rp_e10 <= 0.035) or _sl_e10 <= _ep_e10:
                                rejected.add((sid_e10, sym, t))
                            else:
                                _dist_e10 = max(1.5 * abs(_sl_e10 - _ep_e10), _ep_e10 * 0.008)
                                _tgt_e10 = round(_ep_e10 - _dist_e10, 2)
                                _of_ctx_e10 = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                                _reason_e10 = (
                                    f"EQH 10D UNBROKEN SHORT Swept {eqh_10d:.2f} (Wick {_w_e10 * 100:.0f}%, "
                                    f"Pierce {(_h_e10 - eqh_10d) / atr:.2f}ATR) | RVOL {vr:.1f}x | "
                                    f"Breadth {_mkt_up_pct:.0f}%UP | PrevDay {_prior_day_ret_pct:+.2f}% | "
                                    f"1m confirm {_lbl_ce10} | 0.5 ATR SL, 1.5R Target | exit 15:25"
                                )
                                _call_e10 = _build_sweep_call(
                                    sid_e10, "EQH 10D Unbroken (70%W · 1.5xRVOL)", today_str, _lbl_ce10,
                                    sym, is_fno, "SHORT", _ep_e10, _sl_e10, _tgt_e10, vr,
                                    _of_ctx_e10, _reason_e10, "ANGEL_1M_EXACT", now_iso,
                                )
                                _call_e10["rvol_basis"] = "bars20"
                                _call_e10["bar_time"] = t
                                _call_e10["wick_pct"] = round(_w_e10 * 100.0, 1)
                                _call_e10["pierce_atr"] = round((_h_e10 - eqh_10d) / atr, 2)
                                _emit(_call_e10)
            # ---- PDH+ORB Double-Sweep (09:30-10:00 w>=60% PF 1.38/OOS 1.38 | 10:00-11:30 w>=70% PF 1.35/OOS 1.52) ----
            if (pdh > 0 and orb_hi > 0 and abs(pdh - orb_hi) / pdh <= 0.008
                    and not _mkt_bull_day and _not_strong_leader
                    and vr >= 1.5 and 0 <= now_min - end_v <= 6):
                _ds_hi = max(pdh, orb_hi)
                _ds_lo = min(pdh, orb_hi)
                if h > _ds_hi and c < _ds_lo:
                    for _sid_ds, _name_ds, _t_lo, _t_hi, _min_w_ds in (
                        ("intraday_pdh_orb_ds_0930", "PDH+ORB Double-Sweep (09:30–10:00)", "09:30", "09:59", 0.60),
                        ("intraday_pdh_orb_ds_1000", "PDH+ORB Double-Sweep (10:00–11:30)", "10:00", "11:30", 0.70),
                    ):
                        if not (_t_lo <= t <= _t_hi) or hi_w < _min_w_ds:
                            continue
                        if _sid_ds in RETIRED_STRATEGY_IDS or (today_str, _sid_ds, sym) in existing_keys or (_sid_ds, sym, t) in rejected:
                            continue
                        _conf_ds = None
                        for _lbl_ds in sorted(m1):
                            _vv_ds = m1[_lbl_ds]
                            if not isinstance(_vv_ds, list) or len(_vv_ds) < 5 or _lbl_ds >= hhmm:
                                continue
                            _lm_ds = int(_lbl_ds[:2]) * 60 + int(_lbl_ds[3:5])
                            if end_v <= _lm_ds <= end_v + 1:
                                _o_d1, _c_d1 = float(_vv_ds[0]), float(_vv_ds[3])
                                if _c_d1 < _o_d1 and _c_d1 < _ds_lo:
                                    _conf_ds = (_lbl_ds, _c_d1)
                                    break
                        if _conf_ds is None:
                            if now_min > end_v + 2:
                                rejected.add((_sid_ds, sym, t))
                            continue
                        _lbl_cds, _ep_ds = _conf_ds
                        _ep_ds = round(_ep_ds, 2)
                        _sl_ds = round(h + 0.5 * atr, 2)
                        _rp_ds = abs(_sl_ds - _ep_ds) / _ep_ds if _ep_ds > 0 else 0.0
                        if not (0.005 <= _rp_ds <= 0.035) or _sl_ds <= _ep_ds:
                            rejected.add((_sid_ds, sym, t))
                            continue
                        _r_tgt_ds = 1.75 if _sid_ds == "intraday_pdh_orb_ds_0930" else 1.00
                        _dist_ds = max(_r_tgt_ds * abs(_sl_ds - _ep_ds), _ep_ds * 0.008)
                        _tgt_ds = round(_ep_ds - _dist_ds, 2)
                        _of_ctx_ds = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                        _gap_ds = abs(pdh - orb_hi) / pdh * 100.0
                        _reason_ds = (
                            f"PDH+ORB DOUBLE-SWEEP SHORT PDH {pdh:.2f} & ORB {orb_hi:.2f} (Gap {_gap_ds:.2f}%, "
                            f"Wick {hi_w * 100:.0f}%) | RVOL {vr:.1f}x | Breadth {_mkt_up_pct:.0f}%UP | "
                            f"PrevDay {_prior_day_ret_pct:+.2f}% | 1m confirm {_lbl_cds} | 0.5 ATR SL, {_r_tgt_ds:.2f}R Target | exit 15:25"
                        )
                        _call_ds = _build_sweep_call(
                            _sid_ds, _name_ds, today_str, _lbl_cds, sym, is_fno, "SHORT",
                            _ep_ds, _sl_ds, _tgt_ds, vr, _of_ctx_ds, _reason_ds, "ANGEL_1M_EXACT", now_iso,
                        )
                        _call_ds["rvol_basis"] = "bars20"
                        _call_ds["bar_time"] = t
                        _call_ds["wick_pct"] = round(hi_w * 100.0, 1)
                        _emit(_call_ds)
            # ---- C4 Balanced Confluence: Fresh PDH + Close < VWAP + Wick >= 70% + Pierce >= 0.15 ATR + 5mD <= -10% + 0.5 ATR SL, 0.75R Target, NO BE ----
            sid_c4 = "intraday_15m_c4_pdh_vwap"
            sid_c3 = "intraday_15m_c3_pdh_vwap_d10"
            sid_c5 = "intraday_15m_c5_pdh_red_vwap"
            sid_c7 = "intraday_15m_c7_pdh_h3_vwap"
            sid_of2 = "intraday_of2_pdh_vah_vwap"
            sid_smc5 = "intraday_15m_smc5_pdh_cvd"
            _c4_family = (sid_c4, sid_c3, sid_c5, sid_c7, sid_of2, sid_smc5)
            _vw_c4 = float(_vwap15.get(t) or 0.0)
            if (pdh_fresh and t >= "09:30" and end_v <= 14 * 60 + 45 and vr >= req_vr and 0 <= now_min - end_v <= 6
                    and h > pdh and c < pdh and hi_w >= 0.70 and (h - pdh) >= 0.15 * atr
                    and _vw_c4 > 0 and c < _vw_c4
                    and any(_s not in RETIRED_STRATEGY_IDS and (today_str, _s, sym) not in existing_keys
                            and (_s, sym, t) not in rejected for _s in _c4_family)):
                conf_c4 = None
                for _lbl_c4 in sorted(m1):
                    _vv_c4 = m1[_lbl_c4]
                    if not isinstance(_vv_c4, list) or len(_vv_c4) < 5 or _lbl_c4 >= hhmm:
                        continue
                    _lm_c4 = int(_lbl_c4[:2]) * 60 + int(_lbl_c4[3:5])
                    if end_v <= _lm_c4 <= end_v + 1:
                        _o_c41, _c_c41 = float(_vv_c4[0]), float(_vv_c4[3])
                        if _c_c41 < _o_c41 and _c_c41 < pdh:
                            conf_c4 = (_lbl_c4, _c_c41)
                            break
                if conf_c4 is None:
                    if now_min > end_v + 2:
                        for _s in _c4_family:
                            rejected.add((_s, sym, t))
                else:
                    _lbl_cc4, _ep_c4 = conf_c4
                    _ep_c4 = round(_ep_c4, 2)
                    _of_ctx_c4 = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                    _m5_c4 = _of_ctx_c4.get("m5_footprints") or [{}]
                    _d5_c4 = float(_m5_c4[-1].get("delta_pct") or 0.0)
                    if _d5_c4 > -10.0:
                        for _s in _c4_family:
                            rejected.add((_s, sym, t))
                    else:
                        _vr_c4 = _verify_angel_bar_sweep(
                            sym, today_str, t, 15, "SHORT", pdh, 0.0, 0.70, False,
                            m1_fallback=m1, quote_bar=rows.get(t), allow_doji_near=False)
                        if _vr_c4 is None:
                            if _exact_df_fresh(sym, today_str) is not None:
                                for _s in _c4_family:
                                    rejected.add((_s, sym, t))
                        else:
                            _vo_c4, _h_c4, _l_c4, _c_c4, _v_c4b, _w_c4 = _vr_c4
                            _sl_c4 = round(_h_c4 + 0.5 * atr, 2)
                            _rp_c4 = abs(_sl_c4 - _ep_c4) / _ep_c4 if _ep_c4 > 0 else 0.0
                            if not (0.003 <= _rp_c4 <= 0.035) or _sl_c4 <= _ep_c4:
                                for _s in _c4_family:
                                    rejected.add((_s, sym, t))
                            else:
                                _dist_c4 = max(0.75 * abs(_sl_c4 - _ep_c4), _ep_c4 * 0.005)
                                _tgt_c4 = round(_ep_c4 - _dist_c4, 2)
                                _p_vah = float(ectx.get("p_vah") or 0.0)
                                _prev_avg_v = float(ectx.get("prev_day_avg_v") or 0.0)
                                _pd_vr = (_v_c4b / _prev_avg_v) if _prev_avg_v > 0 else 0.0
                                _f_pdr = _pd_vr >= 2.0
                                _f_red = bool(_prior_red)
                                _f_h3 = bool(h3_max > 0 and _h_c4 > h3_max and _c_c4 < h3_max)
                                _common_txt = (f"Swept PDH {pdh:.2f} (Wick {_w_c4 * 100:.0f}%, <VWAP {_vw_c4:.2f}) | "
                                               f"RVOL {vr:.1f}x | 5mD {_d5_c4:+.0f}% | 1m confirm {_lbl_cc4} | "
                                               f"0.5 ATR SL, 0.75R Target, NO BE | exit 15:25")

                                def _emit_combo(_sid, _name, _reason, _tgt, _no_be=True):
                                    if (_sid in RETIRED_STRATEGY_IDS or (today_str, _sid, sym) in existing_keys
                                            or (_sid, sym, t) in rejected):
                                        return
                                    _cc = _build_sweep_call(
                                        _sid, _name, today_str, _lbl_cc4, sym, is_fno, "SHORT",
                                        _ep_c4, _sl_c4, _tgt, vr, _of_ctx_c4, _reason, "ANGEL_1M_EXACT", now_iso,
                                    )
                                    _cc["rvol_basis"] = "bars20"
                                    _cc["bar_time"] = t
                                    _cc["no_be"] = bool(_no_be)
                                    _emit(_cc)
                                    existing_keys.add((today_str, _sid, sym))

                                # C3: PDH + <VWAP + 5mD <= -10% (base confluence, no PDRVOL filter)
                                _emit_combo(sid_c3, "C3: PDH + <VWAP + 5mD", f"C3 SHORT {_common_txt}", _tgt_c4)
                                # C4: C3 + prior-day RVOL >= 2.0x (PDRVOL)
                                if _f_pdr:
                                    _emit_combo(sid_c4, "C4: PDH + <VWAP Confluence (0.75R)",
                                                f"C4 Confluence SHORT {_common_txt} | PDRVOL {_pd_vr:.1f}x", _tgt_c4)
                                    if _f_red:
                                        _emit_combo(sid_c5, "C5: C4 + Prior Red (0.75R)",
                                                    f"C5 SHORT {_common_txt} | PDRVOL {_pd_vr:.1f}x | PriorRed", _tgt_c4)
                                    if _f_h3:
                                        _emit_combo(sid_c7, "C7: C4 + 3D High (0.75R)",
                                                    f"C7 SHORT {_common_txt} | PDRVOL {_pd_vr:.1f}x | 3D High {h3_max:.2f}", _tgt_c4)
                                    if _p_vah > 0 and pdh >= _p_vah:
                                        _tgt_of2 = round(_ep_c4 - max(1.0 * abs(_sl_c4 - _ep_c4), _ep_c4 * 0.005), 2)
                                        _emit_combo(sid_of2, "OF2: PDH > VAH + <VWAP (1R)",
                                                    f"OF2 SHORT Swept PDH {pdh:.2f} (>= VAH {_p_vah:.2f}, <VWAP {_vw_c4:.2f}, Wick {_w_c4 * 100:.0f}%) | "
                                                    f"RVOL {vr:.1f}x | PDRVOL {_pd_vr:.1f}x | 5mD {_d5_c4:+.0f}% | 1m confirm {_lbl_cc4} | "
                                                    f"0.5 ATR SL, 1.0R Target, NO BE | exit 15:25", _tgt_of2)
                                # ---- SMC5 A+ Sniper: Same C4 setup + Session CVD < 0 (340d: PF 1.86, IS 1.58, OOS 2.22, SL 18.8%, Avg +0.358%) ----
                                if not (sid_smc5 in RETIRED_STRATEGY_IDS or (today_str, sid_smc5, sym) in existing_keys):
                                    if _of_ctx_c4.get("orderflow_source") == "LIVE_ORDERFLOW_DELTA" and _of_ctx_c4.get("session_cvd") is not None:
                                        _cvd_sess_val = float(_of_ctx_c4["session_cvd"])
                                    else:
                                        _cvd_sess_val = 0.0
                                        _end_lbl_s5 = f"{end_v // 60:02d}:{end_v % 60:02d}"
                                        for _mk, _mv in sorted(m1.items()):
                                            if _mk < _end_lbl_s5 and isinstance(_mv, list) and len(_mv) >= 5:
                                                _mo, _mc, _mvol = float(_mv[0]), float(_mv[3]), float(_mv[4] or 0.0)
                                                _cvd_sess_val += _mvol if _mc > _mo else (-_mvol if _mc < _mo else 0.0)
                                    if _cvd_sess_val < 0:
                                        _dist_s5 = max(1.5 * abs(_sl_c4 - _ep_c4), _ep_c4 * 0.005)
                                        _tgt_s5 = round(_ep_c4 - _dist_s5, 2)
                                        _reason_s5 = (
                                            f"SMC5 A+ SHORT Swept PDH {pdh:.2f} | CVD {int(_cvd_sess_val):,} (<0) | "
                                            f"<VWAP {_vw_c4:.2f} | Wick {_w_c4 * 100:.0f}% | 5mD {_d5_c4:+.0f}% | "
                                            f"0.5 ATR SL, 1.5R Target, NO BE (PF 1.86 / OOS 2.22)"
                                        )
                                        _call_s5 = _build_sweep_call(
                                            sid_smc5, "SMC5: PDH + CVD<0 + <VWAP (1.5R)", today_str, _lbl_cc4, sym, is_fno, "SHORT",
                                            _ep_c4, _sl_c4, _tgt_s5, vr, _of_ctx_c4, _reason_s5, "ANGEL_1M_EXACT", now_iso,
                                        )
                                        _call_s5["rvol_basis"] = "bars20"
                                        _call_s5["bar_time"] = t
                                        _call_s5["no_be"] = True
                                        _emit(_call_s5)
            # ---- SSRN HTF Prior-Day Red PDH Sweep (15m, Wick >= 70%, 5m Delta <= -10%, 0.5 ATR SL, 2.0R) ----
            sid_pr = "intraday_15m_pdh_red_sweep"
            if (_prior_red and t >= "09:30" and end_v <= 14 * 60 + 45 and vr >= req_vr and 0 <= now_min - end_v <= 6
                    and pdh > 0 and h > pdh and c < pdh and hi_w >= 0.70
                    and not (sid_pr in RETIRED_STRATEGY_IDS or (today_str, sid_pr, sym) in existing_keys
                             or (sid_pr, sym, t) in rejected)):
                conf_pr = None
                for _lbl_pr in sorted(m1):
                    _vv_pr = m1[_lbl_pr]
                    if not isinstance(_vv_pr, list) or len(_vv_pr) < 5 or _lbl_pr >= hhmm:
                        continue
                    _lm_pr = int(_lbl_pr[:2]) * 60 + int(_lbl_pr[3:5])
                    if end_v <= _lm_pr <= end_v + 1:
                        _o_pr1, _c_pr1 = float(_vv_pr[0]), float(_vv_pr[3])
                        if _c_pr1 < _o_pr1 and _c_pr1 < pdh:
                            conf_pr = (_lbl_pr, _c_pr1)
                            break
                if conf_pr is None:
                    if now_min > end_v + 2:
                        rejected.add((sid_pr, sym, t))
                else:
                    _lbl_cpr, _ep_pr = conf_pr
                    _ep_pr = round(_ep_pr, 2)
                    _of_ctx_pr = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                    _m5_pr = _of_ctx_pr.get("m5_footprints") or [{}]
                    _d5_pr = float(_m5_pr[-1].get("delta_pct") or 0.0)
                    if _d5_pr > -15.0:
                        rejected.add((sid_pr, sym, t))
                    else:
                        _vr_pr = _verify_angel_bar_sweep(
                            sym, today_str, t, 15, "SHORT", pdh, 0.0, 0.70, False,
                            m1_fallback=m1, quote_bar=rows.get(t), allow_doji_near=False)
                        if _vr_pr is None:
                            rejected.add((sid_pr, sym, t))
                        else:
                            _vo_pr, _h_pr, _l_pr, _c_pr, _v_prb, _w_pr = _vr_pr
                            _sl_pr = round(_h_pr + 0.5 * atr, 2)
                            _rp_pr = abs(_sl_pr - _ep_pr) / _ep_pr if _ep_pr > 0 else 0.0
                            if not (0.010 <= _rp_pr <= 0.030) or _sl_pr <= _ep_pr:
                                rejected.add((sid_pr, sym, t))
                            else:
                                _dist_pr = max(2.0 * abs(_sl_pr - _ep_pr), _ep_pr * 0.010)
                                _tgt_pr = round(_ep_pr - _dist_pr, 2)
                                _reason_pr = (
                                    f"SSRN PRIOR-DAY RED PDH SHORT Swept PDH {pdh:.2f} (Wick {_w_pr * 100:.0f}%) | "
                                    f"RVOL {vr:.1f}x | 5mD {_d5_pr:+.0f}% | 1m confirm {_lbl_cpr} | "
                                    f"0.5 ATR SL, 2.0R Target | exit 15:25"
                                )
                                _call_pr = _build_sweep_call(
                                    sid_pr, "SSRN Prior-Day Red PDH Sweep (2.0R)", today_str, _lbl_cpr, sym, is_fno, "SHORT",
                                    _ep_pr, _sl_pr, _tgt_pr, vr, _of_ctx_pr, _reason_pr, "ANGEL_1M_EXACT", now_iso,
                                )
                                _call_pr["rvol_basis"] = "bars20"
                                _call_pr["bar_time"] = t
                                _emit(_call_pr)
            # ---- SSRN Delta-Flip PDH Sweep (15m, prev 15mD >= +20% -> last 5mD <= -15%, Wick >= 70%, 0.5 ATR SL, 2.0R) ----
            sid_df = "intraday_15m_ssrn_delta_flip_pdh"
            if (t >= "09:30" and end_v <= 14 * 60 + 45 and vr >= req_vr and 0 <= now_min - end_v <= 6
                    and pdh > 0 and h > pdh and c < pdh and hi_w >= 0.70
                    and not (sid_df in RETIRED_STRATEGY_IDS or (today_str, sid_df, sym) in existing_keys
                             or (sid_df, sym, t) in rejected)):
                conf_df = None
                for _lbl_df in sorted(m1):
                    _vv_df = m1[_lbl_df]
                    if not isinstance(_vv_df, list) or len(_vv_df) < 5 or _lbl_df >= hhmm:
                        continue
                    _lm_df = int(_lbl_df[:2]) * 60 + int(_lbl_df[3:5])
                    if end_v <= _lm_df <= end_v + 1:
                        _o_df1, _c_df1 = float(_vv_df[0]), float(_vv_df[3])
                        if _c_df1 < _o_df1 and _c_df1 < pdh:
                            conf_df = (_lbl_df, _c_df1)
                            break
                if conf_df is None:
                    if now_min > end_v + 2:
                        rejected.add((sid_df, sym, t))
                else:
                    _lbl_cdf, _ep_df = conf_df
                    _ep_df = round(_ep_df, 2)
                    _of_ctx_df = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                    _prev_d_df = float(_of_ctx_df.get("prev_delta") or 0.0)
                    _m5_df = _of_ctx_df.get("m5_footprints") or [{}]
                    _d5_df = float(_m5_df[-1].get("delta_pct") or 0.0)
                    if not (_prev_d_df >= 20.0 and _d5_df <= -15.0):
                        rejected.add((sid_df, sym, t))
                    else:
                        _vr_df = _verify_angel_bar_sweep(
                            sym, today_str, t, 15, "SHORT", pdh, 0.0, 0.70, False,
                            m1_fallback=m1, quote_bar=rows.get(t), allow_doji_near=False)
                        if _vr_df is None:
                            rejected.add((sid_df, sym, t))
                        else:
                            _vo_df, _h_df, _l_df, _c_df, _v_dfb, _w_df = _vr_df
                            _sl_df = round(_h_df + 0.5 * atr, 2)
                            _rp_df = abs(_sl_df - _ep_df) / _ep_df if _ep_df > 0 else 0.0
                            if not (0.010 <= _rp_df <= 0.030) or _sl_df <= _ep_df:
                                rejected.add((sid_df, sym, t))
                            else:
                                _dist_df = max(2.0 * abs(_sl_df - _ep_df), _ep_df * 0.010)
                                _tgt_df = round(_ep_df - _dist_df, 2)
                                _reason_df = (
                                    f"SSRN DELTA-FLIP PDH SHORT Swept PDH {pdh:.2f} (Wick {_w_df * 100:.0f}%) | "
                                    f"Flip {_prev_d_df:+.0f}% -> {_d5_df:+.0f}% | RVOL {vr:.1f}x | 1m confirm {_lbl_cdf} | "
                                    f"0.5 ATR SL, 2.0R Target | exit 15:25"
                                )
                                _call_df = _build_sweep_call(
                                    sid_df, "SSRN Delta-Flip PDH Sweep (2.0R)", today_str, _lbl_cdf, sym, is_fno, "SHORT",
                                    _ep_df, _sl_df, _tgt_df, vr, _of_ctx_df, _reason_df, "ANGEL_1M_EXACT", now_iso,
                                )
                                _call_df["rvol_basis"] = "bars20"
                                _call_df["bar_time"] = t
                                _emit(_call_df)
            # ---- Liquidity Sweep V8 (15m Confluence: PDH & 15m ORB High within 0.8%, Wick >= 70%, 5m Delta <= -10%, 2.0R) ----
            sid_v8 = "intraday_15m_sweep_v8"
            if (t >= "09:45" and end_v <= 14 * 60 + 45 and vr >= req_vr and 0 <= now_min - end_v <= 6
                    and pdh > 0 and orb_hi > 0 and abs(pdh - orb_hi) / pdh <= 0.008
                    and not (sid_v8 in RETIRED_STRATEGY_IDS or (today_str, sid_v8, sym) in existing_keys
                             or (sid_v8, sym, t) in rejected)):
                _z_lo = min(pdh, orb_hi)
                _z_hi = max(pdh, orb_hi)
                if _is_top_sweep_or_doji(o, h, l, c, _z_lo, 0.70):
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
                        _of_ctx8 = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                        _m5_8 = _of_ctx8.get("m5_footprints") or [{}]
                        _d5_8 = float(_m5_8[-1].get("delta_pct") or 0.0)
                        if _d5_8 > -10.0:
                            rejected.add((sid_v8, sym, t))
                        else:
                            _vr8 = _verify_angel_bar_sweep(
                                sym, today_str, t, 15, "SHORT", _z_lo, 0.0, 0.70, False,
                                m1_fallback=m1, quote_bar=rows.get(t), allow_doji_near=True)
                            if _vr8 is None:
                                rejected.add((sid_v8, sym, t))
                            else:
                                _vo8, _h8, _l8, _c8, _v8b, _w8 = _vr8
                                _sl8 = round(_h8 + 0.5 * atr, 2)
                                _rp8 = abs(_sl8 - _ep8) / _ep8 if _ep8 > 0 else 0.0
                                if not (0.010 <= _rp8 <= 0.030) or _sl8 <= _ep8:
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
                                        _ep8, _sl8, _tgt8, vr, _of_ctx8, _reason8, "ANGEL_1M_EXACT", now_iso,
                                    )
                                    _call8["rvol_basis"] = "bars20"
                                    _call8["bar_time"] = t
                                    _emit(_call8)
            # ---- Liquidity Sweep V9 (Unfiltered) & V9 New Filter (15m 3-Day High) ----
            if (t >= "09:30" and end_v <= 14 * 60 + 45 and vr >= req_vr and 0 <= now_min - end_v <= 6
                    and h3_max > 0 and _is_top_sweep_or_doji(o, h, l, c, h3_max, 0.70)):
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
                        _of_ctx9 = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                        _m5_9 = _of_ctx9.get("m5_footprints") or [{}]
                        _d5_9 = float(_m5_9[-1].get("delta_pct") or 0.0)
                        if _d5_9 > -30.0:
                            rejected.add((sid_v9, sym, t))
                        else:
                            _vr9 = _verify_angel_bar_sweep(
                                sym, today_str, t, 15, "SHORT", h3_max, 0.0, 0.70, False,
                                m1_fallback=m1, quote_bar=rows.get(t), allow_doji_near=True)
                            if _vr9 is None:
                                rejected.add((sid_v9, sym, t))
                            else:
                                _vo9, _h9, _l9, _c9, _v9b, _w9 = _vr9
                                if (_h9 - h3_max) < 0.25 * atr:
                                    rejected.add((sid_v9, sym, t))
                                    continue
                                _sl9 = round(_h9 + 0.5 * atr, 2)
                                _rp9 = abs(_sl9 - _ep9) / _ep9 if _ep9 > 0 else 0.0
                                if not (0.010 <= _rp9 <= 0.030) or _sl9 <= _ep9:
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
                                        _ep9, _sl9, _tgt9, vr, _of_ctx9, _reason9, "ANGEL_1M_EXACT", now_iso,
                                    )
                                    _call9["rvol_basis"] = "bars20"
                                    _call9["bar_time"] = t
                                    _emit(_call9)
            # ---- SSRN MTF 10-Day High Sweep (09:30-14:45, Wick >= 70%, Close < VWAP, 0.5 ATR SL, 2.0R) ----
            sid_m10 = "intraday_15m_ssrn_mtf10_vwap"
            _vw_t = float(_vwap15.get(t) or 0.0)
            if (t >= "09:30" and end_v <= 14 * 60 + 45 and vr >= req_vr and 0 <= now_min - end_v <= 6
                    and h10_max > 0 and h > h10_max and c < h10_max and hi_w >= 0.70 and _vw_t > 0 and c < _vw_t
                    and not (sid_m10 in RETIRED_STRATEGY_IDS or (today_str, sid_m10, sym) in existing_keys
                             or (sid_m10, sym, t) in rejected)):
                conf_m10 = None
                for _lbl10 in sorted(m1):
                    _vv10 = m1[_lbl10]
                    if not isinstance(_vv10, list) or len(_vv10) < 5 or _lbl10 >= hhmm:
                        continue
                    _lm10 = int(_lbl10[:2]) * 60 + int(_lbl10[3:5])
                    if end_v <= _lm10 <= end_v + 1:
                        _o10_1, _c10_1 = float(_vv10[0]), float(_vv10[3])
                        if _c10_1 < _o10_1 and _c10_1 < h10_max:
                            conf_m10 = (_lbl10, _c10_1)
                            break
                if conf_m10 is None:
                    if now_min > end_v + 2:
                        rejected.add((sid_m10, sym, t))
                else:
                    _lbl_cm10, _ep_m10 = conf_m10
                    _ep_m10 = round(_ep_m10, 2)
                    _of_ctx_m10 = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                    _vr_m10 = _verify_angel_bar_sweep(
                        sym, today_str, t, 15, "SHORT", h10_max, 0.0, 0.70, False,
                        m1_fallback=m1, quote_bar=rows.get(t), allow_doji_near=False)
                    if _vr_m10 is None:
                        rejected.add((sid_m10, sym, t))
                    else:
                        _vo_m10, _h_m10, _l_m10, _c_m10, _v_m10b, _w_m10 = _vr_m10
                        if (_h_m10 - h10_max) < 0.25 * atr:
                            rejected.add((sid_m10, sym, t))
                            continue
                        _sl_m10 = round(_h_m10 + 0.5 * atr, 2)
                        _rp_m10 = abs(_sl_m10 - _ep_m10) / _ep_m10 if _ep_m10 > 0 else 0.0
                        if not (0.010 <= _rp_m10 <= 0.030) or _sl_m10 <= _ep_m10:
                            rejected.add((sid_m10, sym, t))
                        else:
                            _dist_m10 = max(2.0 * abs(_sl_m10 - _ep_m10), _ep_m10 * 0.010)
                            _tgt_m10 = round(_ep_m10 - _dist_m10, 2)
                            _reason_m10 = (
                                f"SSRN MTF 10D-High SHORT Swept {h10_max:.2f} (Wick {_w_m10 * 100:.0f}%, <VWAP {_vw_t:.2f}) | "
                                f"RVOL {vr:.1f}x | 1m confirm {_lbl_cm10} | 0.5 ATR SL, 2.0R Target | exit 15:25"
                            )
                            _call_m10 = _build_sweep_call(
                                sid_m10, "SSRN MTF 10D Sweep (Below VWAP, 2.0R)", today_str, _lbl_cm10, sym, is_fno, "SHORT",
                                _ep_m10, _sl_m10, _tgt_m10, vr, _of_ctx_m10, _reason_m10, "ANGEL_1M_EXACT", now_iso,
                            )
                            _call_m10["rvol_basis"] = "bars20"
                            _call_m10["bar_time"] = t
                            _emit(_call_m10)
            # ---- MTF 20-Day High (15m Sweep, Morning 09:30-11:30, Wick >= 65%, 5m Delta <= -10%, 2.0R) ----
            sid_mtf = "intraday_mtf_20d_sweep"
            if (t >= "09:30" and end_v <= 11 * 60 + 30 and not _mkt_bull_day and _not_strong_leader
                    and vr >= req_vr and 0 <= now_min - end_v <= 6
                    and h20_max > 0 and h > h20_max and c < h20_max and hi_w >= 0.65
                    and not (sid_mtf in RETIRED_STRATEGY_IDS or (today_str, sid_mtf, sym) in existing_keys
                             or (sid_mtf, sym, t) in rejected)):
                conf_mtf = None
                for _lblm in sorted(m1):
                    _vvm = m1[_lblm]
                    if not isinstance(_vvm, list) or len(_vvm) < 5 or _lblm >= hhmm:
                        continue
                    _lmm = int(_lblm[:2]) * 60 + int(_lblm[3:5])
                    if end_v <= _lmm <= end_v + 1:
                        _om1, _cm1 = float(_vvm[0]), float(_vvm[3])
                        if _cm1 < _om1 and _cm1 < h20_max:
                            conf_mtf = (_lblm, _cm1)
                            break
                if conf_mtf is None:
                    if now_min > end_v + 2:
                        rejected.add((sid_mtf, sym, t))
                else:
                    _lbl_cm, _epm = conf_mtf
                    _epm = round(_epm, 2)
                    _of_ctxm = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                    _m5_m = _of_ctxm.get("m5_footprints") or [{}]
                    _d5_m = float(_m5_m[-1].get("delta_pct") or 0.0)
                    if _d5_m > -10.0:
                        rejected.add((sid_mtf, sym, t))
                    else:
                        _vrm = _verify_angel_bar_sweep(
                            sym, today_str, t, 15, "SHORT", h20_max, 0.0, 0.65, False,
                            m1_fallback=m1, quote_bar=rows.get(t))
                        if _vrm is None:
                            rejected.add((sid_mtf, sym, t))
                        else:
                            _vom, _hm, _lm, _cm, _vvm_b, _wm = _vrm
                            _slm = round(_hm + 0.5 * atr, 2)
                            _rpm = abs(_slm - _epm) / _epm if _epm > 0 else 0.0
                            if not (0.010 <= _rpm <= 0.030) or _slm <= _epm:
                                rejected.add((sid_mtf, sym, t))
                            else:
                                _distm = max(2.0 * abs(_slm - _epm), _epm * 0.008)
                                _tgtm = round(_epm - _distm, 2)
                                _reasonm = (
                                    f"MTF 20D-High SHORT Swept {h20_max:.2f} (Wick {_wm * 100:.0f}%) | "
                                    f"RVOL {vr:.1f}x | 5mD {_d5_m:+.0f}% | 1m confirm {_lbl_cm} | "
                                    f"0.5 ATR SL, 2.0R Target | exit 15:15"
                                )
                                _callm = _build_sweep_call(
                                    sid_mtf, "MTF 20D High Sweep", today_str, _lbl_cm, sym, is_fno, "SHORT",
                                    _epm, _slm, _tgtm, vr, _of_ctxm, _reasonm, "ANGEL_1M_EXACT", now_iso,
                                )
                                _callm["rvol_basis"] = "bars20"
                                _callm["bar_time"] = t
                                _emit(_callm)
            # ---- V1 N-Day High Sweeps (3D, 5D, 7D, 10D, 14D, 15D, 20D, 22D, 30D, 45D, 60D; Morning 09:30-11:30) ----
            if (t >= "09:30" and end_v <= 11 * 60 + 30 and not _mkt_bull_day and _not_strong_leader
                    and vr >= req_vr and 0 <= now_min - end_v <= 6 and hi_w >= 0.70):
                for _lb_v1 in (3, 5, 7, 10, 14, 15, 20, 22, 30, 45, 60):
                    _lvl_v1 = float(v1_levels.get(_lb_v1) or 0.0)
                    if _lvl_v1 <= 0 or (orb_hi > 0 and orb_hi >= _lvl_v1) or not (h > _lvl_v1 and c < _lvl_v1):
                        continue
                    _sid_v1 = f"intraday_v1_{_lb_v1}d_sweep"
                    if _sid_v1 in RETIRED_STRATEGY_IDS or (today_str, _sid_v1, sym) in existing_keys or (_sid_v1, sym, t) in rejected:
                        continue
                    _conf_v1 = None
                    for _lbl_v1 in sorted(m1):
                        _vv_v1 = m1[_lbl_v1]
                        if not isinstance(_vv_v1, list) or len(_vv_v1) < 5 or _lbl_v1 >= hhmm:
                            continue
                        _lm_v1 = int(_lbl_v1[:2]) * 60 + int(_lbl_v1[3:5])
                        if end_v <= _lm_v1 <= end_v + 1:
                            _ov1_1, _cv1_1 = float(_vv_v1[0]), float(_vv_v1[3])
                            if _cv1_1 < _ov1_1 and _cv1_1 < _lvl_v1:
                                _conf_v1 = (_lbl_v1, _cv1_1)
                                break
                    if _conf_v1 is None:
                        if now_min > end_v + 2:
                            rejected.add((_sid_v1, sym, t))
                        continue
                    _lbl_cv1, _ep_v1 = _conf_v1
                    _ep_v1 = round(_ep_v1, 2)
                    _of_ctx_v1 = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                    _m5_v1 = _of_ctx_v1.get("m5_footprints") or [{}]
                    _d5_v1 = float(_m5_v1[-1].get("delta_pct") or 0.0)
                    if _d5_v1 > -10.0:
                        rejected.add((_sid_v1, sym, t))
                        continue
                    _vr_v1 = _verify_angel_bar_sweep(
                        sym, today_str, t, 15, "SHORT", _lvl_v1, 0.0, 0.70, False,
                        m1_fallback=m1, quote_bar=rows.get(t), allow_doji_near=False)
                    if _vr_v1 is None:
                        if _exact_df_fresh(sym, today_str) is not None:
                            rejected.add((_sid_v1, sym, t))
                        continue
                    _vo_v1, _h_v1, _l_v1, _c_v1, _v_v1b, _w_v1 = _vr_v1
                    if _lb_v1 == 20 and (_h_v1 - _lvl_v1) < 0.25 * atr:
                        rejected.add((_sid_v1, sym, t))
                        continue
                    _sl_m_v1 = 1.0 if _lb_v1 == 20 else 0.5
                    _sl_v1 = round(_h_v1 + _sl_m_v1 * atr, 2)
                    _rp_v1 = abs(_sl_v1 - _ep_v1) / _ep_v1 if _ep_v1 > 0 else 0.0
                    if not (0.010 <= _rp_v1 <= 0.030) or _sl_v1 <= _ep_v1:
                        rejected.add((_sid_v1, sym, t))
                        continue
                    _dist_v1 = max(2.0 * abs(_sl_v1 - _ep_v1), _ep_v1 * 0.010)
                    _tgt_v1 = round(_ep_v1 - _dist_v1, 2)
                    _reason_v1 = (
                        f"V1 {_lb_v1}D-High SHORT Swept {_lvl_v1:.2f} (Wick {_w_v1 * 100:.0f}%) | "
                        f"RVOL {vr:.1f}x | 5mD {_d5_v1:+.0f}% | 1m confirm {_lbl_cv1} | "
                        f"{_sl_m_v1:.1f} ATR SL, 2.0R Target | exit 15:25"
                    )
                    _call_v1 = _build_sweep_call(
                        _sid_v1, f"V1 ({_lb_v1}D High)", today_str, _lbl_cv1, sym, is_fno, "SHORT",
                        _ep_v1, _sl_v1, _tgt_v1, vr, _of_ctx_v1, _reason_v1, "ANGEL_1M_EXACT", now_iso,
                    )
                    _call_v1["rvol_basis"] = "bars20"
                    _call_v1["bar_time"] = t
                    _emit(_call_v1)
            # ---- V3 Morning Delta-Flip Bull Traps (3D, 5D, 20D High: prev 15mD >= +20% -> last 5mD <= -15%) ----
            if t >= "09:30" and end_v <= 14 * 60 + 45 and vr >= req_vr and 0 <= now_min - end_v <= 6 and hi_w >= 0.70:
                for _lb_v3 in (3, 5, 20):
                    _lvl_v3 = float(v1_levels.get(_lb_v3) or 0.0)
                    if _lvl_v3 <= 0 or (orb_hi > 0 and orb_hi >= _lvl_v3) or not (h > _lvl_v3 and c < _lvl_v3):
                        continue
                    _sid_v3 = f"intraday_v3_{_lb_v3}d_delta_flip"
                    if _sid_v3 in RETIRED_STRATEGY_IDS or (today_str, _sid_v3, sym) in existing_keys or (_sid_v3, sym, t) in rejected:
                        continue
                    _conf_v3 = None
                    for _lbl_v3 in sorted(m1):
                        _vv_v3 = m1[_lbl_v3]
                        if not isinstance(_vv_v3, list) or len(_vv_v3) < 5 or _lbl_v3 >= hhmm:
                            continue
                        _lm_v3 = int(_lbl_v3[:2]) * 60 + int(_lbl_v3[3:5])
                        if end_v <= _lm_v3 <= end_v + 1:
                            _ov3_1, _cv3_1 = float(_vv_v3[0]), float(_vv_v3[3])
                            if _cv3_1 < _ov3_1 and _cv3_1 < _lvl_v3:
                                _conf_v3 = (_lbl_v3, _cv3_1)
                                break
                    if _conf_v3 is None:
                        if now_min > end_v + 2:
                            rejected.add((_sid_v3, sym, t))
                        continue
                    _lbl_cv3, _ep_v3 = _conf_v3
                    _ep_v3 = round(_ep_v3, 2)
                    _of_ctx_v3 = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                    _prev_d_v3 = float(_of_ctx_v3.get("prev_delta") or 0.0)
                    _m5_v3 = _of_ctx_v3.get("m5_footprints") or [{}]
                    _d5_v3 = float(_m5_v3[-1].get("delta_pct") or 0.0)
                    if not (_prev_d_v3 >= 20.0 and _d5_v3 <= -15.0):
                        rejected.add((_sid_v3, sym, t))
                        continue
                    _vr_v3 = _verify_angel_bar_sweep(
                        sym, today_str, t, 15, "SHORT", _lvl_v3, 0.0, 0.70, False,
                        m1_fallback=m1, quote_bar=rows.get(t), allow_doji_near=False)
                    if _vr_v3 is None:
                        if _exact_df_fresh(sym, today_str) is not None:
                            rejected.add((_sid_v3, sym, t))
                        continue
                    _vo_v3, _h_v3, _l_v3, _c_v3, _v_v3b, _w_v3 = _vr_v3
                    _sl_v3 = round(_h_v3 + 0.5 * atr, 2)
                    _rp_v3 = abs(_sl_v3 - _ep_v3) / _ep_v3 if _ep_v3 > 0 else 0.0
                    if not (0.010 <= _rp_v3 <= 0.030) or _sl_v3 <= _ep_v3:
                        rejected.add((_sid_v3, sym, t))
                        continue
                    _dist_v3 = max(2.0 * abs(_sl_v3 - _ep_v3), _ep_v3 * 0.010)
                    _tgt_v3 = round(_ep_v3 - _dist_v3, 2)
                    _reason_v3 = (
                        f"V3 {_lb_v3}D DELTA-FLIP SHORT Swept {_lvl_v3:.2f} (Wick {_w_v3 * 100:.0f}%) | "
                        f"prev15mD {_prev_d_v3:+.0f}% -> 5mD {_d5_v3:+.0f}% | RVOL {vr:.1f}x | "
                        f"1m confirm {_lbl_cv3} | 0.5 ATR SL, 2.0R Target | exit 15:15"
                    )
                    _call_v3 = _build_sweep_call(
                        _sid_v3, f"V3 ({_lb_v3}D Delta-Flip)", today_str, _lbl_cv3, sym, is_fno, "SHORT",
                        _ep_v3, _sl_v3, _tgt_v3, vr, _of_ctx_v3, _reason_v3, "ANGEL_1M_EXACT", now_iso,
                    )
                    _call_v3["rvol_basis"] = "bars20"
                    _call_v3["bar_time"] = t
                    _emit(_call_v3)
            # ---- EQH 15D (SHORT, Morning 09:30-11:30, 0.75 ATR SL, 2.0R) ----
            if (t >= "09:30" and end_v <= 11 * 60 + 30 and not _mkt_bull_day and _not_strong_leader
                    and vr >= req_vr and 0 <= now_min - end_v <= 6):
                _eq_specs = (
                    ("intraday_eqh_15d_sweep", "EQH 15D High Sweep (SHORT)", "SHORT", eqh_15d, 0.75),
                )
                for _sid_eq, _name_eq, _side_eq, _lvl_eq, _slm_eq in _eq_specs:
                    if _lvl_eq <= 0 or _sid_eq in RETIRED_STRATEGY_IDS or (today_str, _sid_eq, sym) in existing_keys or (_sid_eq, sym, t) in rejected:
                        continue
                    if _side_eq == "SHORT":
                        if (orb_hi > 0 and orb_hi >= _lvl_eq) or not (h > _lvl_eq and c < _lvl_eq and hi_w >= 0.70 and (h - _lvl_eq) >= 0.25 * atr):
                            continue
                    else:
                        _lo_w_eq = (min(o, c) - l) / (h - l) if (h - l) > 0 else 0.0
                        _orb_lo_eq = float(rows["09:15"][2]) if "09:15" in rows and len(rows["09:15"]) >= 3 else 0.0
                        if (_orb_lo_eq > 0 and _orb_lo_eq <= _lvl_eq) or not (l < _lvl_eq and c > _lvl_eq and _lo_w_eq >= 0.70):
                            continue
                    _conf_eq = None
                    for _lbl_eq in sorted(m1):
                        _vv_eq = m1[_lbl_eq]
                        if not isinstance(_vv_eq, list) or len(_vv_eq) < 5 or _lbl_eq >= hhmm:
                            continue
                        _lm_eq = int(_lbl_eq[:2]) * 60 + int(_lbl_eq[3:5])
                        if end_v <= _lm_eq <= end_v + 1:
                            _oeq1, _ceq1 = float(_vv_eq[0]), float(_vv_eq[3])
                            if (_side_eq == "SHORT" and _ceq1 < _oeq1 and _ceq1 < _lvl_eq) or (_side_eq == "LONG" and _ceq1 > _oeq1 and _ceq1 > _lvl_eq):
                                _conf_eq = (_lbl_eq, _ceq1)
                                break
                    if _conf_eq is None:
                        if now_min > end_v + 2:
                            rejected.add((_sid_eq, sym, t))
                        continue
                    _lbl_ceq, _ep_eq = _conf_eq
                    _ep_eq = round(_ep_eq, 2)
                    _of_ctx_eq = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                    _prev_d_eq = float(_of_ctx_eq.get("prev_delta") or 0.0)
                    _m5_eq = _of_ctx_eq.get("m5_footprints") or [{}]
                    _d5_eq = float(_m5_eq[-1].get("delta_pct") or 0.0)
                    if (_side_eq == "SHORT" and _d5_eq > -10.0) or (_side_eq == "LONG" and not (_prev_d_eq <= -20.0 and _d5_eq >= 15.0)):
                        rejected.add((_sid_eq, sym, t))
                        continue
                    _vr_eq = _verify_angel_bar_sweep(
                        sym, today_str, t, 15, _side_eq,
                        _lvl_eq if _side_eq == "SHORT" else 0.0,
                        _lvl_eq if _side_eq == "LONG" else 0.0,
                        0.70, False, m1_fallback=m1, quote_bar=rows.get(t), allow_doji_near=False)
                    if _vr_eq is None:
                        if _exact_df_fresh(sym, today_str) is not None:
                            rejected.add((_sid_eq, sym, t))
                        continue
                    _vo_eq, _h_eq, _l_eq, _c_eq, _v_eqb, _w_eq = _vr_eq
                    _sl_eq = round((_h_eq + _slm_eq * atr) if _side_eq == "SHORT" else (_l_eq - _slm_eq * atr), 2)
                    _rp_eq = abs(_sl_eq - _ep_eq) / _ep_eq if _ep_eq > 0 else 0.0
                    _max_rp = 0.035 if _slm_eq >= 1.0 else 0.030
                    if not (0.010 <= _rp_eq <= _max_rp) or (_side_eq == "SHORT" and _sl_eq <= _ep_eq) or (_side_eq == "LONG" and _sl_eq >= _ep_eq):
                        rejected.add((_sid_eq, sym, t))
                        continue
                    _dist_eq = max(2.0 * abs(_sl_eq - _ep_eq), _ep_eq * 0.010)
                    _tgt_eq = round((_ep_eq - _dist_eq) if _side_eq == "SHORT" else (_ep_eq + _dist_eq), 2)
                    _reason_eq = (
                        f"{_name_eq} Swept {_lvl_eq:.2f} (Wick {_w_eq * 100:.0f}%) | "
                        f"RVOL {vr:.1f}x | 5mD {_d5_eq:+.0f}% | 1m confirm {_lbl_ceq} | "
                        f"{_slm_eq:.2f} ATR SL, 2.0R Target | exit 15:25"
                    )
                    _call_eq = _build_sweep_call(
                        _sid_eq, _name_eq, today_str, _lbl_ceq, sym, is_fno, _side_eq,
                        _ep_eq, _sl_eq, _tgt_eq, vr, _of_ctx_eq, _reason_eq, "ANGEL_1M_EXACT", now_iso,
                    )
                    _call_eq["rvol_basis"] = "bars20"
                    _call_eq["bar_time"] = t
                    _emit(_call_eq)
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
                    if _exact_df_fresh(sym, today_str) is not None:
                        rejected.add((sid, sym, t))
                    continue
                _vo, h, l, _vc, _vv, wick = _vr_bar
                sl = (h + 0.5 * atr) if side == "SHORT" else (l - 0.5 * atr)
                if (side == "SHORT" and sl <= ep) or (side == "LONG" and sl >= ep):
                    rejected.add((sid, sym, t))
                    continue
                rp = abs(sl - ep) / ep if ep > 0 else 0.0
                if not (0.010 <= rp <= 0.025):
                    rejected.add((sid, sym, t))
                    continue
                tgt_dist = max(2.0 * abs(sl - ep), ep * 0.010)
                tgt = (ep - tgt_dist) if side == "SHORT" else (ep + tgt_dist)
                of_ctx = _quote_of_ctx(m1, t, sym, source="ANGEL_1M_OHLC")
                wick_pct = wick * 100.0
                lvl = f"PDH {pdh:.2f}" if side == "SHORT" else f"PDL {pdl:.2f}"
                if sid == "ssrn_fake_breakout_v2":
                    reason = (f"FAKE_BREAKOUT_V2 Rejected {lvl} (Wick {wick_pct:.0f}%) | "
                              f"1m confirm {conf_lbl} | RVOL {vr:.1f}x | quote bars")
                else:
                    reason = (f"LIVE 15m Swept {lvl} (Wick {wick_pct:.0f}%) | 1m confirm {conf_lbl} "
                              f"(quote bars) | RVOL {vr:.1f}x | 15s quote bars")
                call = _build_sweep_call(sid, name, today_str, conf_lbl, sym, is_fno, side, ep, sl, tgt, vr,
                                         of_ctx, reason, "ANGEL_1M_EXACT", now_iso)
                call["rvol_basis"] = "bars20"
                call["bar_time"] = t
                _emit(call)

        # Restore ORB-based freshness so 5m (V7/V10) and 1m (V11) loops never inherit stale cand15 loop values.
        pdh_fresh, pdl_fresh, h3_fresh = _orb_pdh_fresh, _orb_pdl_fresh, _orb_h3_fresh

        # ---- 5m bars: Liquidity Sweep V1 (5m)
        atr5 = atr / 3.0
        for t5 in cand5:
            o5, h5, l5, c5, v5 = [float(x) for x in rows5[t5][:5]]
            rng5 = h5 - l5
            if rng5 <= 0:
                continue
            b0_5 = int(t5[:2]) * 60 + int(t5[3:5])
            _b15_of_5 = b0_5 - (b0_5 % 15)
            _t15_of_5 = f"{_b15_of_5 // 60:02d}:{_b15_of_5 % 60:02d}"
            vol20_5 = float(_vol5.get(t5) or ((_vol15.get(_t15_of_5) or vol20) / 3.0))
            vr5 = v5 / vol20_5 if vol20_5 > 0 else 0.0
            if vr5 > 20.0:
                continue
            _prev_m5 = b0_5 - 5
            _prev_t5 = f"{_prev_m5 // 60:02d}:{_prev_m5 % 60:02d}"
            _pr5 = rows5.get(_prev_t5)
            _po5 = float(_pr5[0]) if (isinstance(_pr5, (list, tuple)) and len(_pr5) >= 5) else 0.0
            _ph5 = float(_pr5[1]) if (isinstance(_pr5, (list, tuple)) and len(_pr5) >= 5) else 0.0
            _pl5 = float(_pr5[2]) if (isinstance(_pr5, (list, tuple)) and len(_pr5) >= 5) else 0.0

            def _match_5m_lvl(lvl_v: float, min_w: float):
                hiw1 = (h5 - max(o5, c5)) / rng5
                if _is_top_sweep_or_doji(o5, h5, l5, c5, lvl_v, min_w):
                    return (False, h5, hiw1)
                if _ph5 > lvl_v and c5 < lvl_v and c5 < o5:
                    ch = max(h5, _ph5)
                    cl = min(l5, _pl5) if _pl5 > 0 else l5
                    cr = ch - cl
                    if cr > 0:
                        cw = (ch - max(_po5, c5)) / cr
                        if cw >= min_w:
                            return (True, ch, cw)
                return None

            # ---- 5m Liquidity Sweep (3-bar reclaim, 70%W · 2xRVOL · 1.25R) ----
            sid_5mr = "intraday_5m_sweep_reclaim_125r"
            end_v5r = b0_5 + 5
            if (570 <= end_v5r <= 690 and 0 <= now_min - end_v5r <= 3
                    and pdh > 0 and not _mkt_bull_day and _not_strong_leader
                    and c5 < pdh and c5 < o5 and atr5 > 0
                    and not (sid_5mr in RETIRED_STRATEGY_IDS or (today_str, sid_5mr, sym) in existing_keys
                             or (sid_5mr, sym, t5) in rejected)):
                _win_start5 = b0_5 - 10
                _prior_touched = False
                _poke_t5 = None
                _win_bars = []
                for _tk5 in sorted(rows5):
                    _bm5 = int(_tk5[:2]) * 60 + int(_tk5[3:5])
                    if _bm5 > b0_5:
                        break
                    _rk5 = rows5[_tk5]
                    if not (isinstance(_rk5, (list, tuple)) and len(_rk5) >= 5):
                        continue
                    _ro5, _rh5, _rl5, _rc5, _rv5 = [float(x) for x in _rk5[:5]]
                    if _bm5 < _win_start5:
                        if _rh5 >= pdh:
                            _prior_touched = True
                            break
                    else:
                        _win_bars.append((_tk5, _bm5, _ro5, _rh5, _rl5, _rc5, _rv5))
                if not _prior_touched and _win_bars:
                    _poke_idx = None
                    for _i5, _wb in enumerate(_win_bars):
                        if _wb[3] > pdh:
                            _poke_idx = _i5
                            break
                    if _poke_idx is not None:
                        _seg = _win_bars[_poke_idx:]
                        _sw_o5 = _seg[0][2]
                        _sw_hi5 = max(x[3] for x in _seg)
                        _sw_lo5 = min(x[4] for x in _seg)
                        _sw_rng5 = _sw_hi5 - _sw_lo5
                        _pierce5 = _sw_hi5 - pdh
                        _comb_w5 = ((_sw_hi5 - max(_sw_o5, c5)) / _sw_rng5) if _sw_rng5 > 0 else 0.0
                        _max_vr5 = 0.0
                        for _stk, _sbm, _so, _sh, _sl, _sc, _sv in _seg:
                            _sb15 = _sbm - (_sbm % 15)
                            _st15 = f"{_sb15 // 60:02d}:{_sb15 % 60:02d}"
                            _svol20 = float(_vol5.get(_stk) or ((_vol15.get(_st15) or vol20) / 3.0))
                            _svr = (_sv / _svol20) if _svol20 > 0 else 0.0
                            if _svr > _max_vr5:
                                _max_vr5 = _svr
                        if _comb_w5 >= 0.70 and _pierce5 >= 0.15 * atr5 and 2.0 <= _max_vr5 <= 20.0:
                            _ep5r = round(c5, 2)
                            _sl5r = round(_sw_hi5 + 0.75 * atr5, 2)
                            _rp5r = ((_sl5r - _ep5r) / _ep5r) if _ep5r > 0 else 0.0
                            if _sl5r > _ep5r and 0.005 <= _rp5r <= 0.035:
                                _tgt5r = round(_ep5r - 1.25 * (_sl5r - _ep5r), 2)
                                _nb5r = len(_seg)
                                _of_ctx5r = _of_ctx_span(m1, b0_5, b0_5 + 5, b0_5 - 5, b0_5, source="ANGEL_1M_OHLC")
                                _reason5r = (
                                    f"5M RECLAIM ({_nb5r}-bar) SHORT PDH {pdh:.2f} | Wick {_comb_w5 * 100:.0f}% | "
                                    f"Pierce {_pierce5 / atr5:.2f} ATR5 | MaxRVOL {_max_vr5:.1f}x | "
                                    f"0.75 ATR5 SL, 1.25R Target | exit 15:25"
                                )
                                _call5r = _build_sweep_call(
                                    sid_5mr, "5m Liquidity Sweep (70%W · 2xRVOL · 1.25R)", today_str, t5,
                                    sym, is_fno, "SHORT", _ep5r, _sl5r, _tgt5r, _max_vr5,
                                    _of_ctx5r, _reason5r, "ANGEL_1M_EXACT", now_iso,
                                )
                                _call5r["rvol_basis"] = "bars20"
                                _call5r["bar_time"] = t5
                                _call5r["wick_pct"] = round(_comb_w5 * 100.0, 1)
                                _call5r["pierce_atr"] = round(_pierce5 / atr5, 2)
                                _emit(_call5r)

            # ---- Liquidity Sweep V10 (5m: Fresh PDH/3D/ORB, 1-Bar & 2-Bar, Morning 09:30-11:30, Wick >= 70%, 5m Delta <= -10%, 1.5R) ----
            sid_v10 = "intraday_5m_sweep_v10"
            b0_v10 = b0_5
            end_v10 = b0_v10 + 5
            if (570 <= end_v10 <= 690 and vr5 >= req_vr and 0 <= now_min - end_v10 <= 3
                    and not (sid_v10 in RETIRED_STRATEGY_IDS or (today_str, sid_v10, sym) in existing_keys
                             or (sid_v10, sym, t5) in rejected)):
                _lvl10_name, _lvl10_val, _m10 = None, 0.0, None
                if pdh_fresh:
                    _m10 = _match_5m_lvl(pdh, 0.70)
                    if _m10 is not None:
                        _lvl10_name, _lvl10_val = "PDH", pdh
                if _m10 is None and h3_fresh:
                    _m10 = _match_5m_lvl(h3_max, 0.70)
                    if _m10 is not None:
                        _lvl10_name, _lvl10_val = "3D-High", h3_max
                if _m10 is None and t5 >= "09:30" and orb_hi > 0:
                    _m10 = _match_5m_lvl(orb_hi, 0.70)
                    if _m10 is not None:
                        _lvl10_name, _lvl10_val = "15m ORB High", orb_hi
                if _lvl10_name is not None and _m10 is not None:
                    _is2b_10, _sw_hi10, _cw10 = _m10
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
                        _of_ctx10 = _of_ctx_span(m1, b0_v10, b0_v10 + 5, b0_v10 - 5, b0_v10, source="ANGEL_1M_OHLC")
                        _m5_10 = _of_ctx10.get("m5_footprints") or [{}]
                        _d5_10 = float(_m5_10[-1].get("delta_pct") or 0.0)
                        if _d5_10 > -10.0:
                            rejected.add((sid_v10, sym, t5))
                        else:
                            if _is2b_10:
                                _h10, _w10 = _sw_hi10, _cw10
                            else:
                                _vr10 = _verify_angel_bar_sweep(
                                    sym, today_str, t5, 5, "SHORT", _lvl10_val, 0.0, 0.70, False, m1_fallback=m1)
                                if _vr10 is None:
                                    rejected.add((sid_v10, sym, t5))
                                    _h10 = 0.0
                                else:
                                    _vo10, _h10, _l10, _c10, _v10b, _w10 = _vr10
                            if _h10 > 0:
                                _sl10 = round(_h10 + 0.5 * atr, 2)
                                _rp10 = abs(_sl10 - _ep10) / _ep10 if _ep10 > 0 else 0.0
                                if not (0.010 <= _rp10 <= 0.030) or _sl10 <= _ep10:
                                    rejected.add((sid_v10, sym, t5))
                                else:
                                    _dist10 = max(1.5 * abs(_sl10 - _ep10), _ep10 * 0.008)
                                    _tgt10 = round(_ep10 - _dist10, 2)
                                    _b2_tag10 = " 2Bar" if _is2b_10 else ""
                                    _reason10 = (
                                        f"V10{_b2_tag10} 5M SHORT Swept {_lvl10_name} {_lvl10_val:.2f} (Wick {_w10 * 100:.0f}%) | "
                                        f"RVOL {vr5:.1f}x | 5mD {_d5_10:+.0f}% | 1m confirm {_lbl_c10} | "
                                        f"0.5 ATR15 SL, 1.5R Target | exit 15:15"
                                    )
                                    _call10 = _build_sweep_call(
                                        sid_v10, "Liquidity Sweep V10 (5m)", today_str, _lbl_c10, sym, is_fno, "SHORT",
                                        _ep10, _sl10, _tgt10, vr5, _of_ctx10, _reason10, "ANGEL_1M_EXACT", now_iso,
                                    )
                                    _call10["rvol_basis"] = "bars20"
                                    _call10["bar_time"] = t5
                                    _emit(_call10)
            # ---- Liquidity Sweep V7 (5m SHORT only: 1-bar & 2-bar sweeps, PDH + 15m ORB High) ----
            sid_v7 = "intraday_5m_sweep_v7"
            if not (sid_v7 in RETIRED_STRATEGY_IDS or (today_str, sid_v7, sym) in existing_keys
                    or (sid_v7, sym, t5) in rejected):
                b0_v7 = b0_5
                end_v7 = b0_v7 + 5
                _lvl7_name, _lvl7_val, _m7 = None, 0.0, None
                if pdh_fresh:
                    _m7 = _match_5m_lvl(pdh, 0.70)
                    if _m7 is not None:
                        _lvl7_name, _lvl7_val = "PDH", pdh
                if _m7 is None and t5 >= "09:30" and orb_hi > 0:
                    _m7 = _match_5m_lvl(orb_hi, 0.70)
                    if _m7 is not None:
                        _lvl7_name, _lvl7_val = "15m ORB High", orb_hi
                if (_lvl7_name is not None and _m7 is not None and 570 <= end_v7 <= 885 and vr5 >= req_vr
                        and 0 <= now_min - end_v7 <= 3):
                    _is2b_7, _sw_hi7, _cw7 = _m7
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
                        _of_ctx7 = _of_ctx_span(m1, b0_v7, b0_v7 + 5, b0_v7 - 5, b0_v7, source="ANGEL_1M_OHLC")
                        _m5_7 = _of_ctx7.get("m5_footprints") or [{}]
                        _d5_7 = float(_m5_7[-1].get("delta_pct") or 0.0)
                        if _d5_7 > -10.0:
                            rejected.add((sid_v7, sym, t5))
                        else:
                            if _is2b_7:
                                _h7, _w7 = _sw_hi7, _cw7
                            else:
                                _vr7 = _verify_angel_bar_sweep(
                                    sym, today_str, t5, 5, "SHORT", _lvl7_val, 0.0, 0.70, False,
                                    m1_fallback=m1, quote_bar=rows5.get(t5), allow_doji_near=True)
                                if _vr7 is None:
                                    rejected.add((sid_v7, sym, t5))
                                    continue
                                _vo7, _h7, _l7, _c7, _v7b, _w7 = _vr7
                            _sl7 = round(_h7 + 0.5 * atr, 2)
                            _rp7 = abs(_sl7 - _ep7) / _ep7 if _ep7 > 0 else 0.0
                            if not (0.010 <= _rp7 <= 0.030) or _sl7 <= _ep7:
                                rejected.add((sid_v7, sym, t5))
                            else:
                                _dist7 = max(1.5 * abs(_sl7 - _ep7), _ep7 * 0.008)
                                _tgt7 = round(_ep7 - _dist7, 2)
                                _b2_tag7 = " 2Bar" if _is2b_7 else ""
                                _reason7 = (
                                    f"V7{_b2_tag7} 5M SHORT Swept {_lvl7_name} {_lvl7_val:.2f} (Wick {_w7 * 100:.0f}%) | "
                                    f"RVOL {vr5:.1f}x | 5mD {_d5_7:+.0f}% | 1m confirm {_lbl_c7} | "
                                    f"0.5 ATR15 SL, 1.5R Target | exit 15:15"
                                )
                                _call7 = _build_sweep_call(
                                    sid_v7, "Liquidity Sweep V7 (5m, New Filter)", today_str, _lbl_c7, sym, is_fno, "SHORT",
                                    _ep7, _sl7, _tgt7, vr5, _of_ctx7, _reason7, "ANGEL_1M_EXACT", now_iso,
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
                                if 0.010 <= rp_v2 <= 0.030:
                                    of_ctx_v2 = _of_ctx_span(m1, b0_v2, end_v2, b0_v2 - 5, b0_v2)
                                    reason_v2 = (f"LV2 SHORT 5m PDH swept {t5}-{end_v2 // 60:02d}:{end_v2 % 60:02d} "
                                                 f"(Wick {hiw_v2 * 100:.0f}%, {watr_v2:.1f}x ATR) | 1m red confirm {conf_lbl_v2} | "
                                                 f"SL sweep high +0.2 ATR | exit 15:15")
                                    call_v2 = _build_sweep_call(sid_lv2, "Liquidity Sweep V2", today_str, conf_lbl_v2,
                                                               sym, is_fno, "SHORT", round(ep_v2, 2), sl_v2, None,
                                                               vr5, of_ctx_v2, reason_v2, "ANGEL_1M_EXACT", now_iso)
                                    call_v2["rvol_basis"] = "bars20"
                                    call_v2["bar_time"] = t5
                                    _emit(call_v2)
                        elif now_min > end_v2 + 10:
                            rejected.add((sid_lv2, sym, t5))
            if c5 * v5 < 2_000_000:
                continue
            if vr5 < 2.0:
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
            if not (0.010 <= rp5 <= 0.025):
                rejected.add((sid5, sym, t5))
                continue
            dist5 = max(2.0 * abs(sl5 - ep), ep * 0.010)
            tgt5 = (ep - dist5) if side5 == "SHORT" else (ep + dist5)
            wick5 = (hi5 if side5 == "SHORT" else lo5) * 100.0
            lvl5 = f"PDH {pdh:.2f}" if side5 == "SHORT" else f"PDL {pdl:.2f}"
            reason5 = (f"V1(5m) Swept {lvl5} (Wick {wick5:.0f}%) | 1m confirm {conf_lbl} | "
                       f"RVOL {vr5:.1f}x | quote 5m bars")
            call5 = _build_sweep_call(sid5, "Liquidity Sweep V1 (5m)", today_str, conf_lbl, sym, is_fno,
                                      side5, ep, sl5, tgt5, vr5, ctx5, reason5, "ANGEL_1M_EXACT", now_iso)
            call5["rvol_basis"] = "bars20"
            call5["bar_time"] = t5
            _emit(call5)

        # ---- FVG Morning Short (5m bearish FVG retest, 09:30-11:30, stock up on day, RVOL >= 1.0x, not below VWAP+EMA50) ----
        sid_fvg = "intraday_fvg_morning_short"
        if (not (sid_fvg in RETIRED_STRATEGY_IDS or (today_str, sid_fvg, sym) in existing_keys)
                and labels5 and "09:30" <= hhmm <= "14:46"):
            _t5f = labels5[-1]
            _e5f = int(_t5f[:2]) * 60 + int(_t5f[3:5]) + 5
            if 0 <= now_min - _e5f <= 2 and _t5f in rows5 and (sid_fvg, sym, _t5f) not in rejected:
                _fsig = _fvg_short_live_check(
                    rows5, _t5f,
                    vwap5=ectx.get("vwap_by5") or {},
                    ema5=ectx.get("ema50_by5") or {},
                    vol5=_vol5,
                    atr5=ectx.get("atr_by5") or {},
                )
                if _fsig is not None:
                    _ep_f = round(float(_fsig["entry"]), 2)
                    _sl_f = round(float(_fsig["stop"]), 2)
                    _rp_f = ((_sl_f - _ep_f) / _ep_f) if _ep_f > 0 else 0.0
                    if not (0.003 <= _rp_f <= 0.025):
                        rejected.add((sid_fvg, sym, _t5f))
                    else:
                        _tgt_f = round(_ep_f - 2.0 * (_sl_f - _ep_f), 2)
                        _b0_f = int(_t5f[:2]) * 60 + int(_t5f[3:5])
                        _of_ctx_f = _of_ctx_span(m1, _b0_f, _b0_f + 5, _b0_f - 5, _b0_f, source="ANGEL_1M_OHLC")
                        _reason_f = (
                            f"FVG Morning SHORT Retest 5m zone {_fsig['zone_lo']:.2f}-{_fsig['zone_hi']:.2f} | "
                            f"Day {_fsig['day_ret']:+.2f}% | Disp RVOL {_fsig['rvol']:.1f}x | "
                            f"not below VWAP+EMA50 | SL far edge + 0.2 ATR, 2.0R Target | exit 15:15"
                        )
                        _call_f = _build_sweep_call(
                            sid_fvg, "FVG Morning Short", today_str, _t5f, sym, is_fno, "SHORT",
                            _ep_f, _sl_f, _tgt_f, float(_fsig["rvol"]), _of_ctx_f, _reason_f, "ANGEL_1M_EXACT", now_iso,
                        )
                        _call_f["bar_time"] = _t5f
                        _emit(_call_f)

        # ---- 1m bars: Liquidity Sweep V11 (1m SHORT: PDH + 15m ORB High + 3D-High, Wick >= 65%, 1m RVOL >= 2.0x, 1m Delta <= -15%) ----
        sid_v11 = "intraday_1m_sweep_v11"
        if m1 and not (sid_v11 in RETIRED_STRATEGY_IDS or (today_str, sid_v11, sym) in existing_keys):
            vol20_1 = vol20 / 15.0
            for t1 in sorted(m1)[-3:]:
                if t1 >= hhmm or t1 < "09:30" or t1 >= "14:45" or (sid_v11, sym, t1) in rejected:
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
                if not (0.010 <= _rp11 <= 0.030) or _sl11 <= _ep11:
                    rejected.add((sid_v11, sym, t1))
                    continue
                _dist11 = max(1.5 * abs(_sl11 - _ep11), _ep11 * 0.008)
                _tgt11 = round(_ep11 - _dist11, 2)
                _of_ctx11 = _quote_of_ctx(m1, t1, sym, source="ANGEL_1M_OHLC")
                _reason11 = (
                    f"V11 1M SHORT Swept {_lvl11_name} {_lvl11_val:.2f} (Wick {hiw1 * 100:.0f}%) | "
                    f"1m RVOL {vr1:.1f}x | 1mD {_d1_pct:+.0f}% | 0.5 ATR15 SL, 1.5R Target | exit 15:15"
                )
                _call11 = _build_sweep_call(
                    sid_v11, "Liquidity Sweep V11 (1m, New Filter)", today_str, t1, sym, is_fno, "SHORT",
                    _ep11, _sl11, _tgt11, vr1, _of_ctx11, _reason11, "ANGEL_1M_EXACT", now_iso,
                )
                _call11["rvol_basis"] = "bars20"
                _call11["bar_time"] = t1
                _emit(_call11)
                break

    _fast_state_write({"at": now.isoformat(), "hhmm": hhmm, "window": True,
                       "labels": labels15, "labels5": labels5,
                       "bars": len(bars_snap), "m1": len(m1_snap), "m5": len(m5_snap), "ref": len(ref),
                       "screen": _diag["screened"], "window_ok": _diag["window"],
                       "ctx": _diag["ctx"], "emitted": len(new_calls)})
    if not new_calls:
        return []
    added = 0
    with _LOCK:
        hist = _load_history()
        calls = [
        c for c in hist.get("calls", [])
        if (str(c.get("category") or "").lower() in ("intraday", "scalping") or str(c.get("strategy_id") or "") in LIVE_SWING_IDS)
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
    if "intraday_gap_go_aligned" in RETIRED_STRATEGY_IDS:
        return []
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
        if (str(c.get("category") or "").lower() in ("intraday", "scalping") or str(c.get("strategy_id") or "") in LIVE_SWING_IDS)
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
        ma20 = float(m.get("sma20") or m.get("ma20") or 0)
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
        if (str(c.get("category") or "").lower() in ("intraday", "scalping") or str(c.get("strategy_id") or "") in LIVE_SWING_IDS)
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


def _scan_fno_gapdn_bounce_tick() -> List[Dict[str, Any]]:
    """Live F&O Extreme Gap-Down Bounce (09:15–09:20 IST): Gap <= -3.0% -> LONG at Open, 2.5% SL, 09:40 exit."""
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    if now.weekday() >= 5 or not ("09:15" <= hhmm <= "09:20"):
        return []
    today_str = now.strftime("%Y-%m-%d")
    fno_set = set(_load_fno_symbols())
    scan_syms = sorted(fno_set)
    if not scan_syms:
        return []
    try:
        from backend_py.engine.market_engine import MarketEngine
        from backend_py.engine.live_data_router import get_quotes as _router_quotes
        _me = MarketEngine.get_instance()
        metrics = getattr(_me, "stock_metrics", {}) or {}
        quotes = dict(getattr(_me, "angel_quotes", {}) or {})
        q_live = _router_quotes(scan_syms, max_age_seconds=5.0)
        if q_live:
            quotes.update(q_live)
    except Exception:
        return []

    meta = _strategy_meta_map().get("intraday_fno_gapdn_bounce") or {}
    with _LOCK:
        hist = _load_history()
        calls = hist.get("calls", [])
        existing_syms = {
            c.get("symbol") for c in calls
            if c.get("date") == today_str and c.get("strategy_id") == "intraday_fno_gapdn_bounce"
        }

    new_calls: List[Dict[str, Any]] = []
    now_iso = now.isoformat()
    for sym in scan_syms:
        if sym in existing_syms:
            continue
        is_fno = sym in fno_set
        q = quotes.get(sym) or {}
        day_open = float(q.get("open") or 0.0)
        ltp = float(q.get("ltp") or 0.0)
        prev_close = float(q.get("close") or (metrics.get(sym) or {}).get("prevClose") or (metrics.get(sym) or {}).get("prev_close") or 0.0)
        if day_open <= 0 or ltp <= 0 or prev_close <= 0:
            continue
        # Guard against Angel One glitch/pre-open auction prints (e.g. open=402 vs ltp=418)
        if abs(ltp - day_open) / day_open > 0.015:
            continue
        gap_pct = (day_open - prev_close) / prev_close
        ltp_gap_pct = (ltp - prev_close) / prev_close
        if gap_pct > -0.030 or ltp_gap_pct > -0.020:
            continue
        # Use actual tradeable LTP as entry price (never unfillable day_open)
        ep = round(ltp, 2)
        sl = round(ep * 0.975, 2)
        raw_ret = 0.0
        net_ret = raw_ret - MIS_COST
        reason = (
            f"F&O Gap-Down {gap_pct * 100:.2f}% (Open ₹{day_open:.2f}, Entry LTP ₹{ep:.2f} vs PrevClose ₹{prev_close:.2f}) | "
            f"2.5% SL ₹{sl:.2f} | Hard Exit 09:40 IST (577d: WR 60.6%, PF 2.23)"
        )
        new_calls.append({
            "id": f"{today_str}_intraday_fno_gapdn_bounce_{sym}",
            "date": today_str,
            "time": hhmm,
            "symbol": sym,
            "strategy_id": "intraday_fno_gapdn_bounce",
            "strategy_name": meta.get("name", "F&O Gap-Down Bounce (WR 60.6%)"),
            "category": "Intraday",
            "side": "LONG",
            "is_fno": is_fno,
            "entry_price": ep,
            "stop_loss": sl,
            "initial_stop_loss": sl,
            "target_price": None,
            "friction": MIS_COST,
            "ltp": round(ltp, 2),
            "ltp_source": "angelone",
            "last_ltp_at": now.isoformat(timespec="seconds"),
            "day_open": ep,
            "gap_pct": round(gap_pct * 100.0, 2),
            "status": "OPEN",
            "exit_price": None,
            "exit_time": None,
            "return_pct": round(net_ret * 100.0, 2),
            "net_pnl": round(net_ret * CAP_PER_TRADE, 2),
            "rvol": 0.0,
            "reason": reason,
            "source": "ANGEL_QUOTES",
            "detected_at": now_iso,
        })

    if new_calls:
        added_calls: List[Dict[str, Any]] = []
        with _LOCK:
            hist = _load_history()
            calls = hist.get("calls", [])
            seen = {c.get("id") for c in calls}
            for nc in new_calls:
                if nc["id"] not in seen:
                    calls.append(nc)
                    seen.add(nc["id"])
                    added_calls.append(nc)
            if added_calls:
                hist["calls"] = calls
                _save_history(hist)
        if added_calls:
            if is_strategy_tg_enabled("intraday_fno_gapdn_bounce"):
                for nc in added_calls:
                    _send_telegram_message(
                        f"🚀 <b>F&amp;O GAP-DOWN BOUNCE (LONG)</b>\n"
                        f"<b>{nc['symbol']}</b> | Gap: <b>{nc['gap_pct']:+.2f}%</b>\n"
                        f"Entry: <b>₹{nc['entry_price']:.2f}</b> | SL (2.5%): ₹{nc['stop_loss']:.2f} | Exit: 09:40 IST"
                    )
            print(f"[StrategyLiveTracker] F&O Gap-Down Bounce added {len(added_calls)} calls at {now.strftime('%H:%M:%S')}")
    return new_calls


def _scan_gappey_tick() -> List[Dict[str, Any]]:
    """Live gappey (205 F&O, 09:20–09:35 IST): Gap +1.5%..+4.0% + 5m ORB High break + Above VWAP + RVOL >= 3.0x + Delta >= +10%."""
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    if now.weekday() >= 5 or not ("09:20" <= hhmm <= "09:38"):
        return []
    today_str = now.strftime("%Y-%m-%d")
    _live_bars_ensure(today_str)
    with _LIVE_BARS_LOCK:
        m5_snap = {s: dict(v) for s, v in (_LIVE_BARS.get("m5") or {}).items() if v}
        m1_snap = {s: dict(v) for s, v in (_LIVE_BARS.get("m1") or {}).items() if v}
        ref = dict(_LIVE_BARS.get("ref") or {})
        hist_by_sym = dict(_LIVE_BARS.get("hist15") or {})
    if not m5_snap:
        return []
    fno_set = set(_load_fno_symbols())
    scan_syms = _load_universe_symbols() or list(fno_set)
    angel_ref_syms = _angel_ref_load(today_str).get("symbols") or {}
    try:
        from backend_py.engine.market_engine import MarketEngine
        _me = MarketEngine.get_instance()
        metrics = getattr(_me, "stock_metrics", {}) or {}
        quotes = getattr(_me, "angel_quotes", {}) or {}
    except Exception:
        return []

    meta = _strategy_meta_map().get("intraday_gappey_5m_orb") or {}
    with _LOCK:
        hist = _load_history()
        calls = hist.get("calls", [])
        existing_syms = {
            c.get("symbol") for c in calls
            if c.get("date") == today_str and c.get("strategy_id") == "intraday_gappey_5m_orb"
        }

    new_calls: List[Dict[str, Any]] = []
    now_iso = now.isoformat()
    now_min = now.hour * 60 + now.minute
    for sym in scan_syms:
        if sym in existing_syms:
            continue
        is_fno = sym in fno_set
        rows5 = m5_snap.get(sym) or {}
        b915 = rows5.get("09:15")
        if not isinstance(b915, (list, tuple)) or len(b915) < 5:
            continue
        q = quotes.get(sym) or {}
        day_open = float(b915[0] or q.get("open") or 0.0)
        prev_close = float(q.get("close") or (metrics.get(sym) or {}).get("prevClose") or (metrics.get(sym) or {}).get("prev_close") or 0.0)
        if day_open <= 0 or prev_close <= 0:
            continue
        gap_pct = (day_open - prev_close) / prev_close
        if not (0.015 <= gap_pct <= 0.040):
            continue
        orb5_hi = float(b915[1])
        if orb5_hi <= 0:
            continue

        hist_rows = hist_by_sym.get(sym) or []
        trs = []
        for idx_h in range(1, len(hist_rows)):
            h_i, l_i, pc_i = float(hist_rows[idx_h][2]), float(hist_rows[idx_h][3]), float(hist_rows[idx_h - 1][4])
            trs.append(max(h_i - l_i, abs(h_i - pc_i), abs(l_i - pc_i)))
        atr15 = float(np.mean(trs[-14:])) if len(trs) >= 5 else 0.0
        _local_m = _get_local_hist_meta(sym) or {}
        if atr15 <= 0:
            atr15 = float(_local_m.get("atr14") or 0.0)
        if atr15 <= 0:
            r_ref = angel_ref_syms.get(sym) or ref.get(sym) or {}
            pdh_r, pdl_r = float(r_ref.get("pdh") or 0.0), float(r_ref.get("pdl") or 0.0)
            if pdh_r > pdl_r > 0:
                atr15 = (pdh_r - pdl_r) / 15.0
        _avg_bar_v = float(_get_univ_liq(sym).get("avgVol20") or 0.0) / 25.0
        vol20_5 = _avg_bar_v / 3.0 if _avg_bar_v > 0 else 0.0
        if vol20_5 <= 0:
            _v20_loc = float(_local_m.get("vol20") or 0.0)
            vol20_5 = _v20_loc / 3.0 if _v20_loc > 0 else 0.0
        if atr15 <= 0 or vol20_5 <= 0:
            continue

        # Cumulative 5m VWAP up to each bar
        cum_pv, cum_v = 0.0, 0.0
        m1 = m1_snap.get(sym) or {}
        for t5 in sorted(rows5):
            if t5 > "09:30":
                break
            o5, h5, l5, c5, v5 = [float(x) for x in rows5[t5][:5]]
            tp5 = (h5 + l5 + c5) / 3.0
            cum_pv += tp5 * v5
            cum_v += v5
            if t5 < "09:20":
                continue
            b0 = int(t5[:2]) * 60 + int(t5[3:5])
            end_m = b0 + 5
            if not (0 <= now_min - end_m <= 3):
                continue
            rng5 = h5 - l5
            if rng5 <= 0:
                continue
            vr5 = v5 / vol20_5
            hi_w = (h5 - max(o5, c5)) / rng5
            body_r = abs(c5 - o5) / rng5
            vwap = float(q.get("vwap") or 0.0) or (cum_pv / cum_v if cum_v > 0 else c5)
            d5 = ((2.0 * (c5 - l5) / rng5) - 1.0) * 100.0
            if not (vr5 >= 3.0 and c5 > o5 and body_r >= 0.50 and hi_w <= 0.25 and d5 >= 10.0 and c5 > vwap and o5 <= orb5_hi and c5 > orb5_hi):
                continue
            ep = round(c5, 2)
            sl = round(l5 - 1.2 * (atr15 / 3.0), 2)
            rp = (ep - sl) / ep if ep > 0 else 0.0
            if not (0.003 <= rp <= 0.030) or sl >= ep:
                continue
            tgt = round(ep + 1.1 * (ep - sl), 2)
            ltp = float(q.get("ltp") or ep)
            net_ret = ((ltp - ep) / ep) - MIS_COST
            of_ctx = _quote_of_ctx(m1, t5, sym)
            close_lbl = f"{end_m // 60:02d}:{end_m % 60:02d}"
            reason = (
                f"gappey LONG Gap {gap_pct * 100:+.2f}% | Broke 5m ORB {orb5_hi:.2f} | "
                f"RVOL {vr5:.1f}x | > VWAP {vwap:.2f} | 5mD {d5:+.0f}% | 1.2 ATR5 SL, 1.1R Target"
            )
            call = _build_sweep_call(
                "intraday_gappey_5m_orb", meta.get("name", "gappey"), today_str, close_lbl,
                sym, is_fno, "LONG", ep, sl, tgt, vr5, of_ctx, reason, "ANGEL_QUOTES", now_iso,
            )
            call["gap_pct"] = round(gap_pct * 100.0, 2)
            call["day_open"] = round(day_open, 2)
            call["ltp"] = round(ltp, 2)
            call["return_pct"] = round(net_ret * 100.0, 2)
            call["net_pnl"] = round(net_ret * CAP_PER_TRADE, 2)
            call["bar_time"] = t5
            new_calls.append(call)
            break

    if new_calls:
        added_calls: List[Dict[str, Any]] = []
        with _LOCK:
            hist = _load_history()
            calls = hist.get("calls", [])
            seen = {c.get("id") for c in calls}
            for nc in new_calls:
                if nc["id"] not in seen:
                    calls.append(nc)
                    seen.add(nc["id"])
                    added_calls.append(nc)
            if added_calls:
                hist["calls"] = calls
                _save_history(hist)
        if added_calls:
            if is_strategy_tg_enabled("intraday_gappey_5m_orb"):
                for nc in added_calls:
                    _send_telegram_message(
                        f"⚡ <b>GAPPEY (5M ORB LONG)</b>\n"
                        f"<b>{nc['symbol']}</b> | Gap: <b>{nc['gap_pct']:+.2f}%</b> | RVOL: <b>{nc['rvol']:.1f}x</b>\n"
                        f"Entry: <b>₹{nc['entry_price']:.2f}</b> | SL: ₹{nc['stop_loss']:.2f} | Target (1.1R): <b>₹{nc['target_price']:.2f}</b>"
                    )
            print(f"[StrategyLiveTracker] gappey added {len(added_calls)} calls at {now.strftime('%H:%M:%S')}")
    return new_calls


def _nifty_is_expiry_day(today_str: str) -> bool:
    """True when today_str is an NSE NIFTY weekly expiry day.

    Uses the live NSE expiry list when it answers; falls back to the weekday rule used
    in the backtest: Tuesday from 2025-09-01, Thursday before that.
    """
    try:
        from backend_py.engine import nse_options
        exps = nse_options.expiries("NIFTY")
        if exps:
            return today_str in exps
    except Exception:
        pass
    try:
        d = datetime.date.fromisoformat(today_str)
    except Exception:
        return False
    return (d.weekday() == 1) if today_str >= "2025-09-01" else (d.weekday() == 3)


def _expiry_straddle_levels(prem: float) -> tuple:
    """Entry premium -> (stop, target): stop at 50% of premium, target at 150%."""
    return round(prem * 0.5, 2), round(prem * 1.5, 2)


def _oc_combined(chain_data: Dict[str, Any], strike: float) -> float:
    """Combined premium (CE LTP + PE LTP) at one strike from an NSE chain payload."""
    for s in (chain_data.get("strikes") or []):
        if abs(float(s.get("strike") or 0.0) - strike) < 0.01:
            ce = s.get("ce") or {}
            pe = s.get("pe") or {}
            return float(ce.get("ltp") or 0.0) + float(pe.get("ltp") or 0.0)
    return 0.0


def _scan_expiry_straddle_tick(now: Optional[datetime.datetime] = None) -> List[Dict[str, Any]]:
    """Paper tracker for the NIFTY expiry-day long ATM straddle at 09:21.

    Expiry day only. Entry at 09:21-09:24: buy the ATM CE + PE of the expiry that
    settles today, at the combined NSE option-chain premium. Exit when the combined
    premium falls to 50% of entry (SL) or rises to 150% (TARGET), else at 15:28
    (EOD_1528). Uses real NSE chain quotes and places NO order (paper only).

    Backtest (scripts/backtest_nifty_expiry_daily.py, 57 usable expiry sessions,
    modelled premiums at IV = 20d RV x 1.15, full costs, lot 65): 57 trades,
    1 per expiry day, WR 75.4%, PF 2.00, OOS PF 1.42, PF without top 5 = 1.56.
    """
    now = now or _now_ist()
    hhmm = now.strftime("%H:%M")
    if now.weekday() >= 5 or not ("09:21" <= hhmm <= "15:30"):
        return []
    today_str = now.strftime("%Y-%m-%d")
    meta = _strategy_meta_map().get(EXPIRY_STRADDLE_ID) or {}
    try:
        from backend_py.engine import nse_options
    except Exception:
        return []

    with _LOCK:
        hist0 = _load_history()
        ours_open = [
            c for c in hist0.get("calls", [])
            if c.get("strategy_id") == EXPIRY_STRADDLE_ID and c.get("status") == "OPEN"
        ]
        have_today = any(
            c.get("strategy_id") == EXPIRY_STRADDLE_ID and c.get("date") == today_str
            for c in hist0.get("calls", [])
        )
    want_entry = ((not have_today) and ("09:21" <= hhmm <= "09:24")
                  and _nifty_is_expiry_day(today_str))
    if not ours_open and not want_entry:
        return []

    try:
        chain_data = nse_options.chain("NIFTY")
    except Exception:
        chain_data = None
    now_iso = now.isoformat()
    new_calls: List[Dict[str, Any]] = []
    changed = False

    with _LOCK:
        hist = _load_history()
        calls = hist.get("calls", [])
        for c in calls:
            if c.get("strategy_id") != EXPIRY_STRADDLE_ID or c.get("status") != "OPEN":
                continue
            ep = float(c.get("entry_price") or 0.0)
            if ep <= 0:
                continue
            sl = float(c.get("stop_loss") or 0.0)
            tgt = float(c.get("target_price") or 0.0)
            fric = float(c.get("friction", MIS_COST))
            strike = float(c.get("opt_strike") or 0.0)
            same_day = (c.get("date") == today_str and chain_data is not None
                        and str(chain_data.get("expiry") or "") == str(c.get("opt_expiry") or ""))
            if same_day:
                comb = _oc_combined(chain_data, strike)
                if comb <= 0:
                    continue
                ex = st = ex_time = None
                if comb <= sl:
                    ex, st, ex_time = sl, "SL", hhmm
                elif comb >= tgt:
                    ex, st, ex_time = tgt, "TARGET", hhmm
                elif hhmm >= "15:28":
                    ex, st, ex_time = comb, "EOD_1528", hhmm
                c["ltp"] = round(comb, 2)
                c["ltp_source"] = "nse_option_chain"
                c["last_ltp_at"] = now_iso
                if ex is None:
                    net_ret = ((comb - ep) / ep) - fric
                    c["return_pct"] = round(net_ret * 100.0, 2)
                    c["net_pnl"] = round(net_ret * CAP_PER_TRADE, 2)
                else:
                    net_ret = ((ex - ep) / ep) - fric
                    c["exit_price"] = round(ex, 2)
                    c["exit_time"] = ex_time
                    c["status"] = st
                    c["return_pct"] = round(net_ret * 100.0, 2)
                    c["net_pnl"] = round(net_ret * CAP_PER_TRADE, 2)
                changed = True
            elif c.get("date") != today_str:
                # Leftover from an earlier day (server was down at 15:28): close at last price.
                last = float(c.get("ltp") or ep) or ep
                net_ret = ((last - ep) / ep) - fric
                c["exit_price"] = round(last, 2)
                c["exit_time"] = "15:28"
                c["status"] = "EOD_1528"
                c["return_pct"] = round(net_ret * 100.0, 2)
                c["net_pnl"] = round(net_ret * CAP_PER_TRADE, 2)
                changed = True

        if want_entry and chain_data is not None:
            strike = float(chain_data.get("atm") or 0.0)
            exp = str(chain_data.get("expiry") or "")
            comb = _oc_combined(chain_data, strike) if strike > 0 else 0.0
            if strike > 0 and comb > 0 and exp == today_str:
                sl, tgt = _expiry_straddle_levels(comb)
                cid = f"{today_str}__{EXPIRY_STRADDLE_ID}__{strike:.0f}"
                if all(x.get("id") != cid for x in calls):
                    nc = {
                        "id": cid,
                        "date": today_str,
                        "time": "09:21",
                        "strategy_id": EXPIRY_STRADDLE_ID,
                        "strategy_name": meta.get("name", "NIFTY Expiry Straddle (09:21)"),
                        "category": "Intraday",
                        "symbol": EXPIRY_STRADDLE_SYMBOL,
                        "index_tag": "INDEX",
                        "is_fno": False,
                        "side": "LONG",
                        "entry_price": round(comb, 2),
                        "stop_loss": sl,
                        "initial_stop_loss": sl,
                        "target_price": tgt,
                        "ltp": round(comb, 2),
                        "ltp_source": "nse_option_chain",
                        "status": "OPEN",
                        "reason": (
                            f"NIFTY expiry {exp} | ATM {strike:.0f} CE+PE bought at 09:21 for {comb:.2f} "
                            f"| SL 50% of premium {sl:.2f} | target +50% {tgt:.2f} | 15:28 exit"
                        ),
                        "exit_price": None,
                        "exit_time": None,
                        "net_pnl": 0.0,
                        "return_pct": 0.0,
                        "friction": MIS_COST,
                        "opt_strike": strike,
                        "opt_expiry": exp,
                        "data_source": "NSE_OPTION_CHAIN",
                        "created_at": now_iso,
                    }
                    calls.append(nc)
                    new_calls.append(nc)
                    changed = True

        if changed:
            hist["calls"] = calls
            _save_history(hist)

    if new_calls:
        for nc in new_calls:
            if is_strategy_tg_enabled(EXPIRY_STRADDLE_ID):
                _send_telegram_message(
                    f"\U0001f3af <b>NIFTY EXPIRY STRADDLE (09:21)</b>\n"
                    f"ATM {nc['opt_strike']:.0f} CE+PE | Entry: <b>\u20b9{nc['entry_price']:.2f}</b>\n"
                    f"SL (50%): \u20b9{nc['stop_loss']:.2f} | Target (+50%): <b>\u20b9{nc['target_price']:.2f}</b> | 15:28 exit\n"
                    f"Paper trade on NSE chain quotes."
                )
        print(f"[StrategyLiveTracker] NIFTY expiry straddle added {len(new_calls)} call at {now.strftime('%H:%M:%S')}")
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
                _scan_fno_gapdn_bounce_tick()
                _scan_gappey_tick()
                _scan_expiry_straddle_tick()
            except Exception as exc:
                print(f"[StrategyLiveTracker] fast sweep loop error: {exc}")
            time.sleep(3)

    threading.Thread(target=_run, daemon=True, name="live-sweep-fast").start()


_LEGACY_15M_IDS = {
    "intraday_15m_pdh_sweep_short", "intraday_15m_pdl_sweep_of", "intraday_5m_pdh_sweep_short",
    "intraday_pdh_pdl_sweep_v3", "intraday_ssrn_orb_htf", "ssrn_fake_breakout_v2",
    "ssrn_fake_breakout_v2_new", "ssrn_fake_gap_fade", "ssrn_fake_volume_churn_v2",
    "ssrn_material_news_drive", "ssrn_real_inst_big_flow", "ssrn_real_pdh_breakout",
}


def _scan_intraday_15m_strategies(today_str: str, existing_keys: set) -> tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Scans the liquid NSE universe, upgrading candidate & open symbols to live Angel One 1m candles."""
    global _YF_1M_BLOCKED_UNTIL
    # Run only when at least one strategy of this legacy pass is on the active board. The pass
    # now reads exact live broker 1m candles only (never Yahoo data); with no active id it is pure
    # load and would only stall the 3-second live loop.
    active_ids = set(_strategy_meta_map())
    if not (_LEGACY_15M_IDS & active_ids):
        return [], {}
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
        from backend_py.engine.live_data_router import provider_status
        _ps = provider_status()
        angel_ok = bool(_ps.get("fyers") or _ps.get("angel") or _ps.get("yahoo"))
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
        # The 3-second fast loop owns the sweep calls and needs the broker candle window;
        # this slow pass keeps its exact-candle fetches to a few names so the two do not
        # starve each other on the historical-candle rate limit.
        _live_angel_mode, _live_angel_frames, _live_quotes = _angel_live_scan_frames(
            today_str, uni_syms, open_syms=_open_call_syms, max_candidates=20, deadline=_scan_deadline)
        for _sym, _q in (_live_quotes or {}).items():
            _ltp = float(_q.get("ltp") or 0.0)
            if _ltp > 0 and _sym not in latest_prices:
                latest_prices[_sym] = {"close": _ltp, "high": float(_q.get("high") or 0.0),
                                       "low": float(_q.get("low") or 0.0), "date": today_str, "bars": []}

    batch_size = 120
    _angel_1m_budget = 0     # disabled: reserve 100% of Angel getCandleData bandwidth for exact-1m-worker
    _saved_ids: set = set()
    if not _live_angel_mode:
        # No broker quotes or no reference: this pass never emits from Yahoo data.
        return [], {}
    print(f"[StrategyLiveTracker] 15m scan start: {len(uni_syms)} liquid symbols "
          f"(source=ANGEL_LIVE, exact frames {len(_live_angel_frames)})")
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
            # Exact broker 1m frames only; the 3-second loop owns the calls for names outside
            # this candidate slice. Do not download Yahoo candles here.
            for _sym in chunk:
                _fa = _live_angel_frames.get(_sym)
                if _fa is not None:
                    frames[_sym] = _fa
                    _angel_syms.add(_sym)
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
        _angel_syms = (set(_live_angel_frames) & set(frames)) if _live_angel_mode else set()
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
                if data_src != "ANGEL_ONE":
                    # Live calls only: a Yahoo-derived bar never becomes a legacy call.
                    continue

                # The old per-symbol "upgrade to Angel One 1m" block lived here: every breach
                # candidate on the Yahoo frames called the broker candle API (no cap). In live
                # mode the exact broker 1m frames already come from the capped live screen, and
                # the 3-second fast loop owns the exact sweep decisions. Removed so the scan no
                # longer burns the one-call-per-3.4s candle window on a burst of 403s.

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

                kz = cur_df[(cur_df["time"] >= "09:15") & (cur_df["time"] <= "14:45")]
                _recent_cut = _now_ist().replace(tzinfo=None) - pd.Timedelta(minutes=SWEEP_CALL_MAX_AGE_MIN)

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
                # A setup older than 30 minutes is not a live call (same limit as the sweep path).
                kz = kz[kz.index >= _recent_cut]
                kz_v1 = kz_v1[kz_v1.index >= _recent_cut]
                kz_sw_v1 = kz_sw_v1[kz_sw_v1.index >= _recent_cut]
                kz_sw_base = kz_sw_base[kz_sw_base.index >= _recent_cut]
                req_vr_pdh = 2.0
                # Live sweep calls are made only from exact broker 1m candles (data_src ANGEL_ONE).
                # A Yahoo 5m-derived bar is delayed / sampled and never becomes a sweep call.
                if data_src == "ANGEL_ONE" and "intraday_15m_pdh_sweep_short" not in RETIRED_STRATEGY_IDS and (target_d, "intraday_15m_pdh_sweep_short", sym) not in existing_keys:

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
                            if 0.010 <= rp <= 0.025:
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
                        kz_5m = kz_5m[kz_5m.index >= _recent_cut]
                    except Exception:
                        kz_5m = pd.DataFrame()

                # 1b) Liquidity Sweep V1 (5m)
                if data_src == "ANGEL_ONE" and "intraday_5m_pdh_sweep_short" not in RETIRED_STRATEGY_IDS and (target_d, "intraday_5m_pdh_sweep_short", sym) not in existing_keys and not kz_5m.empty:
                    for ts5, row5 in kz_5m.iterrows():
                        o5, h5, l5, c5, v5 = float(row5["open"]), float(row5["high"]), float(row5["low"]), float(row5["close"]), float(row5["volume"])
                        atr5 = float(row5["atr14"]) if math.isfinite(float(row5["atr14"])) else 0.0
                        v20_5 = float(row5["vol20"]) if math.isfinite(float(row5["vol20"])) else 0.0
                        vr5 = v5 / max(v20_5, 1.0) if v20_5 > 0 else 0.0
                        rng5 = h5 - l5
                        if atr5 <= 0 or vr5 < 2.0 or rng5 <= 0 or (c5 * v5) < 2_000_000:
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
                            if 0.010 <= rp5 <= 0.025:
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
                if False and data_src == "ANGEL_ONE" and (target_d, "intraday_pdh_pdl_sweep_v3", sym) not in existing_keys:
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
                            if 0.010 <= rp <= 0.025:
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
                        and c.get("strategy_id") in active_ids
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
        if sid not in active_ids:
            continue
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
        "news_driven_gap_ups", "intraday_ssrn_orb_htf",
        "news_live", "news_live_mid", "news_live_strict", "news_flash_30m", "intraday_liquidity_sweep_v2",
        "intraday_15m_sweep_v4", "intraday_15m_sweep_v6",
        "intraday_5m_sweep_v7", "intraday_15m_sweep_v8", "intraday_15m_sweep_v9",
        "intraday_15m_sweep_v9_nf", "intraday_5m_sweep_v10", "intraday_5m_sweep_v10_nf",
        "intraday_1m_sweep_v11", "intraday_fno_gapdn_bounce", "intraday_gappey_5m_orb",
        "intraday_fvg_morning_short",
        "intraday_mtf_20d_sweep",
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
        from backend_py.engine.live_data_router import get_quotes as _router_quotes
        aq = _router_quotes(symbols)
        for s, q in (aq or {}).items():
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
_PREOPEN_FULL_CACHE: Dict[str, List[Dict[str, Any]]] = {}
PREOPEN_ALL_LIVE_IDS = frozenset({
    "news_driven_gap_ups",
    "intraday_preopen_gap_914",
    "pre40_top10_base_fade",
    "pre40_top10_gap_gt35_fade",
    "pre40_top10_c2_counter_ma20",
    "pre40_top10_c1_2day_exhaust",
    "pre40_top10_c3_rsi3_extreme",
})
_UNIVERSE_SET_CACHE: Optional[set] = None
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


def _load_liquid_universe_set() -> set:
    global _UNIVERSE_SET_CACHE
    if _UNIVERSE_SET_CACHE is not None:
        return _UNIVERSE_SET_CACHE
    try:
        uni_path = HISTORY_PATH.parent / "universe_filtered.json"
        if uni_path.exists():
            raw = json.loads(uni_path.read_text(encoding="utf-8"))
            stocks = raw.get("stocks", raw) if isinstance(raw, dict) else raw
            _UNIVERSE_SET_CACHE = {
                str(s["symbol"] if isinstance(s, dict) else s).strip().upper()
                for s in stocks
                if s
            }
            return _UNIVERSE_SET_CACHE
    except Exception as exc:
        print(f"[PreOpen40] Failed to load universe_filtered.json: {exc}")
    _UNIVERSE_SET_CACHE = set()
    return _UNIVERSE_SET_CACHE


def _prepare_preopen_watchlist(today_str: str) -> List[Dict[str, Any]]:
    """09:08-09:18: Fetches NSE pre-open snapshot in <1s WITHOUT blocking on news lookup.

    Populates:
      - _PREOPEN_FULL_CACHE[today_str]: ALL liquid 1,006 NSE symbols with |gap| >= 2.0%
        (used by intraday_preopen_gap_914 and all 5 pre40_top10_* strategies).
      - _PREOPEN_CACHE[today_str]: Top-30 Gainers + Top-10 Losers (tov >= 0.10 Cr)
        (used by news_driven_gap_ups).
    """
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    cached = _PREOPEN_CACHE.get(today_str)
    if cached and _PREOPEN_FULL_CACHE.get(today_str):
        # Inside the auction window the book moves; re-read it every 15 s so the 09:14 call
        # is never built from an 09:09 snapshot. After 09:16 NSE's stamp is final.
        if hhmm >= "09:16" or (time.time() - _PREOPEN_CACHE_FETCHED.get(today_str, 0.0)) < 15.0:
            return cached
    gainers: List[Dict[str, Any]] = []
    losers: List[Dict[str, Any]] = []
    full_pool: List[Dict[str, Any]] = []
    uni_set = _load_liquid_universe_set()
    try:
        import urllib.request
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
        # previous session's rows. Only a snapshot stamped with today's date is today's snapshot.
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
            if iep <= 0 or prev <= 0:
                continue
            pchg = float(m.get("pChange") or p.get("perChange") or ((iep - prev) / prev * 100.0))
            tov = float(m.get("totalTurnover") or 0) / 1e7
            bq = int(p.get("totalBuyQuantity") or 0)
            sq = int(p.get("totalSellQuantity") or 0)
            rec = {
                "symbol": sym,
                "iep": iep,
                "prev_close": prev,
                "gap_pct": round(pchg, 2),
                "tov_cr": round(tov, 2),
                "buy_q": bq,
                "sell_q": sq,
                "catalyst": "TECHNICAL_TAPE",
                "news_note": "",
            }
            # Full liquid 1,006 NSE pool (no gainers[:30]/losers[:10] crowding, no tov>=0.10 drop)
            if abs(pchg) >= 2.0 and (not uni_set or sym in uni_set):
                full_pool.append(rec)
            # Legacy Top-30G + Top-10L watchlist for news_driven_gap_ups
            if iep >= 50 and tov >= 0.10:
                if pchg >= 2.0:
                    gainers.append(rec)
                elif pchg <= -2.0:
                    losers.append(rec)
        gainers.sort(key=lambda x: -x["gap_pct"])
        losers.sort(key=lambda x: x["gap_pct"])
        rows = gainers[:30] + losers[:10]
        full_pool.sort(key=lambda x: -abs(x["gap_pct"]))
        if rows or full_pool:
            try:
                from backend_py.engine.angel_snap_recorder import angel_snap_recorder
                sub_syms = list(dict.fromkeys([r["symbol"] for r in (rows + full_pool[:20])]))
                angel_snap_recorder.set_dynamic_symbols(sub_syms)
            except Exception:
                pass
            _PREOPEN_CACHE[today_str] = rows
            _PREOPEN_FULL_CACHE[today_str] = full_pool
            _PREOPEN_CACHE_TS[today_str] = snap_ts
            _PREOPEN_CACHE_FETCHED[today_str] = time.time()
            return rows
    except Exception as exc:
        print(f"[PreOpen40] NSE pre-open fetch failed: {type(exc).__name__}: {exc}")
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
PREOPEN_GAP_914_ID = "intraday_preopen_gap_914"


def _is_news_tagged(catalyst: Any) -> bool:
    t = str(catalyst or "").upper()
    return "NEWS" in t or "CATALYST" in t


def _select_preopen_gap_914(rows: List[Dict[str, Any]],
                            metrics: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Pre-Open Gap (09:14) selection across the full 1,006 liquid NSE universe.

    Matches Fyers N=1,254 backtest: 2.0% <= |gap| <= 5.0%, Counter-MA20
    (Gap-Up with IEP < MA20 -> SHORT; Gap-Down with IEP > MA20 -> LONG).
    No Top-10 cap and no buy_q/sell_q gate so valid calls are never dropped.
    """
    if metrics is None:
        try:
            from backend_py.engine.market_engine import MarketEngine
            metrics = getattr(MarketEngine.get_instance(), "stock_metrics", {}) or {}
        except Exception:
            metrics = {}
    picks: List[Dict[str, Any]] = []
    for r in rows or []:
        try:
            gp = float(r.get("gap_pct") or 0.0)
            ag = abs(gp)
            if not (2.0 <= ag <= 5.0):
                continue
            sym = str(r.get("symbol") or "").strip().upper()
            m = metrics.get(sym) or {}
            sma20 = float(m.get("sma20") or m.get("ma20") or 0.0)
            iep = float(r.get("iep") or 0.0)
            prev_c = float(r.get("prev_close") or m.get("prevClose") or 0.0)
            if sma20 <= 0 or iep <= 0 or prev_c <= 0:
                continue
            if gp > 0 and iep < sma20:
                side = "SHORT"
            elif gp < 0 and iep > sma20:
                side = "LONG"
            else:
                continue
            pick = dict(r)
            pick["_side"] = side
            pick["_sma20"] = sma20
            picks.append(pick)
        except Exception:
            continue
    picks.sort(key=lambda x: -abs(float(x.get("gap_pct") or 0.0)))
    return picks


def _load_cached_rsi3_map(today_str: str) -> Dict[str, float]:
    """Compute prior RSI(3) from cached Fyers 1D closes if available (fast, 0 API calls)."""
    out: Dict[str, float] = {}
    try:
        import pickle
        p = HISTORY_PATH.parent / "fyers_n300_cache" / "d1_closes_2025_2026.pkl"
        if not p.exists():
            return out
        d1 = pickle.load(open(p, "rb"))
        for sym, cmap in d1.items():
            prior = [k for k in sorted(cmap.keys()) if k < today_str]
            if len(prior) < 4:
                continue
            vals = [float(cmap[x]) for x in prior[-4:]]
            diffs = [vals[i] - vals[i - 1] for i in range(1, len(vals))]
            g = sum(d for d in diffs if d > 0)
            l = abs(sum(d for d in diffs if d < 0))
            out[sym] = 100.0 if l <= 1e-9 else (100.0 - 100.0 / (1.0 + g / l))
    except Exception:
        pass
    return out


def _select_pre40_top10_fades(
    full_pool: List[Dict[str, Any]],
    today_str: str,
    metrics: Optional[Dict[str, Any]] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """Select Top-10 widest gaps (2-10%) from full 1,006 NSE universe for all 5 proven fade strategies."""
    if metrics is None:
        try:
            from backend_py.engine.market_engine import MarketEngine
            metrics = getattr(MarketEngine.get_instance(), "stock_metrics", {}) or {}
        except Exception:
            metrics = {}
    rsi3_map = _load_cached_rsi3_map(today_str)
    pool = [r for r in (full_pool or []) if 2.0 <= abs(float(r.get("gap_pct") or 0.0)) <= 10.0]
    pool.sort(key=lambda r: -abs(float(r.get("gap_pct") or 0.0)))
    top10 = pool[:10]

    out: Dict[str, List[Dict[str, Any]]] = {
        "pre40_top10_base_fade": [],
        "pre40_top10_gap_gt35_fade": [],
        "pre40_top10_c2_counter_ma20": [],
        "pre40_top10_c1_2day_exhaust": [],
        "pre40_top10_c3_rsi3_extreme": [],
    }
    for r in top10:
        sym = str(r.get("symbol") or "").strip().upper()
        gp = float(r.get("gap_pct") or 0.0)
        ag = abs(gp)
        side = "SHORT" if gp > 0 else "LONG"
        m = metrics.get(sym) or {}
        sma20 = float(m.get("sma20") or m.get("ma20") or 0.0)
        prev_c = float(r.get("prev_close") or m.get("prevClose") or 0.0)
        perf1d = float(m.get("perf1D") or m.get("todayChangePercent") or 0.0) / 100.0
        rsi3 = rsi3_map.get(sym)

        item = dict(r)
        item["_side"] = side
        item["_sma20"] = sma20
        item["_prev_ret"] = perf1d
        item["_rsi3"] = rsi3

        out["pre40_top10_base_fade"].append(item)
        if ag >= 3.5:
            out["pre40_top10_gap_gt35_fade"].append(item)
        if sma20 > 0 and prev_c > 0 and ((gp > 0 and prev_c < sma20) or (gp < 0 and prev_c > sma20)):
            out["pre40_top10_c2_counter_ma20"].append(item)
        if (gp > 0 and perf1d >= 0.01) or (gp < 0 and perf1d <= -0.01):
            out["pre40_top10_c1_2day_exhaust"].append(item)
        if rsi3 is not None and ((gp > 0 and rsi3 >= 80.0) or (gp < 0 and rsi3 <= 20.0)):
            out["pre40_top10_c3_rsi3_extreme"].append(item)
    return out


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
    """09:12-09:18: fires all 6 proven pre-open fade strategies (<1s, decoupled from news)
    plus News-Driven Gap-Ups separately; 09:16+ marks them live."""
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    if hhmm < "09:08" or hhmm > "09:45":
        return []
    watch_all = _prepare_preopen_watchlist(today_str)
    full_pool = _PREOPEN_FULL_CACHE.get(today_str) or watch_all
    if not full_pool and not watch_all:
        return []
    gap_watch = _select_preopen_gap_914(full_pool)
    pre40_groups = _select_pre40_top10_fades(full_pool, today_str)

    new_calls: List[Dict[str, Any]] = []
    fno_set = set(_load_fno_symbols())
    now_iso = now.isoformat()
    entry_src = "PREOPEN_IEP" if hhmm <= "09:14" else "PREOPEN_IEP_FALLBACK"
    from backend_py.engine.angel_snap_recorder import angel_snap_recorder

    # 1c) Technical Pre-Open Fade Strategies FIRST (<1s, never blocked by news lookup)
    #     Window widened from 09:12-09:14 to 09:12-09:18 (one shot per symbol per day).
    if "09:12" <= hhmm <= "09:18":
        for w in gap_watch:
            sym = w["symbol"]
            if (today_str, PREOPEN_GAP_914_ID, sym) in existing_keys:
                continue
            side = w["_side"]
            ep = round(w["iep"], 2)
            sl = round(ep * (1.0 + PREOPEN_STOP_PCT) if side == "SHORT" else ep * (1.0 - PREOPEN_STOP_PCT), 2)
            ma20 = float(w.get("_sma20") or 0.0)
            reason = (f"[GAP_FADE_MA20] Gap {w['gap_pct']:+.2f}% -> {side} "
                      f"(IEP {ep:.2f} vs MA20 {ma20:.2f}) | 2% stop, exit 09:30")
            new_calls.append({
                "id": f"{today_str}_{PREOPEN_GAP_914_ID}_{sym}",
                "date": today_str,
                "time": "09:14",
                "signal_time": hhmm,
                "entry_source": entry_src,
                "strategy_id": PREOPEN_GAP_914_ID,
                "strategy_name": "Pre-Open Gap (09:14)",
                "category": "Scalping",
                "symbol": sym,
                "index_tag": _get_index_bucket(sym),
                "catalyst_tag": "Technical",
                "setup_tag": "GAP_FADE_MA20",
                "gap_pct": w["gap_pct"],
                "m15_pct": 0.0,
                "move_since_open_pct": 0.0,
                "is_fno": sym in fno_set,
                "side": side,
                "entry_price": ep,
                "stop_loss": sl,
                "initial_stop_loss": sl,
                "target_price": None,
                "exit_rule": "TIME_0930",
                "selection": "FULL_1006_GAP_2.0_5.0_COUNTER_MA20",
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
                "data_source": "NSE_PREOPEN_GAP_914",
                "data_timestamp": _PREOPEN_CACHE_TS.get(today_str),
                "created_at": now_iso,
            })
            existing_keys.add((today_str, PREOPEN_GAP_914_ID, sym))

        _pre40_labels = {
            "pre40_top10_base_fade": ("Pre-Open 40 Top-10 Fade (2-10%)", "TOP10_BASE_FADE"),
            "pre40_top10_gap_gt35_fade": ("Pre-Open 40 Gap >=3.5% Fade", "TOP10_GAP_GT35_FADE"),
            "pre40_top10_c2_counter_ma20": ("Pre-Open 40 Counter-MA20 Fade", "TOP10_COUNTER_MA20"),
            "pre40_top10_c1_2day_exhaust": ("Pre-Open 40 2-Day Exhaustion Fade", "TOP10_2DAY_EXHAUST"),
            "pre40_top10_c3_rsi3_extreme": ("Pre-Open 40 RSI(3) Extreme Fade", "TOP10_RSI3_EXTREME"),
        }
        for sid, items in pre40_groups.items():
            sname, tag = _pre40_labels[sid]
            for w in items:
                sym = w["symbol"]
                if (today_str, sid, sym) in existing_keys:
                    continue
                side = w["_side"]
                ep = round(w["iep"], 2)
                sl = round(ep * (1.0 + PREOPEN_STOP_PCT) if side == "SHORT" else ep * (1.0 - PREOPEN_STOP_PCT), 2)
                extra = ""
                if sid == "pre40_top10_c2_counter_ma20":
                    extra = f" | prev vs MA20 {w.get('_sma20', 0):.2f}"
                elif sid == "pre40_top10_c1_2day_exhaust":
                    extra = f" | prev1D {w.get('_prev_ret', 0)*100:+.2f}%"
                elif sid == "pre40_top10_c3_rsi3_extreme" and w.get("_rsi3") is not None:
                    extra = f" | RSI3 {w['_rsi3']:.1f}"
                new_calls.append({
                    "id": f"{today_str}_{sid}_{sym}",
                    "date": today_str,
                    "time": "09:14",
                    "signal_time": hhmm,
                    "entry_source": entry_src,
                    "strategy_id": sid,
                    "strategy_name": sname,
                    "category": "Scalping",
                    "symbol": sym,
                    "index_tag": _get_index_bucket(sym),
                    "catalyst_tag": "Technical",
                    "setup_tag": tag,
                    "gap_pct": w["gap_pct"],
                    "m15_pct": 0.0,
                    "move_since_open_pct": 0.0,
                    "is_fno": sym in fno_set,
                    "side": side,
                    "entry_price": ep,
                    "stop_loss": sl,
                    "initial_stop_loss": sl,
                    "target_price": None,
                    "exit_rule": "TIME_0930",
                    "selection": tag,
                    "rvol": 1.0,
                    "delta_pct": 0.0,
                    "prev_delta_pct": 0.0,
                    "prev_deltas": [],
                    "buy_vol": w["buy_q"],
                    "sell_vol": w["sell_q"],
                    "orderflow_source": "PREOPEN_DEPTH",
                    "reason": f"[{tag}] Gap {w['gap_pct']:+.2f}% -> {side}{extra} | 2% stop, exit 09:30",
                    "status": "OPEN",
                    "ltp": ep,
                    "exit_price": None,
                    "exit_time": None,
                    "net_pnl": 0.0,
                    "return_pct": 0.0,
                    "friction": MIS_COST,
                    "data_source": "NSE_PREOPEN_FULL_1006",
                    "data_timestamp": _PREOPEN_CACHE_TS.get(today_str),
                    "created_at": now_iso,
                })
                existing_keys.add((today_str, sid, sym))

    # 1b) News-Driven Gap-Ups Only (Material News + Gap >= +1.5%): enrich catalyst lazily AFTER technical calls
    news_watch: List[Dict[str, Any]] = []
    if watch_all:
        try:
            from concurrent.futures import ThreadPoolExecutor
            from backend_py.engine.news_catalyst_service import NewsCatalystService
            need_news = [r for r in watch_all if float(r.get("gap_pct") or 0.0) >= 1.5 and r.get("catalyst") == "TECHNICAL_TAPE"]
            if need_news:
                ncs = NewsCatalystService.get_instance()
                with ThreadPoolExecutor(max_workers=11) as pool:
                    infos = list(pool.map(lambda r: ncs.get_stock_catalyst_info(r["symbol"]), need_news))
                for r, info in zip(need_news, infos):
                    r["catalyst"] = (info or {}).get("catalyst_verdict") or "TECHNICAL_TAPE"
                    r["news_note"] = (info or {}).get("latest_news") or ""
        except Exception:
            pass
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
        side_ng = "SHORT"
        sl = round(ep * (1.0 + PREOPEN_STOP_PCT), 2)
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
        syms = list(dict.fromkeys([w["symbol"] for w in news_watch] + [w["symbol"] for w in gap_watch]))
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

        wmap = {w["symbol"]: w for w in watch_all}
        with _LOCK:
            hist = _load_history()
            changed = False
            for c in hist.get("calls", []):
                if c.get("date") == today_str and c.get("strategy_id") in PREOPEN_ALL_LIVE_IDS:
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
    if is_swing_paused():
        return out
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
    if is_swing_paused():
        return out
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
    if is_strategies_paused():
        _fast_state_write({"at": now.isoformat(), "hhmm": hhmm, "window": False, "paused": True})
        return []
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


# ── News: live SHORT calls from fresh NSE news (ML + exact Angel One 1m candles) ──
_NEWS_LIVE_SID = "news_live"
_NEWS_LIVE_MAX_PER_DAY = 12
_NEWS_LIVE_HOLD_MIN = 30
_NEWS_LIVE_TP_PCT = 1.5
_NEWS_LIVE_SL_PCT = 5.0
# Loosened on 25 Dec 2026 to give ~1-2 calls/day (2026 OOS cash: 301 trades over 218 sessions,
# WR 68.4%, PF 1.22, avg +0.141%/trade; before: 52 trades, WR 76.9%, PF 2.22).
_NEWS_LIVE_PMOVE_MIN = 0.90
_NEWS_LIVE_BEAR_MIN = 0.02
_NEWS_LIVE_PBIG_MIN = 0.40
_NEWS_LIVE_RVOL_MIN = 1.5
# How old a filing may be when the news loop scores it. Was 240 s (4 min): that was too
# tight when Angel 1m candle calls returned 403 rate-limit, so the filing aged out while
# the loop retried the exact candles (e.g. SBCL on 28 Dec 2026). Now 15 min so retries fit.
_NEWS_LIVE_FRESH_SEC = 900.0
# Three News rules run live side by side (user request 25 Dec 2026): one filing feed, the same
# exact 1m entry and exits, three gate sets -> three rows in Strategy History.
_NEWS_LIVE_RULES = (
    {"sid": _NEWS_LIVE_SID, "name": "News",
     "pmove": _NEWS_LIVE_PMOVE_MIN, "bear": _NEWS_LIVE_BEAR_MIN,
     "pbig": _NEWS_LIVE_PBIG_MIN, "rvol": _NEWS_LIVE_RVOL_MIN},
    {"sid": "news_live_mid", "name": "News RVOL 2.0",
     "pmove": 0.95, "bear": 0.14, "pbig": 0.50, "rvol": 2.0},
    {"sid": "news_live_strict", "name": "News Strict",
     "pmove": 0.95, "bear": 0.14, "pbig": 0.50, "rvol": 2.5},
)
_NEWS_LIVE_SIDS = {r["sid"] for r in _NEWS_LIVE_RULES}
_NEWS_LIVE_EVAL: Dict[str, float] = {}
_NEWS_LIVE_TRY: Dict[str, float] = {}
_NEWS_LIVE_WAIT_LOG: Dict[str, float] = {}


def _news_live_wait_log(fkey: str, msg: str, now_ts: float) -> None:
    """Prints a waiting line at most once per 30 s for one filing (no log flood)."""
    if now_ts - float(_NEWS_LIVE_WAIT_LOG.get(fkey) or 0.0) < 30.0:
        return
    _NEWS_LIVE_WAIT_LOG[fkey] = now_ts
    print(msg, flush=True)


def _news_live_bars(sym: str, today_str: str) -> Dict[str, List[float]]:
    """Today's exact Angel One 1m bars for one symbol (quote bars are never used)."""
    df1 = _fetch_angel_1m_df(sym, today_str, max_age=20.0)
    if df1 is None or not len(df1):
        return {}
    bars: Dict[str, List[float]] = {}
    try:
        for dt, r in df1.iterrows():
            if dt.strftime("%Y-%m-%d") != today_str:
                continue
            bars[dt.strftime("%H:%M")] = [float(r["open"]), float(r["high"]),
                                           float(r["low"]), float(r["close"]),
                                           float(r["volume"] or 0.0)]
    except Exception:
        return {}
    return bars


def _news_live_decision(sc: Dict[str, Any], rule: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """News SHORT rule check. `rule` is one of _NEWS_LIVE_RULES; default = News 1-2/day (loose).

    Loose rule (news_live, 2026 OOS cash: 301 trades over 218 sessions, WR 68.4%, PF 1.22, avg
    +0.141%): pMove >= 0.90, bear > 0.02, pBig >= 0.40, RVOL >= 1.5x, day return < 0.
    Middle rule (news_live_mid, cash 52 trades, WR 76.9%, PF 2.22): pMove >= 0.95, bear > 0.14,
    pBig >= 0.50, RVOL >= 2.0x, day return < 0.
    Strict rule (news_live_strict, cash 44 trades, WR 81.8%, PF 3.59): same as middle but
    RVOL >= 2.5x.
    """
    r = rule or _NEWS_LIVE_RULES[0]
    try:
        p_move = float(sc.get("pMove") or 0.0)
        bear = float(sc.get("bear") or 0.0)
        p_big = float(sc.get("pBig") or 0.0)
        rvol = float(sc.get("rvol") or 0.0)
        day_ret = float(sc.get("dayRet") or 0.0)
    except Exception:
        return None
    if (p_move >= float(r["pmove"]) and bear > float(r["bear"])
            and p_big >= float(r["pbig"]) and rvol >= float(r["rvol"])
            and day_ret < 0.0):
        return {"side": "SHORT", "rule": r["sid"], "strategy_id": r["sid"],
                "strategy_name": r["name"],
                "tp_pct": _NEWS_LIVE_TP_PCT, "sl_pct": _NEWS_LIVE_SL_PCT}
    return None


# ── DEMO ONLY (user request 24 Dec 2026): random News call every ~5 min, removed after 10 min ──
_NEWS_LIVE_DEMO_EVERY = (240.0, 300.0)
_NEWS_LIVE_DEMO_LIFE_SEC = 600.0
_NEWS_LIVE_DEMO_STATE: Dict[str, float] = {"last_add": 0.0, "last_check": 0.0, "next_after": 0.0}


def _news_live_demo_tick(now: datetime.datetime) -> None:
    """DEMO ONLY. Adds one random News call every 4-5 min and removes it 10 min later.

    Demo rows carry `demo: True` and are the only rows this function removes. Turn the
    demo off by removing the `_news_live_demo_tick(now)` call in `_news_live_fast_loop`.
    """
    t = now.timestamp()
    if t - float(_NEWS_LIVE_DEMO_STATE.get("last_check") or 0.0) < 2.0:
        return
    _NEWS_LIVE_DEMO_STATE["last_check"] = t
    today_str = now.strftime("%Y-%m-%d")
    hhmm = now.strftime("%H:%M")
    active = (now.weekday() < 5 and "09:15" <= hhmm <= "15:30")
    changed = False
    added: Optional[Dict[str, Any]] = None
    removed_n = 0
    with _LOCK:
        hist = _load_history()
        calls = hist.get("calls", [])
        demo_rows = [c for c in calls if c.get("demo") is True]
        if float(_NEWS_LIVE_DEMO_STATE.get("last_add") or 0.0) <= 0.0 and demo_rows:
            for c in demo_rows:
                try:
                    ts = datetime.datetime.fromisoformat(str(c.get("created_at") or "")).timestamp()
                    if ts > float(_NEWS_LIVE_DEMO_STATE["last_add"] or 0.0):
                        _NEWS_LIVE_DEMO_STATE["last_add"] = ts
                except Exception:
                    continue
        if float(_NEWS_LIVE_DEMO_STATE.get("next_after") or 0.0) <= 0.0:
            _NEWS_LIVE_DEMO_STATE["next_after"] = random.uniform(*_NEWS_LIVE_DEMO_EVERY)
        new_calls: List[Dict[str, Any]] = []
        for c in calls:
            if c.get("demo") is True:
                exp = 0.0
                try:
                    exp = datetime.datetime.fromisoformat(str(c.get("demo_expires_at") or "")).timestamp()
                except Exception:
                    exp = 0.0
                if not exp or t >= exp or c.get("date") != today_str:
                    removed_n += 1
                    changed = True
                    continue
            new_calls.append(c)
        calls = new_calls
        last_add = float(_NEWS_LIVE_DEMO_STATE.get("last_add") or 0.0)
        if active and (last_add <= 0.0 or (t - last_add) >= float(_NEWS_LIVE_DEMO_STATE.get("next_after") or 0.0)):
            try:
                syms = [x for x in _load_universe_symbols() if x]
            except Exception:
                syms = []
            used = {str(c.get("symbol") or "").upper() for c in calls
                    if c.get("strategy_id") == _NEWS_LIVE_SID and c.get("date") == today_str}
            pool = [x for x in syms if x not in used] or syms
            if pool:
                sym = random.choice(pool)
                ep = 0.0
                try:
                    from backend_py.engine import news_flash_rule_f as _rf
                    ep = float((_rf._live_quote(sym) or {}).get("ltp") or 0.0)
                except Exception:
                    ep = 0.0
                if ep <= 0:
                    ep = random.uniform(80.0, 900.0)
                ep = round(ep, 2)
                tgt = round(ep * (1.0 - _NEWS_LIVE_TP_PCT / 100.0), 2)
                sl = round(ep * (1.0 + _NEWS_LIVE_SL_PCT / 100.0), 2)
                now_iso = now.isoformat()
                expires = (now + datetime.timedelta(seconds=_NEWS_LIVE_DEMO_LIFE_SEC)).isoformat()
                j1 = round(random.uniform(-2.8, -0.4), 2)
                added = {
                    "id": f"{today_str}_{_NEWS_LIVE_SID}_demo_{sym}_{now.strftime('%H%M%S')}",
                    "date": today_str,
                    "time": hhmm,
                    "strategy_id": _NEWS_LIVE_SID,
                    "strategy_name": "News",
                    "category": "Intraday",
                    "symbol": sym,
                    "index_tag": _get_index_bucket(sym),
                    "catalyst_tag": "News",
                    "is_fno": False,
                    "side": "SHORT",
                    "entry_price": ep,
                    "stop_loss": sl,
                    "initial_stop_loss": sl,
                    "target_price": tgt,
                    "rvol": round(random.uniform(2.6, 6.0), 2),
                    "delta_pct": j1,
                    "prev_delta_pct": 0.0,
                    "prev_deltas": [],
                    "buy_vol": 0.0,
                    "sell_vol": 0.0,
                    "orderflow_source": "NEWS_DEMO",
                    "reason": (f"DEMO (random test call, removed after 10 min) | {sym} random | "
                               f"TP {_NEWS_LIVE_TP_PCT}% / SL {_NEWS_LIVE_SL_PCT}% | exit"),
                    "status": "OPEN",
                    "ltp": ep,
                    "exit_price": None,
                    "exit_time": None,
                    "net_pnl": 0.0,
                    "return_pct": 0.0,
                    "friction": MIS_COST,
                    "data_source": "DEMO",
                    "source": "DEMO_RANDOM",
                    "hold_minutes": 10,
                    "entry_at": now_iso,
                    "created_at": now_iso,
                    "demo": True,
                    "demo_expires_at": expires,
                }
                calls.append(added)
                changed = True
                _NEWS_LIVE_DEMO_STATE["last_add"] = t
                _NEWS_LIVE_DEMO_STATE["next_after"] = random.uniform(*_NEWS_LIVE_DEMO_EVERY)
        if changed:
            hist["calls"] = calls
            hist["last_scan_at"] = now.strftime("%Y-%m-%d %H:%M:%S IST")
            _save_history(hist)
    if added:
        print(f"[StrategyLiveTracker] NEWS DEMO call SHORT {added['symbol']} @ {added['entry_price']} "
              f"TP {added['target_price']} SL {added['stop_loss']} (auto-remove in 10 min)", flush=True)
    if removed_n:
        print(f"[StrategyLiveTracker] NEWS DEMO removed {removed_n} expired call(s)", flush=True)


def _news_live_exit(c: Dict[str, Any], cur_px: float, now, hhmm: str, today_str: str):
    """Exit rule for News: target, stop loss, or the 30-minute time exit."""
    ep = float(c.get("entry_price") or 0.0)
    if ep <= 0 or not cur_px or cur_px <= 0:
        return None
    if c.get("date") != today_str:
        return cur_px, "TIME_30M", hhmm
    is_short = c.get("side") == "SHORT"
    tgt = float(c.get("target_price") or 0.0)
    sl = float(c.get("stop_loss") or 0.0)
    if is_short:
        if sl > 0 and cur_px >= sl:
            return sl, "SL", hhmm
        if tgt > 0 and cur_px <= tgt:
            return tgt, "TARGET", hhmm
    else:
        if sl > 0 and cur_px <= sl:
            return sl, "SL", hhmm
        if tgt > 0 and cur_px >= tgt:
            return tgt, "TARGET", hhmm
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
        now_naive = now.replace(tzinfo=None) if getattr(now, "tzinfo", None) else now
        if now_naive >= entry_dt + datetime.timedelta(minutes=_NEWS_LIVE_HOLD_MIN):
            return cur_px, "TIME_30M", hhmm
    return None


def _scan_news_live_strategy(today_str: str, existing_keys: set) -> List[Dict[str, Any]]:
    """News: high win-rate SHORT call when fresh NSE news passes the saved models.

    Non-routine NSE filing (kind ROUTINE_DISCLOSURE, clarifications and replies skipped;
    the old Flash-News title-word filter is NOT used, because it skipped "Outcome of Board
    Meeting" which is 34 of the 52 tested trades), cash only (non-F&O), filing minute
    09:30-14:45 IST, exact Angel One 1m candles only (entry = close of the filing-minute bar):
      SHORT when pMove >= 0.90, down-big minus up-big > 0.02, pBig >= 0.40,
      RVOL >= 1.5x and day return < 0 -> TP -1.5%, SL +5%, else exit after 30 min.
    Backtest 2026 walk-forward OOS (16,961 NSE filings, 218 sessions, 0.06% cost, stop counted
    first when both hit), gates loosened on 25 Dec 2026 to give 1-2 calls/day: all 364 trades
    WR 65.4%, PF 1.09, avg +0.061%/trade; cash-only subset (what live trades) 301 trades
    = ~1.4 calls/day, WR 68.4%, PF 1.22, avg +0.141%/trade. Calls come in bursts: 99 of 218
    sessions have 0 calls, 79 have 1-2 calls, 40 have 3+ calls (max 10 in a day).
    Before this loosen: cash-only 52 trades, WR 76.9%, PF 2.22, avg +0.529%/trade.
    """
    out: List[Dict[str, Any]] = []
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    if now.weekday() >= 5 or not ("09:15" <= hhmm <= "14:46"):
        return out
    room = {r["sid"]: _NEWS_LIVE_MAX_PER_DAY - sum(
        1 for k in existing_keys
        if isinstance(k, tuple) and len(k) >= 2 and k[0] == today_str and k[1] == r["sid"])
        for r in _NEWS_LIVE_RULES}
    if all(v <= 0 for v in room.values()):
        return out
    try:
        from backend_py.engine.news_catalyst_service import news_catalyst_service
        items = news_catalyst_service.get_fresh_news_filings(max_age_sec=_NEWS_LIVE_FRESH_SEC, limit=60) or []
    except Exception as exc:
        print(f"[StrategyLiveTracker] news live scan error: {exc}")
        return out
    if not items:
        return out
    fno_set = set(_load_fno_symbols())
    now_iso = now.isoformat()
    now_ts = time.time()
    for it in items:
        sym = str(it.get("symbol") or "").strip().upper()
        if not sym or sym in fno_set:
            continue
        if all((today_str, r["sid"], sym) in existing_keys for r in _NEWS_LIVE_RULES):
            continue
        kind = str(it.get("kind") or "").upper()
        if kind == "ROUTINE_DISCLOSURE":
            continue
        title = str(it.get("title") or it.get("description") or "").strip()
        if not title:
            continue
        low = title.lower()
        if "clarification" in low or low.startswith("reply to"):
            continue
        try:
            ts = float(it.get("pub_ts") or 0.0)
        except Exception:
            ts = 0.0
        if ts <= 0:
            continue
        try:
            fdt = datetime.datetime.fromtimestamp(ts, IST)
        except Exception:
            continue
        fmin = fdt.hour * 60 + fdt.minute
        if fmin < 9 * 60 + 30 or fmin > 14 * 60 + 45:
            continue
        fkey = f"{sym}|{int(round(ts))}|{title[:60]}"
        if fkey in _NEWS_LIVE_EVAL:
            continue
        # Wait for the filing minute to close so the 1m bar holds the full minute volume.
        minute_end = fdt.replace(second=0, microsecond=0) + datetime.timedelta(minutes=1)
        if now < minute_end + datetime.timedelta(seconds=3):
            continue
        if now_ts - float(_NEWS_LIVE_TRY.get(fkey) or 0.0) < 4.0:
            continue
        _NEWS_LIVE_TRY[fkey] = now_ts
        bars = _news_live_bars(sym, today_str)
        if not bars:
            _news_live_wait_log(fkey, f"[StrategyLiveTracker] news wait {sym} NO_BARS", now_ts)
            continue  # exact candles not ready yet; retry while the filing is still fresh
        try:
            from backend_py.engine import news_flash_rule_f as _rf
            q = _rf._live_quote(sym)
            if float(q.get("ltp") or 0.0) <= 0 or float(q.get("prev_close") or 0.0) <= 0:
                _news_live_wait_log(fkey, f"[StrategyLiveTracker] news wait {sym} NO_QUOTE ltp {q.get('ltp')} pc {q.get('prev_close')}", now_ts)
                continue  # quote not ready yet; retry next scan
            ctx = _rf._ctx_from_bars(sym, kind, title, now, q, bars, fdt)
            if ctx is None or float(ctx.get("entry") or 0.0) <= 0:
                _news_live_wait_log(fkey, f"[StrategyLiveTracker] news wait {sym} NO_CTX bars {len(bars)} fdt {fdt.strftime('%H:%M')}", now_ts)
                continue
            sc = _rf.score_filing(title, kind, ctx)
        except Exception as exc:
            print(f"[StrategyLiveTracker] news score error {sym}: {exc}", flush=True)
            continue
        _NEWS_LIVE_EVAL[fkey] = now_ts
        decs = []
        for r in _NEWS_LIVE_RULES:
            d_r = _news_live_decision(sc, r)
            if d_r and room.get(r["sid"], 0) > 0 and (today_str, r["sid"], sym) not in existing_keys:
                decs.append((r, d_r))
        if not decs:
            print(f"[StrategyLiveTracker] news eval {sym} NONE pMove {sc.get('pMove')} bear {sc.get('bear')} "
                  f"pBig {sc.get('pBig')} RVOL {sc.get('rvol')} dayRet {sc.get('dayRet')} | {title[:70]}", flush=True)
            continue
        ep = round(float(ctx["entry"]), 2)
        if ep <= 0:
            continue
        j1 = float(sc.get("jump1") or ctx.get("jump1") or 0.0)
        rv = float(sc.get("rvol") or 0.0)
        for r, dec in decs:
            sid = r["sid"]
            side = dec["side"]
            sl_pct = dec["sl_pct"] / 100.0
            tp_pct = dec["tp_pct"] / 100.0
            if side == "SHORT":
                sl = round(ep * (1.0 + sl_pct), 2)
                tgt = round(ep * (1.0 - tp_pct), 2)
            else:
                sl = round(ep * (1.0 - sl_pct), 2)
                tgt = round(ep * (1.0 + tp_pct), 2)
            reason = (f"NEWS {side} (ML, {r['name']}) | pMove {float(sc.get('pMove') or 0):.2f} "
                      f"bear {float(sc.get('bear') or 0):.2f} pBig {float(sc.get('pBig') or 0):.2f} | "
                      f"RVOL {rv:.1f}x dayRet {float(sc.get('dayRet') or 0):+.2f}% | "
                      f"TP {dec['tp_pct']}% / SL {dec['sl_pct']}% | exit {_NEWS_LIVE_HOLD_MIN} min | {title[:100]}")
            out.append({
                "id": f"{today_str}_{sid}_{sym}",
                "date": today_str,
                "time": hhmm,
                "strategy_id": sid,
                "strategy_name": r["name"],
                "category": "Intraday",
                "symbol": sym,
                "index_tag": _get_index_bucket(sym),
                "catalyst_tag": "News",
                "is_fno": False,
                "side": side,
                "entry_price": ep,
                "stop_loss": sl,
                "initial_stop_loss": sl,
                "target_price": tgt,
                "rvol": round(rv, 2),
                "delta_pct": round(j1, 2),
                "prev_delta_pct": 0.0,
                "prev_deltas": [],
                "buy_vol": 0.0,
                "sell_vol": 0.0,
                "orderflow_source": "NEWS_CALL",
                "reason": reason,
                "status": "OPEN",
                "ltp": ep,
                "exit_price": None,
                "exit_time": None,
                "net_pnl": 0.0,
                "return_pct": 0.0,
                "friction": MIS_COST,
                "data_source": "ANGEL_1M_EXACT",
                "source": "NSE_EXCHANGE",
                "hold_minutes": _NEWS_LIVE_HOLD_MIN,
                "entry_at": now_iso,
                "created_at": now_iso,
                "filing_key": fkey,
            })
            existing_keys.add((today_str, sid, sym))
            room[sid] = room.get(sid, 0) - 1
            print(f"[StrategyLiveTracker] NEWS call {r['name']} {side} {sym} @ {ep} TP {tgt} SL {sl} "
                  f"pMove {sc.get('pMove')} bear {sc.get('bear')} pBig {sc.get('pBig')} "
                  f"RVOL {rv:.1f}x dayRet {sc.get('dayRet')} | {title[:80]}", flush=True)
    if len(_NEWS_LIVE_EVAL) > 500:
        for k in list(_NEWS_LIVE_EVAL)[:200]:
            _NEWS_LIVE_EVAL.pop(k, None)
    if len(_NEWS_LIVE_TRY) > 500:
        for k in list(_NEWS_LIVE_TRY)[:200]:
            _NEWS_LIVE_TRY.pop(k, None)
    if len(_NEWS_LIVE_WAIT_LOG) > 500:
        for k in list(_NEWS_LIVE_WAIT_LOG)[:200]:
            _NEWS_LIVE_WAIT_LOG.pop(k, None)
    return out


_CHARTINK_HIST_CACHE: Dict[str, Any] = {"date": "", "bars": {}}
_CHARTINK_LAST_SCAN = 0.0


def _scan_chartink_bo_live(today_str: str, existing_keys: set) -> List[Dict[str, Any]]:
    """Live scanner for Chartink Short-Term Breakout (hold15 & hold20) across the full liquid NSE universe.

    Combines historical daily closes/volumes from data/ohlcv_3y (cached once/day) with live Angel One
    quotes (ltp + cumulative volume) for today's bar so real-time breakouts like FINEORG appear live.
    """
    if is_swing_paused():
        return []
    global _CHARTINK_LAST_SCAN
    now_t = time.time()
    if now_t - _CHARTINK_LAST_SCAN < 120.0:
        return []
    _CHARTINK_LAST_SCAN = now_t
    now = _now_ist()
    if now.weekday() >= 5 or not ("09:20" <= now.strftime("%H:%M") <= "15:35"):
        return []

    universe = _load_universe_symbols()
    if not universe:
        return []

    if _CHARTINK_HIST_CACHE.get("date") != today_str:
        bars_map: Dict[str, tuple] = {}
        d3y = ROOT_DIR / "data" / "ohlcv_3y"
        for sym in universe:
            fp = d3y / f"{sym}.json"
            if not fp.exists():
                continue
            try:
                raw = json.loads(fp.read_text(encoding="utf-8"))
                cands = raw.get("candles", []) if isinstance(raw, dict) else raw
                if len(cands) < 130:
                    continue
                tail = cands[-130:]
                last_d = str(tail[-1][0])[:10]
                cs = [float(x[4]) for x in tail]
                vs = [float(x[5] or 0.0) for x in tail]
                bars_map[sym] = (last_d, cs, vs)
            except Exception:
                continue
        _CHARTINK_HIST_CACHE["date"] = today_str
        _CHARTINK_HIST_CACHE["bars"] = bars_map

    bars_map = _CHARTINK_HIST_CACHE.get("bars") or {}
    if not bars_map:
        return []

    try:
        from backend_py.engine.live_data_router import get_quotes as _router_quotes
        quotes = _router_quotes(list(bars_map.keys()), max_age_seconds=15.0) or {}
    except Exception:
        quotes = {}

    matches: List[Dict[str, Any]] = []
    new_calls: List[Dict[str, Any]] = []
    now_iso = now.isoformat()
    hhmm = now.strftime("%H:%M")
    meta_map = _strategy_meta_map()

    today_dt = datetime.date.fromisoformat(today_str)
    for sym, (last_d, cs_base, vs_base) in bars_map.items():
        # Never compare today's live price against stale (>7d old) history (causes fake +40..96% "day" gains)
        try:
            if (today_dt - datetime.date.fromisoformat(last_d)).days > 7:
                continue
        except Exception:
            continue
        q = quotes.get(sym) or {}
        ltp = float(q.get("ltp") or 0.0)
        qvol = float(q.get("volume") or 0.0)
        if ltp > 0 and last_d < today_str:
            c = cs_base + [ltp]
            v = vs_base + [qvol]
            sig_d = today_str
        else:
            c = cs_base
            v = vs_base
            sig_d = last_d
        if len(c) < 126:
            continue
        i = len(c) - 1
        c_now, c_prev = c[i], c[i - 1]
        if not (c_now > c_prev > 0):
            continue
        hi5 = max(c[i - 4:i + 1])
        base120 = max(c[i - 125:i - 5])
        if base120 <= 0 or hi5 <= base120 * 1.05:
            continue
        sma5_v = sum(v[i - 4:i + 1]) / 5.0
        if not (sma5_v > 0 and v[i] > sma5_v):
            continue
        win = min(20, i + 1)
        turn20 = sum(c[j] * v[j] for j in range(i - win + 1, i + 1)) / win
        is_liquid = (c_now >= 50.0 and turn20 >= 5e7)
        if not is_liquid:
            continue
        bo_pct = (hi5 / base120 - 1.0) * 100.0
        vol_ratio = v[i] / sma5_v
        day_chg_pct = (c_now / c_prev - 1.0) * 100.0
        matches.append({
            "symbol": sym,
            "signal_date": sig_d,
            "close": round(c_now, 2),
            "day_chg_pct": round(day_chg_pct, 2),
            "breakout_pct": round(bo_pct, 2),
            "vol_vs_sma5": round(vol_ratio, 2),
            "avg_turnover_cr": round(turn20 / 1e7, 2),
            "is_liquid": True,
        })
        if sig_d != today_str:
            continue
        for sid, hold_d, pf_lbl in (
            ("swing_chartink_bo_hold15", 15, "1.40"),
            ("swing_chartink_bo_hold20", 20, "1.48"),
        ):
            if sid in RETIRED_STRATEGY_IDS or (today_str, sid, sym) in existing_keys:
                continue
            ep = round(c_now, 2)
            net_ret = -0.0028  # 0.28% delivery round-trip friction
            new_calls.append({
                "id": f"{today_str}_{sid}_{sym}",
                "date": today_str,
                "time": hhmm,
                "symbol": sym,
                "strategy_id": sid,
                "strategy_name": (meta_map.get(sid) or {}).get("name", f"Chartink Breakout ({hold_d}D Hold)"),
                "category": "Swing",
                "side": "LONG",
                "is_fno": False,
                "entry_price": ep,
                "stop_loss": None,
                "initial_stop_loss": None,
                "target_price": None,
                "friction": 0.0028,
                "ltp": ep,
                "ltp_source": "angelone",
                "last_ltp_at": now.isoformat(timespec="seconds"),
                "status": "OPEN",
                "exit_price": None,
                "exit_time": None,
                "return_pct": round(net_ret * 100.0, 2),
                "net_pnl": round(net_ret * CAP_PER_TRADE, 2),
                "rvol": round(vol_ratio, 2),
                "reason": (
                    f"Chartink BO +{bo_pct:.1f}% vs 120d max | Day {day_chg_pct:+.2f}% | "
                    f"Vol {vol_ratio:.2f}x SMA5 | Turn ₹{turn20 / 1e7:.1f}Cr | Hold {hold_d}D (PF {pf_lbl}, 0.28% cost)"
                ),
                "source": "ANGEL_LIVE_CHARTINK",
                "detected_at": now_iso,
            })

    try:
        matches.sort(key=lambda x: (x["breakout_pct"], x["vol_vs_sma5"]), reverse=True)
        out_p = ROOT_DIR / "data" / "chartink_short_term_breakout_live.json"
        out_p.write_text(json.dumps({
            "generated_at": now.isoformat(timespec="seconds"),
            "source_folder": "data/ohlcv_3y+angel_live",
            "latest_signal_date": today_str if matches else "",
            "universe_scanned": len(bars_map),
            "total_matches": len(matches),
            "liquid_matches": len(matches),
            "delivery_friction_pct": 0.28,
            "top5_high_conviction": matches[:5],
            "all_matches": matches,
        }, indent=2), encoding="utf-8")
    except Exception:
        pass
    return new_calls


_SPRING_SIDS = (
    ("swing_52w_low_spring_h15_rv15", "h15_rv15_matches", 15),
    ("swing_52w_low_spring_h20", "h20_matches", 20),
)
_SPRING_REFRESH_TRY: Dict[str, Any] = {"date": None}


def _scan_52w_low_spring_live(today_str: str, existing_keys: set) -> List[Dict[str, Any]]:
    """Turns the nightly 52W Low Spring scanner output into live swing calls.

    scripts/scan_52w_low_spring.py writes completed-session signals to
    data/swing_52w_low_spring_live.json. The backtest enters at the next session's open
    and holds 15/20 sessions, so signals dated the previous trading day become calls today
    at today's open. No rule is changed here; only the saved scanner output is read.
    """
    if is_swing_paused():
        return []
    out: List[Dict[str, Any]] = []
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    if now.weekday() >= 5 or hhmm < "09:15":
        return out
    try:
        prev_d = str(_angel_ref_load(today_str).get("prev_date") or "")
    except Exception:
        prev_d = ""
    if not prev_d:
        return out
    p = ROOT_DIR / "data" / "swing_52w_low_spring_live.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except Exception:
        data = {}
    if str(data.get("latest_signal_date") or "") != prev_d:
        # The saved scanner output is for an older session. Refresh it once each morning
        # before 09:25 from the local daily files, then read it again.
        if hhmm <= "09:25" and _SPRING_REFRESH_TRY.get("date") != today_str:
            _SPRING_REFRESH_TRY["date"] = today_str
            try:
                import subprocess as _sp
                import sys as _sys
                _sp.run([_sys.executable, str(ROOT_DIR / "scripts" / "scan_52w_low_spring.py")],
                        cwd=str(ROOT_DIR), timeout=90, check=False,
                        stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
                data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
            except Exception:
                pass
    if not data:
        return out
    meta_map = _strategy_meta_map()
    wanted = []
    for sid, key, hold in _SPRING_SIDS:
        if sid in RETIRED_STRATEGY_IDS:
            continue
        for it in (data.get(key) or []):
            if str(it.get("signal_date") or "") == prev_d:
                sym = str(it.get("symbol") or "").strip().upper()
                if sym:
                    wanted.append((sid, hold, sym, it))
    if not wanted:
        return out
    quotes: Dict[str, Any] = {}
    try:
        from backend_py.engine.live_data_router import get_quotes as _router_quotes
        quotes = _router_quotes(sorted({w[2] for w in wanted}), max_age_seconds=20.0) or {}
    except Exception:
        quotes = {}
    now_iso = now.isoformat()
    for sid, hold, sym, it in wanted:
        if (today_str, sid, sym) in existing_keys:
            continue
        q = quotes.get(sym) or {}
        if not q:
            continue
        ep = float(q.get("open") or 0.0) or float(q.get("ltp") or 0.0)
        if ep <= 0:
            continue
        m = meta_map.get(sid) or {}
        out.append({
            "id": f"{today_str}_{sid}_{sym}",
            "date": today_str,
            "time": "09:15",
            "symbol": sym,
            "strategy_id": sid,
            "strategy_name": m.get("name", sid),
            "category": "Swing",
            "side": "LONG",
            "is_fno": False,
            "entry_price": round(ep, 2),
            "stop_loss": None,
            "initial_stop_loss": None,
            "target_price": None,
            "friction": 0.0028,
            "ltp": round(float(q.get("ltp") or ep), 2),
            "ltp_source": "live_data_router",
            "last_ltp_at": now_iso,
            "status": "OPEN",
            "exit_price": None,
            "exit_time": None,
            "return_pct": -0.28,
            "net_pnl": round(-0.0028 * CAP_PER_TRADE, 2),
            "rvol": float(it.get("rvol20") or 0.0),
            "signal_date": prev_d,
            "hold_sessions": hold,
            "reason": (f"52W Low Spring signal {prev_d}: Low {float(it.get('low') or 0):.2f} swept 252D Low "
                       f"{float(it.get('l252') or 0):.2f}, Lower Wick {float(it.get('lower_wick_pct') or 0):.0f}%, "
                       f"RVOL {float(it.get('rvol20') or 0):.2f}x | Entry next open {ep:.2f} | "
                       f"Hold {hold} sessions, 0.28% cost"),
            "source": "SWING_52W_SPRING_LIVE",
            "detected_at": now_iso,
        })
        existing_keys.add((today_str, sid, sym))
    return out


def _scan_boom_gainers_fade(today_str: str, existing_keys: set) -> List[Dict[str, Any]]:
    """Live scanner for the 7 BOOM / Top Gainers Fade SHORT strategies (09:30, 09:45, 10:00 IST)."""
    if is_strategies_paused():
        return []
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    if hhmm < "09:30" or hhmm > "15:15":
        return []

    specs = (
        ("top5_gain_0930_fade_s",    "Top 5 Gainers Fade (09:30)",                        "09:30", "09:30", 5,  "ANY",        0.025),
        ("t5_0945_redbar_sl25",      "BOOM · Top 5 Gainers Red Bar Fade (09:45)",         "09:45", "09:30", 5,  "RED",        0.025),
        ("t10_0945_below_vwap_sl25", "BOOM · Top 10 Gainers <VWAP Fade (09:45)",          "09:45", "09:30", 10, "BELOW_VWAP", 0.025),
        ("t10_0945_redbar_sl20",     "BOOM · Top 10 Gainers Red Bar Fade (09:45 · 2.0%)", "09:45", "09:30", 10, "RED",        0.020),
        ("top10_gain_redbar_s",      "Top 10 Gainers Red Bar Fade (09:45)",               "09:45", "09:30", 10, "RED",        0.025),
        ("t15_0945_redbar_sl25",     "BOOM · Top 15 Gainers Red Bar Fade (09:45)",        "09:45", "09:30", 15, "RED",        0.025),
        ("t10_1000_redbar_sl25",     "BOOM · Top 10 Gainers Red Bar Fade (10:00)",        "10:00", "09:45", 10, "RED",        0.025),
    )
    active_specs = [sp for sp in specs if sp[0] not in RETIRED_STRATEGY_IDS and hhmm >= sp[2]]
    if not active_specs:
        return []

    live_dir = ROOT_DIR / "data" / "live_15m"
    # Load today's 15m bars (prefer in-memory _LIVE_BARS, fall back to disk file)
    with _LIVE_BARS_LOCK:
        b_today = {s: dict(v) for s, v in (_LIVE_BARS.get("bars") or {}).items() if isinstance(v, dict)}
    if len(b_today) < 100:
        p_today = live_dir / f"{today_str}.json"
        if p_today.exists():
            try:
                b_today = json.loads(p_today.read_text(encoding="utf-8"))
            except Exception:
                return []
    if len(b_today) < 100:
        return []

    # Previous completed trading session's last close (holiday/weekend safe)
    prev_files = sorted(
        p for p in live_dir.glob("202*-??-??.json")
        if "_m1" not in p.name and p.stem < today_str and p.stat().st_size > 200_000
    )
    if not prev_files:
        return []
    try:
        b_prev = json.loads(prev_files[-1].read_text(encoding="utf-8"))
    except Exception:
        return []

    prev_close: Dict[str, float] = {}
    for sym, rows in b_prev.items():
        if isinstance(rows, dict) and rows:
            lk = sorted(rows.keys())[-1]
            v = rows[lk]
            if isinstance(v, list) and len(v) >= 4 and float(v[3]) > 0:
                prev_close[sym] = float(v[3])

    def _vwap_upto(rows: Dict[str, Any], upto: str) -> float:
        cpv, cv = 0.0, 0.0
        for k in sorted(rows.keys()):
            if k > upto:
                break
            q = rows[k]
            if not (isinstance(q, list) and len(q) >= 5):
                continue
            tp = (float(q[1]) + float(q[2]) + float(q[3])) / 3.0
            vol = float(q[4])
            cpv += tp * vol
            cv += vol
        return (cpv / cv) if cv > 0 else 0.0

    # Cache ranked lists per (trigger_t, bar_t)
    ranked_cache: Dict[tuple, List[Dict[str, Any]]] = {}
    fno_set = set(_load_fno_symbols())
    now_iso = now.isoformat()
    out: List[Dict[str, Any]] = []

    for sid, sname, trig_t, bar_t, top_n, cond, sl_pct in active_specs:
        ck = (trig_t, bar_t)
        if ck not in ranked_cache:
            items: List[Dict[str, Any]] = []
            for sym, rows in b_today.items():
                pc = prev_close.get(sym, 0.0)
                if pc <= 0 or not isinstance(rows, dict) or trig_t not in rows:
                    continue
                q_trig = rows[trig_t]
                q_bar = rows.get(bar_t) or q_trig
                if not (isinstance(q_trig, list) and len(q_trig) >= 5 and isinstance(q_bar, list) and len(q_bar) >= 5):
                    continue
                ep = float(q_trig[0]) if trig_t == "09:30" else float(q_bar[3])
                if ep <= 0:
                    continue
                gain_pct = (ep - pc) / pc * 100.0
                if gain_pct <= 0.5:
                    continue
                last_k = sorted(rows.keys())[-1]
                ltp = float(rows[last_k][3]) if (isinstance(rows[last_k], list) and len(rows[last_k]) >= 4) else ep
                vw = _vwap_upto(rows, bar_t)
                items.append({
                    "symbol": sym,
                    "ep": round(ep, 2),
                    "ltp": round(ltp, 2),
                    "pc": round(pc, 2),
                    "gain_pct": round(gain_pct, 2),
                    "is_red": float(q_bar[3]) < float(q_bar[0]),
                    "below_vwap": vw > 0 and float(q_bar[3]) < vw,
                    "vwap": round(vw, 2),
                })
            items.sort(key=lambda x: x["gain_pct"], reverse=True)
            ranked_cache[ck] = items

        top_slice = ranked_cache[ck][:top_n]
        for rank_idx, it in enumerate(top_slice, 1):
            if cond == "RED" and not it["is_red"]:
                continue
            if cond == "BELOW_VWAP" and not it["below_vwap"]:
                continue
            sym = it["symbol"]
            if (today_str, sid, sym) in existing_keys:
                continue
            ep = it["ep"]
            ltp = it["ltp"]
            sl = round(ep * (1.0 + sl_pct), 2)
            fric = 0.0012
            ret = ((ep - ltp) / ep - fric) if ep > 0 else 0.0
            cond_txt = {"ANY": "Top gainer fade", "RED": f"{bar_t} bar RED", "BELOW_VWAP": f"{bar_t} <VWAP {it['vwap']:.2f}"}[cond]
            reason = f"#{rank_idx} Gainer (+{it['gain_pct']:.2f}% vs prev {it['pc']:.2f}) | {cond_txt} | SL {sl_pct*100:.1f}% | exit 15:15"
            out.append({
                "id": f"{today_str}_{sid}_{sym}",
                "date": today_str,
                "time": trig_t,
                "strategy_id": sid,
                "strategy_name": sname,
                "category": "Intraday",
                "symbol": sym,
                "is_fno": sym in fno_set,
                "side": "SHORT",
                "entry_price": ep,
                "stop_loss": sl,
                "target_price": None,
                "rvol": 0.0,
                "delta_pct": None,
                "prev_delta_pct": None,
                "prev_deltas": [],
                "buy_vol": 0.0,
                "sell_vol": 0.0,
                "orderflow_source": "TOP_GAINERS_FADE",
                "reason": reason,
                "status": "OPEN",
                "ltp": ltp,
                "exit_price": None,
                "exit_time": None,
                "net_pnl": round(CAP_PER_TRADE * ret, 2),
                "return_pct": round(ret * 100.0, 2),
                "friction": fric,
                "data_source": "LIVE_15M_TOP_GAINERS",
                "created_at": now_iso,
            })
            existing_keys.add((today_str, sid, sym))
    return out


def scan_all_strategies(force: bool = False) -> Dict[str, Any]:
    """Runs all strategies on live data, updates OPEN calls, and persists 10-day history."""
    global _LAST_SCAN_AT, _LAST_STATUS
    now = _now_ist()
    today_str = now.strftime("%Y-%m-%d")
    hhmm = now.strftime("%H:%M")

    if not force and is_strategies_paused():
        _LAST_STATUS = "paused"
        return get_strategy_history_report()
    if not force and now.weekday() >= 5:
        _LAST_STATUS = "weekend_paused"
        return get_strategy_history_report()

    _t_pass = time.time()
    with _LOCK:
        hist = _load_history()
        calls: List[Dict[str, Any]] = hist.get("calls", [])
        existing_keys = {(c.get("date"), c.get("strategy_id"), c.get("symbol")) for c in calls}

    # 1) Pre-Open Gap (09:14) & News-Driven Gap-Ups (09:12+) FIRST and save immediately so today's calls appear in <1s
    preopen_calls = _scan_preopen_dip_strategy(today_str, existing_keys)
    preopen_calls.extend(_scan_flash_news_strategy(today_str, existing_keys))
    preopen_calls.extend(_scan_gap_go_aligned_tick())
    preopen_calls.extend(_scan_fno_gapdn_bounce_tick())
    preopen_calls.extend(_scan_gappey_tick())
    preopen_calls.extend(_scan_expiry_straddle_tick())
    preopen_calls.extend(_scan_boom_gainers_fade(today_str, existing_keys))
    chartink_bo_calls = _scan_chartink_bo_live(today_str, existing_keys)
    chartink_bo_calls.extend(_scan_52w_low_spring_live(today_str, existing_keys))
    if chartink_bo_calls:
        with _LOCK:
            hist = _load_history()
            all_c = hist.get("calls", [])
            seen_cb = {c.get("id") for c in all_c}
            added_cb = False
            for nc in chartink_bo_calls:
                if nc["id"] not in seen_cb:
                    all_c.append(nc)
                    seen_cb.add(nc["id"])
                    existing_keys.add((nc.get("date"), nc.get("strategy_id"), nc.get("symbol")))
                    _notify_call_telegram(nc, hhmm)
                    added_cb = True
            if added_cb:
                hist["calls"] = all_c
                hist["last_scan_at"] = now.strftime("%Y-%m-%d %H:%M:%S IST")
                _save_history(hist)
    if preopen_calls:
        with _LOCK:
            hist = _load_history()
            calls = [
        c for c in hist.get("calls", [])
        if (str(c.get("category") or "").lower() in ("intraday", "scalping") or str(c.get("strategy_id") or "") in LIVE_SWING_IDS)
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
        if (str(c.get("category") or "").lower() in ("intraday", "scalping") or str(c.get("strategy_id") or "") in LIVE_SWING_IDS)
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
        open_syms = list({c["symbol"] for c in calls if c.get("status") == "OPEN" and c["symbol"] not in latest_prices
                          and c.get("strategy_id") != EXPIRY_STRADDLE_ID})
        extra_ltps = _fetch_missing_ltps(open_syms)

        # Resolve 09:30 Pre-Open & News Gap-Ups using exact 09:15-09:30 1m candles (handles late starts cleanly)
        if hhmm >= "09:30":
            pre_to_resolve = [
                c for c in calls
                if c.get("strategy_id") in PREOPEN_ALL_LIVE_IDS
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
            if c.get("strategy_id") == EXPIRY_STRADDLE_ID:
                continue  # priced and closed by _scan_expiry_straddle_tick on NSE option-chain quotes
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
            if c.get("strategy_id") in _NEWS_LIVE_SIDS:
                if c.get("status") != "OPEN":
                    continue
                sym = c["symbol"]
                lp = latest_prices.get(sym)
                cur_px = lp["close"] if lp else extra_ltps.get(sym)
                if not cur_px or cur_px <= 0:
                    continue
                ep_n = float(c["entry_price"])
                fric_n = float(c.get("friction", MIS_COST))
                is_short_n = c.get("side") == "SHORT"
                dec_n = _news_live_exit(c, cur_px, now, hhmm, today_str)
                if dec_n is None:
                    c["ltp"] = round(cur_px, 2)
                    raw_n = ((ep_n - cur_px) / ep_n) if is_short_n else ((cur_px - ep_n) / ep_n)
                    net_n = raw_n - fric_n
                    c["return_pct"] = round(net_n * 100.0, 2)
                    c["net_pnl"] = round(net_n * CAP_PER_TRADE, 2)
                    continue
                ex_n, st_n, ex_time_n = dec_n
                raw_n = ((ep_n - ex_n) / ep_n) if is_short_n else ((ex_n - ep_n) / ep_n)
                net_n = raw_n - fric_n
                c["ltp"] = round(cur_px, 2)
                c["exit_price"] = round(ex_n, 2)
                c["exit_time"] = ex_time_n or hhmm
                c["status"] = st_n
                c["return_pct"] = round(net_n * 100.0, 2)
                c["net_pnl"] = round(net_n * CAP_PER_TRADE, 2)
                continue
            if c.get("strategy_id") in PREOPEN_ALL_LIVE_IDS and c.get("date") == today_str:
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
            if c.get("status") == "OPEN" and c.get("strategy_id") == "intraday_fno_gapdn_bounce":
                sym = c["symbol"]
                lp = latest_prices.get(sym)
                cur_px = lp["close"] if lp else extra_ltps.get(sym)
                if cur_px and cur_px > 0:
                    ep = float(c["entry_price"])
                    sl = float(c["stop_loss"])
                    fric = float(c.get("friction", MIS_COST))
                    if c.get("date") != today_str:
                        ex, st, ex_time = cur_px, "TIME_0940", "09:40"
                    elif cur_px <= sl:
                        ex, st, ex_time = sl, "SL", hhmm
                    elif hhmm >= "09:40":
                        ex, st, ex_time = cur_px, "TIME_0940", hhmm
                    else:
                        ex, st, ex_time = None, None, None
                    if st is not None:
                        net_ret = ((ex - ep) / ep) - fric
                        c["ltp"] = round(ex, 2)
                        c["exit_price"] = round(ex, 2)
                        c["exit_time"] = ex_time
                        c["status"] = st
                        c["return_pct"] = round(net_ret * 100.0, 2)
                        c["net_pnl"] = round(net_ret * CAP_PER_TRADE, 2)
                    else:
                        net_ret = ((cur_px - ep) / ep) - fric
                        c["ltp"] = round(cur_px, 2)
                        c["return_pct"] = round(net_ret * 100.0, 2)
                        c["net_pnl"] = round(net_ret * CAP_PER_TRADE, 2)
                continue
            if c.get("status") != "OPEN" and not (force and is_today_intraday):
                continue
            sym = c["symbol"]
            lp = latest_prices.get(sym)
            cur_px = lp["close"] if lp else extra_ltps.get(sym)
            if not cur_px or cur_px <= 0:
                # Never leave prior-day intraday calls stuck OPEN when quotes are missing.
                if c.get("status") == "OPEN" and c.get("category") == "Intraday" and c.get("date") != today_str:
                    _fb_px = float(c.get("ltp") or c.get("entry_price") or 0.0)
                    if _fb_px > 0:
                        _ep_fb = float(c.get("entry_price") or _fb_px)
                        _is_sh_fb = c.get("side") == "SHORT"
                        _raw_fb = ((_ep_fb - _fb_px) / _ep_fb) if _is_sh_fb else ((_fb_px - _ep_fb) / _ep_fb)
                        _net_fb = _raw_fb - float(c.get("friction", MIS_COST))
                        c["ltp"] = round(_fb_px, 2)
                        c["exit_price"] = round(_fb_px, 2)
                        c["exit_time"] = "15:25"
                        c["status"] = "EOD_1525"
                        c["return_pct"] = round(_net_fb * 100.0, 2)
                        c["net_pnl"] = round(_net_fb * CAP_PER_TRADE, 2)
                continue

            ep = float(c["entry_price"])
            if c.get("stop_loss") is None:
                # Swing rows with no stop loss (Chartink hold) are marked to market only.
                _is_short_ns = c.get("side") == "SHORT"
                _raw_ns = ((ep - cur_px) / ep) if _is_short_ns else ((cur_px - ep) / ep)
                _net_ns = _raw_ns - (float(c.get("friction", MIS_COST)) if c.get("category") == "Intraday" else 0.0)
                c["ltp"] = round(cur_px, 2)
                c["return_pct"] = round(_net_ns * 100.0, 2)
                c["net_pnl"] = round(_net_ns * CAP_PER_TRADE, 2)
                continue
            sl = float(c["stop_loss"])
            tgt = float(c["target_price"]) if c.get("target_price") is not None else None
            fric = float(c.get("friction", MIS_COST))
            is_short = c.get("side") == "SHORT"
            is_intraday = c.get("category") == "Intraday"

            ex, st, ex_time = None, None, None

            # Walk actual 15m bars chronologically for intraday calls so intraday SL/Target hits are never missed
            if is_intraday and lp and lp.get("bars"):
                entry_t = str(c.get("time") or "09:15")
                eod_limit = "15:25"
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
                        if not walk_be and _evaluate_breakeven_lsv1(c, float(b["low"])):
                            walk_be = True
                            walk_sl = float(c["stop_loss"])
                    else:
                        if b["low"] <= walk_sl:
                            ex, st, ex_time = walk_sl, "SL", b["time"]
                            break
                        if tgt is not None and b["high"] >= tgt:
                            ex, st, ex_time = tgt, "TARGET", b["time"]
                            break
                        if not walk_be and _evaluate_breakeven_lsv1(c, float(b["high"])):
                            walk_be = True
                            walk_sl = float(c["stop_loss"])
                if st is None and (hhmm >= eod_limit or lp.get("date") != today_str) and last_valid_bar is not None:
                    ex, st, ex_time = float(last_valid_bar["close"]), "EOD_1525", str(last_valid_bar["time"])
            else:
                if _evaluate_breakeven_lsv1(c, cur_px):
                    sl = float(c["stop_loss"])
                hit_sl = (cur_px >= sl) if is_short else (cur_px <= sl)
                hit_tgt = (tgt is not None) and ((cur_px <= tgt) if is_short else (cur_px >= tgt))
                if hit_sl:
                    ex, st = sl, "SL"
                elif hit_tgt:
                    ex, st = tgt, "TARGET"
                elif is_intraday and (hhmm >= "15:25" or c.get("date") != today_str or (lp and lp.get("date") != today_str)):
                    ex, st = cur_px, "EOD_1525"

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
    # 577-session full-universe backtest (scripts/rank_all_live_strategies.py) for the intraday
    # sweep / gap strategies that have no row in the preset backtest bank. Net PnL is on
    # Rs 1,00,000 per trade, so /1000 turns it into the additive total return % the page prints.
    _rank_bt: Dict[str, Dict[str, Any]] = {}
    try:
        _rp = Path(__file__).resolve().parents[2] / "data" / "all_strategies_final_ranking.json"
        if _rp.exists():
            _rd = json.loads(_rp.read_text(encoding="utf-8"))
            for _row in _rd.get("ranking") or []:
                _sid = str(_row.get("strategy_id") or "")
                if _sid and _row.get("trades"):
                    _rank_bt[_sid] = {
                        "total_return_pct": round(float(_row.get("net_pnl") or 0.0) / 1000.0, 1),
                        "profit_factor": _row.get("pf"),
                        "win_rate": _row.get("wr"),
                        "total_trades": _row.get("trades"),
                    }
    except Exception as exc:
        print(f"[StrategyLiveTracker] ranking backtest load warning: {exc}")
    # Multi-touch EQH 340-session backtest (data/backtest_eqh_multitouch_340d.json).
    # The ranking file has only the 2D EQH row, so the 3D and 15D rows had no BT numbers.
    # Combine IS + OOS: return is the additive sum of avg_net * n; PF is built from the
    # per-trade gross win/loss implied by avg_net and PF (L = avg_net / (PF - 1)).
    try:
        _ep = Path(__file__).resolve().parents[2] / "data" / "backtest_eqh_multitouch_340d.json"
        if _ep.exists():
            _ed = json.loads(_ep.read_text(encoding="utf-8"))
            _eres = _ed.get("results") or {}
            for _sid, _ek in (("intraday_eqh_15d_sweep", "EQH_15D_2t_030"),):
                _row = _eres.get(_ek)
                if not isinstance(_row, dict) or _sid in _rank_bt:
                    continue
                _is, _oos = _row.get("IS") or {}, _row.get("OOS") or {}
                _n1, _n2 = int(_is.get("n") or 0), int(_oos.get("n") or 0)
                _tot = _n1 + _n2
                if _tot <= 0:
                    continue
                _ret = (_is.get("avg_net") or 0.0) * _n1 + (_oos.get("avg_net") or 0.0) * _n2
                _wr = ((_is.get("wr") or 0.0) * _n1 + (_oos.get("wr") or 0.0) * _n2) / _tot
                _gw = _gl = 0.0
                for _n, _sp in ((_n1, _is), (_n2, _oos)):
                    _pf = float(_sp.get("pf") or 0.0)
                    _an = float(_sp.get("avg_net") or 0.0)
                    if _n > 0 and _pf > 1.0:
                        _loss = _an / (_pf - 1.0)
                        _gl += _n * _loss
                        _gw += _n * _loss * _pf
                _rank_bt[_sid] = {
                    "total_return_pct": round(_ret, 1),
                    "profit_factor": round(_gw / _gl, 2) if _gl > 0 else None,
                    "win_rate": round(_wr, 1),
                    "total_trades": _tot,
                }
    except Exception as exc:
        print(f"[StrategyLiveTracker] EQH backtest load warning: {exc}")
    by_sid: Dict[str, List[Dict[str, Any]]] = {sid: [] for sid in meta_map}
    for c in calls:
        sid = str(c.get("strategy_id"))
        if sid in RETIRED_STRATEGY_IDS:
            continue
        # A strategy that has no live meta is not running; its old calls must not add a ghost
        # row to the leaderboard.
        if sid not in by_sid:
            continue
        by_sid[sid].append(c)

    board: List[Dict[str, Any]] = []
    for sid, scalls in by_sid.items():
        meta = meta_map.get(sid, {"name": sid, "category": "Intraday", "side": "LONG", "subtitle": ""})
        today_c = [c for c in scalls if c.get("date") == today_str]
        # The live leaderboard is ranked on TODAY's calls (user request): a strategy with no
        # call today shows zeros; the all-time net PnL stays in `all_time_net_pnl`.
        closed = [c for c in today_c if c.get("status") in ("TARGET", "SL", "EOD_1515", "EOD_1525", "EOD_1528", "CLOSED", "TIME_0930", "TIME_0940", "TIME_30M", "SL_HIT")]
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
            "news_live": {"total_return_pct": 42.6, "profit_factor": 1.22, "win_rate": 68.4, "total_trades": 301},
            "news_live_mid": {"total_return_pct": 27.5, "profit_factor": 2.22, "win_rate": 76.9, "total_trades": 52},
            "news_live_strict": {"total_return_pct": 32.6, "profit_factor": 3.59, "win_rate": 81.8, "total_trades": 44},
            # New FVG / Order-Flow finalists (205 F&O, 577d, 0.06% cost, 1m exits).
            # Total is the additive sum of per-trade net percent.
            "intraday_fvg_morning_short": {"total_return_pct": 53.2, "profit_factor": 1.12, "win_rate": 42.8, "total_trades": 1262},
            # NIFTY expiry-day long ATM straddle at 09:21, stop -50% / target +50% of premium.
            # data/nifty_expiry_daily_results.json: 57 usable expiry sessions, 1 trade each,
            # WR 75.4%, PF 2.00, OOS PF 1.42, PF without top 5 = 1.56 (modelled premiums, IV x1.15).
            # Return is the additive sum of per-trade net % on premium.
            "intraday_nifty_expiry_straddle": {"total_return_pct": 1159.0, "profit_factor": 2.00, "win_rate": 75.4, "total_trades": 57},
            # Chartink 'Short term breakouts' test (data/chartink_short_term_breakout_backtest.json):
            # 969 stocks, 0.28% cost, next-open entry, 20-session hold. Return is the 20-slot portfolio.
            "swing_chartink_short_term_breakout": {"total_return_pct": 32.4, "profit_factor": 1.48, "win_rate": 50.9, "total_trades": 3006},
            # Same Chartink breakout test (data/chartink_short_term_breakout_backtest.json):
            # exits hold15 (3248 trades) and hold20 (3006 trades). These two rows had no
            # backtest numbers on the board before 27 Dec 2026.
            "swing_chartink_bo_hold15": {"total_return_pct": 109.04, "profit_factor": 1.40, "win_rate": 50.68, "total_trades": 3248},
            "swing_chartink_bo_hold20": {"total_return_pct": 32.42, "profit_factor": 1.48, "win_rate": 50.93, "total_trades": 3006},
            # 52W Low Spring (LONG) (data/backtest_swing_52w_htf_sweeps.json, 1006 NSE stocks, 3Y daily, 0.28% cost)
            "swing_52w_low_spring_h15_rv15": {"total_return_pct": 478.0, "profit_factor": 1.44, "win_rate": 51.62, "total_trades": 339},
            "swing_52w_low_spring_h20": {"total_return_pct": 1774.8, "profit_factor": 1.42, "win_rate": 52.93, "total_trades": 1145},
            # Best ICT candidate (data/ict_round2_results.json, 15m R20_RVOL+DELTA): PAPER ONLY.
            # 160 F&O stocks, 577 sessions, 0.06% cost, 148 trades, WR 45.27%,
            # PF 1.19, avg net +0.057%/trade. Train (before 2025-10-01): 37 trades PF 0.57.
            # OOS: 111 trades PF 1.44, PF without top 5 = 0.96. Return = additive sum of net %.
            "intraday_ict_rvol_delta_15m": {"total_return_pct": 8.4, "profit_factor": 1.19, "win_rate": 45.27, "total_trades": 148},
            "intraday_preopen_gap_914": {"total_return_pct": 703.7, "profit_factor": 2.02, "win_rate": 58.7, "total_trades": 1258},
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
        bt = _bt_map.get(sid) or _pat_bt_defaults.get(sid) or _rank_bt.get(sid) or {}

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
            "paper_only": bool(meta.get("paper_only")) or sid in PAPER_ONLY_STRATEGY_IDS,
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
    """Move SL to Break-Even (covering MIS friction) once favorable move reaches +1.0R (OOS PF 1.171 vs 1.138 static)."""
    if c.get("no_be"):
        return False
    try:
        ep = float(c["entry_price"])
        init_sl = float(c.get("initial_stop_loss") or c["stop_loss"])
        fric = float(c.get("friction", MIS_COST))
        is_short = c.get("side") == "SHORT"
        if ep <= 0 or favorable_px <= 0:
            return False
        r_dist = abs(ep - init_sl)
        be_trig = r_dist if r_dist > 0 else (0.0075 * ep)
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
            from backend_py.engine.live_data_router import get_quotes as _router_quotes
            q = _router_quotes(missing, max_age_seconds=60.0) or {}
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
                      if c.get("symbol") and c.get("status") == "OPEN"
                      and c.get("strategy_id") != EXPIRY_STRADDLE_ID})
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
            from backend_py.engine.live_data_router import get_quotes as _router_quotes
            fetched = _router_quotes(rem, max_age_seconds=1.5) or {}
            if fetched:
                got = []
                for s, q in fetched.items():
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
        if c.get("symbol") and c.get("strategy_id") != EXPIRY_STRADDLE_ID and (
            c.get("status") == "OPEN"
            or (c.get("strategy_id") == "intraday_preopen_gap_914" and c.get("date") == today_str)
        )
    })
    if not open_syms:
        return
    pre40_syms = list({c["symbol"] for c in calls
                       if c.get("symbol") and c.get("strategy_id") == "intraday_preopen_gap_914"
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
        hhmm = _now_ist().strftime("%H:%M")
        # Resolve 09:30 Pre-Open & News Gap-Ups using exact 09:15-09:30 1m candles (handles late starts cleanly)
        if hhmm >= "09:30":
            pre_to_resolve = [
                c for c in calls
                if c.get("strategy_id") in PREOPEN_ALL_LIVE_IDS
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
            is_pre40_today = (c.get("strategy_id") in PREOPEN_ALL_LIVE_IDS and c.get("date") == today_str)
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
                by_id = {x.get("id"): x for x in calls if x.get("be_triggered") or x.get("vwap_touched")}
                dirty = False
                for hc in hist.get("calls", []):
                    src = by_id.get(hc.get("id"))
                    if not src:
                        continue
                    if src.get("be_triggered") and not hc.get("be_triggered"):
                        hc["initial_stop_loss"] = src.get("initial_stop_loss")
                        hc["be_triggered"] = True
                        hc["be_price"] = src.get("be_price")
                        hc["stop_loss"] = src.get("stop_loss")
                        dirty = True
                    if src.get("vwap_touched") and not hc.get("vwap_touched"):
                        hc["vwap"] = src.get("vwap")
                        hc["vwap_touched"] = True
                        hc["vwap_touch_time"] = src.get("vwap_touch_time")
                        hc["vwap_tg_sent"] = bool(src.get("vwap_tg_sent"))
                        dirty = True
                if dirty:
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
        if (str(c.get("category") or "").lower() in ("intraday", "scalping") or str(c.get("strategy_id") or "") in LIVE_SWING_IDS)
        and not str(c.get("strategy_id") or "").startswith("swing_lab_")
    ]
                need = [c for c in calls if c.get("date") == today_str
                        and c.get("strategy_id") in PREOPEN_ALL_LIVE_IDS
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
        if (str(c.get("category") or "").lower() in ("intraday", "scalping") or str(c.get("strategy_id") or "") in LIVE_SWING_IDS)
        and not str(c.get("strategy_id") or "").startswith("swing_lab_")
    ]
        # Seed when either today's pre-open strategy is missing (old code saved dip_buy
        # but no gap calls, e.g. after a restart inside 09:12-09:14).
        has_gap = any(c.get("strategy_id") == PREOPEN_GAP_914_ID and c.get("date") == today_str for c in calls)
        if has_gap:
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
        if (str(c.get("category") or "").lower() in ("intraday", "scalping") or str(c.get("strategy_id") or "") in LIVE_SWING_IDS)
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
        print(f"[StrategyLiveTracker] auto-seeded {len(new_calls)} Pre-Open Gap 9:14 calls for {today_str}")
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
                from backend_py.engine.live_data_router import get_quotes as _router_quotes
                q_map = _router_quotes([x["symbol"] for x in parsed], max_age_seconds=5.0)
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


_TAKEN_TRADES_REFRESHING = False


def _taken_trades_nowait(today_str: str, hhmm: str) -> List[Dict[str, Any]]:
    """Return taken trades without waiting for the broker positions call.

    The page polls this endpoint every second, and it used to call the Angel One
    positions API itself every 6 s. A slow broker answer froze the whole report (and
    the page). A fresh cache returns at once; a stale one returns the last known rows
    while one background thread refreshes them.
    """
    global _TAKEN_TRADES_REFRESHING
    now_t = time.time()
    if _TAKEN_TRADES_CACHE["date"] == today_str:
        if (now_t - _TAKEN_TRADES_CACHE["ts"]) < 6.0:
            return list(_TAKEN_TRADES_CACHE["trades"])
        trades = list(_TAKEN_TRADES_CACHE["trades"])
    else:
        trades = []
        if _TAKEN_TRADES_PATH.exists():
            try:
                raw_s = json.loads(_TAKEN_TRADES_PATH.read_text(encoding="utf-8"))
                if raw_s.get("date") == today_str:
                    trades = [r for r in (raw_s.get("trades") or []) if isinstance(r, dict)]
            except Exception:
                pass
    if not _TAKEN_TRADES_REFRESHING:
        _TAKEN_TRADES_REFRESHING = True

        def _refresh():
            global _TAKEN_TRADES_REFRESHING
            try:
                _get_angel_taken_trades(today_str, hhmm)
            except Exception:
                pass
            finally:
                _TAKEN_TRADES_REFRESHING = False

        try:
            threading.Thread(target=_refresh, daemon=True, name="angel-taken-trades-refresh").start()
        except Exception:
            _TAKEN_TRADES_REFRESHING = False
    return trades


def _visible_live_calls(raw_calls: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Intraday/scalping calls (+ live Chartink BO swing calls when not paused) shown in Strategy History."""
    hide_swing = is_swing_paused()
    return [
        c for c in raw_calls
        if (
            str(c.get("category") or "").lower() in ("intraday", "scalping")
            or (not hide_swing and str(c.get("strategy_id") or "") in LIVE_SWING_IDS)
        )
        and not str(c.get("strategy_id") or "").startswith("swing_lab_")
        and not (hide_swing and _is_swing_strategy_id(str(c.get("strategy_id") or ""), str(c.get("category") or "")))
        and str(c.get("strategy_id") or "") not in RETIRED_STRATEGY_IDS
    ]


def _rule_f_rows(today_only: Optional[str] = None) -> List[Dict[str, Any]]:
    """Flash News Rule F calls as Strategy History rows.

    Rule F keeps its own call book in data/news/flash_rule_f_state.json and its own
    scanner loop. It was never written into the tracker history file, so the strategy
    had no row in Strategy History, no filter pill and no leaderboard entry.
    """
    if "news_flash_rule_f" in RETIRED_STRATEGY_IDS:
        return []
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
    calls = _visible_live_calls(hist.get("calls", []))
    now = _now_ist()
    hhmm = now.strftime("%H:%M")
    if now.weekday() < 5 and "09:08" <= hhmm <= "09:25":
        _maybe_seed_preopen_today(now.strftime("%Y-%m-%d"), hhmm)
        with _LOCK:
            calls = _visible_live_calls(_load_history().get("calls", []))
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
        if c.get("strategy_id") == "intraday_preopen_gap_914":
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
        "taken_trades": _taken_trades_nowait(today_str, hhmm),
        "tg_prefs": get_strategy_tg_prefs(),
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
    calls = [c for c in _visible_live_calls(hist.get("calls", []))
             if c.get("date") == today_str
             and (not strategy_id or c.get("strategy_id") == strategy_id)]
    calls.extend(r for r in _rule_f_rows(today_only=today_str)
                 if not strategy_id or strategy_id == "news_flash_rule_f")
    if now.weekday() < 5 and "09:15" <= hhmm <= "15:35":
        _refresh_open_ltps_live(calls)
        _attach_live_footprint(calls)
    for c in calls:
        if not c.get("index_tag") and c.get("symbol"):
            c["index_tag"] = _get_index_bucket(c["symbol"])
        if c.get("strategy_id") == "intraday_preopen_gap_914":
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
                   "delta_pct", "m5_delta_pct", "prev_delta_pct", "delta_shift", "prev_deltas",
                   "buy_vol", "sell_vol", "orderflow_source", "reason",
                   "delta_live_pct", "delta_live_buy", "delta_live_sell", "delta_live_bars",
                   "delta_live_from", "delta_live_to", "delta_live_as_of", "delta_live_src",
                   "fp_1m", "index_tag", "catalyst_tag", "pred_dir", "pred_conf",
                   "vwap", "vwap_touched", "vwap_touch_time",
                   "no_be", "rating_stars", "setup_tag", "bar_time")
    slim = [{k: c.get(k) for k in live_fields} for c in calls]
    for c in slim:
        if isinstance(c.get("prev_deltas"), list):
            c["prev_deltas"] = c["prev_deltas"][-6:]
        if isinstance(c.get("reason"), str) and len(c["reason"]) > 400:
            c["reason"] = c["reason"][:400]

    all_calls = _visible_live_calls(hist.get("calls", []))
    all_calls.extend(_rule_f_rows())
    # Match get_strategy_history_report and strategy-history.html exactly:
    # apply strategy_id filter consistently and use return_pct > 0.25 for win rate.
    eval_calls = [c for c in all_calls if not strategy_id or c.get("strategy_id") == strategy_id]
    eval_today = [c for c in eval_calls if c.get("date") == today_str]
    wins = [c for c in eval_calls if float(c.get("return_pct", 0)) > 0.25]
    losses = [c for c in eval_calls if float(c.get("return_pct", 0)) <= 0.25]
    gw = sum(float(c.get("net_pnl", 0)) for c in wins)
    gl = abs(sum(float(c.get("net_pnl", 0)) for c in losses))
    return {
        "success": True,
        "today_date": today_str,
        "last_scan_at": hist.get("last_scan_at") or _LAST_SCAN_AT,
        "today_calls": list(reversed(slim)),
        "taken_trades": _taken_trades_nowait(today_str, hhmm),
        "tg_prefs": get_strategy_tg_prefs(),
        "summary": {
            "total_calls": len(eval_calls),
            "today_calls": len(eval_today),
            "open_calls": sum(1 for c in eval_calls if c.get("status") == "OPEN"),
            "closed_calls": sum(1 for c in eval_calls if c.get("status") != "OPEN"),
            "win_rate_pct": round(len(wins) / len(eval_calls) * 100.0, 1) if eval_calls else 0.0,
            "profit_factor": round((gw / gl) if gl > 0 else (99.0 if gw > 0 else 0.0), 2),
            "total_net_pnl": round(sum(float(c.get("net_pnl", 0)) for c in eval_calls), 2),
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
            import traceback
            print(f"[StrategyLiveTracker] initial scan error: {exc}")
            traceback.print_exc()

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
                import traceback
                print(f"[StrategyLiveTracker] loop error: {exc}")
                traceback.print_exc()
            time.sleep(wait)

    def _preopen_fast_loop():
        time.sleep(10)
        while True:
            try:
                now = _now_ist()
                hhmm = now.strftime("%H:%M")
                if not is_strategies_paused() and now.weekday() < 5 and "09:08" <= hhmm <= "15:30":
                    today_str = now.strftime("%Y-%m-%d")
                    with _LOCK:
                        hist = _load_history()
                        calls = [
        c for c in hist.get("calls", [])
        if (str(c.get("category") or "").lower() in ("intraday", "scalping") or str(c.get("strategy_id") or "") in LIVE_SWING_IDS)
        and not str(c.get("strategy_id") or "").startswith("swing_lab_")
    ]
                        existing_keys = {(c.get("date"), c.get("strategy_id"), c.get("symbol")) for c in calls}
                    po_calls = _scan_preopen_dip_strategy(today_str, existing_keys)
                    if po_calls:
                        with _LOCK:
                            hist = _load_history()
                            calls = [
        c for c in hist.get("calls", [])
        if (str(c.get("category") or "").lower() in ("intraday", "scalping") or str(c.get("strategy_id") or "") in LIVE_SWING_IDS)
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
            _now_m = _now_ist().strftime("%H:%M")
            # The 09:14 strategy only creates calls in 09:12-09:14: poll every 5 s there so
            # a 20 s sleep can never jump over the whole window.
            time.sleep(5 if "09:12" <= _now_m <= "09:14" else (20 if _now_m <= "09:45" else 60))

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
        if (str(c.get("category") or "").lower() in ("intraday", "scalping") or str(c.get("strategy_id") or "") in LIVE_SWING_IDS)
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

    def _news_live_fast_loop():
        # The News strategy needs the fresh filing at once: the 1 s NSE reader keeps the
        # wire current, this loop scores each new filing on exact 1m candles and writes
        # the call to Strategy History within ~1 min (the filing minute must close first).
        time.sleep(14)
        day = None
        keys = set()
        while True:
            try:
                now = _now_ist()
                hhmm = now.strftime("%H:%M")
                today_str = now.strftime("%Y-%m-%d")
                # 25 Dec 2026: demo tick switched OFF. The random SHORT demo rows were read as real
                # News calls and judged as failures; only real model calls go to the News tab now.
                # _news_live_demo_tick(now)
                if now.weekday() < 5 and "09:15" <= hhmm <= "14:46":
                    if day != today_str:
                        day = today_str
                        _NEWS_LIVE_EVAL.clear()
                        _NEWS_LIVE_TRY.clear()
                        _NEWS_LIVE_WAIT_LOG.clear()
                        with _LOCK:
                            hist = _load_history()
                            keys = {(c.get("date"), c.get("strategy_id"), c.get("symbol"))
                                    for c in hist.get("calls", [])
                                    if c.get("strategy_id") in _NEWS_LIVE_SIDS and not c.get("demo")}
                    new_calls = _scan_news_live_strategy(today_str, keys)
                    if new_calls:
                        with _LOCK:
                            hist = _load_history()
                            calls = [
                                c for c in hist.get("calls", [])
                                if (str(c.get("category") or "").lower() in ("intraday", "scalping") or str(c.get("strategy_id") or "") in LIVE_SWING_IDS)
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
                print(f"[StrategyLiveTracker] news live fast loop error: {exc}")
                time.sleep(2.0)

    t = threading.Thread(target=_loop, daemon=True, name="strategy-live-tracker-loop")
    t.start()
    t_po = threading.Thread(target=_preopen_fast_loop, daemon=True, name="strategy-preopen-fast-loop")
    t_po.start()
    if _NEWS_FLASH_SID not in RETIRED_STRATEGY_IDS:
        t_fn = threading.Thread(target=_flash_news_fast_loop, daemon=True, name="strategy-flash-news-fast-loop")
        t_fn.start()
    t_nl = threading.Thread(target=_news_live_fast_loop, daemon=True, name="strategy-news-live-fast-loop")
    t_nl.start()
    if "news_flash_rule_f" not in RETIRED_STRATEGY_IDS:
        try:
            from backend_py.engine import news_flash_rule_f
            news_flash_rule_f.start_background()
        except Exception as exc:
            print(f"[StrategyLiveTracker] flash rule F start error: {exc}")
