"""
scripts/options_helper.py
-------------------------
Centralized utility module for dynamic options strike selection, Angel One token resolution,
and real-time quote fetching for the 09:20 AM Systematic Strangle Engine.
"""

import os
import sys
import json
import subprocess
from datetime import datetime, date

MASTER_PATH = '.freebuff/angel_master.json'
_CACHED_MASTER = None

MONTH_MAP = {
    'JAN': 1, 'FEB': 2, 'MAR': 3, 'APR': 4, 'MAY': 5, 'JUN': 6,
    'JUL': 7, 'AUG': 8, 'SEP': 9, 'OCT': 10, 'NOV': 11, 'DEC': 12
}

def round_strike(val, step):
    """Rounds strike price to the nearest step (50 for NIFTY, 100 for BANKNIFTY)."""
    return int(round(val / step) * step)

def load_master():
    """Loads and caches angel master JSON in memory."""
    global _CACHED_MASTER
    if _CACHED_MASTER is not None:
        return _CACHED_MASTER
    if os.path.exists(MASTER_PATH):
        try:
            with open(MASTER_PATH, 'r', encoding='utf-8') as f:
                _CACHED_MASTER = json.load(f)
                return _CACHED_MASTER
        except Exception as e:
            print(f"[options_helper] Error loading angel master: {e}", file=sys.stderr)
    return []

def parse_expiry_str(exp_str):
    """Parses '23NOV2026' into date(2026, 11, 23)."""
    try:
        dd = int(exp_str[:2])
        mm = MONTH_MAP[exp_str[2:5].upper()]
        yy = int(exp_str[5:])
        return date(yy, mm, dd)
    except Exception:
        return None

def format_expiry_display(exp_date, exp_str):
    """
    Returns tuple:
    (exp_date, master_code, display_date, short_code)
    e.g. (date(2026,11,23), '23NOV2026', '23-NOV-2026', '23NOV')
    """
    mon_name = exp_str[2:5].upper()
    dd = f"{exp_date.day:02d}"
    display = f"{dd}-{mon_name}-{exp_date.year}"
    short_code = f"{dd}{mon_name}"
    return exp_date, exp_str, display, short_code

def get_next_expiry(symbol, master=None):
    """
    Finds the active upcoming option expiry on or after today.
    Returns (exp_date, master_code, display_date, short_code).
    """
    if master is None:
        master = load_master()
    today = datetime.now().date()
    candidates = set()
    for row in master:
        if row.get('name') == symbol and row.get('instrumenttype') == 'OPTIDX':
            exp = row.get('expiry')
            if exp:
                d = parse_expiry_str(exp)
                if d and d >= today:
                    candidates.add((d, exp))
    if not candidates:
        # Fallback to current month end
        d = today
        return d, "23NOV2026", "23-NOV-2026", "23NOV"
    sorted_cand = sorted(list(candidates), key=lambda x: x[0])
    best_date, best_exp = sorted_cand[0]
    return format_expiry_display(best_date, best_exp)

def compute_dynamic_strikes(symbol, spot_price):
    """
    Calculates exact dynamic 09:20 AM Strangle strikes:
    - NIFTY 50:
      Call Strike = +1.0% OTM rounded to nearest 50
      Put Strike  = -1.0% OTM rounded to nearest 50
      Call Hedge  = +2.0% OTM rounded to nearest 50
      Put Hedge   = -2.0% OTM rounded to nearest 50
      Lot size    = 25
    - BANKNIFTY:
      Call Strike = +1.2% OTM rounded to nearest 100
      Put Strike  = -1.2% OTM rounded to nearest 100
      Call Hedge  = +2.2% OTM rounded to nearest 100
      Put Hedge   = -2.2% OTM rounded to nearest 100
      Lot size    = 15
    """
    spot = float(spot_price)
    if symbol == 'BANKNIFTY':
        call_sell = round_strike(spot * 1.012, 100)
        put_sell = round_strike(spot * 0.988, 100)
        call_hedge = round_strike(spot * 1.022, 100)
        put_hedge = round_strike(spot * 0.978, 100)
        lot_size = 15
        margin_hedged = "₹55,000"
    else:  # NIFTY
        call_sell = round_strike(spot * 1.010, 50)
        put_sell = round_strike(spot * 0.990, 50)
        call_hedge = round_strike(spot * 1.020, 50)
        put_hedge = round_strike(spot * 0.980, 50)
        lot_size = 25
        margin_hedged = "₹48,500"

    return {
        "symbol": symbol,
        "spot": spot,
        "lotSize": lot_size,
        "marginHedged": margin_hedged,
        "callSellStrike": call_sell,
        "putSellStrike": put_sell,
        "callHedgeStrike": call_hedge,
        "putHedgeStrike": put_hedge
    }

