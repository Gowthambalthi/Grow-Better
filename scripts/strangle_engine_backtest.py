"""
scripts/strangle_engine_backtest.py
-----------------------------------
Corrected backtester for the 09:20 AM Systematic Strangle Engine (Theta Harvester).

Strategy under test (exactly what the live engine places):
  Entry   : 09:20 IST
  Legs    : SELL call +1.0% OTM (BANKNIFTY +1.2%), SELL put -1.0% / -1.2% OTM
            BUY call wing +2.5% OTM (BN +2.8%), BUY put wing -2.5% / -2.8% OTM
  Stop    : +25% premium on each sold leg, independently
  Exit    : 15:15 IST square-off
  Lot     : NIFTY 25, BANKNIFTY 15

Five modelling bugs in the legacy scripts are fixed here:
 1. PRICING. The old scripts assumed entry premium = a fixed % of spot (0.35%-0.50%)
    for every session of every regime, and decayed it with an invented curve. Legs are
    now priced with Black-Scholes off realised volatility (20d close-to-close * 1.15)
    and real days-to-expiry, so premium, delta and theta scale with the vol regime and
    with the expiry cycle (0DTE vs 4DTE weeks behave completely differently).
 2. ENTRY BAR. The old loop started at bars[0] (09:15) while calling that the "09:20
    spot", so 5 minutes of pre-entry excursion and decay were folded into the trade,
    and the SL could trigger on a move that happened before entry. Only bars strictly
    after the 09:20 bar are used now.
 3. STOP DETECTION. The old code compared bar CLOSES to the stop level. A stop is a
    resting order: an intrabar spike that retraces still fills it. Stops are now tested
    on the adverse extreme of each bar (high for the call, low for the put), priced
    through Black-Scholes at that bar's remaining tenor.
 4. HEDGES. The old hedge P&L used a hand-picked 0.12 delta and a fixed 35% haircut.
    Wings are marked at their Black-Scholes value at exit.
 5. COSTS. The old flat "Rs 40" ignored that a 4-leg basket is 8 orders. Full Indian
    stack now: Rs 20/order, STT 0.1% on sell premium, NSE txn 0.03503%, GST 18% on
    (brokerage+txn), SEBI 0.0001%, stamp 0.003% on buys, plus per-leg slippage.

Data (all local where possible, yfinance for what is not):
  * data/ohlcv_1m_full/NIFTY.json           1-minute NIFTY tape (298 sessions, exact path)
  * data/ohlcv_1m_tapes/NIFTY.json          1-minute NIFTY tape, Oct 2026
  * yfinance 5m, 60d                        ^NSEI and ^NSEBANK (exact intrabar path)
  * yfinance daily 2015-2026                ^NSEI and ^NSEBANK (~2,900 sessions each)

On daily bars the intraday ORDER of the high and the low is unknown. That does not
affect stop detection (touching a stop level fills it either way) - it only affects
which leg is stopped first, so both wings are evaluated against their own extreme.

Usage:
    python scripts/strangle_engine_backtest.py            # full run
    python scripts/strangle_engine_backtest.py --no-net   # local 1m tape only
"""

from __future__ import annotations

import json
import math
import os
import sys
from datetime import date, datetime, timedelta

sys.stdout.reconfigure(encoding="utf-8")

# ----------------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------------
CFG = {
    # NIFTY: Tuesday weekly (NSE convention since Sep 2025; the broker master's monthlies
    # are all last-Tuesday). BANKNIFTY: MONTHLY only - the master carries no BANKNIFTY
    # weeklies at all, so treating it as a weekly was wrong and under-priced its premium
    # by roughly 3x (median Rs 297 -> Rs 922 per 2-leg lot).
    # Matched to scripts/options_helper.py compute_dynamic_strikes (the live 09:20 engine):
    # NIFTY sell 1.5% OTM / wing 3.0%, BANKNIFTY 1.6% / 3.2%; lots 65 / 30 per the
    # exchange master; margins as quoted by the engine's own SPAN+exposure check.
    "NIFTY": dict(lot=65, step=50, otm=0.015, hedge=0.030, sl=0.25,
                  margin=92500, weekly=True, expiry_day=0, slip=0.5, prem_floor=2.0),
    "BANKNIFTY": dict(lot=30, step=100, otm=0.016, hedge=0.032, sl=0.25,
                      margin=107000, weekly=False, expiry_day=0, slip=1.0, prem_floor=4.0),
}

# 09:15-09:19 opening-momentum skew, straight from fetch_0920_opening_momentum:
# move > +0.12% widens the CALL side by 0.4%, < -0.12% widens the PUT side.
SKEW_THRESHOLD_PCT = 0.12
SKEW_SHIFT = 0.004

# Expiry convention, taken from the live engine's own active contract rather than assumed:
# data/options/live_strangle_calls.json (2026-11-18, a Wednesday) resolves the next NIFTY and
# BANKNIFTY expiry to 23-NOV-2026, a MONDAY, i.e. 5 days out. The legacy scripts backtested a
# Thursday/Monday-agnostic premium, which changes both the premium and the stop distance a lot.
EXPIRY_WEEKDAY = 0   # Monday (Mon=0 .. Sun=6)
# DTE/expiry convention is the single largest modelling input, so it is configurable per
# index and every variant is reported:
#   0 = Monday, 1 = Tuesday, 3 = Thursday, and weekly=False for a monthly-only contract.

