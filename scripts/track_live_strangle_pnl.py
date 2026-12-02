"""
scripts/track_live_strangle_pnl.py
-----------------------------------
Automated Live Paper Trade Tracker for 09:20 AM Strangle Engine.
Tracks real-time prices, MTM P&L throughout the session, and locks in the final 15:15 PM result.
Dynamically calculates strikes from 09:20 AM live Spot, automatically archives daily results,
and synchronizes with data/options/live_strangle_tracker.json and live_strangle_calls.json.
"""

import os
import sys
import json
import math
from datetime import datetime, time, timezone

# Ensure options_helper can be imported
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import options_helper as oh

sys.stdout.reconfigure(encoding='utf-8')

DATA_DIR = 'data/options'
TRACKER_FILE = os.path.join(DATA_DIR, 'live_strangle_tracker.json')
HISTORY_FILE = os.path.join(DATA_DIR, 'strangle_history.json')

def archive_past_session(prev_tr):
    """Archives a completed day session to strangle_history.json."""
    if not prev_tr or not prev_tr.get('date'):
        return
    prev_date = prev_tr['date']
    combined_pnl = float(prev_tr.get('combinedPnl', 0.0))
    nifty_pnl = float(prev_tr.get('nifty', {}).get('netPnl', 0.0))
    bn_pnl = float(prev_tr.get('bankNifty', {}).get('netPnl', 0.0))
    total_margin = 92500 + 107000
    roi_pct = round((combined_pnl / total_margin) * 100, 2) if total_margin > 0 else 0.0

    n_c_strk = prev_tr.get('nifty', {}).get('callLeg', {}).get('strike', '---')
    n_p_strk = prev_tr.get('nifty', {}).get('putLeg', {}).get('strike', '---')
    b_c_strk = prev_tr.get('bankNifty', {}).get('callLeg', {}).get('strike', '---')
    b_p_strk = prev_tr.get('bankNifty', {}).get('putLeg', {}).get('strike', '---')

    try:
        dt = datetime.strptime(prev_date, '%Y-%m-%d')
        day_name = dt.strftime('%A')
    except Exception:
        day_name = 'Weekday'

    # Extract or preserve all 4 legs for Nifty and BankNifty
    def extract_symbol_legs(sym_key, sym_name):
        obj = prev_tr.get(sym_key, {})
        # NOTE: this used to reference an undefined `tv_code`, which raised NameError the
        # moment a surviving hedge leg was archived - so the session was never written to
        # strangle_history.json (and the whole archive call aborted mid-way).
        tv_sym = 'BANKNIFTY' if 'BANK' in str(sym_name).upper() else 'NIFTY'
        c_leg = obj.get('callLeg', {})
        p_leg = obj.get('putLeg', {})
        c_hdg = obj.get('callHedge', {})
        p_hdg = obj.get('putHedge', {})
        parts = prev_date.split('-')
        yy = parts[0][2:] if len(parts) >= 3 else '26'
        mm = parts[1] if len(parts) >= 3 else '11'
        dd = parts[2] if len(parts) >= 3 else '17'
        return [
            {
                "legNumber": "Leg 1",
                "type": "SELL_CALL",
                "name": f"{c_leg.get('strike')} CE",
                "strike": c_leg.get('strike'),
                "entryPrem": float(c_leg.get('entryPrem') or 0.0),
                "exitPrem": float(c_leg.get('exitPrice') or c_leg.get('currentPrem') or 0.0),
                "stopLoss": float(c_leg.get('sl') or 0.0),
                "slHit": bool(c_leg.get('slHit')),
                "pnl": float(c_leg.get('pnl') or 0.0),
                "status": "SL HIT (+25%)" if c_leg.get('slHit') else "DECAYED (WIN)",
                "chartUrl": f"https://in.tradingview.com/chart/?symbol=NSE:{sym_name}{yy}{mm}{dd}C{c_leg.get('strike')}"
            },
            {
                "legNumber": "Leg 2",
                "type": "SELL_PUT",
                "name": f"{p_leg.get('strike')} PE",
                "strike": p_leg.get('strike'),
                "entryPrem": float(p_leg.get('entryPrem') or 0.0),
                "exitPrem": float(p_leg.get('exitPrice') or p_leg.get('currentPrem') or 0.0),
                "stopLoss": float(p_leg.get('sl') or 0.0),
                "slHit": bool(p_leg.get('slHit')),
                "pnl": float(p_leg.get('pnl') or 0.0),
                "status": "SL HIT (+25%)" if p_leg.get('slHit') else "DECAYED (WIN)",
                "chartUrl": f"https://in.tradingview.com/chart/?symbol=NSE:{sym_name}{yy}{mm}{dd}P{p_leg.get('strike')}"
            },
            {
                "legNumber": "Leg 3 (Hedge)",
                "type": "BUY_CALL_HEDGE",
                "name": f"{c_hdg.get('strike')} CE",
                "strike": c_hdg.get('strike'),
                "entryPrem": float(c_hdg.get('entryPrem') or c_hdg.get('prem') or 0.0),
                "exitPrem": float(c_hdg.get('currentPrem') or 0.0),
                "stopLoss": None,
                "slHit": False,
                "pnl": float(c_hdg.get('pnl') or 0.0),
                "status": "HEDGE DRAG" if float(c_hdg.get('pnl') or 0.0) <= 0 else "HEDGE GAIN",
                "chartUrl": f"https://in.tradingview.com/chart/?symbol=NSE%3A{tv_sym}&interval=5"
            },
            {
                "legNumber": "Leg 4 (Hedge)",
                "type": "BUY_PUT_HEDGE",
                "name": f"{p_hdg.get('strike')} PE",
                "strike": p_hdg.get('strike'),
                "entryPrem": float(p_hdg.get('entryPrem') or p_hdg.get('prem') or 0.0),
                "exitPrem": float(p_hdg.get('currentPrem') or 0.0),
                "stopLoss": None,
                "slHit": False,
                "pnl": float(p_hdg.get('pnl') or 0.0),
                "status": "HEDGE DRAG" if float(p_hdg.get('pnl') or 0.0) <= 0 else "HEDGE GAIN",
                "chartUrl": f"https://in.tradingview.com/chart/?symbol=NSE%3A{tv_sym}&interval=5"
            }
        ]

    record = {
        "date": prev_date,
        "day": day_name,
        "niftyPnl": round(nifty_pnl, 2),
        "bankNiftyPnl": round(bn_pnl, 2),
        "combinedPnl": round(combined_pnl, 2),
        "roiPct": roi_pct,
        "status": "WIN" if combined_pnl >= 0 else "LOSS",
        "niftyStrikes": f"{n_c_strk} CE / {n_p_strk} PE",
        "bankNiftyStrikes": f"{b_c_strk} CE / {b_p_strk} PE",
        "niftyLegs": extract_symbol_legs('nifty', 'NIFTY'),
        "bankNiftyLegs": extract_symbol_legs('bankNifty', 'BANKNIFTY')
    }

    history = []
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
                history = json.load(f)
        except Exception:
            history = []

    # Check if record for this date already exists
    existing = False
    for i, h in enumerate(history):
        if h.get('date') == prev_date:
            history[i] = record
            existing = True
            break
    if not existing:
        history.append(record)

    # Sort by date ascending
    try:
        history.sort(key=lambda x: x.get('date', ''))
    except Exception:
        pass

    with open(HISTORY_FILE, 'w', encoding='utf-8') as f:
        json.dump(history, f, indent=2)
    print(f"[Tracker] Successfully archived session {prev_date} with P&L: ₹{combined_pnl:+,.2f} to {HISTORY_FILE}")

