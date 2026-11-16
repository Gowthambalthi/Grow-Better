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
from datetime import datetime, time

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
    total_margin = 48500 + 55000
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

    record = {
        "date": prev_date,
        "day": day_name,
        "niftyPnl": round(nifty_pnl, 2),
        "bankNiftyPnl": round(bn_pnl, 2),
        "combinedPnl": round(combined_pnl, 2),
        "roiPct": roi_pct,
        "status": "WIN" if combined_pnl >= 0 else "LOSS",
        "niftyStrikes": f"{n_c_strk} CE / {n_p_strk} PE",
        "bankNiftyStrikes": f"{b_c_strk} CE / {b_p_strk} PE"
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
            "lotSize": 25,
            "marginRequired": "₹48,500",
            "entrySpot": 0.0,
            "currentSpot": 0.0,
            "callLeg": {"strike": 0, "token": None, "brokerSymbol": "", "entryPrem": 0.0, "currentPrem": 0.0, "sl": 0.0, "slHit": False, "pnl": 0.0},
            "putLeg":  {"strike": 0, "token": None, "brokerSymbol": "", "entryPrem": 0.0, "currentPrem": 0.0, "sl": 0.0, "slHit": False, "pnl": 0.0},
            "callHedge": {"strike": 0, "token": None, "brokerSymbol": "", "prem": 0.0},
            "putHedge":  {"strike": 0, "token": None, "brokerSymbol": "", "prem": 0.0},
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
            "lotSize": 15,
            "marginRequired": "₹55,000",
            "entrySpot": 0.0,
            "currentSpot": 0.0,
            "callLeg": {"strike": 0, "token": None, "brokerSymbol": "", "entryPrem": 0.0, "currentPrem": 0.0, "sl": 0.0, "slHit": False, "pnl": 0.0},
            "putLeg":  {"strike": 0, "token": None, "brokerSymbol": "", "entryPrem": 0.0, "currentPrem": 0.0, "sl": 0.0, "slHit": False, "pnl": 0.0},
            "callHedge": {"strike": 0, "token": None, "brokerSymbol": "", "prem": 0.0},
            "putHedge":  {"strike": 0, "token": None, "brokerSymbol": "", "prem": 0.0},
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
    # If it is >= 09:20 and not yet locked, lock it now!
    if (is_live or is_closed) and not tracker.get('isLocked', False):
        print(f"[Tracker] 🔒 Locking 09:20 AM entry at Spot Nifty={nf_spot}, BankNifty={bn_spot}...")
        tracker["nifty"]["entrySpot"] = round(nf_spot, 2)
        tracker["bankNifty"]["entrySpot"] = round(bn_spot, 2)

        # Calculate dynamic strikes from 09:20 spot
        nf_st = oh.compute_dynamic_strikes('NIFTY', nf_spot)
        bn_st = oh.compute_dynamic_strikes('BANKNIFTY', bn_spot)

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

        # Helper to get price
        def get_price(c_obj, fallback_prem):
            if not c_obj or not c_obj.get('token'):
                return fallback_prem
            tok = c_obj['token']
            if tok in quotes:
                q = quotes[tok]
                # If during 09:20 entry, open or ltp is entry price
                ltp = float(q.get('ltp') or 0.0)
                open_p = float(q.get('open') or 0.0)
                if open_p > 0 and abs(now_time.hour * 60 + now_time.minute - (9 * 60 + 20)) <= 15:
                    return open_p
                if ltp > 0:
                    return ltp
                if float(q.get('close') or 0.0) > 0:
                    return float(q['close'])
            return fallback_prem

        # Set Nifty legs
        n_c_prem = get_price(c_nc, 108.5)
        n_p_prem = get_price(c_np, 107.5)
        n_ch_prem = get_price(c_nch, 51.5)
        n_ph_prem = get_price(c_nph, 45.0)

        tracker["nifty"]["callLeg"] = {
            "strike": nf_st['callSellStrike'],
            "token": c_nc.get('token') if c_nc else None,
            "brokerSymbol": f"NIFTY {nf_code} {nf_st['callSellStrike']} CE",
            "tradingSymbol": c_nc.get('symbol') if c_nc else "",
            "entryPrem": round(n_c_prem, 1),
            "currentPrem": round(n_c_prem, 1),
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
            "currentPrem": round(n_p_prem, 1),
            "sl": round(n_p_prem * 1.25, 1),
            "slHit": False,
            "pnl": 0.0
        }
        tracker["nifty"]["callHedge"] = {
            "strike": nf_st['callHedgeStrike'],
            "token": c_nch.get('token') if c_nch else None,
            "brokerSymbol": f"NIFTY {nf_code} {nf_st['callHedgeStrike']} CE",
            "prem": round(n_ch_prem, 1)
        }
        tracker["nifty"]["putHedge"] = {
            "strike": nf_st['putHedgeStrike'],
            "token": c_nph.get('token') if c_nph else None,
            "brokerSymbol": f"NIFTY {nf_code} {nf_st['putHedgeStrike']} PE",
            "prem": round(n_ph_prem, 1)
        }

        # Set BankNifty legs
        b_c_prem = get_price(c_bc, 233.0)
        b_p_prem = get_price(c_bp, 298.0)
        b_ch_prem = get_price(c_bch, 115.0)
        b_ph_prem = get_price(c_bph, 159.0)

        tracker["bankNifty"]["callLeg"] = {
            "strike": bn_st['callSellStrike'],
            "token": c_bc.get('token') if c_bc else None,
            "brokerSymbol": f"BANKNIFTY {bn_code} {bn_st['callSellStrike']} CE",
            "tradingSymbol": c_bc.get('symbol') if c_bc else "",
            "entryPrem": round(b_c_prem, 1),
            "currentPrem": round(b_c_prem, 1),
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
            "currentPrem": round(b_p_prem, 1),
            "sl": round(b_p_prem * 1.25, 1),
            "slHit": False,
            "pnl": 0.0
        }
        tracker["bankNifty"]["callHedge"] = {
            "strike": bn_st['callHedgeStrike'],
            "token": c_bch.get('token') if c_bch else None,
            "brokerSymbol": f"BANKNIFTY {bn_code} {bn_st['callHedgeStrike']} CE",
            "prem": round(b_ch_prem, 1)
        }
        tracker["bankNifty"]["putHedge"] = {
            "strike": bn_st['putHedgeStrike'],
            "token": c_bph.get('token') if c_bph else None,
            "brokerSymbol": f"BANKNIFTY {bn_code} {bn_st['putHedgeStrike']} PE",
            "prem": round(b_ph_prem, 1)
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

        # Update NIFTY legs
        for leg_key in ['callLeg', 'putLeg']:
            leg = tracker["nifty"][leg_key]
            tok = leg.get('token')
            if tok and str(tok) in quotes:
                q = quotes[str(tok)]
                ltp = float(q.get('ltp') or 0.0)
                if ltp > 0:
                    leg["currentPrem"] = round(ltp, 1)

            entry_p = leg.get('entryPrem', 0.0)
            cur_p = leg.get('currentPrem', entry_p)
            sl_p = leg.get('sl', round(entry_p * 1.25, 1))

            if cur_p >= sl_p:
                leg["slHit"] = True
                cur_p = sl_p
                leg["currentPrem"] = cur_p

            leg_pnl = (entry_p - cur_p) * 25
            leg["pnl"] = round(leg_pnl, 2)

        nf_c_pnl = tracker["nifty"]["callLeg"]["pnl"]
        nf_p_pnl = tracker["nifty"]["putLeg"]["pnl"]
        nf_net_pnl = round(nf_c_pnl + nf_p_pnl, 2)
        nf_net_pts = round((tracker["nifty"]["callLeg"]["entryPrem"] - tracker["nifty"]["callLeg"]["currentPrem"]) +
                           (tracker["nifty"]["putLeg"]["entryPrem"] - tracker["nifty"]["putLeg"]["currentPrem"]), 1)
        tracker["nifty"]["netPnl"] = nf_net_pnl
        tracker["nifty"]["netPoints"] = nf_net_pts
        tracker["nifty"]["roiPct"] = round((nf_net_pnl / 48500) * 100, 2)
        tracker["nifty"]["status"] = "CLOSED" if is_closed else "ACTIVE"

        # Update BANKNIFTY legs
        for leg_key in ['callLeg', 'putLeg']:
            leg = tracker["bankNifty"][leg_key]
            tok = leg.get('token')
            if tok and str(tok) in quotes:
                q = quotes[str(tok)]
                ltp = float(q.get('ltp') or 0.0)
                if ltp > 0:
                    leg["currentPrem"] = round(ltp, 1)

            entry_p = leg.get('entryPrem', 0.0)
            cur_p = leg.get('currentPrem', entry_p)
            sl_p = leg.get('sl', round(entry_p * 1.25, 1))

            if cur_p >= sl_p:
                leg["slHit"] = True
                cur_p = sl_p
                leg["currentPrem"] = cur_p

            leg_pnl = (entry_p - cur_p) * 15
            leg["pnl"] = round(leg_pnl, 2)

        bn_c_pnl = tracker["bankNifty"]["callLeg"]["pnl"]
        bn_p_pnl = tracker["bankNifty"]["putLeg"]["pnl"]
        bn_net_pnl = round(bn_c_pnl + bn_p_pnl, 2)
        bn_net_pts = round((tracker["bankNifty"]["callLeg"]["entryPrem"] - tracker["bankNifty"]["callLeg"]["currentPrem"]) +
                           (tracker["bankNifty"]["putLeg"]["entryPrem"] - tracker["bankNifty"]["putLeg"]["currentPrem"]), 1)
        tracker["bankNifty"]["netPnl"] = bn_net_pnl
        tracker["bankNifty"]["netPoints"] = bn_net_pts
        tracker["bankNifty"]["roiPct"] = round((bn_net_pnl / 55000) * 100, 2)
        tracker["bankNifty"]["status"] = "CLOSED" if is_closed else "ACTIVE"

        # Combined totals
        combined_pnl = round(nf_net_pnl + bn_net_pnl, 2)
        tracker["combinedPnl"] = combined_pnl
        total_margin = 48500 + 55000
        tracker["combinedRoiPct"] = round((combined_pnl / total_margin) * 100, 2)

        if is_closed:
            tracker["dailySummary"] = f"Session Finalized at 15:15 PM! Combined Net Profit: ₹{combined_pnl:+,.2f} (BankNifty: ₹{bn_net_pnl:+,.2f}, Nifty: ₹{nf_net_pnl:+,.2f})"
            # Archive on session close
            archive_past_session(tracker)
        else:
            tracker["dailySummary"] = f"Live Session Tracking: Combined Running MTM = ₹{combined_pnl:+,.2f} (BankNifty: ₹{bn_net_pnl:+,.2f}, Nifty: ₹{nf_net_pnl:+,.2f})"

    def clean_nans(obj):
        if isinstance(obj, float):
            return 0.0 if (math.isnan(obj) or math.isinf(obj)) else round(obj, 2)
        elif isinstance(obj, dict):
            return {k: clean_nans(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [clean_nans(v) for v in obj]
        return obj

    sanitized = clean_nans(tracker)
    with open(TRACKER_FILE, 'w', encoding='utf-8') as f:
        json.dump(sanitized, f, indent=2, allow_nan=False)

    print(f"[{datetime.now().strftime('%H:%M:%S')}] Live Strangle Tracker: Status={tracker['status']}, "
          f"NIFTY={tracker['nifty']['netPnl']:+,.2f} ({tracker['nifty']['roiPct']}%), "
          f"BN={tracker['bankNifty']['netPnl']:+,.2f} ({tracker['bankNifty']['roiPct']}%), "
          f"Combined=₹{tracker['combinedPnl']:+,.2f} ({tracker.get('combinedRoiPct', 0)}% ROI)")

if __name__ == '__main__':
    update_tracker()