RISK_FREE = 0.065
IV_MULT = 1.15          # vol-risk-premium: quoted IV runs above realised
IV_FLOOR = 0.08
IV_CAP = 0.60

# Cost stack (per leg, per side, in rupees of premium turnover)
BROKERAGE_PER_ORDER = 20.0
ORDERS_PER_BASKET = 8   # 4 entries + 4 exits
STT_SELL_RATE = 0.0010
EXCH_TXN_RATE = 0.0003503
GST_RATE = 0.18
SEBI_RATE = 0.0000010
STAMP_BUY_RATE = 0.00003

ENTRY_CUTOFF = "09:20"
EXIT_CUTOFF = "15:15"
MARKET_CLOSE_MIN = 15 * 60 + 30   # 15:30

OHLCV_1M = "data/ohlcv_1m_full/NIFTY.json"
OHLCV_1M_TAPES = "data/ohlcv_1m_tapes/NIFTY.json"
OUT_JSON = "data/strangle_backtest_v2_results.json"
CACHE_DIR = "data/strangle_bt_cache"   # filled by scripts/fetch_strangle_bt_data.py


# ----------------------------------------------------------------------------
# Option maths
# ----------------------------------------------------------------------------
def _ncdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs_price(S: float, K: float, T: float, sigma: float, kind: str, r: float = RISK_FREE) -> float:
    """Black-Scholes price of a European call ('C') or put ('P')."""
    if S <= 0 or K <= 0:
        return 0.0
    if T <= 0:
        return max(0.0, S - K) if kind == "C" else max(0.0, K - S)
    sigma = max(1e-4, sigma)
    sqrtT = math.sqrt(T)
    dp = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * sqrtT)
    dm = dp - sigma * sqrtT
    if kind == "C":
        return S * _ncdf(dp) - K * math.exp(-r * T) * _ncdf(dm)
    return K * math.exp(-r * T) * _ncdf(-dm) - S * _ncdf(-dp)


def realized_vol(closes: list[float], window: int = 20, iv_mult: float | None = None) -> float:
    """Annualised close-to-close realised vol of the last `window` sessions."""
    if len(closes) < 6:
        return 0.15
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes)) if closes[i - 1] > 0]
    r = rets[-window:]
    if len(r) < 5:
        return 0.15
    mean = sum(r) / len(r)
    var = sum((x - mean) ** 2 for x in r) / (len(r) - 1)
    mult = IV_MULT if iv_mult is None else iv_mult
    return max(IV_FLOOR, min(IV_CAP, math.sqrt(var * 252.0) * mult))


def days_to_expiry(d: date, weekly: bool = True, weekday: int = EXPIRY_WEEKDAY) -> int:
    """Calendar days from `d` to the next expiry the live engine would pick.

    Both indices in this engine use the nearest weekly contract (the live generator calls
    get_next_expiry() for NIFTY and BANKNIFTY alike), so weekly=True is the default.
    """
    if weekly:
        return (weekday - d.weekday()) % 7

    # Monthly alternative: last <weekday> of the month.
    # The roll must advance from the trade date's month, not from the expiry's month -
    # doing the latter re-derived the same (already past) expiry and produced negative DTE.
    def _last_wd(y: int, m: int) -> date:
        nxt = date(y + (m == 12), (m % 12) + 1, 1)
        last = nxt - timedelta(days=1)
        return last - timedelta(days=(last.weekday() - weekday) % 7)

    exp = _last_wd(d.year, d.month)
    if d > exp:
        exp = _last_wd(d.year + (d.month == 12), (d.month % 12) + 1)
    return (exp - d).days


def tenor(dte: int, minute_of_day: int) -> float:
    """Years to expiry at a given clock minute, shrinking through the session."""
    mins_left = max(0, MARKET_CLOSE_MIN - minute_of_day)
    intraday = mins_left / 1440.0
    if dte <= 0:
        return max(2e-5, intraday / 365.0)
    return (dte + intraday) / 365.0


def _minutes(t_str: str) -> int:
    try:
        return int(t_str[:2]) * 60 + int(t_str[3:5])
    except Exception:
        return 9 * 60 + 20


def _ceil_step(x: float, step: float) -> float:
    return math.ceil(x / step - 1e-9) * step


def _floor_step(x: float, step: float) -> float:
    return math.floor(x / step + 1e-9) * step


# ----------------------------------------------------------------------------
# Basket simulation core
# ----------------------------------------------------------------------------
def _costs(sold_in_pts: float, sold_out_pts: float, hdg_in_pts: float, hdg_out_pts: float, lot: int) -> dict:
    """Indian F&O cost stack for one 4-leg basket (all figures in rupees)."""
    sell_turnover = (sold_in_pts + hdg_out_pts) * lot
    buy_turnover = (hdg_in_pts + sold_out_pts) * lot
    turnover = sell_turnover + buy_turnover

    brokerage = BROKERAGE_PER_ORDER * ORDERS_PER_BASKET
    stt = STT_SELL_RATE * sell_turnover
    txn = EXCH_TXN_RATE * turnover
    gst = GST_RATE * (brokerage + txn)
    sebi = SEBI_RATE * turnover
    stamp = STAMP_BUY_RATE * buy_turnover
    total = brokerage + stt + txn + gst + sebi + stamp
    return {
        "brokerage": round(brokerage, 2),
        "stt": round(stt, 2),
        "exchange": round(txn, 2),
        "gst": round(gst, 2),
        "sebi_stamp": round(sebi + stamp, 2),
        "total": round(total, 2),
    }