def init_fresh_tracker(today_str, master=None):
    """Initializes a new daily tracker structure with dynamic expiry."""
    if master is None:
        master = oh.load_master()

    nf_date, nf_master_exp, nf_disp_exp, nf_code = oh.get_next_expiry('NIFTY', master)
    bn_date, bn_master_exp, bn_disp_exp, bn_code = oh.get_next_expiry('BANKNIFTY', master)

    return {
        "date": today_str,
        "status": "ARMED_FOR_0920_ENTRY",
        "isLocked": False,
        "entryTime": "09:20:00 IST",
        "exitTime": "15:15:00 IST",
        "lastUpdated": datetime.now().strftime('%Y-%m-%d %H:%M:%S IST'),
        "nifty": {
            "symbol": "NIFTY",
            "expiry": nf_disp_exp,
            "expiryCode": nf_code,
            "masterExpiry": nf_master_exp,
            "lotSize": 65,
            "marginRequired": "₹92,500",
            "entrySpot": 0.0,
            "currentSpot": 0.0,
            "callLeg": {"strike": 0, "token": None, "brokerSymbol": "", "entryPrem": 0.0, "currentPrem": 0.0, "sl": 0.0, "slHit": False, "pnl": 0.0},
            "putLeg":  {"strike": 0, "token": None, "brokerSymbol": "", "entryPrem": 0.0, "currentPrem": 0.0, "sl": 0.0, "slHit": False, "pnl": 0.0},
            "callHedge": {"strike": 0, "token": None, "brokerSymbol": "", "entryPrem": 0.0, "currentPrem": 0.0, "prem": 0.0, "pnl": 0.0},
            "putHedge":  {"strike": 0, "token": None, "brokerSymbol": "", "entryPrem": 0.0, "currentPrem": 0.0, "prem": 0.0, "pnl": 0.0},
            "netPnl": 0.0,
            "netPoints": 0.0,
            "roiPct": 0.0,
            "status": "ARMED"
        },
        "bankNifty": {
            "symbol": "BANKNIFTY",
            "expiry": bn_disp_exp,
            "expiryCode": bn_code,
            "masterExpiry": bn_master_exp,
            "lotSize": 30,
            "marginRequired": "₹1,07,000",
            "entrySpot": 0.0,
            "currentSpot": 0.0,
            "callLeg": {"strike": 0, "token": None, "brokerSymbol": "", "entryPrem": 0.0, "currentPrem": 0.0, "sl": 0.0, "slHit": False, "pnl": 0.0},
            "putLeg":  {"strike": 0, "token": None, "brokerSymbol": "", "entryPrem": 0.0, "currentPrem": 0.0, "sl": 0.0, "slHit": False, "pnl": 0.0},
            "callHedge": {"strike": 0, "token": None, "brokerSymbol": "", "entryPrem": 0.0, "currentPrem": 0.0, "prem": 0.0, "pnl": 0.0},
            "putHedge":  {"strike": 0, "token": None, "brokerSymbol": "", "entryPrem": 0.0, "currentPrem": 0.0, "prem": 0.0, "pnl": 0.0},
            "netPnl": 0.0,
            "netPoints": 0.0,
            "roiPct": 0.0,
            "status": "ARMED"
        },
        "combinedPnl": 0.0,
        "combinedRoiPct": 0.0,
        "dailySummary": "Pre-Market Armed: Exact strikes and entry premiums lock at 09:20 AM IST based on live spot."
    }