def find_contract(master, symbol, exp_master_code, strike, opt_type):
    """
    Finds token and trading symbol in master for given criteria.
    opt_type: 'CE' or 'PE'
    """
    target_strike = float(strike) * 100
    for row in master:
        if row.get('name') == symbol and row.get('expiry') == exp_master_code and row.get('instrumenttype') == 'OPTIDX':
            sym = row.get('symbol', '')
            if sym.endswith(opt_type):
                s_val = float(row.get('strike', 0))
                if abs(s_val - target_strike) < 1.0:
                    return {
                        "token": row.get('token'),
                        "symbol": sym,
                        "strike": strike,
                        "type": opt_type
                    }
    return None

def fetch_live_quotes(nfo_tokens=None, nse_tokens=None):
    """
    Fetches live market quotes for tokens from Angel One SmartAPI via Node.
    Returns dict: { token: { 'ltp': float, 'open': float, 'high': float, 'low': float, 'close': float, 'symbol': str } }
    """
    nfo_list = list(nfo_tokens) if nfo_tokens else []
    nse_list = list(nse_tokens) if nse_tokens else ['99926000', '99926009']

    node_script = f"""
const axios = require('axios');
const angelAuth = require('./angelone/auth');
const env = require('./config/env');

(async () => {{
  try {{
    const authRes = await angelAuth.login();
    const session = authRes.session;
    const apiKey = env.angel.apiKey();
    const headers = {{
      'Authorization': 'Bearer ' + session.jwtToken,
      'Content-Type': 'application/json',
      'Accept': 'application/json',
      'X-UserType': 'USER',
      'X-SourceID': 'WEB',
      'X-ClientLocalIP': '127.0.0.1',
      'X-ClientPublicIP': '127.0.0.1',
      'X-MACAddress': 'fe80::1',
      'X-PrivateKey': apiKey
    }};
    const res = await axios.post('https://apiconnect.angelone.in/rest/secure/angelbroking/market/v1/quote/', {{
      mode: 'FULL',
      exchangeTokens: {{
        NFO: {json.dumps(nfo_list)},
        NSE: {json.dumps(nse_list)}
      }}
    }}, {{ headers, timeout: 8000 }});
    const fetched = res.data?.data?.fetched || [];
    const map = {{}};
    fetched.forEach(item => {{
      map[item.symbolToken] = {{
        ltp: item.ltp,
        open: item.open,
        high: item.high,
        low: item.low,
        close: item.close,
        symbol: item.tradingSymbol
      }};
    }});
    console.log(JSON.stringify(map));
  }} catch (err) {{
    console.error(JSON.stringify({{ error: err.message }}));
  }}
}})();
"""
    try:
        proc = subprocess.run(['node', '-e', node_script], capture_output=True, text=True, cwd='.', timeout=12)
        if proc.returncode == 0 and proc.stdout.strip():
            quotes = json.loads(proc.stdout.strip())
            return quotes
    except Exception as e:
        print(f"[options_helper] Error fetching quotes: {e}", file=sys.stderr)
    return {}