def _build_legs(S0: float, symbol: str, cfg: dict, iv: float, T0: float, skew: float = 0.0):
    step = cfg["step"]
    call_otm = cfg["otm"] + max(0.0, skew)
    put_otm = cfg["otm"] + max(0.0, -skew)
    cK = _ceil_step(S0 * (1 + call_otm), step)
    pK = _floor_step(S0 * (1 - put_otm), step)
    chK = _ceil_step(S0 * (1 + cfg["hedge"] + max(0.0, skew)), step)
    phK = _floor_step(S0 * (1 - cfg["hedge"] - max(0.0, -skew)), step)

    cE = max(cfg["prem_floor"], bs_price(S0, cK, T0, iv, "C"))
    pE = max(cfg["prem_floor"], bs_price(S0, pK, T0, iv, "P"))
    chE = max(0.05, bs_price(S0, chK, T0, iv, "C"))
    phE = max(0.05, bs_price(S0, phK, T0, iv, "P"))

    return dict(cK=cK, pK=pK, chK=chK, phK=phK, cE=cE, pE=pE, chE=chE, phE=phE)


def _settle(trade: dict, cfg: dict, sold_in: float, sold_out: float,
            sold_sl_pts: float, hdg_in: float, hdg_out: float) -> dict:
    lot = cfg["lot"]
    slip_cost = 8 * cfg["slip"] * lot          # 4 legs, entry + exit, all filled worse

    gross = (sold_in - sold_out) * lot + (hdg_out - hdg_in) * lot
    costs = _costs(sold_in, sold_out, hdg_in, hdg_out, lot)
    net = gross - costs["total"] - slip_cost

    trade.update({
        "sold_in": round(sold_in, 2),
        "sold_out": round(sold_out, 2),
        "sl_points": round(sold_sl_pts, 2),
        "hedge_in": round(hdg_in, 2),
        "hedge_out": round(hdg_out, 2),
        "gross_pnl": round(gross, 2),
        "costs": costs,
        "slippage": round(slip_cost, 2),
        "net_pnl": round(net, 2),
        "roi_pct": round(net / cfg["margin"] * 100, 2),
        "is_win": net > 0,
    })
    return trade


def simulate_intraday(date_str: str, bars: list[dict], symbol: str, iv: float,
                      dte: int, cfg: dict, wing_at_stop: bool = False) -> dict | None:
    """Bar-by-bar simulation on a real intraday path."""
    entry_idx = None
    for i, b in enumerate(bars):
        if b["t"] >= ENTRY_CUTOFF:
            entry_idx = i
            break
    if entry_idx is None or entry_idx >= len(bars) - 2:
        return None

    exit_idx = None
    for i in range(len(bars) - 1, entry_idx, -1):
        if bars[i]["t"] <= EXIT_CUTOFF:
            exit_idx = i
            break
    if exit_idx is None:
        return None

    ebar = bars[entry_idx]
    S0 = ebar["o"] if ebar["o"] > 0 else ebar["c"]
    T0 = tenor(dte, _minutes(ebar["t"]))

    # Replicate the live engine's 09:15-09:19 momentum skew off the real tape.
    skew = 0.0
    if entry_idx >= 1:
        op_0915 = bars[0]["o"]
        c_0919 = bars[entry_idx - 1]["c"]
        if op_0915 > 0:
            mom_pct = (c_0919 - op_0915) / op_0915 * 100.0
            if mom_pct > SKEW_THRESHOLD_PCT:
                skew = SKEW_SHIFT
            elif mom_pct < -SKEW_THRESHOLD_PCT:
                skew = -SKEW_SHIFT
    legs = _build_legs(S0, symbol, cfg, iv, T0, skew=skew)

    sl_c = legs["cE"] * (1 + cfg["sl"])
    sl_p = legs["pE"] * (1 + cfg["sl"])

    # Stop regime. "leg" = the engine's 25% per-leg stop; "basket" = only the combined
    # 35% rule on total sold premium; "none" = hold both shorts to the 15:15 square-off
    # (what the iron-condor plan implies: let the inner strikes dry up).
    mode = cfg.get("stop_mode", "leg")
    basket_sl = (legs["cE"] + legs["pE"]) * cfg.get("basket_mult", 1.35)

    call_live, put_live = True, True
    call_exit = put_exit = None
    call_time = put_time = None
    wing_c_at_stop = wing_p_at_stop = None

    max_up = max_dn = 0.0

    for b in bars[entry_idx + 1: exit_idx + 1]:
        Tb = tenor(dte, _minutes(b["t"]))
        hi, lo, cl = b["h"], b["l"], b["c"]

        max_up = max(max_up, (hi - S0) / S0)
        max_dn = max(max_dn, (S0 - lo) / S0)

        if mode == "leg":
            if call_live:
                # A short call can only be stopped on the upside: price it at the bar high.
                if bs_price(hi, legs["cK"], Tb, iv, "C") >= sl_c:
                    call_exit, call_live, call_time = sl_c, False, b["t"]
                    if wing_at_stop:
                        wing_c_at_stop = bs_price(cl, legs["chK"], Tb, iv, "C")
            if put_live:
                if bs_price(lo, legs["pK"], Tb, iv, "P") >= sl_p:
                    put_exit, put_live, put_time = sl_p, False, b["t"]
                    if wing_at_stop:
                        wing_p_at_stop = bs_price(cl, legs["phK"], Tb, iv, "P")
        elif mode == "basket" and (call_live or put_live):
            # Combined-value stop must be read at one instant: use the bar close for both legs.
            cv = bs_price(cl, legs["cK"], Tb, iv, "C") if call_live else 0.0
            pv = bs_price(cl, legs["pK"], Tb, iv, "P") if put_live else 0.0
            if cv + pv >= basket_sl:
                if call_live:
                    call_exit, call_time = cv, b["t"]
                if put_live:
                    put_exit, put_time = pv, b["t"]
                call_live = put_live = False

    last = bars[exit_idx]
    Tl = tenor(dte, _minutes(last["t"]))
    Sx = last["c"]
    if call_live:
        call_exit = bs_price(Sx, legs["cK"], Tl, iv, "C")
    if put_live:
        put_exit = bs_price(Sx, legs["pK"], Tl, iv, "P")
    hdg_cx = wing_c_at_stop if wing_c_at_stop is not None else bs_price(Sx, legs["chK"], Tl, iv, "C")
    hdg_px = wing_p_at_stop if wing_p_at_stop is not None else bs_price(Sx, legs["phK"], Tl, iv, "P")

    trade = {
        "date": date_str,
        "symbol": symbol,
        "spot_entry": round(S0, 2),
        "spot_exit": round(Sx, 2),
        "iv_pct": round(iv * 100, 2),
        "dte": dte,
        "call_strike": legs["cK"],
        "put_strike": legs["pK"],
        "call_entry": round(legs["cE"], 2),
        "put_entry": round(legs["pE"], 2),
        "call_sl_hit": not call_live,
        "put_sl_hit": not put_live,
        "call_exit_time": call_time,
        "put_exit_time": put_time,
        "max_up_pct": round(max_up * 100, 2),
        "max_down_pct": round(max_dn * 100, 2),
        "max_adverse_pct": round(max(max_up, max_dn) * 100, 2),
        "close_move_pct": round((Sx - S0) / S0 * 100, 2),
        "skew_pct": round(skew * 100, 2),
        "path": "intraday",
    }
    return _settle(trade, cfg, legs["cE"] + legs["pE"], call_exit + put_exit, sl_c + sl_p,
                   legs["chE"] + legs["phE"], hdg_cx + hdg_px)


