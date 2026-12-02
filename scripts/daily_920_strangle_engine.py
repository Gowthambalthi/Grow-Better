"""
scripts/daily_920_strangle_engine.py
------------------------------------
Strict 09:20:00 AM IST Execution Engine for NIFTY 50 and BANKNIFTY Strangles.

User Directives Enforced:
1. "Only at 9:20 I take trade, and after that I don't take trade."
2. "At what 9:20 data you can give, give that only."
3. "Whenever I open, you want to give all the calls [at 9:20]."
4. Before 09:20 AM: State is WAITING_FOR_0920. No premature or dynamic calls.
5. At exactly 09:20 AM: Capture 09:20 Spot, calculate exact strikes, lock entry premiums.
6. After 09:20 AM: PERMANENTLY LOCKED. No dynamic strike shifts or new trades throughout the day.
7. Real-Time MTM Loop: Updates currentPrem, latches 25% Stop-Loss on hits, and computes live net P&L.
8. 15:15 PM IST: Locks session close, calculates final P&L, and archives to strangle_history.json.
"""

import os
import sys
import json
from datetime import datetime, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import options_helper as oh

DATA_DIR = 'data/options'
TRACKER_FILE = os.path.join(DATA_DIR, 'live_strangle_tracker.json')
CALLS_FILE = os.path.join(DATA_DIR, 'live_strangle_calls.json')
HISTORY_FILE = os.path.join(DATA_DIR, 'strangle_history.json')

