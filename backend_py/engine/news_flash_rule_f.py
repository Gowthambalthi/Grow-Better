"""Flash News Rule F — live SHORT calls from fresh NSE filings (high win-rate rule).

Rule F (from docs/NEWS-PROFIT-IMPROVED-BACKTEST.md):
  p_move >= 0.93 (touches +-0.5% in 30 min), p_down_big - p_up_big > 0.08,
  p_big_avg >= 0.5, rvol_cap >= 2, day_ret < 0  ->  SHORT
  Exit: take profit at +0.75% (price -0.75% from entry), else exit after 30 minutes.
  Cost: 0.06% round trip.
  Out-of-sample backtest (news_move_v5_oos + news_wide_v4_oos): n=178, WR 80.3%,
  avg +0.188%/trade, PF 1.53, H1 +0.107% / H2 +0.264%, TP hit rate 77%.
  Entry window in OOS: 09:17-14:45 IST. Live window used here: 09:15-14:45 IST.

Live scores come from the saved models (move_v5 + wide_v4) on live quotes and EXACT
Angel One 1-minute candles (the same 1m bars as the OOS backtest: wick, volume, day
return and RVOL come from the broker candles, never from quote-polled bars). Filings
whose exact candles are not ready wait for the next scan; they are never scored on
quote-built bars. Entry is the exact close of the filing-minute 1m candle. The live
tracker is separate from the older "news_flash_30m" strategy and does not trade; it
only records calls and outcomes.
"""

import datetime
import json
import os
import threading
import time
from typing import Any, Dict, List, Optional

import numpy as np

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STATE_PATH = os.path.join(BASE_DIR, "data", "news", "flash_rule_f_state.json")

RULE = {
    "id": "news_flash_rule_f",
    "name": "Flash News — Rule F",
    "side": "SHORT",
    "p_move_min": 0.93,
    "bear_gap_min": 0.08,
    "p_big_min": 0.50,
    "rvol_min": 2.0,
    "day_ret_max": 0.0,
    "tp_pct": 0.75,
    "hold_minutes": 30,
    "cost_pct": 0.06,
}

BACKTEST = {
    "trades": 178,
    "win_rate": 80.3,
    "avg_net_pct": 0.188,
    "profit_factor": 1.53,
    "h1_avg_pct": 0.107,
    "h2_avg_pct": 0.264,
    "tp_hit_rate": 77.0,
    "cost_pct": 0.06,
    "window": "Jun 2025 – Oct 2026 OOS, 09:17–14:45 IST",
}

ENTRY_START = "09:15"
ENTRY_END = "14:45"
MARKET_START = "09:15"
MARKET_END = "15:30"
FRESH_FILING_SEC = 150.0
MAX_CALLS_PER_DAY = 12
SYMBOL_COOLDOWN_MIN = 30
KEEP_DAYS = 10

_LOCK = threading.RLock()
_STATE: Optional[Dict[str, Any]] = None
_THREAD_STARTED = False
_LAST_ERROR: Optional[str] = None
_LAST_SCAN_AT: Optional[str] = None
_SAVE_LAST: float = 0.0
_QUOTE_CACHE: Dict[str, Any] = {}


# ── time helpers ─────────────────────────────────────────────────────────────
def _now_ist() -> datetime.datetime:
    return datetime.datetime.now(IST)


def _hhmm(now: datetime.datetime) -> str:
    return now.strftime("%H:%M")


def _in_entry_window(now: datetime.datetime) -> bool:
    if now.weekday() >= 5:
        return False
    t = _hhmm(now)
    return ENTRY_START <= t <= ENTRY_END


def _market_open(now: datetime.datetime) -> bool:
    if now.weekday() >= 5:
        return False
    t = _hhmm(now)
    return MARKET_START <= t <= MARKET_END


def _parse_dt(v: Any) -> Optional[datetime.datetime]:
    if not v:
        return None
    try:
        dt = datetime.datetime.fromisoformat(str(v)[:19])
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST)
        return dt.astimezone(IST)
    except Exception:
        return None


# ── state persistence ────────────────────────────────────────────────────────
def _fresh_state() -> Dict[str, Any]:
    return {
        "v": 1,
        "evalDate": "",
        "evaluated": {},
        "calls": [],
        "updatedAt": None,
    }