def simulate_daily(date_str: str, o: float, h: float, l: float, c: float, symbol: str,
                   iv: float, dte: int, cfg: dict) -> dict | None:
    """Daily-bar simulation: stops are tested against the day's extremes."""
    if o <= 0 or h <= 0 or l <= 0 or c <= 0:
        return None
    S0 = o
    T0 = tenor(dte, _minutes(ENTRY_CUTOFF))
    legs = _build_legs(S0, symbol, cfg, iv, T0)

    sl_c = legs["cE"] * (1 + cfg["sl"])
    sl_p = legs["pE"] * (1 + cfg["sl"])

    mode = cfg.get("stop_mode", "leg")
    basket_sl = (legs["cE"] + legs["pE"]) * cfg.get("basket_mult", 1.35)
    c_hi = bs_price(h, legs["cK"], T0, iv, "C")
    p_lo = bs_price(l, legs["pK"], T0, iv, "P")

    if mode == "none":
        call_hit = put_hit = False
    elif mode == "basket":
        p_at_h = bs_price(h, legs["pK"], T0, iv, "P")
        c_at_l = bs_price(l, legs["cK"], T0, iv, "C")
        hit_up = (c_hi + p_at_h) >= basket_sl
        hit_dn = (c_at_l + p_lo) >= basket_sl
        basket_hit = hit_up or hit_dn
        call_hit = put_hit = basket_hit
    else:
        call_hit = c_hi >= sl_c
        put_hit = p_lo >= sl_p

    Tl = tenor(dte, _minutes(EXIT_CUTOFF))
    if mode == "basket":
        if basket_hit:
            # Basket exit at whichever extreme caused the breach (or worst if both)
            if hit_up and not hit_dn:
                call_exit = c_hi
                put_exit = p_at_h
            elif hit_dn and not hit_up:
                call_exit = c_at_l
                put_exit = p_lo
            else:
                call_exit = max(c_hi, c_at_l)
                put_exit = max(p_at_h, p_lo)
        else:
            call_exit = bs_price(c, legs["cK"], Tl, iv, "C")
            put_exit = bs_price(c, legs["pK"], Tl, iv, "P")
    else:
        call_exit = sl_c if call_hit else bs_price(c, legs["cK"], Tl, iv, "C")
        put_exit = sl_p if put_hit else bs_price(c, legs["pK"], Tl, iv, "P")
    hdg_cx = bs_price(c, legs["chK"], Tl, iv, "C")
    hdg_px = bs_price(c, legs["phK"], Tl, iv, "P")

    trade = {
        "date": date_str,
        "symbol": symbol,
        "spot_entry": round(S0, 2),
        "spot_exit": round(c, 2),
        "iv_pct": round(iv * 100, 2),
        "dte": dte,
        "call_strike": legs["cK"],
        "put_strike": legs["pK"],
        "call_entry": round(legs["cE"], 2),
        "put_entry": round(legs["pE"], 2),
        "call_sl_hit": call_hit,
        "put_sl_hit": put_hit,
        "call_exit_time": None,
        "put_exit_time": None,
        "max_up_pct": round((h - S0) / S0 * 100, 2),
        "max_down_pct": round((S0 - l) / S0 * 100, 2),
        "max_adverse_pct": round(max((h - S0) / S0, (S0 - l) / S0) * 100, 2),
        "close_move_pct": round((c - S0) / S0 * 100, 2),
        "path": "daily",
    }
    return _settle(trade, cfg, legs["cE"] + legs["pE"], call_exit + put_exit, sl_c + sl_p,
                   legs["chE"] + legs["phE"], hdg_cx + hdg_px)