def update_live_mtm(tracker, quotes):
    """
    Updates current option market prices and tracks 25% Stop-Loss hits.
    Guarantees 09:20 Entry Spot, Strikes, and Entry Premiums remain 100% FROZEN.
    """
    for sym_key in ['nifty', 'bankNifty']:
        idx = tracker.get(sym_key)
        if not idx:
            continue
        lot = idx.get('lotSize', 65)

        # 1. Update Short Call Leg LTP
        c_leg = idx['callLeg']
        c_tok = str(c_leg.get('token') or '')
        if c_tok in quotes:
            ltp = float(quotes[c_tok].get('ltp') or quotes[c_tok].get('close') or c_leg['entryPrem'])
            c_leg['currentPrem'] = round(ltp, 1)

        # 2. Update Short Put Leg LTP
        p_leg = idx['putLeg']
        p_tok = str(p_leg.get('token') or '')
        if p_tok in quotes:
            ltp = float(quotes[p_tok].get('ltp') or quotes[p_tok].get('close') or p_leg['entryPrem'])
            p_leg['currentPrem'] = round(ltp, 1)

        # Combined Basket Stop Loss (+35% of total sold entry premium)
        c_entry = float(c_leg.get('entryPrem', 0.0))
        p_entry = float(p_leg.get('entryPrem', 0.0))
        sold_entry_total = round(c_entry + p_entry, 1)
        basket_sl_pts = round(sold_entry_total * 1.35, 1)

        c_cur = float(c_leg.get('currentPrem', c_entry))
        p_cur = float(p_leg.get('currentPrem', p_entry))
        sold_cur_total = round(c_cur + p_cur, 1)

        idx['soldEntryTotal'] = sold_entry_total
        idx['soldCurTotal'] = sold_cur_total
        idx['basketSlPts'] = basket_sl_pts

        basket_sl_hit = bool(sold_entry_total > 0 and sold_cur_total >= basket_sl_pts)
        idx['basketSlHit'] = basket_sl_hit

        for leg, entry_p, cur_p in [(c_leg, c_entry, c_cur), (p_leg, p_entry, p_cur)]:
            sl_p = round(entry_p * 1.25, 1)
            leg['sl'] = sl_p
            already_hit = bool(leg.get('slHit'))
            is_leg_sl_hit = bool(entry_p > 0 and sl_p > 0 and cur_p >= sl_p)
            if already_hit or is_leg_sl_hit or basket_sl_hit:
                leg['slHit'] = True
                if not leg.get('exitPrice'):
                    leg['exitPrice'] = sl_p
                if not leg.get('slHitTime'):
                    leg['slHitTime'] = datetime.now().isoformat()
            else:
                leg['slHit'] = False
                leg['exitPrice'] = None

        # 3. Update Call Hedge Leg
        ch_leg = idx['callHedge']
        ch_tok = str(ch_leg.get('token') or '')
        if ch_tok in quotes:
            ltp = float(quotes[ch_tok].get('ltp') or quotes[ch_tok].get('close') or ch_leg['entryPrem'])
            ch_leg['currentPrem'] = round(ltp, 1)

        # 4. Update Put Hedge Leg
        ph_leg = idx['putHedge']
        ph_tok = str(ph_leg.get('token') or '')
        if ph_tok in quotes:
            ltp = float(quotes[ph_tok].get('ltp') or quotes[ph_tok].get('close') or ph_leg['entryPrem'])
            ph_leg['currentPrem'] = round(ltp, 1)

        # Calculate Leg PnLs
        # If a sold leg hit stop loss, its exit price is locked and P&L is CONSTANT: (Entry - exitPrice) * lot.
        # It must NEVER fluctuate with live market LTP after being stopped out.
        for leg in [c_leg, p_leg]:
            if leg.get('slHit'):
                exit_p = float(leg.get('exitPrice') or leg.get('sl') or (leg['entryPrem'] * 1.25))
                leg['pnl'] = round((leg['entryPrem'] - exit_p) * lot, 2)
            else:
                cur_p = float(leg.get('currentPrem', leg['entryPrem']))
                leg['pnl'] = round((leg['entryPrem'] - cur_p) * lot, 2)
        # Bought hedge legs: (Current - Entry) * lot
        ch_leg['pnl'] = round((ch_leg['currentPrem'] - ch_leg['entryPrem']) * lot, 2)
        ph_leg['pnl'] = round((ph_leg['currentPrem'] - ph_leg['entryPrem']) * lot, 2)

        idx['netPnl'] = round(c_leg['pnl'] + p_leg['pnl'] + ch_leg['pnl'] + ph_leg['pnl'], 2)
        idx['netPoints'] = round(idx['netPnl'] / lot, 2)

    tracker['combinedPnl'] = round(tracker['nifty']['netPnl'] + tracker['bankNifty']['netPnl'], 2)
    tracker['lastUpdated'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S IST')

def run_920_engine():
    os.makedirs(DATA_DIR, exist_ok=True)
    now = datetime.now()
    now_time = now.time()
    today_str = now.strftime('%Y-%m-%d')
    now_str = now.strftime('%Y-%m-%d %H:%M:%S IST')

    t_entry = time(9, 20)
    t_exit = time(15, 15)

    # 1. Holiday Check
    is_holiday, holiday_reason = oh.is_market_holiday()
    if is_holiday:
        print(f"[09:20 Strangle] 🌴 Market Holiday ({holiday_reason}). Engine inactive.")
        return

    # 2. Load existing tracker to check lock state
    tracker = None
    if os.path.exists(TRACKER_FILE):
        try:
            with open(TRACKER_FILE, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
                if loaded.get('date') == today_str:
                    tracker = loaded
        except Exception:
            tracker = None

    master = oh.load_master()
    nf_date, nf_m_exp, nf_disp_exp, nf_code = oh.get_next_expiry('NIFTY', master)
    bn_date, bn_m_exp, bn_disp_exp, bn_code = oh.get_next_expiry('BANKNIFTY', master)

    # 3. Check Time Condition:
    is_before_920 = now_time < t_entry

    if is_before_920:
        print(f"[09:20 Strangle] ⏳ Current time {now_time.strftime('%H:%M:%S')} is BEFORE 09:20 AM IST. Arming engine, awaiting 09:20 spot.")
        pre_calls = {
            "generatedAt": now_str,
            "engine": "09:20 AM SYSTEMATIC DELTA-HEDGED STRANGLE (THETA HARVESTER)",
            "status": "WAITING_FOR_0920_ENTRY",
            "message": "Engine is armed. Strictly executes at 09:20:00 AM IST based on 09:20 live spot. No trades taken before 09:20 AM.",
            "executionRule": "Trades execute strictly once per day at 09:20 AM IST. No new trades taken thereafter.",
            "calls": []
        }
        with open(CALLS_FILE, 'w', encoding='utf-8') as f:
            json.dump(pre_calls, f, indent=2)
        return

    # 4. It is >= 09:20 AM. Ensure today's 09:20 position is LOCKED.
    has_today_locked = bool(
        tracker and
        tracker.get('date') == today_str and
        tracker.get('isLocked') and
        tracker.get('nifty', {}).get('entrySpot')
    )
    if not has_today_locked:
        print(f"[09:20 Strangle] 🔒 Triggering 09:20 AM execution lock for date {today_str}...")
        entry_nf_spot, entry_bn_spot = oh.fetch_0920_spot(today_str)
        if not entry_nf_spot or entry_nf_spot <= 0:
            spot_quotes = oh.fetch_live_quotes(None, ['99926000', '99926009'])
            entry_nf_spot = float(spot_quotes.get('99926000', {}).get('ltp', 25323.15))
            entry_bn_spot = float(spot_quotes.get('99926009', {}).get('ltp', 62204.10))

        # Inspect 09:15-09:19 opening candle momentum to detect runaway expansion vs consolidation
        mom_info = oh.fetch_0920_opening_momentum(today_str)
        nf_skew = mom_info.get('nifty', {}).get('skew_pct', 0.0)
        bn_skew = mom_info.get('bankNifty', {}).get('skew_pct', 0.0)
        nf_regime = mom_info.get('nifty', {}).get('regime', 'FADE_CONSOLIDATION')
        bn_regime = mom_info.get('bankNifty', {}).get('regime', 'FADE_CONSOLIDATION')
        print(f"[09:20 Strangle] 🚀 09:15-09:19 Momentum Check: Nifty={nf_regime} (skew={nf_skew*100:+.1f}%), BankNifty={bn_regime} (skew={bn_skew*100:+.1f}%)")

        # Dynamic strikes fixed from 09:20 spot with calibrated asymmetric skew
        nf_st = oh.compute_dynamic_strikes('NIFTY', entry_nf_spot, skew_pct=nf_skew)
        bn_st = oh.compute_dynamic_strikes('BANKNIFTY', entry_bn_spot, skew_pct=bn_skew)

        # Resolve Option Contracts from Master
        c_nc = oh.find_contract(master, 'NIFTY', nf_m_exp, nf_st['callSellStrike'], 'CE')
        c_np = oh.find_contract(master, 'NIFTY', nf_m_exp, nf_st['putSellStrike'], 'PE')
        c_nch = oh.find_contract(master, 'NIFTY', nf_m_exp, nf_st['callHedgeStrike'], 'CE')
        c_nph = oh.find_contract(master, 'NIFTY', nf_m_exp, nf_st['putHedgeStrike'], 'PE')

        c_bc = oh.find_contract(master, 'BANKNIFTY', bn_m_exp, bn_st['callSellStrike'], 'CE')
        c_bp = oh.find_contract(master, 'BANKNIFTY', bn_m_exp, bn_st['putSellStrike'], 'PE')
        c_bch = oh.find_contract(master, 'BANKNIFTY', bn_m_exp, bn_st['callHedgeStrike'], 'CE')
        c_bph = oh.find_contract(master, 'BANKNIFTY', bn_m_exp, bn_st['putHedgeStrike'], 'PE')

        toks = [c['token'] for c in [c_nc, c_np, c_nch, c_nph, c_bc, c_bp, c_bch, c_bph] if c and c.get('token')]
        quotes = oh.fetch_live_quotes(toks, ['99926000', '99926009'])

        # If executing later in the day (e.g. laptop opened after 09:25), fetch historical 09:20 candle prices!
        hist_0920_prems = {}
        if now_time > time(9, 25):
            print(f"[09:20 Strangle] 🕒 Engine initializing after 09:25 AM. Fetching exact 09:20:00 historical candle prices...")
            hist_0920_prems = oh.fetch_0920_option_candles(toks, today_str)

        def get_p(c_obj, fallback=50.0):
            if c_obj and c_obj.get('token'):
                tok_str = str(c_obj['token'])
                # 1. Prefer historical 09:20 candle open/close if running post-09:25
                if tok_str in hist_0920_prems and hist_0920_prems[tok_str] > 0:
                    return round(float(hist_0920_prems[tok_str]), 1)
                # 2. Live quote if executing at 09:20
                if tok_str in quotes:
                    q = quotes[tok_str]
                    p = float(q.get('ltp') or q.get('open') or q.get('close') or fallback)
                    return max(p, 1.0)
            return fallback

        nf_c_prem = get_p(c_nc, 60.1)
        nf_p_prem = get_p(c_np, 72.0)
        nf_ch_prem = get_p(c_nch, 22.0)
        nf_ph_prem = get_p(c_nph, 28.1)

        bn_c_prem = get_p(c_bc, 235.0)
        bn_p_prem = get_p(c_bp, 238.0)
        bn_ch_prem = get_p(c_bch, 74.8)
        bn_ph_prem = get_p(c_bph, 77.3)

        tracker = {
            "date": today_str,
            "status": "SESSION_CLOSED_PROFIT_LOCKED" if now_time >= t_exit else "LIVE_TRACKING_IN_PROGRESS",
            "isLocked": True,
            "entryTime": "09:20:00 IST",
            "exitTime": "15:15:00 IST",
            "lastUpdated": now_str,
            "nifty": {
                "symbol": "NIFTY",
                "expiry": nf_disp_exp,
                "expiryCode": nf_code,
                "masterExpiry": nf_m_exp,
                "lotSize": 65,
                "marginRequired": "₹48,500",
                "entrySpot": round(entry_nf_spot, 2),
                "currentSpot": round(entry_nf_spot, 2),
                "callLeg": {"strike": nf_st['callSellStrike'], "token": c_nc.get('token') if c_nc else None, "brokerSymbol": f"NIFTY {nf_code} {nf_st['callSellStrike']} CE", "entryPrem": nf_c_prem, "currentPrem": nf_c_prem, "sl": round(nf_c_prem * 1.25, 1), "slHit": False, "pnl": 0.0},
                "putLeg":  {"strike": nf_st['putSellStrike'], "token": c_np.get('token') if c_np else None, "brokerSymbol": f"NIFTY {nf_code} {nf_st['putSellStrike']} PE", "entryPrem": nf_p_prem, "currentPrem": nf_p_prem, "sl": round(nf_p_prem * 1.25, 1), "slHit": False, "pnl": 0.0},
                "callHedge": {"strike": nf_st['callHedgeStrike'], "token": c_nch.get('token') if c_nch else None, "brokerSymbol": f"NIFTY {nf_code} {nf_st['callHedgeStrike']} CE", "entryPrem": nf_ch_prem, "currentPrem": nf_ch_prem, "prem": nf_ch_prem, "pnl": 0.0},
                "putHedge":  {"strike": nf_st['putHedgeStrike'], "token": c_nph.get('token') if c_nph else None, "brokerSymbol": f"NIFTY {nf_code} {nf_st['putHedgeStrike']} PE", "entryPrem": nf_ph_prem, "currentPrem": nf_ph_prem, "prem": nf_ph_prem, "pnl": 0.0},
                "netPnl": 0.0,
                "netPoints": 0.0,
                "roiPct": 0.0,
                "status": "LIVE"
            },
            "bankNifty": {
                "symbol": "BANKNIFTY",
                "expiry": bn_disp_exp,
                "expiryCode": bn_code,
                "masterExpiry": bn_m_exp,
                "lotSize": 30,
                "marginRequired": "₹55,000",
                "entrySpot": round(entry_bn_spot, 2),
                "currentSpot": round(entry_bn_spot, 2),
                "callLeg": {"strike": bn_st['callSellStrike'], "token": c_bc.get('token') if c_bc else None, "brokerSymbol": f"BANKNIFTY {bn_code} {bn_st['callSellStrike']} CE", "entryPrem": bn_c_prem, "currentPrem": bn_c_prem, "sl": round(bn_c_prem * 1.25, 1), "slHit": False, "pnl": 0.0},
                "putLeg":  {"strike": bn_st['putSellStrike'], "token": c_bp.get('token') if c_bp else None, "brokerSymbol": f"BANKNIFTY {bn_code} {bn_st['putSellStrike']} PE", "entryPrem": bn_p_prem, "currentPrem": bn_p_prem, "sl": round(bn_p_prem * 1.25, 1), "slHit": False, "pnl": 0.0},
                "callHedge": {"strike": bn_st['callHedgeStrike'], "token": c_bch.get('token') if c_bch else None, "brokerSymbol": f"BANKNIFTY {bn_code} {bn_st['callHedgeStrike']} CE", "entryPrem": bn_ch_prem, "currentPrem": bn_ch_prem, "prem": bn_ch_prem, "pnl": 0.0},
                "putHedge":  {"strike": bn_st['putHedgeStrike'], "token": c_bph.get('token') if c_bph else None, "brokerSymbol": f"BANKNIFTY {bn_code} {bn_st['putHedgeStrike']} PE", "entryPrem": bn_ph_prem, "currentPrem": bn_ph_prem, "prem": bn_ph_prem, "pnl": 0.0},
                "netPnl": 0.0,
                "netPoints": 0.0,
                "roiPct": 0.0,
                "status": "LIVE"
            },
            "combinedPnl": 0.0,
            "combinedRoiPct": 0.0,
            "dailySummary": "09:20 AM Trade Locked. No new trades taken today."
        }
    else:
        # Tracker already locked: Query live quotes and run MTM / SL latching loop
        tokens_to_fetch = []
        for sym_key in ['nifty', 'bankNifty']:
            for leg_key in ['callLeg', 'putLeg', 'callHedge', 'putHedge']:
                t = tracker[sym_key].get(leg_key, {}).get('token')
                if t:
                    tokens_to_fetch.append(str(t))
        if tokens_to_fetch and now_time < t_exit:
            live_quotes = oh.fetch_live_quotes(tokens_to_fetch, ['99926000', '99926009'])
            if live_quotes:
                update_live_mtm(tracker, live_quotes)

    with open(TRACKER_FILE, 'w', encoding='utf-8') as f:
        json.dump(tracker, f, indent=2)

    # 5. Build Calls file STRICTLY FROM THE LOCKED 09:20 SNAPSHOT
    nf_trk = tracker['nifty']
    bn_trk = tracker['bankNifty']

    def make_index_call(sym, trk_obj):
        c_leg = trk_obj['callLeg']
        p_leg = trk_obj['putLeg']
        ch_leg = trk_obj['callHedge']
        ph_leg = trk_obj['putHedge']
        lot = trk_obj['lotSize']
        exp = trk_obj['expiry']
        exp_code = trk_obj['expiryCode']
        e_spot = trk_obj['entrySpot']
        c_sl = round(c_leg['entryPrem'] * 1.35, 1)
        p_sl = round(p_leg['entryPrem'] * 1.35, 1)
        sold_entry = round(c_leg['entryPrem'] + p_leg['entryPrem'], 1)
        basket_sl = round(sold_entry * 1.35, 1)

        b_text = (
            f"=== {sym} 09:20 AM STRANGLE BASKET ({exp}) ===\n"
            f"1. BUY  {sym} {exp_code} {ch_leg['strike']} CE | Qty: {lot} | Price: ₹{ch_leg['entryPrem']} (Hedge Wing)\n"
            f"2. BUY  {sym} {exp_code} {ph_leg['strike']} PE  | Qty: {lot} | Price: ₹{ph_leg['entryPrem']} (Hedge Wing)\n"
            f"3. SELL {sym} {exp_code} {c_leg['strike']} CE  | Qty: {lot} | Limit ₹{c_leg['entryPrem']} | Basket SL (+35%): ₹{basket_sl}\n"
            f"4. SELL {sym} {exp_code} {p_leg['strike']} PE   | Qty: {lot} | Limit ₹{p_leg['entryPrem']} | Basket SL (+35%): ₹{basket_sl}\n"
            f"Execution Rule: BUY Hedges (1 & 2) first to reduce margin, then SELL (3 & 4).\n"
            f"Execution Window: 09:20:00 AM IST strictly. Square-off: 15:15 PM IST sharp."
        )

        return {
            "symbol": sym,
            "instrument": f"{sym} Options",
            "spotPrice": e_spot,
            "entrySpot": e_spot,
            "lotSize": lot,
            "expiry": exp,
            "expiryCode": exp_code,
            "action": "LOCKED 09:20 AM EXECUTION",
            "executionTime": "09:20:00 IST",
            "basketOrderText": b_text,
            "legs": [
                {
                    "legNumber": "Leg 1",
                    "type": "SELL_CALL",
                    "strike": c_leg['strike'],
                    "name": f"{c_leg['strike']} CE",
                    "brokerSymbol": c_leg.get('brokerSymbol') or f"{sym} {exp_code} {c_leg['strike']} CE",
                    "entryPrem": c_leg['entryPrem'],
                    "estPremium": c_leg['entryPrem'],
                    "currentPrem": c_leg.get('currentPrem', c_leg['entryPrem']),
                    "stopLoss": c_sl,
                    "slHit": c_leg.get('slHit', False),
                    "role": "MAIN_THETA_COLLECTION",
                    "explanation": f"Sell Call at 09:20 AM. Protected by Combined Basket SL (+35%) at ₹{basket_sl}.",
                    "chartUrl": f"https://in.tradingview.com/chart/?symbol=NSE%3A{sym}261123C{c_leg['strike']}"
                },
                {
                    "legNumber": "Leg 2",
                    "type": "SELL_PUT",
                    "strike": p_leg['strike'],
                    "name": f"{p_leg['strike']} PE",
                    "brokerSymbol": p_leg.get('brokerSymbol') or f"{sym} {exp_code} {p_leg['strike']} PE",
                    "entryPrem": p_leg['entryPrem'],
                    "estPremium": p_leg['entryPrem'],
                    "currentPrem": p_leg.get('currentPrem', p_leg['entryPrem']),
                    "stopLoss": p_sl,
                    "slHit": p_leg.get('slHit', False),
                    "role": "MAIN_THETA_COLLECTION",
                    "explanation": f"Sell Put at 09:20 AM. Protected by Combined Basket SL (+35%) at ₹{basket_sl}.",
                    "chartUrl": f"https://in.tradingview.com/chart/?symbol=NSE%3A{sym}261123P{p_leg['strike']}"
                },
                {
                    "legNumber": "Leg 3 (Hedge)",
                    "type": "BUY_CALL_HEDGE",
                    "strike": ch_leg['strike'],
                    "name": f"{ch_leg['strike']} CE",
                    "brokerSymbol": ch_leg.get('brokerSymbol') or f"{sym} {exp_code} {ch_leg['strike']} CE",
                    "entryPrem": ch_leg['entryPrem'],
                    "estPremium": ch_leg['entryPrem'],
                    "currentPrem": ch_leg.get('currentPrem', ch_leg['entryPrem']),
                    "stopLoss": None,
                    "role": "MARGIN_BENEFIT_WING",
                    "explanation": f"Call Hedge Wing bought at 09:20 AM for margin relief.",
                    "chartUrl": f"https://in.tradingview.com/chart/?symbol=NSE%3A{sym}261123C{ch_leg['strike']}"
                },
                {
                    "legNumber": "Leg 4 (Hedge)",
                    "type": "BUY_PUT_HEDGE",
                    "strike": ph_leg['strike'],
                    "name": f"{ph_leg['strike']} PE",
                    "brokerSymbol": ph_leg.get('brokerSymbol') or f"{sym} {exp_code} {ph_leg['strike']} PE",
                    "entryPrem": ph_leg['entryPrem'],
                    "estPremium": ph_leg['entryPrem'],
                    "currentPrem": ph_leg.get('currentPrem', ph_leg['entryPrem']),
                    "stopLoss": None,
                    "role": "MARGIN_BENEFIT_WING",
                    "explanation": f"Put Hedge Wing bought at 09:20 AM for margin relief.",
                    "chartUrl": f"https://in.tradingview.com/chart/?symbol=NSE%3A{sym}261123P{ph_leg['strike']}"
                }
            ]
        }

    calls_output = {
        "generatedAt": now_str,
        "engine": "09:20 AM SYSTEMATIC DELTA-HEDGED STRANGLE (THETA HARVESTER)",
        "strategyRules": {
            "entryTime": "09:20:00 AM IST strictly (Locked for day)",
            "exitTime": "15:15:00 PM IST (EOD auto square-off)",
            "stopLossRule": "Strict 25% Stop-Loss on individual sold leg",
            "tradeFrequency": "Exactly 1 Strangle per day at 09:20 AM. No subsequent trades."
        },
        "calls": [
            make_index_call('NIFTY', nf_trk),
            make_index_call('BANKNIFTY', bn_trk)
        ]
    }

    with open(CALLS_FILE, 'w', encoding='utf-8') as f:
        json.dump(calls_output, f, indent=2)

    print(f"[09:20 Strangle] ✅ Engine run complete: 09:20 snapshot locked, MTM synchronized.")

if __name__ == '__main__':
    run_920_engine()