def update_tracker():
    os.makedirs(DATA_DIR, exist_ok=True)
    today_str = datetime.now().strftime('%Y-%m-%d')
    now = datetime.now()
    now_time = now.time()
    t_entry = time(9, 20)
    t_exit = time(15, 15)

    master = oh.load_master()
    tracker = None

    # 1. Load existing tracker or handle date rollover
    if os.path.exists(TRACKER_FILE):
        try:
            with open(TRACKER_FILE, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
                if loaded.get('date') == today_str:
                    tracker = loaded
                else:
                    # Archive previous day session
                    archive_past_session(loaded)
        except Exception as e:
            print(f"[Tracker] Error reading {TRACKER_FILE}: {e}", file=sys.stderr)

    # Check for NSE Market Holiday or Weekend
    is_holiday, holiday_reason = oh.is_market_holiday()
    if is_holiday:
        print(f"[Tracker] 🌴 Market Holiday / Non-Trading Day: {holiday_reason}. Writing None.")
        holiday_tracker = {
            "date": today_str,
            "status": "MARKET_HOLIDAY",
            "isHoliday": True,
            "holidayReason": holiday_reason,
            "dailySummary": f"None — Market Holiday: {holiday_reason}. Strangle Engine Inactive.",
            "isLocked": False,
            "combinedPnl": 0.0,
            "combinedRoiPct": 0.0,
            "lastUpdated": datetime.now().strftime('%Y-%m-%d %H:%M:%S IST')
        }
        with open(TRACKER_FILE, 'w', encoding='utf-8') as f:
            json.dump(holiday_tracker, f, indent=2)
        return

    if tracker is None:
        tracker = init_fresh_tracker(today_str, master)

    # 2. Collect tokens needed for quote query
    tokens_to_fetch = set()
    # Always include current spot tokens
    spot_tokens = ['99926000', '99926009']

    # If legs already resolved, add them
    for idx_key in ['nifty', 'bankNifty']:
        for leg_key in ['callLeg', 'putLeg', 'callHedge', 'putHedge']:
            t = tracker[idx_key].get(leg_key, {}).get('token')
            if t:
                tokens_to_fetch.add(str(t))

    # Fetch quotes
    quotes = oh.fetch_live_quotes(list(tokens_to_fetch), spot_tokens)

    # Resolve latest spots
    nf_spot = tracker["nifty"]["currentSpot"] or 25230.0
    bn_spot = tracker["bankNifty"]["currentSpot"] or 61400.0

    if quotes:
        if '99926000' in quotes and quotes['99926000'].get('ltp'):
            nf_spot = float(quotes['99926000']['ltp'])
        if '99926009' in quotes and quotes['99926009'].get('ltp'):
            bn_spot = float(quotes['99926009']['ltp'])

    tracker["nifty"]["currentSpot"] = round(nf_spot, 2)
    tracker["bankNifty"]["currentSpot"] = round(bn_spot, 2)
    tracker["lastUpdated"] = datetime.now().strftime('%Y-%m-%d %H:%M:%S IST')

    # Determine session phase
    is_pre_market = now_time < t_entry
    is_live = t_entry <= now_time < t_exit
    is_closed = now_time >= t_exit

    # 3. Handle 09:20 Entry Lock
    # IMMUTABILITY RULE: Once locked for today's date with valid strikes, NEVER recalculate or overwrite strikes mid-day!
    has_today_strikes = bool(
        tracker.get('date') == today_str and
        tracker.get('nifty', {}).get('callLeg', {}).get('strike') and
        tracker.get('nifty', {}).get('putLeg', {}).get('strike') and
        tracker.get('nifty', {}).get('entrySpot')
    )
    if has_today_strikes:
        is_locked = True
        tracker['isLocked'] = True
    else:
        is_locked = tracker.get('isLocked', False)

    if (is_live or is_closed) and not is_locked:
        # Determine 09:20 AM Entry Spot from live quotes / market open
        # The strategy enters at 09:20, so the entry must be the 09:20 price, not the 09:15
        # day-open (the old code used the day open, which mis-priced every strike/premium).
        entry_nf_spot, entry_bn_spot = oh.fetch_0920_spot(today_str)
        if not entry_nf_spot or entry_nf_spot <= 0:
            entry_nf_spot = nf_spot
        if not entry_bn_spot or entry_bn_spot <= 0:
            entry_bn_spot = bn_spot

        print(f"[Tracker] 🔒 Locking 09:20 AM entry at Spot Nifty={entry_nf_spot}, BankNifty={entry_bn_spot}...")
        tracker["nifty"]["entrySpot"] = round(entry_nf_spot, 2)
        tracker["bankNifty"]["entrySpot"] = round(entry_bn_spot, 2)

        # Inspect 09:15-09:19 opening candle momentum to detect runaway expansion vs consolidation
        mom_info = oh.fetch_0920_opening_momentum(today_str)
        nf_skew = mom_info.get('nifty', {}).get('skew_pct', 0.0)
        bn_skew = mom_info.get('bankNifty', {}).get('skew_pct', 0.0)

        # Calculate dynamic strikes from 09:20 spot with asymmetric skew
        nf_st = oh.compute_dynamic_strikes('NIFTY', entry_nf_spot, skew_pct=nf_skew)
        bn_st = oh.compute_dynamic_strikes('BANKNIFTY', entry_bn_spot, skew_pct=bn_skew)

        nf_m_exp = tracker["nifty"].get('masterExpiry', '23NOV2026')
        bn_m_exp = tracker["bankNifty"].get('masterExpiry', '23NOV2026')
        nf_code = tracker["nifty"].get('expiryCode', '23NOV')
        bn_code = tracker["bankNifty"].get('expiryCode', '23NOV')

        # Find contracts
        c_nc = oh.find_contract(master, 'NIFTY', nf_m_exp, nf_st['callSellStrike'], 'CE')
        c_np = oh.find_contract(master, 'NIFTY', nf_m_exp, nf_st['putSellStrike'], 'PE')
        c_nch = oh.find_contract(master, 'NIFTY', nf_m_exp, nf_st['callHedgeStrike'], 'CE')
        c_nph = oh.find_contract(master, 'NIFTY', nf_m_exp, nf_st['putHedgeStrike'], 'PE')

        c_bc = oh.find_contract(master, 'BANKNIFTY', bn_m_exp, bn_st['callSellStrike'], 'CE')
        c_bp = oh.find_contract(master, 'BANKNIFTY', bn_m_exp, bn_st['putSellStrike'], 'PE')
        c_bch = oh.find_contract(master, 'BANKNIFTY', bn_m_exp, bn_st['callHedgeStrike'], 'CE')
        c_bph = oh.find_contract(master, 'BANKNIFTY', bn_m_exp, bn_st['putHedgeStrike'], 'PE')

        # Collect fresh tokens to quote
        fresh_tokens = []
        for c in [c_nc, c_np, c_nch, c_nph, c_bc, c_bp, c_bch, c_bph]:
            if c and c.get('token'):
                fresh_tokens.append(c['token'])

        fresh_quotes = oh.fetch_live_quotes(fresh_tokens, spot_tokens)
        quotes.update(fresh_quotes)

        # Helper to get price: prioritizes today's real open / ltp from Angel One
        def get_price(c_obj):
            if not c_obj or not c_obj.get('token'):
                return 0.0
            tok = str(c_obj['token'])
            if tok in quotes:
                q = quotes[tok]
                # LTP first: the day `open` of an option is a 09:15 print, not the 09:20 fill.
                ltp = float(q.get('ltp') or 0.0)
                if ltp > 0:
                    return ltp
                open_p = float(q.get('open') or 0.0)
                if open_p > 0:
                    return open_p
                if float(q.get('close') or 0.0) > 0:
                    return float(q['close'])
            return 0.0

        def get_ltp(c_obj, fallback_p):
            if not c_obj or not c_obj.get('token'):
                return fallback_p
            tok = str(c_obj['token'])
            if tok in quotes:
                ltp = float(quotes[tok].get('ltp') or 0.0)
                if ltp > 0:
                    return ltp
            return fallback_p

        # Set Nifty legs
        n_c_prem = get_price(c_nc)
        n_p_prem = get_price(c_np)
        n_ch_prem = get_price(c_nch)
        n_ph_prem = get_price(c_nph)

        tracker["nifty"]["callLeg"] = {
            "strike": nf_st['callSellStrike'],
            "token": c_nc.get('token') if c_nc else None,
            "brokerSymbol": f"NIFTY {nf_code} {nf_st['callSellStrike']} CE",
            "tradingSymbol": c_nc.get('symbol') if c_nc else "",
            "entryPrem": round(n_c_prem, 1),
            "currentPrem": round(get_ltp(c_nc, n_c_prem), 1),
            "sl": round(n_c_prem * 1.25, 1),
            "slHit": False,
            "pnl": 0.0
        }
        tracker["nifty"]["putLeg"] = {
            "strike": nf_st['putSellStrike'],
            "token": c_np.get('token') if c_np else None,
            "brokerSymbol": f"NIFTY {nf_code} {nf_st['putSellStrike']} PE",
            "tradingSymbol": c_np.get('symbol') if c_np else "",
            "entryPrem": round(n_p_prem, 1),
            "currentPrem": round(get_ltp(c_np, n_p_prem), 1),
            "sl": round(n_p_prem * 1.25, 1),
            "slHit": False,
            "pnl": 0.0
        }
        tracker["nifty"]["callHedge"] = {
            "strike": nf_st['callHedgeStrike'],
            "token": c_nch.get('token') if c_nch else None,
            "brokerSymbol": f"NIFTY {nf_code} {nf_st['callHedgeStrike']} CE",
            "tradingSymbol": c_nch.get('symbol') if c_nch else "",
            "entryPrem": round(n_ch_prem, 1),
            "currentPrem": round(get_ltp(c_nch, n_ch_prem), 1),
            "prem": round(n_ch_prem, 1),
            "pnl": 0.0
        }
        tracker["nifty"]["putHedge"] = {
            "strike": nf_st['putHedgeStrike'],
            "token": c_nph.get('token') if c_nph else None,
            "brokerSymbol": f"NIFTY {nf_code} {nf_st['putHedgeStrike']} PE",
            "tradingSymbol": c_nph.get('symbol') if c_nph else "",
            "entryPrem": round(n_ph_prem, 1),
            "currentPrem": round(get_ltp(c_nph, n_ph_prem), 1),
            "prem": round(n_ph_prem, 1),
            "pnl": 0.0
        }

        # Set BankNifty legs
        b_c_prem = get_price(c_bc)
        b_p_prem = get_price(c_bp)
        b_ch_prem = get_price(c_bch)
        b_ph_prem = get_price(c_bph)

        tracker["bankNifty"]["callLeg"] = {
            "strike": bn_st['callSellStrike'],
            "token": c_bc.get('token') if c_bc else None,
            "brokerSymbol": f"BANKNIFTY {bn_code} {bn_st['callSellStrike']} CE",
            "tradingSymbol": c_bc.get('symbol') if c_bc else "",
            "entryPrem": round(b_c_prem, 1),
            "currentPrem": round(get_ltp(c_bc, b_c_prem), 1),
            "sl": round(b_c_prem * 1.25, 1),
            "slHit": False,
            "pnl": 0.0
        }
        tracker["bankNifty"]["putLeg"] = {
            "strike": bn_st['putSellStrike'],
            "token": c_bp.get('token') if c_bp else None,
            "brokerSymbol": f"BANKNIFTY {bn_code} {bn_st['putSellStrike']} PE",
            "tradingSymbol": c_bp.get('symbol') if c_bp else "",
            "entryPrem": round(b_p_prem, 1),
            "currentPrem": round(get_ltp(c_bp, b_p_prem), 1),
            "sl": round(b_p_prem * 1.25, 1),
            "slHit": False,
            "pnl": 0.0
        }
        tracker["bankNifty"]["callHedge"] = {
            "strike": bn_st['callHedgeStrike'],
            "token": c_bch.get('token') if c_bch else None,
            "brokerSymbol": f"BANKNIFTY {bn_code} {bn_st['callHedgeStrike']} CE",
            "tradingSymbol": c_bch.get('symbol') if c_bch else "",
            "entryPrem": round(b_ch_prem, 1),
            "currentPrem": round(get_ltp(c_bch, b_ch_prem), 1),
            "prem": round(b_ch_prem, 1),
            "pnl": 0.0
        }
        tracker["bankNifty"]["putHedge"] = {
            "strike": bn_st['putHedgeStrike'],
            "token": c_bph.get('token') if c_bph else None,
            "brokerSymbol": f"BANKNIFTY {bn_code} {bn_st['putHedgeStrike']} PE",
            "tradingSymbol": c_bph.get('symbol') if c_bph else "",
            "entryPrem": round(b_ph_prem, 1),
            "currentPrem": round(get_ltp(c_bph, b_ph_prem), 1),
            "prem": round(b_ph_prem, 1),
            "pnl": 0.0
        }

        tracker["isLocked"] = True
        tracker["status"] = "LIVE_TRACKING_IN_PROGRESS"

    # 4. If Pre-Market (before 09:20), compute dynamic projected strikes so UI is fresh and not zero
    elif is_pre_market and not tracker.get('isLocked', False):
        tracker["status"] = "ARMED_FOR_0920_ENTRY"
        tracker["nifty"]["entrySpot"] = round(nf_spot, 2)
        tracker["bankNifty"]["entrySpot"] = round(bn_spot, 2)

        nf_st = oh.compute_dynamic_strikes('NIFTY', nf_spot)
        bn_st = oh.compute_dynamic_strikes('BANKNIFTY', bn_spot)
        nf_code = tracker["nifty"].get('expiryCode', '23NOV')
        bn_code = tracker["bankNifty"].get('expiryCode', '23NOV')

        tracker["nifty"]["callLeg"]["strike"] = nf_st['callSellStrike']
        tracker["nifty"]["callLeg"]["brokerSymbol"] = f"NIFTY {nf_code} {nf_st['callSellStrike']} CE"
        tracker["nifty"]["putLeg"]["strike"] = nf_st['putSellStrike']
        tracker["nifty"]["putLeg"]["brokerSymbol"] = f"NIFTY {nf_code} {nf_st['putSellStrike']} PE"

        tracker["bankNifty"]["callLeg"]["strike"] = bn_st['callSellStrike']
        tracker["bankNifty"]["callLeg"]["brokerSymbol"] = f"BANKNIFTY {bn_code} {bn_st['callSellStrike']} CE"
        tracker["bankNifty"]["putLeg"]["strike"] = bn_st['putSellStrike']
        tracker["bankNifty"]["putLeg"]["brokerSymbol"] = f"BANKNIFTY {bn_code} {bn_st['putSellStrike']} PE"

        tracker["dailySummary"] = "Pre-Market Armed: Exact strikes and entry premiums lock at 09:20 AM IST based on live opening spot."

    # 5. Live Tracking Calculation (if locked)
    if tracker.get('isLocked', False):
        if is_closed:
            tracker["status"] = "SESSION_CLOSED_PROFIT_LOCKED"
        else:
            tracker["status"] = "LIVE_TRACKING_IN_PROGRESS"

        # Update NIFTY sold legs (Leg 1 & 2)
        nf_lot = int(tracker["nifty"].get('lotSize') or 25)
        for leg_key in ['callLeg', 'putLeg']:
            leg = tracker["nifty"][leg_key]
            tok = leg.get('token')
            if tok and str(tok) in quotes:
                q = quotes[str(tok)]
                ltp = float(q.get('ltp') or 0.0)
                if ltp > 0:
                    leg["currentPrem"] = round(ltp, 1)
                    leg["ltp"] = round(ltp, 1)

        # Institutional Combined Basket Stop-Loss (+35% of total sold entry premium)
        nf_c_leg = tracker["nifty"]["callLeg"]
        nf_p_leg = tracker["nifty"]["putLeg"]
        nf_c_entry = float(nf_c_leg.get('entryPrem') or 0.0)
        nf_p_entry = float(nf_p_leg.get('entryPrem') or 0.0)
        nf_sold_entry_total = round(nf_c_entry + nf_p_entry, 1)
        nf_basket_sl_pts = round(nf_sold_entry_total * 1.35, 1)

        nf_c_cur = float(nf_c_leg.get('currentPrem', nf_c_entry))
        nf_p_cur = float(nf_p_leg.get('currentPrem', nf_p_entry))
        nf_sold_cur_total = round(nf_c_cur + nf_p_cur, 1)

        tracker["nifty"]["soldEntryTotal"] = nf_sold_entry_total
        tracker["nifty"]["soldCurTotal"] = nf_sold_cur_total
        tracker["nifty"]["basketSlPts"] = nf_basket_sl_pts

        nf_basket_sl_hit = bool(nf_sold_entry_total > 0 and nf_sold_cur_total >= nf_basket_sl_pts)
        # Latched for the session, exactly like angelMultiFeedManager.handleOptionTick.
        if nf_basket_sl_hit and not tracker["nifty"].get("basketSlHitAt"):
            tracker["nifty"]["basketSlHitAt"] = datetime.now(timezone.utc).isoformat()
        nf_basket_sl_hit = bool(nf_basket_sl_hit or tracker["nifty"].get("basketSlHitAt"))
        tracker["nifty"]["basketSlHit"] = nf_basket_sl_hit

        for leg, entry_p, cur_p in [(nf_c_leg, nf_c_entry, nf_c_cur), (nf_p_leg, nf_p_entry, nf_p_cur)]:
            # ONE STOP RULE: 25% on the individual sold leg (live_strangle_calls.json).
            # Always recomputed — never inherited from the file, which could hold a 1.35x
            # level written by another process and make the same leg show two stops.
            sl_p = round(entry_p * 1.25, 1)
            leg['sl'] = sl_p
            already_hit = bool(leg.get("slHit"))
            is_leg_sl_hit = bool(entry_p > 0 and sl_p > 0 and cur_p >= sl_p)
            if already_hit or is_leg_sl_hit or nf_basket_sl_hit:
                leg["slHit"] = True
                if not leg.get("exitPrice"):
                    leg["exitPrice"] = sl_p
                if not leg.get("slHitTime"):
                    leg["slHitTime"] = datetime.now(timezone.utc).isoformat()
                exit_p = float(leg.get("exitPrice") or sl_p)
                leg_pnl = (entry_p - exit_p) * nf_lot
            else:
                leg["slHit"] = False
                leg["exitPrice"] = None
                leg_pnl = (entry_p - cur_p) * nf_lot
            leg["pnl"] = round(leg_pnl, 2)

        # Update NIFTY bought hedge legs (Leg 3 & 4)
        for hdg_key in ['callHedge', 'putHedge']:
            h_leg = tracker["nifty"][hdg_key]
            tok = h_leg.get('token')
            if tok and str(tok) in quotes:
                q = quotes[str(tok)]
                ltp = float(q.get('ltp') or 0.0)
                if ltp > 0:
                    h_leg["currentPrem"] = round(ltp, 1)

            h_entry = h_leg.get('entryPrem', h_leg.get('prem', 0.0))
            if h_leg.get('entryPrem') is None or h_leg.get('entryPrem') == 0:
                h_leg['entryPrem'] = h_entry
            h_cur = h_leg.get('currentPrem', h_entry)
            # Bought Option P&L = (Current LTP - Entry Premium) * Lot Size
            h_pnl = (h_cur - h_entry) * nf_lot
            h_leg["pnl"] = round(h_pnl, 2)

        nf_c_pnl = tracker["nifty"]["callLeg"]["pnl"]
        nf_p_pnl = tracker["nifty"]["putLeg"]["pnl"]
        nf_ch_pnl = tracker["nifty"]["callHedge"]["pnl"]
        nf_ph_pnl = tracker["nifty"]["putHedge"]["pnl"]
        nf_net_pnl = round(nf_c_pnl + nf_p_pnl + nf_ch_pnl + nf_ph_pnl, 2)
        nf_net_pts = round(
            (tracker["nifty"]["callLeg"]["entryPrem"] - tracker["nifty"]["callLeg"]["currentPrem"]) +
            (tracker["nifty"]["putLeg"]["entryPrem"] - tracker["nifty"]["putLeg"]["currentPrem"]) +
            (tracker["nifty"]["callHedge"]["currentPrem"] - tracker["nifty"]["callHedge"]["entryPrem"]) +
            (tracker["nifty"]["putHedge"]["currentPrem"] - tracker["nifty"]["putHedge"]["entryPrem"]),
            1
        )
        tracker["nifty"]["netPnl"] = nf_net_pnl
        tracker["nifty"]["netPoints"] = nf_net_pts
        tracker["nifty"]["roiPct"] = round((nf_net_pnl / 48500) * 100, 2)
        tracker["nifty"]["status"] = "CLOSED" if is_closed else "ACTIVE"

        # Update BANKNIFTY sold legs (Leg 1 & 2)
        bn_lot = int(tracker["bankNifty"].get('lotSize') or 15)
        for leg_key in ['callLeg', 'putLeg']:
            leg = tracker["bankNifty"][leg_key]
            tok = leg.get('token')
            if tok and str(tok) in quotes:
                q = quotes[str(tok)]
                ltp = float(q.get('ltp') or 0.0)
                if ltp > 0:
                    leg["currentPrem"] = round(ltp, 1)
                    leg["ltp"] = round(ltp, 1)

        # Institutional Combined Basket Stop-Loss (+35% of total sold entry premium)
        bn_c_leg = tracker["bankNifty"]["callLeg"]
        bn_p_leg = tracker["bankNifty"]["putLeg"]
        bn_c_entry = float(bn_c_leg.get('entryPrem') or 0.0)
        bn_p_entry = float(bn_p_leg.get('entryPrem') or 0.0)
        bn_sold_entry_total = round(bn_c_entry + bn_p_entry, 1)
        bn_basket_sl_pts = round(bn_sold_entry_total * 1.35, 1)

        bn_c_cur = float(bn_c_leg.get('currentPrem', bn_c_entry))
        bn_p_cur = float(bn_p_leg.get('currentPrem', bn_p_entry))
        bn_sold_cur_total = round(bn_c_cur + bn_p_cur, 1)

        tracker["bankNifty"]["soldEntryTotal"] = bn_sold_entry_total
        tracker["bankNifty"]["soldCurTotal"] = bn_sold_cur_total
        tracker["bankNifty"]["basketSlPts"] = bn_basket_sl_pts

        bn_basket_sl_hit = bool(bn_sold_entry_total > 0 and bn_sold_cur_total >= bn_basket_sl_pts)
        if bn_basket_sl_hit and not tracker["bankNifty"].get("basketSlHitAt"):
            tracker["bankNifty"]["basketSlHitAt"] = datetime.now(timezone.utc).isoformat()
        bn_basket_sl_hit = bool(bn_basket_sl_hit or tracker["bankNifty"].get("basketSlHitAt"))
        tracker["bankNifty"]["basketSlHit"] = bn_basket_sl_hit

        for leg, entry_p, cur_p in [(bn_c_leg, bn_c_entry, bn_c_cur), (bn_p_leg, bn_p_entry, bn_p_cur)]:
            sl_p = round(entry_p * 1.25, 1)
            leg['sl'] = sl_p
            already_hit = bool(leg.get("slHit"))
            is_leg_sl_hit = bool(entry_p > 0 and sl_p > 0 and cur_p >= sl_p)
            if already_hit or is_leg_sl_hit or bn_basket_sl_hit:
                leg["slHit"] = True
                if not leg.get("exitPrice"):
                    leg["exitPrice"] = sl_p
                if not leg.get("slHitTime"):
                    leg["slHitTime"] = datetime.now(timezone.utc).isoformat()
                exit_p = float(leg.get("exitPrice") or sl_p)
                leg_pnl = (entry_p - exit_p) * bn_lot
            else:
                leg["slHit"] = False
                leg["exitPrice"] = None
                leg_pnl = (entry_p - cur_p) * bn_lot
            leg["pnl"] = round(leg_pnl, 2)

        # Update BANKNIFTY bought hedge legs (Leg 3 & 4)
        for hdg_key in ['callHedge', 'putHedge']:
            h_leg = tracker["bankNifty"][hdg_key]
            tok = h_leg.get('token')
            if tok and str(tok) in quotes:
                q = quotes[str(tok)]
                ltp = float(q.get('ltp') or 0.0)
                if ltp > 0:
                    h_leg["currentPrem"] = round(ltp, 1)

            h_entry = h_leg.get('entryPrem', h_leg.get('prem', 0.0))
            if h_leg.get('entryPrem') is None or h_leg.get('entryPrem') == 0:
                h_leg['entryPrem'] = h_entry
            h_cur = h_leg.get('currentPrem', h_entry)
            # Bought Option P&L = (Current LTP - Entry Premium) * Lot Size
            h_pnl = (h_cur - h_entry) * bn_lot
            h_leg["pnl"] = round(h_pnl, 2)

        bn_c_pnl = tracker["bankNifty"]["callLeg"]["pnl"]
        bn_p_pnl = tracker["bankNifty"]["putLeg"]["pnl"]
        bn_ch_pnl = tracker["bankNifty"]["callHedge"]["pnl"]
        bn_ph_pnl = tracker["bankNifty"]["putHedge"]["pnl"]
        bn_net_pnl = round(bn_c_pnl + bn_p_pnl + bn_ch_pnl + bn_ph_pnl, 2)
        bn_net_pts = round(
            (tracker["bankNifty"]["callLeg"]["entryPrem"] - tracker["bankNifty"]["callLeg"]["currentPrem"]) +
            (tracker["bankNifty"]["putLeg"]["entryPrem"] - tracker["bankNifty"]["putLeg"]["currentPrem"]) +
            (tracker["bankNifty"]["callHedge"]["currentPrem"] - tracker["bankNifty"]["callHedge"]["entryPrem"]) +
            (tracker["bankNifty"]["putHedge"]["currentPrem"] - tracker["bankNifty"]["putHedge"]["entryPrem"]),
            1
        )
        tracker["bankNifty"]["netPnl"] = bn_net_pnl
        tracker["bankNifty"]["netPoints"] = bn_net_pts
        tracker["bankNifty"]["roiPct"] = round((bn_net_pnl / 55000) * 100, 2)
        tracker["bankNifty"]["status"] = "CLOSED" if is_closed else "ACTIVE"

        # Combined totals
        combined_pnl = round(nf_net_pnl + bn_net_pnl, 2)
        tracker["combinedPnl"] = combined_pnl
        total_margin = 92500 + 107000
        tracker["combinedRoiPct"] = round((combined_pnl / total_margin) * 100, 2)

        if is_closed:
            tracker["dailySummary"] = f"Session Finalized at 15:15 PM! Combined 4-Leg Basket Net Profit: ₹{combined_pnl:+,.2f} (BankNifty: ₹{bn_net_pnl:+,.2f}, Nifty: ₹{nf_net_pnl:+,.2f})"
            archive_past_session(tracker)
        else:
            tracker["dailySummary"] = f"Live Session Tracking: Combined Running 4-Leg Basket MTM = ₹{combined_pnl:+,.2f} (BankNifty: ₹{bn_net_pnl:+,.2f}, Nifty: ₹{nf_net_pnl:+,.2f})"

    def clean_nans(obj):
        if isinstance(obj, float):
            return 0.0 if (math.isnan(obj) or math.isinf(obj)) else round(obj, 2)
        elif isinstance(obj, dict):
            return {k: clean_nans(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [clean_nans(v) for v in obj]
        return obj

    sanitized = clean_nans(tracker)
    tmp_file = TRACKER_FILE + '.tmp'
    with open(tmp_file, 'w', encoding='utf-8') as f:
        json.dump(sanitized, f, indent=2, allow_nan=False)
    os.replace(tmp_file, TRACKER_FILE)

    print(f"[{datetime.now().strftime('%H:%M:%S')}] Live Strangle Tracker: Status={tracker['status']}, "
          f"NIFTY={tracker['nifty']['netPnl']:+,.2f} ({tracker['nifty']['roiPct']}%), "
          f"BN={tracker['bankNifty']['netPnl']:+,.2f} ({tracker['bankNifty']['roiPct']}%), "
          f"Combined=₹{tracker['combinedPnl']:+,.2f} ({tracker.get('combinedRoiPct', 0)}% ROI)")

if __name__ == '__main__':
    update_tracker()