# ----------------------------------------------------------------------------
# Data loading
# ----------------------------------------------------------------------------
def load_local_1m(path: str) -> dict[str, list[dict]]:
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        candles = json.load(f).get("candles", [])
    sessions: dict[str, list[dict]] = {}
    for c in candles:
        ts = str(c[0])
        d = ts[:10]
        t = ts[11:16] if len(ts) >= 16 else ""
        sessions.setdefault(d, []).append({
            "t": t, "o": float(c[1]), "h": float(c[2]), "l": float(c[3]), "c": float(c[4]),
        })
    for d in sessions:
        sessions[d].sort(key=lambda b: b["t"])
    return sessions


_TAGS = {
    "^NSEI_1d": "NSEI_1d", "^NSEBANK_1d": "NSEBANK_1d",
    "^NSEI_5m": "NSEI_5m", "^NSEBANK_5m": "NSEBANK_5m",
}


def _load_rows(symbol: str, interval: str) -> list[dict]:
    """Cached series first (see scripts/fetch_strangle_bt_data.py), live download as fallback."""
    tag = _TAGS.get(f"{symbol}_{interval}")
    if tag:
        path = os.path.join(CACHE_DIR, f"{tag}.json")
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    rows = json.load(f).get("rows", [])
                if rows:
                    print(f"  cache: {tag} ({len(rows)} bars)")
                    return rows
            except Exception as exc:
                print(f"  [warn] cache {tag} unreadable: {exc}")

    try:
        import yfinance as yf
        kwargs = {"start": "2015-01-01"} if interval == "1d" else {"period": "60d"}
        df = yf.download(symbol, interval=interval, progress=False,
                         auto_adjust=False, threads=False, **kwargs)
    except Exception as exc:
        print(f"  [warn] {symbol} {interval} download failed: {exc}")
        return []
    if df is None or len(df) == 0:
        return []
    if getattr(df.columns, "nlevels", 1) > 1:
        df.columns = [c[0] for c in df.columns]

    rows = []
    for dt, row in df.iterrows():
        try:
            rows.append({
                "ts": str(dt),
                "o": float(row["Open"]), "h": float(row["High"]),
                "l": float(row["Low"]), "c": float(row["Close"]),
            })
        except Exception:
            continue
    print(f"  [live] {symbol} {interval}: {len(rows)} bars")
    return rows


def load_yf_intraday(symbol: str, interval: str = "5m", period: str = "60d") -> dict[str, list[dict]]:
    sessions: dict[str, list[dict]] = {}
    for r in _load_rows(symbol, interval):
        s = r["ts"]
        d, t = s[:10], s[11:16]
        sessions.setdefault(d, []).append({"t": t, "o": r["o"], "h": r["h"], "l": r["l"], "c": r["c"]})
    for d in sessions:
        sessions[d].sort(key=lambda b: b["t"])
    return sessions


def _date_closes(rows: list[dict]) -> dict[str, list[float]]:
    """date -> prior closes, for a trailing realised-vol estimate on each session."""
    out: dict[str, list[float]] = {}
    seq: list[float] = []
    for r in rows:
        out[r["date"]] = list(seq)
        seq = (seq + [r["c"]])[-40:]
    return out


def load_yf_daily(symbol: str, start: str = "2015-01-01") -> list[dict]:
    rows = [{"date": r["ts"][:10], "o": r["o"], "h": r["h"], "l": r["l"], "c": r["c"]}
            for r in _load_rows(symbol, "1d")]
    rows.sort(key=lambda r: r["date"])
    return rows


# ----------------------------------------------------------------------------
# Statistics
# ----------------------------------------------------------------------------
def wilson_ci(wins: int, total: int) -> tuple[float, float]:
    if total == 0:
        return 0.0, 0.0
    z = 1.96
    p = wins / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    spread = (z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))) / denom
    return max(0.0, centre - spread), min(1.0, centre + spread)


def max_drawdown(nets: list[float]) -> float:
    peak = equity = dd = 0.0
    for n in nets:
        equity += n
        peak = max(peak, equity)
        dd = min(dd, equity - peak)
    return round(dd, 2)