def _load_state() -> Dict[str, Any]:
    global _STATE
    if _STATE is not None:
        return _STATE
    st = _fresh_state()
    try:
        if os.path.exists(STATE_PATH):
            with open(STATE_PATH, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            if isinstance(raw, dict):
                st["evalDate"] = str(raw.get("evalDate") or "")
                st["evaluated"] = raw.get("evaluated") if isinstance(raw.get("evaluated"), dict) else {}
                st["calls"] = raw.get("calls") if isinstance(raw.get("calls"), list) else []
                st["updatedAt"] = raw.get("updatedAt")
    except Exception as exc:
        print(f"[NewsFlashRuleF] state load error: {exc}")
    _STATE = st
    return st


def _save_state(st: Dict[str, Any]) -> None:
    try:
        os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
        tmp = f"{STATE_PATH}.{os.getpid()}.tmp"
        payload = json.dumps(st, separators=(",", ":"), default=str)
        for attempt in range(3):
            try:
                with open(tmp, "w", encoding="utf-8") as fh:
                    fh.write(payload)
                os.replace(tmp, STATE_PATH)
                return
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(0.05)
    except Exception as exc:
        print(f"[NewsFlashRuleF] state save error: {exc}")


# ── live quote + 1-min bar context ───────────────────────────────────────────
def _filing_capture_window(now: datetime.datetime) -> bool:
    if now.weekday() >= 5:
        return False
    return ENTRY_START <= _hhmm(now) <= "14:47"


def _display_kind(kind: str, title: str) -> str:
    """Use the exchange label from the filing title when the feed kind is generic."""
    k = str(kind or "").strip()
    ku = k.upper()
    if ku in ("", "CORPORATE_FILING", "ROUTINE_DISCLOSURE", "FILING", "NEWS", "OTHER", "M&A", "CORPORATE") or ku.startswith("ROUTINE"):
        t = str(title or "")
        if ":" in t[:70]:
            head = t.split(":", 1)[0].strip()
            if 2 <= len(head) <= 60:
                return head
    return k or "OTHER"


def _mat_for(disp_kind: str, event_type: str, orig_kind: str) -> str:
    """Maps a filing onto the materiality buckets used by the saved models."""
    k = str(disp_kind or "").lower()
    if any(x in k for x in ("trading window", "newspaper publication", "investor presentation",
                            "analyst", "certificate under sebi")):
        return "ROUTINE"
    if "outcome of board" in k:
        return "RESULTS" if event_type == "EARNINGS" else "BOARD"
    if "bagging" in k or "orders/contracts" in k:
        return "ORDER"
    if "record date" in k or "dividend" in k:
        return "CAPITAL"
    if "appointment" in k:
        return "MANAGEMENT"
    if "credit rating" in k:
        return "RATING"
    if "acquisition" in k or "takeover" in k:
        return "CORPORATE_ACTION"
    if str(orig_kind or "").upper().startswith("ROUTINE"):
        return "ROUTINE"
    ev = str(event_type or "")
    return {"EARNINGS": "RESULTS", "ORDER_WIN": "ORDER", "RATING": "RATING",
            "DIVIDEND": "CAPITAL", "BONUS_SPLIT": "CAPITAL", "BUYBACK": "CAPITAL",
            "FUND_RAISE": "CAPITAL", "MNA": "CORPORATE_ACTION", "MGMT": "MANAGEMENT",
            "GOVERNANCE": "BOARD"}.get(ev, "OTHER")


def _merged_1m_bars(sym: str, today: str, use_angel: bool = True) -> Dict[str, List[float]]:
    """Today's EXACT 1m bars for one symbol from Angel One candles.

    Quote-built 1m bars are not used: they miss wicks between polls and carry partial
    volume, so RVOL came out 0.0 on most filings and the Rule-F scores were wrong.
    Returns {} when exact candles are not ready; the caller retries on the next scan.
    """
    bars: Dict[str, List[float]] = {}
    try:
        from backend_py.engine import strategy_live_tracker as slt
        df1 = slt._fetch_angel_1m_df(sym, today)
        if df1 is None or not len(df1):
            return bars
        for dt, r in df1.iterrows():
            try:
                if dt.strftime("%Y-%m-%d") != today:
                    continue
                bars[dt.strftime("%H:%M")] = [float(r["open"]), float(r["high"]),
                                              float(r["low"]), float(r["close"]),
                                              float(r["volume"] or 0)]
            except Exception:
                continue
    except Exception:
        pass
    return bars


def _ctx_from_bars(sym: str, kind: str, title: str, now: datetime.datetime,
                   q: Dict[str, Any], bars: Dict[str, List[float]],
                   ref_dt: datetime.datetime) -> Optional[Dict[str, Any]]:
    """Builds the exact Wide-v4 / Move-v5 feature context from 1m bars.

    Same formulas as scratch/build_news_ml_wide_v4.py: features use bars up to the
    filing minute (ret20, rvol vs prior 20 bars, range-scaled body/wicks, ATR, vwap,
    day return from the day open). Returns None when no usable bar is close to ref_dt.
    """
    eps = 1e-9
    target = ref_dt.strftime("%H:%M")
    ks = sorted(k for k, v in bars.items() if isinstance(v, list) and len(v) >= 5 and k <= target)
    if not ks:
        return None
    last_hm = ks[-1]
    try:
        lm = int(last_hm[:2]) * 60 + int(last_hm[3:5])
        tm = ref_dt.hour * 60 + ref_dt.minute
        if abs(tm - lm) > 3:
            return None
    except Exception:
        pass
    b = [bars[k] for k in ks]
    c = [float(x[3]) for x in b]
    i = len(b) - 1
    o, h, l, cc, vol = [float(x) for x in b[i][:5]]
    if cc <= 0:
        return None

    def ret(k: int) -> float:
        kk = i - k
        if kk < 0 or c[kk] <= 0:
            return 0.0
        return (c[i] - c[kk]) / c[kk] * 100.0

    rng = h - l
    r1, r3, r5, r10, r20 = ret(1), ret(3), ret(5), ret(10), ret(20)
    w20 = b[max(0, i - 20):i]
    w60 = b[max(0, i - 60):i]
    v20 = float(sum(float(x[4]) for x in w20) / len(w20)) if (i >= 1 and w20) else 0.0
    v60 = float(sum(float(x[4]) for x in w60) / len(w60)) if (i >= 1 and w60) else 0.0
    v5m = float(sum(float(x[4]) for x in b[max(0, i - 5):i + 1]) / len(b[max(0, i - 5):i + 1]))
    rvol = min(vol / v20, 20.0) if v20 > 0 else 0.0
    vr5 = min(v5m / (v60 + eps), 20.0) if v60 > 0 else 0.0
    body = (cc - o) / (rng + eps)
    wick_up = (h - max(o, cc)) / (rng + eps)
    wick_dn = (min(o, cc) - l) / (rng + eps)
    range1 = rng / (cc + eps) * 100.0
    closes = c[max(1, i - 20):i + 1]
    rets = [(closes[k] - closes[k - 1]) / (closes[k - 1] + eps) * 100.0
            for k in range(1, len(closes)) if closes[k - 1]]
    vol20 = float(np.std(rets)) if len(rets) >= 5 else 0.0
    closes5 = c[max(1, i - 5):i + 1]
    rets5 = [(closes5[k] - closes5[k - 1]) / (closes5[k - 1] + eps) * 100.0
             for k in range(1, len(closes5)) if closes5[k - 1]]
    vol5 = float(np.std(rets5)) if len(rets5) >= 2 else 0.0
    ranges = [(float(b[k][1]) - float(b[k][2])) / (float(b[k][4]) + eps) * 100.0
              for k in range(max(0, i - 20), i)]
    atr20 = float(np.mean(ranges)) if ranges else 0.0
    range_ratio = min(range1 / (atr20 + eps), 20.0) if atr20 > 0 else 0.0

    day_start = ks[0] <= "09:16"
    day_open = float(q.get("day_open") or 0.0)
    if day_open <= 0 and day_start:
        day_open = float(b[0][0])
    prev_close = float(q.get("prev_close") or 0.0)
    dh = float(q.get("day_high") or 0.0)
    dl = float(q.get("day_low") or 0.0)
    if day_start and (dh <= 0 or dl <= 0):
        dh = max(float(x[1]) for x in b)
        dl = min(float(x[2]) for x in b)
    if dh <= 0:
        dh = max(float(x[1]) for x in b)
    if dl <= 0:
        dl = min(float(x[2]) for x in b)
    day_pos = (cc - dl) / (dh - dl + eps) if dh > dl else 0.5
    day_ret = (cc - day_open) / (day_open + eps) * 100.0 if day_open > 0 else 0.0
    gap_open = (day_open - prev_close) / (prev_close + eps) * 100.0 if (prev_close > 0 and day_open > 0) else 0.0
    day_hi_i = max(range(0, i + 1), key=lambda k: float(b[k][1]))
    day_lo_i = min(range(0, i + 1), key=lambda k: float(b[k][2]))
    mins_hi = min(i - day_hi_i, 300)
    mins_lo = min(i - day_lo_i, 300)
    tot_v = float(np.sum([float(x[4]) for x in b])) if day_start else 0.0
    vwap = (sum(float(x[3]) * float(x[4]) for x in b) / tot_v) if tot_v > 0 else 0.0
    vwap_dist = (cc - vwap) / (vwap + eps) * 100.0 if vwap > 0 else 0.0
    accel = r1 - r5 / 5.0

    try:
        from backend_py.engine.news_event_rules import read_event_type, sector_group
        ev = read_event_type(_display_kind(kind, title), title)
        sec = sector_group(str(q.get("sector") or ""))
        mat = _mat_for(_display_kind(kind, title), ev, kind)
    except Exception:
        ev, sec, mat = "OTHER", "UNKNOWN", "OTHER"
    return {
        "sym": sym, "symbol": sym, "sector_group": sec, "mat": mat,
        "entry": cc, "jump1": r1, "jump5": r5, "r1_pre": r1, "r3_pre": r3,
        "r10_pre": r10, "ret5_pre": r5, "r20_pre": r20, "ret20_pre": r20,
        "rvol": rvol, "rvol_cap": rvol, "vol1_ratio": rvol, "vol5_ratio": vr5,
        "stock_vol20": vol20, "vol20_std": vol20, "vol5": vol5,
        "body": body, "wick_up": wick_up, "wick_dn": wick_dn, "range1": range1,
        "atr20": atr20, "range_ratio": range_ratio, "day_pos": day_pos,
        "day_ret": day_ret, "gap_open": gap_open, "mins_since_high": mins_hi,
        "mins_since_low": mins_lo, "vwap_dist": vwap_dist, "accel": accel,
        "tmin": ref_dt.hour * 60 + ref_dt.minute, "dow": ref_dt.weekday(),
        "_bars": len(b), "_src": "m1", "_event_type": ev, "_display_kind": _display_kind(kind, title),
    }


def _live_quote(sym: str, ttl: float = 2.0) -> Dict[str, Any]:
    """Short cache in front of the quote/bar read, so a 1 s scan does not refetch the same name."""
    now_t = time.time()
    hit = _QUOTE_CACHE.get(sym)
    if hit and (now_t - hit[0]) < ttl:
        return dict(hit[1])
    out = _live_quote_uncached(sym)
    if len(_QUOTE_CACHE) > 400:
        _QUOTE_CACHE.clear()
    _QUOTE_CACHE[sym] = (now_t, dict(out))
    return out


def _live_quote_uncached(sym: str) -> Dict[str, Any]:
    """Live quote + 1-minute bar metrics for one symbol. No network call unless cached quote is old."""
    out: Dict[str, Any] = {"ltp": 0.0, "prev_close": 0.0, "day_high": 0.0, "day_low": 0.0,
                           "day_open": 0.0, "sector": "", "rvol": 0.0, "jump1": 0.0, "jump5": 0.0}
    try:
        from backend_py.engine.market_engine import MarketEngine
        me = MarketEngine.get_instance()
        pool = getattr(me, "angel_quotes", {}) or {}
        q = pool.get(sym) or {}
        if not q:
            try:
                from backend_py.engine.live_data_router import get_quotes as _router_quotes
                got = _router_quotes([sym], max_age_seconds=5.0) or {}
                q = got.get(sym) or {}
            except Exception:
                q = {}
        if q:
            out["ltp"] = float(q.get("ltp") or 0.0)
            out["prev_close"] = float(q.get("close") or q.get("prevClose") or 0.0)
            out["day_high"] = float(q.get("high") or 0.0)
            out["day_low"] = float(q.get("low") or 0.0)
            out["day_open"] = float(q.get("open") or 0.0)
        # sector from bhavcopy metrics
        try:
            m = (getattr(me, "stock_metrics", {}) or {}).get(sym) or {}
            out["sector"] = str(m.get("sector") or (getattr(me, "sector_map", {}) or {}).get(sym) or "")
            if out["prev_close"] <= 0:
                out["prev_close"] = float(m.get("prevClose") or 0.0)
        except Exception:
            pass
    except Exception:
        pass

    # 1-minute bars from the strategy live tracker
    try:
        from backend_py.engine import strategy_live_tracker as slt
        now = _now_ist()
        with slt._LIVE_BARS_LOCK:
            m1 = dict((slt._LIVE_BARS.get("m1") or {}).get(sym) or {})
            last = dict((slt._LIVE_BARS.get("last") or {}).get(sym) or {})
        if out["ltp"] <= 0 and last.get("close"):
            out["ltp"] = float(last.get("close") or 0.0)
        if out["day_high"] <= 0 and last.get("high"):
            out["day_high"] = float(last.get("high") or 0.0)
        if out["day_low"] <= 0 and last.get("low"):
            out["day_low"] = float(last.get("low") or 0.0)
        if m1 and out["ltp"] > 0:
            met = slt._news_flash_metrics(m1, out["ltp"], now)
            if met:
                out["jump1"] = float(met.get("jump1") or 0.0)
                out["jump5"] = float(met.get("jump5") or 0.0)
                out["rvol"] = float(met.get("rvol") or 0.0)
            # bar shape + vwap from available 1m bars
            hhmm = now.strftime("%H:%M")
            bars = [v for k, v in sorted(m1.items()) if isinstance(v, list) and len(v) >= 5]
            cur = m1.get(hhmm)
            if isinstance(cur, list) and len(cur) >= 5:
                bo, bh, bl, bc, bv = [float(x) for x in cur[:5]]
                if bo > 0:
                    out["body"] = (bc - bo) / bo * 100.0
                    out["range1"] = (bh - bl) / bo * 100.0
                    out["wick_up"] = (bh - max(bo, bc)) / bo * 100.0
                    out["wick_dn"] = (min(bo, bc) - bl) / bo * 100.0
                    out["vol1"] = bv
            av = [float(b[4]) for b in bars[-20:] if float(b[4]) > 0]
            if av:
                avgv = sum(av) / len(av)
                if avgv > 0:
                    if out.get("vol1"):
                        out["vol1_ratio"] = float(out["vol1"]) / avgv
                    v5s = [float(b[4]) for b in bars[-5:] if float(b[4]) > 0]
                    if v5s:
                        out["vol5_ratio"] = (sum(v5s) / len(v5s)) / avgv
            # approximate intraday VWAP from visible 1m bars
            pv = 0.0
            vv = 0.0
            for b in bars:
                try:
                    tp = (float(b[1]) + float(b[2]) + float(b[3])) / 3.0
                    v = float(b[4])
                except Exception:
                    continue
                if v > 0:
                    pv += tp * v
                    vv += v
            if vv > 0 and out["ltp"] > 0:
                vwap = pv / vv
                out["vwap_dist"] = (out["ltp"] - vwap) / vwap * 100.0
    except Exception as exc:
        print(f"[NewsFlashRuleF] bar context error {sym}: {exc}")
    return out


def _build_ctx(sym: str, kind: str, title: str, now: datetime.datetime, q: Dict[str, Any]) -> Dict[str, Any]:
    ltp = float(q.get("ltp") or 0.0)
    prev = float(q.get("prev_close") or 0.0)
    od = float(q.get("day_open") or 0.0)
    hi = float(q.get("day_high") or 0.0)
    lo = float(q.get("day_low") or 0.0)
    # The saved models define day_ret from the day open, not the previous close.
    day_base = od if od > 0 else prev
    day_ret = ((ltp - day_base) / day_base * 100.0) if (day_base > 0 and ltp > 0) else 0.0
    day_pos = ((ltp - lo) / (hi - lo)) if (hi > lo and ltp > 0) else 0.5
    rvol = min(max(float(q.get("rvol") or 0.0), 0.0), 20.0)
    j1 = float(q.get("jump1") or 0.0)
    j5 = float(q.get("jump5") or 0.0)
    try:
        from backend_py.engine.news_event_rules import read_event_type, sector_group
        dk = _display_kind(kind, title)
        ev = read_event_type(dk, title)
        sec = sector_group(str(q.get("sector") or ""))
        mat = _mat_for(dk, ev, kind)
    except Exception:
        sec, mat = "UNKNOWN", "OTHER"
    ctx: Dict[str, Any] = {
        "sym": sym,
        "symbol": sym,
        "sector_group": sec,
        "mat": mat,
        "entry": ltp,
        "jump1": j1,
        "jump5": j5,
        "r1_pre": j1,
        "ret5_pre": j5,
        "ret20_pre": 0.0,
        "rvol": rvol,
        "rvol_cap": rvol,
        "day_ret": day_ret,
        "day_pos": day_pos,
        "tmin": now.hour * 60 + now.minute,
        "dow": now.weekday(),
        "range1": float(q.get("range1") or 0.0),
        "body": float(q.get("body") or 0.0),
        "wick_up": float(q.get("wick_up") or 0.0),
        "wick_dn": float(q.get("wick_dn") or 0.0),
        "vol1_ratio": float(q.get("vol1_ratio") or 0.0),
        "vol5_ratio": float(q.get("vol5_ratio") or 0.0),
        "vwap_dist": float(q.get("vwap_dist") or 0.0),
        "gap_open": ((float(q.get("day_open") or 0.0) / prev - 1.0) * 100.0)
        if (prev > 0 and q.get("day_open")) else 0.0,
    }
    return ctx


# ── scoring ──────────────────────────────────────────────────────────────────
def score_filing(title: str, kind: str, ctx: Dict[str, Any]) -> Dict[str, Any]:
    """Scores one filing with the saved Rule-F models (move_v5 + wide_v4).

    Calls the two readers directly instead of news_ml_reader.read(): read() also lazily
    loads wide_v5 and the base ML artifact, which Rule F never uses, and that cold load
    stalled the server for minutes on the first live filing.
    """
    from backend_py.engine.news_ml_reader import news_ml_reader
    from backend_py.engine.news_event_rules import read_event_type, read_polarity
    title_s = str(title or "").strip()[:600]
    kind_s = _display_kind(kind, title_s)[:120]
    event_type = read_event_type(kind_s, title_s)
    pos_hits, neg_hits = read_polarity(f"{kind_s} {title_s}")
    row = {
        "text": f"{kind_s} | {title_s}" if kind_s else title_s,
        "event_type": event_type,
        "sector_group": str(ctx.get("sector_group") or "UNKNOWN"),
        "mat": str(ctx.get("mat") or "OTHER"),
        "pos_hits": pos_hits, "neg_hits": neg_hits,
    }
    row.update({k: ctx.get(k, 0.0) for k in ("jump1", "jump5", "ret5_pre", "ret20_pre",
                                              "rvol", "stock_vol20", "day_pos", "tmin",
                                              "dow", "nifty_jump5", "nifty_jump30",
                                              "nifty_vol20", "entry")})
    try:
        am = news_ml_reader._load_move5()
        pm = news_ml_reader._move5_read(title_s, kind_s, row, ctx) if am else {}
    except Exception as exc:
        pm = {"error": str(exc)[:160]}
    w4: Dict[str, Any] = {}
    try:
        art4 = news_ml_reader._load_wide4()
        if art4:
            w4 = news_ml_reader._wide_art_read(art4, title_s, kind_s, row, ctx)
    except Exception as exc:
        w4 = {"error": str(exc)[:160]}
    w5: Dict[str, Any] = {}
    if not w4 or w4.get("error"):
        try:
            art5 = news_ml_reader._load_wide5()
            if art5:
                w5 = news_ml_reader._wide_art_read(art5, title_s, kind_s, row, ctx)
        except Exception as exc:
            w5 = {"error": str(exc)[:160]}
    p_move = float(pm.get("p_move_0p5") or 0.0)
    # wide_v4 is the Rule-F model; fall back to wide_v5 only when v4 is missing
    src = w4 if (w4 and not w4.get("error")) else w5
    p_big = float(src.get("p_big") or 0.0)
    p_up = float(src.get("p_up_big") or 0.0)
    p_down = float(src.get("p_down_big") or 0.0)
    bear = p_down - p_up
    rvol_cap = min(max(float(ctx.get("rvol_cap") or ctx.get("rvol") or 0.0), 0.0), 20.0)
    day_ret = float(ctx.get("day_ret") or 0.0)
    checks = {
        "pMove": p_move >= RULE["p_move_min"],
        "bear": bear > RULE["bear_gap_min"],
        "pBig": p_big >= RULE["p_big_min"],
        "rvol": rvol_cap >= RULE["rvol_min"],
        "dayRet": day_ret < RULE["day_ret_max"],
    }
    passed = all(checks.values())
    failed = [k for k, ok in checks.items() if not ok]
    return {
        "pMove": round(p_move, 4),
        "pBig": round(p_big, 4),
        "pUpBig": round(p_up, 4),
        "pDownBig": round(p_down, 4),
        "bear": round(bear, 4),
        "pFlat": round(float(src.get("p_flat") or 0.0), 4),
        "rvol": round(rvol_cap, 2),
        "dayRet": round(day_ret, 3),
        "jump1": round(float(ctx.get("jump1") or 0.0), 3),
        "jump5": round(float(ctx.get("jump5") or 0.0), 3),
        "checks": checks,
        "passed": passed,
        "failed": failed,
        "scoreModel": "wide_v4" if src is w4 else "wide_v5_fallback",
    }


# ── filings ──────────────────────────────────────────────────────────────────
def _filing_key(sym: str, ts: float, title: str) -> str:
    return f"{sym}|{int(round(ts))}|{title[:60]}"


def _fresh_filings(max_age_sec: float = FRESH_FILING_SEC) -> List[Dict[str, Any]]:
    try:
        from backend_py.engine.news_catalyst_service import news_catalyst_service
        return news_catalyst_service.get_fresh_news_filings(max_age_sec=max_age_sec, limit=60) or []
    except Exception as exc:
        print(f"[NewsFlashRuleF] fresh filings error: {exc}")
        return []


# ── call bookkeeping ─────────────────────────────────────────────────────────
def _new_call(sym: str, title: str, kind: str, ts: float, q: Dict[str, Any], sc: Dict[str, Any],
              now: datetime.datetime) -> Dict[str, Any]:
    entry = round(float(q.get("ltp") or 0.0), 2)
    target = round(entry * (1.0 - RULE["tp_pct"] / 100.0), 2)
    now_iso = now.isoformat()
    return {
        "id": f"{now.strftime('%Y-%m-%d')}_rule_f_{sym}",
        "rule": "news_flash_rule_f",
        "date": now.strftime("%Y-%m-%d"),
        "time": _hhmm(now),
        "entryAt": now_iso,
        "createdAt": now_iso,
        "symbol": sym,
        "side": RULE["side"],
        "title": title[:220],
        "kind": kind,
        "source": "NSE_EXCHANGE",
        "entry": entry,
        "target": target,
        "tpPct": RULE["tp_pct"],
        "holdMinutes": RULE["hold_minutes"],
        "ltp": entry,
        "returnPct": 0.0,
        "status": "OPEN",
        "exitPrice": None,
        "exitTime": None,
        "exitReason": None,
        "filingTs": int(ts * 1000),
        "pMove": sc["pMove"],
        "pBig": sc["pBig"],
        "pUpBig": sc["pUpBig"],
        "pDownBig": sc["pDownBig"],
        "bear": sc["bear"],
        "rvol": sc["rvol"],
        "dayRet": sc["dayRet"],
        "jump1": sc["jump1"],
        "jump5": sc["jump5"],
        "scoreModel": sc["scoreModel"],
    }


def _finish_call(call: Dict[str, Any], exit_px: float, reason: str, now: datetime.datetime) -> None:
    entry = float(call.get("entry") or 0.0)
    if entry <= 0 or exit_px <= 0:
        return
    raw = (entry - exit_px) / entry * 100.0  # SHORT
    net = raw - RULE["cost_pct"]
    call["status"] = "TP_HIT" if net > 0 else "CLOSED"
    call["exitReason"] = reason
    call["exitPrice"] = round(exit_px, 2)
    call["exitTime"] = _hhmm(now)
    call["exitAt"] = now.isoformat()
    call["rawPct"] = round(raw, 3)
    call["returnPct"] = round(net, 3)
    call["ltp"] = round(exit_px, 2)


def _update_open_calls(st: Dict[str, Any], now: datetime.datetime) -> None:
    today = now.strftime("%Y-%m-%d")
    for c in st.get("calls") or []:
        if c.get("status") != "OPEN":
            continue
        sym = str(c.get("symbol") or "")
        entry = float(c.get("entry") or 0.0)
        target = float(c.get("target") or 0.0)
        if not sym or entry <= 0:
            continue
        q = _live_quote(sym, ttl=0.5)
        ltp = float(q.get("ltp") or 0.0)
        if ltp <= 0:
            # no fresh price: after the day ends, close flat at entry
            if c.get("date") != today:
                _finish_call(c, entry, "TIME_30M_NO_PRICE", now)
            continue
        c["ltp"] = round(ltp, 2)
        c["returnPct"] = round(((entry - ltp) / entry * 100.0) - RULE["cost_pct"], 3)
        entry_dt = _parse_dt(c.get("entryAt")) or _parse_dt(c.get("createdAt"))
        if c.get("date") != today:
            _finish_call(c, ltp, "TIME_30M", now)
            continue
        if target > 0 and ltp <= target:
            _finish_call(c, target, "TP_0.75%", now)
            continue
        if entry_dt is not None and now >= entry_dt + datetime.timedelta(minutes=RULE["hold_minutes"]):
            _finish_call(c, ltp, "TIME_30M", now)


# ── scan loop ────────────────────────────────────────────────────────────────
def scan(now: Optional[datetime.datetime] = None, force: bool = False) -> Dict[str, Any]:
    """Evaluate new fresh NSE filings and update open Rule-F calls.

    Quote fetch and model scoring run outside the state lock, and fresh filing symbols
    are added to the 1m-bar sampler. A slow quote or the first model call therefore does
    not hold up the state read used by /api/news/flash-calls and Strategy History.
    """
    global _LAST_ERROR, _LAST_SCAN_AT, _SAVE_LAST
    now = now or _now_ist()
    today = now.strftime("%Y-%m-%d")
    added: List[Dict[str, Any]] = []
    with _LOCK:
        st = _load_state()
        if st.get("evalDate") != today:
            st["evalDate"] = today
            st["evaluated"] = {}
        _update_open_calls(st, now)
        known = set(st["evaluated"].keys())

    pending: List[Dict[str, Any]] = []
    if _filing_capture_window(now):
        for f in _fresh_filings():
            sym = str(f.get("symbol") or "").strip().upper()
            title = str(f.get("title") or f.get("description") or "").strip()
            kind = str(f.get("kind") or "CORPORATE_FILING")
            try:
                ts = float(f.get("pub_ts") or 0.0)
            except Exception:
                ts = 0.0
            if not sym or ts <= 0 or not title:
                continue
            try:
                fdt = datetime.datetime.fromtimestamp(ts, IST)
            except Exception:
                continue
            # Score the filing minute only (same window as the OOS backtest).
            if not (ENTRY_START <= fdt.strftime("%H:%M") <= ENTRY_END):
                continue
            key = _filing_key(sym, ts, title)
            if key in known:
                continue
            known.add(key)
            pending.append({"key": key, "sym": sym, "title": title, "kind": kind, "ts": ts, "fdt": fdt})

    prepared: List[Dict[str, Any]] = []
    for item in pending:
        sym = item["sym"]
        fdt = item["fdt"]
        # Wait until the filing minute has closed so the bar has the full minute volume,
        # just like the backtest row (entry at the close of the filing minute).
        minute_end = fdt.replace(second=0, microsecond=0) + datetime.timedelta(minutes=1)
        if now < minute_end + datetime.timedelta(seconds=3):
            continue
        q = _live_quote(sym)
        if float(q.get("ltp") or 0.0) <= 0 or float(q.get("prev_close") or 0.0) <= 0:
            # quote not ready yet; retry on next scan while the filing is still fresh
            continue
        # Exact Angel One 1m candles only. When they are not ready (broker candle window
        # busy or the filing minute has not printed yet), the filing waits for the next
        # scan while it is still fresh. No score is ever taken from quote-built bars.
        bars = _merged_1m_bars(sym, today)
        if not bars:
            continue
        ctx = _ctx_from_bars(sym, item["kind"], item["title"], now, q, bars, fdt)
        if ctx is None:
            # No exact 1m bar at the filing minute yet (or at all): retry next scan.
            continue
        if float(ctx.get("entry") or 0.0) <= 0:
            ctx["entry"] = float(q.get("ltp") or 0.0)
        try:
            sc = score_filing(item["title"], item["kind"], ctx)
        except Exception as exc:
            _LAST_ERROR = f"score error {sym}: {exc}"[:240]
            print(f"[NewsFlashRuleF] {_LAST_ERROR}")
            continue
        rec = {
            "at": now.isoformat(), "symbol": sym, "kind": item["kind"], "title": item["title"][:160],
            "passed": sc["passed"], "failed": sc["failed"],
            "pMove": sc["pMove"], "pBig": sc["pBig"], "pUpBig": sc["pUpBig"],
            "pDownBig": sc["pDownBig"], "bear": sc["bear"],
            "rvol": sc["rvol"], "dayRet": sc["dayRet"],
            "jump1": sc["jump1"], "jump5": sc["jump5"],
            "bars": int(ctx.get("_bars") or 0),
            "noBars": False,
            "src": "ANGEL_1M_EXACT",
        }
        prepared.append({**item, "q": q, "sc": sc, "rec": rec, "entry": float(ctx.get("entry") or 0.0)})

    with _LOCK:
        dirty = False
        for item in prepared:
            key = item["key"]
            if key in st["evaluated"]:
                continue
            dirty = True
            st["evaluated"][key] = item["rec"]
            # keep the evaluated map bounded
            if len(st["evaluated"]) > 400:
                for old_key in list(st["evaluated"].keys())[:100]:
                    st["evaluated"].pop(old_key, None)
            sc = item["sc"]
            if not sc["passed"]:
                continue
            sym = item["sym"]
            calls_today = [c for c in st["calls"] if c.get("date") == today]
            if len(calls_today) >= MAX_CALLS_PER_DAY:
                item["rec"]["skip"] = "daily_cap"
                continue
            if any(c.get("symbol") == sym for c in calls_today):
                item["rec"]["skip"] = "symbol_already_called_today"
                continue
            cooldown_cut = now - datetime.timedelta(minutes=SYMBOL_COOLDOWN_MIN)
            recent = False
            for c in st["calls"]:
                if c.get("symbol") != sym:
                    continue
                cdt = _parse_dt(c.get("entryAt")) or _parse_dt(c.get("createdAt"))
                if cdt is not None and cdt >= cooldown_cut:
                    recent = True
                    break
            if recent:
                item["rec"]["skip"] = "symbol_cooldown"
                continue
            # Entry = exact close of the filing-minute 1m candle (same as the OOS backtest);
            # fall back to the live LTP only when the exact close is missing.
            q_call = dict(item["q"])
            if float(item.get("entry") or 0.0) > 0:
                q_call["ltp"] = float(item["entry"])
            call = _new_call(sym, item["title"], item["kind"], item["ts"], q_call, sc, now)
            st["calls"].append(call)
            added.append(call)
            dirty = True
            print(f"[NewsFlashRuleF] SHORT call {sym} @ {call['entry']} TP {call['target']} "
                  f"pMove {call['pMove']} bear {call['bear']} pBig {call['pBig']} "
                  f"rvol {call['rvol']} dayRet {call['dayRet']}")
        # trim old calls
        cutoff = (now - datetime.timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
        st["calls"] = [c for c in st["calls"] if str(c.get("date") or "") >= cutoff][-300:]
        st["updatedAt"] = now.isoformat()
        # Write the file only when something changed, or every 5 s. Saving every 1 s scan
        # hit a Windows file lock and churned the disk while the board was reading state.
        now_t = time.time()
        if dirty or force or (now_t - _SAVE_LAST) >= 5.0:
            _save_state(st)
            _SAVE_LAST = now_t
        _LAST_SCAN_AT = now.isoformat()
        _LAST_ERROR = None
    return {"added": len(added), "calls": added}


def _loop() -> None:
    # Warm only the two Rule-F models here. Loading wide_v5 + the base ML artifact too
    # (~minutes on this machine) stalled the event loop and delayed every live call.
    try:
        from backend_py.engine.news_ml_reader import news_ml_reader
        news_ml_reader._load_move5()
        news_ml_reader._load_wide4()
        print("[NewsFlashRuleF] models warmed (move_v5 + wide_v4)")
    except Exception as exc:
        print(f"[NewsFlashRuleF] model warm error: {exc}")
    while True:
        wait = 15.0
        try:
            now = _now_ist()
            t = _hhmm(now)
            # Start before the 09:15 entry window so the scanner is visibly alive and
            # the day's evaluated book resets before the first filing. Calls are still
            # only created inside the entry window (09:15-14:45 IST).
            if now.weekday() < 5 and "08:30" <= t <= "15:40":
                scan(now)
                wait = 1.0 if _in_entry_window(now) else (3.0 if _market_open(now) else 5.0)
        except Exception as exc:
            print(f"[NewsFlashRuleF] loop error: {exc}")
        time.sleep(wait)


def start_background() -> None:
    global _THREAD_STARTED
    if _THREAD_STARTED:
        return
    _THREAD_STARTED = True
    t = threading.Thread(target=_loop, daemon=True, name="news-flash-rule-f")
    t.start()
    print("[NewsFlashRuleF] background loop started (1s scan 09:15-14:45 IST weekdays, TP 0.75% / 30m exit)")


# ── read API ─────────────────────────────────────────────────────────────────
def _summarize(calls: List[Dict[str, Any]]) -> Dict[str, Any]:
    closed = [c for c in calls if c.get("status") != "OPEN"]
    wins = [c for c in closed if (c.get("returnPct") or 0) > 0]
    tp = [c for c in closed if c.get("exitReason") == "TP_0.75%"]
    avg = round(sum(float(c.get("returnPct") or 0.0) for c in closed) / len(closed), 3) if closed else None
    total = round(sum(float(c.get("returnPct") or 0.0) for c in closed), 3) if closed else 0.0
    return {
        "total": len(calls),
        "open": sum(1 for c in calls if c.get("status") == "OPEN"),
        "closed": len(closed),
        "wins": len(wins),
        "losses": len(closed) - len(wins),
        "tpHit": len(tp),
        "winRate": round(len(wins) / len(closed) * 100.0, 1) if closed else None,
        "avgNetPct": avg,
        "totalNetPct": total,
    }


def _live_wire(limit: int = 30, max_age_sec: float = 3600.0) -> List[Dict[str, Any]]:
    try:
        from backend_py.engine.news_catalyst_service import news_catalyst_service
        items = list(getattr(news_catalyst_service, "live_wire_items", []) or [])
    except Exception:
        return []
    now_ts = time.time()
    out = []
    for it in items:
        try:
            ts = float(it.get("pub_ts") or 0.0)
        except Exception:
            ts = 0.0
        if ts <= 0 or (now_ts - ts) > max_age_sec or (ts - now_ts) > 300:
            continue
        sym = str(it.get("symbol") or "").strip().upper()
        if not sym:
            continue
        out.append({
            "symbol": sym,
            "title": str(it.get("title") or "")[:240],
            "description": str(it.get("description") or "")[:300],
            "kind": str(it.get("kind") or "NEWS"),
            "source": str(it.get("source") or ""),
            "pubTs": int(ts * 1000),
            "url": str(it.get("link") or ""),
        })
    out.sort(key=lambda x: -x["pubTs"])
    return out[:limit]


def _quick_price(sym: str) -> Dict[str, float]:
    """Read-only price snapshot from in-memory pools (no broker call, no scoring)."""
    ltp = 0.0
    prev = 0.0
    try:
        from backend_py.engine.market_engine import MarketEngine
        me = MarketEngine.get_instance()
        q = (getattr(me, "angel_quotes", {}) or {}).get(sym) or {}
        ltp = float(q.get("ltp") or 0.0)
        prev = float(q.get("close") or q.get("prevClose") or 0.0)
        if prev <= 0:
            m = (getattr(me, "stock_metrics", {}) or {}).get(sym) or {}
            prev = float(m.get("prevClose") or 0.0)
    except Exception:
        pass
    try:
        from backend_py.engine import strategy_live_tracker as slt
        with slt._LIVE_BARS_LOCK:
            last = dict((slt._LIVE_BARS.get("last") or {}).get(sym) or {})
        if ltp <= 0 and last.get("close"):
            ltp = float(last.get("close") or 0.0)
    except Exception:
        pass
    day_ret = ((ltp - prev) / prev * 100.0) if (prev > 0 and ltp > 0) else 0.0
    return {"ltp": round(ltp, 2), "day_ret": round(day_ret, 2)}


def live_catalyst_rows(limit: int = 24, max_age_sec: float = 1800.0) -> List[Dict[str, Any]]:
    """Fresh live news shaped like /api/scalping/catalysts rows, with Rule-F tags when a call exists."""
    today = _now_ist().strftime("%Y-%m-%d")
    with _LOCK:
        st = _load_state()
        calls = list(st.get("calls") or [])
        evaluated = list((st.get("evaluated") or {}).values())
    call_by_sym: Dict[str, Dict[str, Any]] = {}
    for c in calls:
        if c.get("date") == today:
            call_by_sym.setdefault(str(c.get("symbol") or ""), c)
    ev_by_key = {(str(e.get("symbol") or ""), str(e.get("title") or "")[:120]): e for e in evaluated}
    rows: List[Dict[str, Any]] = []
    for it in _live_wire(limit=limit * 2, max_age_sec=max_age_sec):
        sym = it.get("symbol") or ""
        if not sym:
            continue
        ts_ms = it.get("pubTs") or 0
        title = it.get("title") or ""
        call = call_by_sym.get(sym)
        ev = ev_by_key.get((sym, title[:120]))
        ltp = 0.0
        day_ret = 0.0
        q = _quick_price(sym)
        ltp = float(q.get("ltp") or 0.0)
        day_ret = float(q.get("day_ret") or 0.0)
        d_ist = datetime.datetime.fromtimestamp(ts_ms / 1000.0, IST) if ts_ms else _now_ist()
        conf = int(round(float(call.get("pMove") or 0.0) * 100)) if call else 0
        rows.append({
            "id": f"LIVE:{sym}:{ts_ms}",
            "symbol": sym,
            "title": (title if call else title)[:240],
            "description": it.get("description") or "",
            "kind": "FILING",
            "category": it.get("kind") or "NEWS",
            "materiality": "FLASH_CALL" if call else "LIVE_NEWS",
            "badge": "FLASH SHORT" if call else "LIVE",
            "pillClass": "flash" if call else "watch",
            "action": "SHORT" if call else "WATCH",
            "bias": "BEARISH" if call else "NEUTRAL",
            "direction": "DOWN" if call else "NEUTRAL",
            "takeTrade": bool(call),
            "confidence": conf,
            "probability": conf,
            "ts": ts_ms,
            "filingTs": ts_ms,
            "filingTime": d_ist.strftime("%H:%M"),
            "exactFilingTime": d_ist.strftime("%d %b %H:%M IST"),
            "session": "LIVE",
            "isPreMarket": False,
            "source": it.get("source") or "NSE_EXCHANGE",
            "url": it.get("url") or "",
            "price": round(ltp, 2),
            "ltp": round(ltp, 2),
            "close": round(ltp, 2),
            "open": None,
            "priceAtFiling": round(ltp, 2),
            "dayMovePct": round(day_ret, 2),
            "movePct": round(day_ret, 2),
            "postNewsMovePct": 0.0,
            "volume": 0,
            "turnoverCr": None,
            "isEditorial": False,
            "isLive": True,
            "flashCall": call,
            "flashEval": ev,
        })
        if len(rows) >= limit:
            break
    return rows


def get_state_snapshot() -> Dict[str, Any]:
    """Light state read for other boards (Strategy History). No live wire, no scoring."""
    st = _load_state()
    return {
        "rule": dict(RULE),
        "backtest": dict(BACKTEST),
        "calls": [dict(c) for c in list(st.get("calls") or [])],
        "evaluated": [dict(e) for e in list((st.get("evaluated") or {}).values())],
        "updatedAt": st.get("updatedAt"),
        "lastScanAt": _LAST_SCAN_AT,
    }


def get_flash_calls(limit: int = 40) -> Dict[str, Any]:
    """Payload for GET /api/news/flash-calls. Reads state only (no model scoring, no network)."""
    now = _now_ist()
    today = now.strftime("%Y-%m-%d")
    with _LOCK:
        st = _load_state()
        calls = list(st.get("calls") or [])
        # Only today's evaluated book counts as "today". Before the first pre-open scan
        # the file still holds yesterday's rows; counting them showed 148 as if scored today.
        same_day = st.get("evalDate") == today
        evaluated = list((st.get("evaluated") or {}).values()) if same_day else []
    calls.sort(key=lambda c: str(c.get("entryAt") or c.get("createdAt") or ""), reverse=True)
    calls_today = [c for c in calls if c.get("date") == today]
    live = _live_wire(limit=30, max_age_sec=3600.0)
    newest_news_ts = max([int(x.get("pubTs") or 0) for x in live], default=0)
    ev_today = sorted(evaluated, key=lambda e: str(e.get("at") or ""), reverse=True)
    return {
        "success": True,
        "rule": RULE,
        "backtest": BACKTEST,
        "market": {
            "open": _market_open(now),
            "entryWindow": _in_entry_window(now),
            "time": now.strftime("%Y-%m-%d %H:%M:%S IST"),
            "window": f"{ENTRY_START}–{ENTRY_END} IST, weekdays",
            "scanning": bool(_THREAD_STARTED),
        },
        "live": {
            "today": _summarize(calls_today),
            "all": _summarize(calls),
            "evaluatedToday": len(evaluated),
            "evaluatedPassedToday": sum(1 for e in evaluated if e.get("passed")),
            "newsLastHour": len(live),
            "newestNewsAt": newest_news_ts,
            "newsAgeSec": (round(time.time() - newest_news_ts / 1000.0, 1) if newest_news_ts > 0 else None),
            "lastScanAt": _LAST_SCAN_AT,
            "lastError": _LAST_ERROR,
        },
        "calls": calls[:max(1, min(int(limit), 200))],
        "callsToday": calls_today,
        "evaluated": ev_today[:40],
        "news": live,
        "note": ("Live SHORT calls from fresh NSE filings. Scores come from the saved Rule-F models "
                 "on live quotes and exact Angel One 1-minute candles (backtest used 1-minute bars). "
                 "Entry is the exact close of the filing-minute candle."),
    }