def metrics(trades: list[dict], label: str) -> dict:
    if not trades:
        return {"label": label, "sessions": 0}
    n = len(trades)
    wins = [t for t in trades if t["net_pnl"] > 0]
    losses = [t for t in trades if t["net_pnl"] <= 0]
    lo, hi = wilson_ci(len(wins), n)

    gross_win = sum(t["net_pnl"] for t in wins)
    gross_loss = abs(sum(t["net_pnl"] for t in losses)) or 1e-9
    avg_win = gross_win / len(wins) if wins else 0.0
    avg_loss = sum(t["net_pnl"] for t in losses) / len(losses) if losses else 0.0
    nets = [t["net_pnl"] for t in trades]
    total = sum(nets)

    both = sum(1 for t in trades if t["call_sl_hit"] and t["put_sl_hit"])
    one = sum(1 for t in trades if t["call_sl_hit"] != t["put_sl_hit"])
    none = n - both - one

    return {
        "label": label,
        "sessions": n,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(len(wins) / n * 100, 2),
        "win_rate_ci95": [round(lo * 100, 2), round(hi * 100, 2)],
        "profit_factor": round(gross_win / gross_loss, 2),
        "total_net_inr": round(total, 2),
        "avg_net_per_session": round(total / n, 2),
        "total_gross_inr": round(sum(t["gross_pnl"] for t in trades), 2),
        "avg_gross_per_session": round(sum(t["gross_pnl"] for t in trades) / n, 2),
        "avg_win": round(avg_win, 2),
        "avg_loss": round(avg_loss, 2),
        "expectancy_inr": round(total / n, 2),
        "best_session": round(max(nets), 2),
        "worst_session": round(min(nets), 2),
        "max_drawdown_inr": max_drawdown(nets),
        "both_stopped_pct": round(both / n * 100, 1),
        "one_stopped_pct": round(one / n * 100, 1),
        "none_stopped_pct": round(none / n * 100, 1),
        "avg_costs_inr": round(sum(t["costs"]["total"] + t["slippage"] for t in trades) / n, 2),
    }


def group_metrics(trades: list[dict], key_fn, label: str) -> list[dict]:
    groups: dict = {}
    for t in trades:
        groups.setdefault(key_fn(t), []).append(t)
    out = []
    for k in sorted(groups.keys(), key=str):
        m = metrics(groups[k], str(k))
        out.append({"bucket": k, **{kk: vv for kk, vv in m.items() if kk != "label"}})
    return out


MOVE_BUCKETS = [
    ("0.00-0.25%", 0.0, 0.25), ("0.25-0.50%", 0.25, 0.50),
    ("0.50-0.75%", 0.50, 0.75), ("0.75-1.00%", 0.75, 1.00),
    ("1.00-1.50%", 1.00, 1.50), (">1.50%", 1.50, 99.0),
]


def move_bucket(t: dict) -> str:
    m = t["max_adverse_pct"]
    for name, lo, hi in MOVE_BUCKETS:
        if lo <= m < hi:
            return name
    return ">1.50%"


# ----------------------------------------------------------------------------
# Runs
# ----------------------------------------------------------------------------
def run_intraday(sessions: dict, symbol: str, cfg: dict, daily_closes: dict, label: str,
                 max_sessions: int | None = None, iv_mult: float | None = None) -> list[dict]:
    """Simulate an intraday tape. `daily_closes` maps date -> list of prior closes for IV."""
    trades = []
    dates = sorted(sessions.keys())
    if max_sessions:
        dates = dates[-max_sessions:]

    for d in dates:
        bars = sessions[d]
        if len(bars) < 20 or not any(b["t"] >= ENTRY_CUTOFF for b in bars):
            continue
        closes = daily_closes.get(d, [])
        iv = realized_vol(closes, iv_mult=iv_mult) if len(closes) >= 6 else 0.15
        try:
            dt = datetime.strptime(d, "%Y-%m-%d").date()
        except Exception:
            continue
        dte = days_to_expiry(dt, cfg["weekly"], cfg.get("expiry_day", EXPIRY_WEEKDAY))
        tr = simulate_intraday(d, bars, symbol, iv, dte, cfg)
        if tr:
            trades.append(tr)
    return trades


def run_daily(rows: list[dict], symbol: str, cfg: dict, label: str,
              iv_mult: float | None = None) -> list[dict]:
    trades = []
    closes: list[float] = []
    for r in rows:
        d = r["date"]
        try:
            dt = datetime.strptime(d, "%Y-%m-%d").date()
        except Exception:
            closes.append(r["c"])
            continue
        if len(closes) >= 6:
            iv = realized_vol(closes, iv_mult=iv_mult)
            dte = days_to_expiry(dt, cfg["weekly"], cfg.get("expiry_day", EXPIRY_WEEKDAY))
            tr = simulate_daily(d, r["o"], r["h"], r["l"], r["c"], symbol, iv, dte, cfg)
            if tr:
                trades.append(tr)
        closes.append(r["c"])
    return trades


def fmt_table(rows: list[dict], headers: list[str], keys: list[str]) -> str:
    widths = [len(h) for h in headers]
    body = []
    for r in rows:
        cells = [str(r.get(k, "")) for k in keys]
        body.append(cells)
        widths = [max(w, len(c)) for w, c in zip(widths, cells)]
    line = " | ".join(h.ljust(w) for h, w in zip(headers, widths))
    out = [line, "-" * len(line)]
    for cells in body:
        out.append(" | ".join(c.ljust(w) for c, w in zip(cells, widths)))
    return "\n".join(out)


def main() -> int:
    offline = "--no-net" in sys.argv
    for arg in sys.argv:
        if arg.startswith("--expiry-day="):
            ed = int(arg.split("=", 1)[1])
            for k in CFG:
                CFG[k]["expiry_day"] = ed
            print(f"[cfg] expiry weekday overridden to {ed} (0=Mon)")
    os.makedirs("data", exist_ok=True)

    print("=" * 96)
    print("09:20 AM SYSTEMATIC STRANGLE (THETA HARVESTER) - CORRECTED BACKTEST")
    print("=" * 96)

    all_trades: dict[str, list[dict]] = {}
    daily_n: list[dict] = []
    daily_b: list[dict] = []

    # ---- 0. Daily bars first: they supply realised vol + expiry context ----
    if not offline:
        print("\n[1/4] Daily bars 2015-2026 (^NSEI, ^NSEBANK)...")
        daily_n = load_yf_daily("^NSEI")
        daily_b = load_yf_daily("^NSEBANK")
        print(f"      NIFTY {len(daily_n)} bars, BANKNIFTY {len(daily_b)} bars")

    close_n = _date_closes(daily_n)
    close_b = _date_closes(daily_b)

    # ---- 2. Local 1-minute NIFTY tape (exact intrabar path) -----------------
    nifty_1m = load_local_1m(OHLCV_1M)
    oct_1m = load_local_1m(OHLCV_1M_TAPES)
    if oct_1m:
        nifty_1m.update(oct_1m)   # fills the Sep 30 -> yfinance window gap

    if nifty_1m:
        print(f"\n[2/4] NIFTY 1-minute tape: {len(nifty_1m)} sessions "
              f"({min(nifty_1m)} -> {max(nifty_1m)})")
        t1 = run_intraday(nifty_1m, "NIFTY", CFG["NIFTY"], close_n, "NIFTY 1m")
        all_trades["nifty_1m"] = t1
        print(f"      {len(t1)} simulated sessions")

    # ---- 3. yfinance 5m, 60 sessions, both indices --------------------------
    if not offline:
        print("\n[3/4] Downloading 60d of 5-minute tape (^NSEI, ^NSEBANK)...")
        for sym, key, yf_sym, closes in [("NIFTY", "nifty_5m", "^NSEI", close_n),
                                         ("BANKNIFTY", "bank_5m", "^NSEBANK", close_b)]:
            sess = load_yf_intraday(yf_sym)
            if not sess:
                continue
            t = run_intraday(sess, sym, CFG[sym], closes, f"{sym} 5m")
            all_trades[key] = t
            print(f"      {sym}: {len(sess)} sessions on tape -> {len(t)} simulated")

        # ---- 4. Long daily history, both indices ---------------------------
        print("\n[4/4] Daily simulation 2015-2026...")
        if daily_n:
            t = run_daily(daily_n, "NIFTY", CFG["NIFTY"], "NIFTY daily")
            all_trades["nifty_daily"] = t
            print(f"      NIFTY: {len(daily_n)} sessions -> {len(t)} simulated")
        if daily_b:
            t = run_daily(daily_b, "BANKNIFTY", CFG["BANKNIFTY"], "BANKNIFTY daily")
            all_trades["bank_daily"] = t
            print(f"      BANKNIFTY: {len(daily_b)} sessions -> {len(t)} simulated")

    # ---- Report ------------------------------------------------------------
    print("\nResults\n")

    board = []
    for key, label in [
        ("nifty_1m", "NIFTY 1m tape (exact path)"),
        ("nifty_5m", "NIFTY 5m tape (exact path)"),
        ("bank_5m", "BANKNIFTY 5m tape (exact path)"),
        ("nifty_daily", "NIFTY daily 2015-2026"),
        ("bank_daily", "BANKNIFTY daily 2015-2026"),
    ]:
        if all_trades.get(key):
            m = metrics(all_trades[key], label)
            board.append({
                "Dataset": label, "Sessions": m["sessions"], "Win %": m["win_rate_pct"],
                "CI95": f'{m["win_rate_ci95"][0]}-{m["win_rate_ci95"][1]}',
                "Gross": m["avg_gross_per_session"], "Costs": -m["avg_costs_inr"],
                "Net": m["avg_net_per_session"], "PF": m["profit_factor"],
                "Total": m["total_net_inr"],
            })

    combined_daily = all_trades.get("nifty_daily", []) + all_trades.get("bank_daily", [])
    combined_intraday = all_trades.get("nifty_1m", []) + all_trades.get("nifty_5m", []) + all_trades.get("bank_5m", [])
    combined_all = combined_daily + combined_intraday

    for label, tr in [("ALL DATASETS", combined_all),
                      ("All daily (2015-2026)", combined_daily),
                      ("All intraday (exact path)", combined_intraday)]:
        if tr:
            m = metrics(tr, label)
            board.append({
                "Dataset": label, "Sessions": m["sessions"], "Win %": m["win_rate_pct"],
                "CI95": f'{m["win_rate_ci95"][0]}-{m["win_rate_ci95"][1]}',
                "Gross": m["avg_gross_per_session"], "Costs": -m["avg_costs_inr"],
                "Net": m["avg_net_per_session"], "PF": m["profit_factor"],
                "Total": m["total_net_inr"],
            })

    print(fmt_table(board,
                    ["Dataset", "Sessions", "Win %", "CI95", "Gross/sess", "Costs/sess", "Net/sess", "PF", "Total"],
                    ["Dataset", "Sessions", "Win %", "CI95", "Gross", "Costs", "Net", "PF", "Total"]))
    print("Gross = 4-leg price P&L only. Costs = brokerage + STT + exchange + GST + stamp + slippage.")

    # Yearly, on the daily sample
    yearly = group_metrics(combined_daily, lambda t: t["date"][:4], "year")
    if yearly:
        print("\nYEAR BY YEAR (daily sample, both indices)")
        print(fmt_table(yearly, ["Year", "Sess", "Win %", "PF", "Avg", "Total"],
                        ["bucket", "sessions", "win_rate_pct", "profit_factor",
                         "avg_net_per_session", "total_net_inr"]))

    # Move buckets
    buckets = group_metrics(combined_all, move_bucket, "move")
    if buckets:
        print("\nBY MAX INTRADAY ADVERSE MOVE (all datasets)")
        print(fmt_table(buckets, ["Move", "Sess", "Win %", "PF", "Avg", "Both stopped %"],
                        ["bucket", "sessions", "win_rate_pct", "profit_factor",
                         "avg_net_per_session", "both_stopped_pct"]))

    # DTE buckets - the 0DTE effect
    dte_b = group_metrics(combined_all, lambda t: f'{min(t["dte"], 7)}d', "dte")
    if dte_b:
        print("\nBY DAYS TO EXPIRY (all datasets)")
        print(fmt_table(dte_b, ["DTE", "Sess", "Win %", "Avg", "PF"],
                        ["bucket", "sessions", "win_rate_pct", "avg_net_per_session", "profit_factor"]))

    # IV regime
    def iv_bucket(t):
        iv = t["iv_pct"]
        if iv < 12:
            return "<12%"
        if iv < 16:
            return "12-16%"
        if iv < 22:
            return "16-22%"
        return ">22%"

    iv_b = group_metrics(combined_all, iv_bucket, "iv")
    if iv_b:
        print("\nBY VOLATILITY REGIME (all datasets)")
        print(fmt_table(iv_b, ["IV", "Sess", "Win %", "Avg", "PF"],
                        ["bucket", "sessions", "win_rate_pct", "avg_net_per_session", "profit_factor"]))

    # ---- Sensitivity grid (does any parameter set rescue it?) --------------
    print("\nPARAMETER SENSITIVITY (daily sample, both indices)")
    grid = []
    if combined_daily:
        for ivm in (1.0, 1.3, 1.6):
            for sl in (0.25, 0.35, 0.50):
                for otm in (0.010, 0.015):
                    cfg_n = dict(CFG["NIFTY"], sl=sl, otm=otm, hedge=max(0.025, otm * 2.5))
                    cfg_b = dict(CFG["BANKNIFTY"], sl=sl, otm=otm, hedge=max(0.028, otm * 2.5))
                    tr = run_daily(daily_n, "NIFTY", cfg_n, "sens", iv_mult=ivm) if daily_n else []
                    if daily_b:
                        tr += run_daily(daily_b, "BANKNIFTY", cfg_b, "sens", iv_mult=ivm)
                    m = metrics(tr, "sens")
                    grid.append({
                        "iv_mult": ivm, "sl_pct": int(sl * 100), "otm_pct": round(otm * 100, 1),
                        "sessions": m["sessions"], "win_rate_pct": m["win_rate_pct"],
                        "gross_per_session": m["avg_gross_per_session"],
                        "net_per_session": m["avg_net_per_session"],
                        "pf": m["profit_factor"], "total": m["total_net_inr"],
                    })
        print(fmt_table(grid, ["IVx", "SL %", "OTM %", "Sess", "Win %", "Gross", "Net", "PF"],
                        ["iv_mult", "sl_pct", "otm_pct", "sessions", "win_rate_pct",
                         "gross_per_session", "net_per_session", "pf"]))

    # ---- Persist -----------------------------------------------------------
    payload = {
        "generatedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S IST"),
        "engine": "09:20 AM Systematic Strangle (Theta Harvester) - corrected backtest v2",
        "model": {
            "pricing": "Black-Scholes, IV = 20d realised vol x 1.15, real days-to-expiry",
            "stop_detection": "bar extreme (high for call, low for put), not bar close",
            "entry": "first bar at/after 09:20, price = that bar's open",
            "exit": "last bar at/before 15:15 close",
            "costs": {
                "brokerage_per_order": BROKERAGE_PER_ORDER, "orders_per_basket": ORDERS_PER_BASKET,
                "stt_sell": STT_SELL_RATE, "exchange": EXCH_TXN_RATE, "gst": GST_RATE,
                "stamp_buy": STAMP_BUY_RATE, "slippage_points": {k: v["slip"] for k, v in CFG.items()},
            },
            "iv_multiplier": IV_MULT,
        },
        "datasets": {k: metrics(v, k) for k, v in all_trades.items() if v},
        "combined": {
            "all": metrics(combined_all, "all"),
            "daily": metrics(combined_daily, "daily"),
            "intraday": metrics(combined_intraday, "intraday"),
        },
        "yearly": yearly,
        "by_move_bucket": buckets,
        "by_dte": dte_b,
        "by_iv_regime": iv_b,
        "sensitivity": grid,
        "legacy_claims_for_contrast": {
            "note": "Numbers produced by the legacy scripts that this engine replaces.",
            "strangle_4year_comprehensive_audit.json": {
                "sessions": 1450, "win_rate_pct": 81.59, "avg_daily_pnl_inr": 2585.78,
            },
            "backtest_strangle_deep_dive_results.json": "in-sample + OOS runs on a fixed-% premium model",
        },
    }

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    print(f"\nWritten: {OUT_JSON}")

    m_all = payload["combined"]["all"]
    print("\n" + "=" * 96)
    print(f"CORRECTED VERDICT: {m_all['sessions']} sessions, win rate {m_all['win_rate_pct']}% "
          f"[{m_all['win_rate_ci95'][0]}-{m_all['win_rate_ci95'][1]}], "
          f"PF {m_all['profit_factor']}, avg {m_all['avg_net_per_session']:+.0f}/session")
    print("=" * 96)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
