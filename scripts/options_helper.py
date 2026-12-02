"""
scripts/options_helper.py
-------------------------
Centralized utility module for dynamic options strike selection, Angel One token resolution,
and real-time quote fetching for the 09:20 AM Systematic Strangle Engine.
"""

import os
import sys
import json
import math
import subprocess
from datetime import datetime, date, timedelta

MASTER_PATH = '.freebuff/angel_master.json'
HOLIDAYS_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'common', 'market', 'tradingHolidays.json')
_CACHED_MASTER = None

def is_market_holiday(target_date=None):
    """
    Checks if a given date (or today in IST) is an NSE market holiday or weekend.
    Returns (is_holiday: bool, reason: str).
    """
    if target_date is None:
        target_date = datetime.now().date()
    elif isinstance(target_date, datetime):
        target_date = target_date.date()

    # Check weekend (Saturday = 5, Sunday = 6)
    if target_date.weekday() in (5, 6):
        day_name = target_date.strftime('%A')
        return True, f"Weekend ({day_name})"

    # Check NSE Trading Holidays JSON
    date_str = target_date.strftime('%Y-%m-%d')
    if os.path.exists(HOLIDAYS_PATH):
        try:
            with open(HOLIDAYS_PATH, 'r', encoding='utf-8') as f:
                h_data = json.load(f)
                india_holidays = h_data.get('india', {})
                if date_str in india_holidays:
                    return True, india_holidays[date_str]
        except Exception as e:
            print(f"[options_helper] Error reading holidays: {e}", file=sys.stderr)

    return False, ""

MONTH_MAP = {
    'JAN': 1, 'FEB': 2, 'MAR': 3, 'APR': 4, 'MAY': 5, 'JUN': 6,
    'JUL': 7, 'AUG': 8, 'SEP': 9, 'OCT': 10, 'NOV': 11, 'DEC': 12
}

def round_strike(val, step, mode='nearest'):
    """
    Rounds strike price to a step (50 for NIFTY, 100 for BANKNIFTY).

    mode='ceil'  -> never below val (use for SELL CALL: keeps the strike at or above +X% OTM)
    mode='floor' -> never above val (use for SELL PUT:  keeps the strike at or below -X% OTM)
    mode='nearest' -> legacy behaviour.

    The old nearest-rounding could pull a wing strike back inside the intended
    corridor (e.g. 25146 -> 25150 for the put, i.e. only 0.98% away instead of 1%).
    """
    raw = val / float(step)
    if mode == 'ceil':
        n = math.ceil(raw - 1e-9)
    elif mode == 'floor':
        n = math.floor(raw + 1e-9)
    else:
        n = round(raw)
    return int(n * step)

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
        # Master is missing/stale: derive a real date instead of the old hardcoded 23NOV2026.
        # The live engine's active contracts (23-NOV-2026, 09-NOV-2026, 19-OCT-2026) all fall on
        # a MONDAY, so Monday is the weekly expiry weekday this book actually rolls on.
        d = today + timedelta(days=(0 - today.weekday()) % 7)   # next Monday (today if Monday)
        exp = d.strftime('%d%b%Y').upper()
        return format_expiry_display(d, exp)
    sorted_cand = sorted(list(candidates), key=lambda x: x[0])
    best_date, best_exp = sorted_cand[0]
    return format_expiry_display(best_date, best_exp)

def compute_dynamic_strikes(symbol, spot_price, otm_mult=None, skew_pct=0.0):
    """
    Calculates calibrated dynamic Strangle strikes across all indices with Asymmetric Skew support.
    Calibrated to 1.5% - 1.7% OTM base corridor:
    - If skew_pct > 0 (Bullish Momentum / Gap Up Continuation):
      Expands Call strike outward (+1.8% to +2.0% OTM) to give runway, preventing false SL hits.
    - If skew_pct < 0 (Bearish Drift):
      Expands Put strike downward (-1.8% to -2.0% OTM).
    """
    spot = float(spot_price)
    sym_u = str(symbol).upper()

    # Index parameters: (strike_step, lot_size, default_otm, hedge_otm, margin_hedged)
    # Real SPAN + Exposure Margin verified via Angel One Official RMS Margin API (batch/v1)
    idx_config = {
        'NIFTY':       (50,  65, 0.015, 0.030, "₹92,500"),
        'BANKNIFTY':   (100, 30, 0.016, 0.032, "₹1,07,000"),
        'FINNIFTY':    (50,  65, 0.015, 0.030, "₹84,000"),
        'SENSEX':      (100, 20, 0.015, 0.030, "₹1,05,000"),
        'MIDCPNIFTY':  (25,  75, 0.018, 0.035, "₹78,000"),
        'BANKEX':      (100, 30, 0.016, 0.032, "₹98,000"),
        'NIFTYNXT50':  (100, 25, 0.018, 0.035, "₹72,000")
    }

    step, lot, def_otm, hdg_otm, margin = idx_config.get(sym_u, (50, 65, 0.015, 0.030, "₹92,500"))
    base_otm = float(otm_mult) if otm_mult is not None else def_otm

    skew = float(skew_pct or 0.0)
    call_otm = base_otm + max(0.0, skew)
    put_otm = base_otm + max(0.0, -skew)

    call_hdg_otm = hdg_otm + max(0.0, skew)
    put_hdg_otm = hdg_otm + max(0.0, -skew)

    call_sell = round_strike(spot * (1.0 + call_otm), step, 'ceil')
    put_sell = round_strike(spot * (1.0 - put_otm), step, 'floor')
    call_hedge = round_strike(spot * (1.0 + call_hdg_otm), step, 'ceil')
    put_hedge = round_strike(spot * (1.0 - put_hdg_otm), step, 'floor')

    return {
        "symbol": sym_u,
        "spot": spot,
        "lotSize": lot,
        "marginHedged": margin,
        "otmPct": round(base_otm * 100, 2),
        "callOtmPct": round(call_otm * 100, 2),
        "putOtmPct": round(put_otm * 100, 2),
        "skewPct": round(skew * 100, 2),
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
    closest = None
    min_diff = 9999999
    for row in master:
        if row.get('name') == symbol and row.get('expiry') == exp_master_code and row.get('instrumenttype') == 'OPTIDX':
            sym = row.get('symbol', '')
            if sym.endswith(opt_type):
                s_val = float(row.get('strike', 0))
                diff = abs(s_val - target_strike)
                if diff < 1.0:
                    return {
                        "token": row.get('token'),
                        "symbol": sym,
                        "strike": strike,
                        "type": opt_type
                    }
                if diff < min_diff:
                    min_diff = diff
                    closest = {
                        "token": row.get('token'),
                        "symbol": sym,
                        "strike": int(round(s_val / 100)),
                        "type": opt_type
                    }
    return closest

def fetch_live_quotes(nfo_tokens=None, nse_tokens=None, bse_tokens=None):
    """
    Fetches live market quotes for tokens across NFO, NSE, and BSE.
    First checks local running Server.js on port 4000 (instant live WebSocket prices, no rate limits).
    Falls back to Angel One SmartAPI via Node if needed.
    Returns dict: { token: { 'ltp': float, 'open': float, 'high': float, 'low': float, 'close': float, 'symbol': str } }
    """
    map_res = {}
    nfo_list = list(nfo_tokens) if nfo_tokens else []
    nse_list = list(nse_tokens) if nse_tokens else ['99926000', '99926009']
    bse_list = list(bse_tokens) if bse_tokens else []

    # 1. Fast local Server.js WebSocket feed query
    try:
        import urllib.request
        req = urllib.request.Request('http://127.0.0.1:4000/api/scalping/board', headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            board_quotes = data.get('quotes', {})
            # Map index prices
            if 'NIFTY' in board_quotes and board_quotes['NIFTY'].get('price'):
                p = float(board_quotes['NIFTY']['price'])
                map_res['99926000'] = {'ltp': p, 'open': p, 'high': p, 'low': p, 'close': p, 'symbol': 'NIFTY'}
            if 'BANKNIFTY' in board_quotes and board_quotes['BANKNIFTY'].get('price'):
                p = float(board_quotes['BANKNIFTY']['price'])
                map_res['99926009'] = {'ltp': p, 'open': p, 'high': p, 'low': p, 'close': p, 'symbol': 'BANKNIFTY'}
            # Check options in strangleTracker
            st = data.get('strangleTracker', {})
            for idx_key in ['nifty', 'bankNifty']:
                idx_data = st.get(idx_key, {})
                for leg_key in ['callLeg', 'putLeg', 'callHedge', 'putHedge']:
                    leg = idx_data.get(leg_key, {})
                    tok = str(leg.get('token') or '')
                    ltp = float(leg.get('currentPrem') or leg.get('ltp') or leg.get('entryPrem') or 0.0)
                    if tok and ltp > 0:
                        map_res[tok] = {'ltp': ltp, 'open': float(leg.get('entryPrem') or ltp), 'high': ltp, 'low': ltp, 'close': ltp, 'symbol': leg.get('brokerSymbol', '')}
    except Exception:
        pass

    # If all requested tokens found in local feed, return immediately!
    all_needed = set(nfo_list + nse_list + bse_list)
    if all_needed and all_needed.issubset(set(map_res.keys())):
        return map_res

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
    const exchangeTokens = {{
      NFO: {json.dumps(nfo_list)},
      NSE: {json.dumps(nse_list)}
    }};
    if ({json.dumps(bse_list)}.length > 0) {{
      exchangeTokens.BSE = {json.dumps(bse_list)};
    }}
    const res = await axios.post('https://apiconnect.angelone.in/rest/secure/angelbroking/market/v1/quote/', {{
      mode: 'FULL',
      exchangeTokens: exchangeTokens
    }}, {{ headers, timeout: 20000 }});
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
        proc = subprocess.run(['node', '-e', node_script], capture_output=True, text=True, cwd='.', timeout=30)
        if proc.returncode == 0 and proc.stdout.strip():
            quotes = json.loads(proc.stdout.strip())
            return quotes
    except Exception as e:
        print(f"[options_helper] Error fetching quotes: {e}", file=sys.stderr)
    return {}

def fetch_0920_spot(target_date_str=None):
    """
    Fetches the 09:20 AM IST Spot price for NIFTY 50 and BANKNIFTY.
    First attempts 1-minute candle query for 09:20:00 IST.
    Falls back to market open quote if historical candles are unavailable.
    Returns (nf_spot: float, bn_spot: float).
    """
    if not target_date_str:
        target_date_str = datetime.now().strftime('%Y-%m-%d')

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

    const fromDate = '{target_date_str} 09:15';
    const toDate = '{target_date_str} 09:30';

    let nfSpot = null;
    let bnSpot = null;

    try {{
      const resNf = await axios.post('https://apiconnect.angelone.in/rest/secure/angelbroking/historical/v1/getCandleData', {{
        exchange: 'NSE',
        symboltoken: '99926000',
        interval: 'ONE_MINUTE',
        fromdate: fromDate,
        todate: toDate
      }}, {{ headers, timeout: 10000 }});
      const dataNf = resNf.data?.data || [];
      const cNf = dataNf.find(c => c[0].includes('09:20:00')) || dataNf[0];
      if (cNf) nfSpot = cNf[1];
    }} catch (_) {{}}

    try {{
      const resBn = await axios.post('https://apiconnect.angelone.in/rest/secure/angelbroking/historical/v1/getCandleData', {{
        exchange: 'NSE',
        symboltoken: '99926009',
        interval: 'ONE_MINUTE',
        fromdate: fromDate,
        todate: toDate
      }}, {{ headers, timeout: 10000 }});
      const dataBn = resBn.data?.data || [];
      const cBn = dataBn.find(c => c[0].includes('09:20:00')) || dataBn[0];
      if (cBn) bnSpot = cBn[1];
    }} catch (_) {{}}

    console.log(JSON.stringify({{ nfSpot, bnSpot }}));
  }} catch (err) {{
    console.error(JSON.stringify({{ error: err.message }}));
  }}
}})();
"""
    try:
        proc = subprocess.run(['node', '-e', node_script], capture_output=True, text=True, cwd='.', timeout=30)
        if proc.returncode == 0 and proc.stdout.strip():
            res = json.loads(proc.stdout.strip())
            nf = float(res.get('nfSpot') or 0.0)
            bn = float(res.get('bnSpot') or 0.0)
            if nf > 0 and bn > 0:
                return nf, bn
    except Exception as e:
        print(f"[options_helper] Error fetching 09:20 candles: {e}", file=sys.stderr)

    # Fallback to spot quotes
    q = fetch_live_quotes(None, ['99926000', '99926009'])
    # Return 0.0 rather than a made-up index level: callers must refuse to trade on it
    # instead of locking a fabricated entry spot into the day's strikes.
    nf = float(q.get('99926000', {}).get('ltp') or q.get('99926000', {}).get('open') or 0.0)
    bn = float(q.get('99926009', {}).get('ltp') or q.get('99926009', {}).get('open') or 0.0)
    return nf, bn


def fetch_0920_opening_momentum(target_date_str=None):
    """
    Analyzes the 09:15 - 09:19:59 AM IST opening momentum for NIFTY and BANKNIFTY.
    Compares:
    1. Overnight Gap % vs previous session close
    2. 09:15 to 09:19 candle velocity: (Close_0919 - Open_0915) / Open_0915

    Returns dict with keys 'nifty' and 'bankNifty':
    {
      'spot_0920': float,
      'open_0915': float,
      'close_0919': float,
      'candle_move_pct': float,
      'regime': 'RUNAWAY_EXPANSION_BULLISH' | 'RUNAWAY_EXPANSION_BEARISH' | 'FADE_CONSOLIDATION',
      'skew_pct': float,  # +0.004 for call skew, -0.004 for put skew, 0.0 for symmetric
      'silence_adj': int  # -25 for expansion, +15 for consolidation
    }
    """
    if not target_date_str:
        target_date_str = datetime.now().strftime('%Y-%m-%d')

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

    const fromDate = '{target_date_str} 09:15';
    const toDate = '{target_date_str} 09:21';

    async function getCandles(tok) {{
      try {{
        const res = await axios.post('https://apiconnect.angelone.in/rest/secure/angelbroking/historical/v1/getCandleData', {{
          exchange: 'NSE',
          symboltoken: tok,
          interval: 'ONE_MINUTE',
          fromdate: fromDate,
          todate: toDate
        }}, {{ headers, timeout: 8000 }});
        return res.data?.data || [];
      }} catch (_) {{ return []; }}
    }}

    const dataNf = await getCandles('99926000');
    const dataBn = await getCandles('99926009');

    console.log(JSON.stringify({{ dataNf, dataBn }}));
  }} catch (err) {{
    console.error(JSON.stringify({{ error: err.message }}));
  }}
}})();
"""
    result = {
        'nifty': {
            'spot_0920': 0.0,
            'open_0915': 0.0,
            'close_0919': 0.0,
            'candle_move_pct': 0.0,
            'regime': 'FADE_CONSOLIDATION',
            'skew_pct': 0.0,
            'silence_adj': 15
        },
        'bankNifty': {
            'spot_0920': 0.0,
            'open_0915': 0.0,
            'close_0919': 0.0,
            'candle_move_pct': 0.0,
            'regime': 'FADE_CONSOLIDATION',
            'skew_pct': 0.0,
            'silence_adj': 15
        }
    }

    try:
        proc = subprocess.run(['node', '-e', node_script], capture_output=True, text=True, cwd='.', timeout=25)
        if proc.returncode == 0 and proc.stdout.strip():
            raw = json.loads(proc.stdout.strip())
            for key, candles in [('nifty', raw.get('dataNf', [])), ('bankNifty', raw.get('dataBn', []))]:
                if candles and len(candles) >= 2:
                    op_0915 = float(candles[0][1])
                    c_0919 = float(candles[-1][4])
                    c_0920 = float(candles[-1][1])
                    pct = ((c_0919 - op_0915) / op_0915) * 100 if op_0915 > 0 else 0.0
                    result[key]['open_0915'] = round(op_0915, 2)
                    result[key]['close_0919'] = round(c_0919, 2)
                    result[key]['spot_0920'] = round(c_0920, 2)
                    result[key]['candle_move_pct'] = round(pct, 2)

                    if pct > 0.12:
                        result[key]['regime'] = 'RUNAWAY_EXPANSION_BULLISH'
                        result[key]['skew_pct'] = 0.004  # +0.4% outward Call strike expansion (1.5% -> 1.9% OTM)
                        result[key]['silence_adj'] = -25
                    elif pct < -0.12:
                        result[key]['regime'] = 'RUNAWAY_EXPANSION_BEARISH'
                        result[key]['skew_pct'] = -0.004 # -0.4% downward Put strike expansion (-1.5% -> -1.9% OTM)
                        result[key]['silence_adj'] = -25
                    else:
                        result[key]['regime'] = 'FADE_CONSOLIDATION'
                        result[key]['skew_pct'] = 0.0
                        result[key]['silence_adj'] = 15
    except Exception as e:
        print(f"[options_helper] Opening momentum fetch warning: {e}", file=sys.stderr)

    return result


def fetch_0920_option_candles(tokens, target_date_str=None):
    """
    Fetches the exact 09:20:00 AM IST 1-minute candle price for each NFO option token.
    Allows exact retroactive reconstruction of 09:20 entry premiums if laptop was opened later.
    Returns dict { str(token): float(price) }.
    """
    if not tokens:
        return {}
    if not target_date_str:
        target_date_str = datetime.now().strftime('%Y-%m-%d')

    tok_list = json.dumps([str(t) for t in tokens if t])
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

    const fromDate = '{target_date_str} 09:15';
    const toDate = '{target_date_str} 09:30';
    const tokens = {tok_list};
    const out = {{}};

    for (const tok of tokens) {{
      try {{
        const res = await axios.post('https://apiconnect.angelone.in/rest/secure/angelbroking/historical/v1/getCandleData', {{
          exchange: 'NFO',
          symboltoken: String(tok),
          interval: 'ONE_MINUTE',
          fromdate: fromDate,
          todate: toDate
        }}, {{ headers, timeout: 6000 }});
        const data = res.data?.data || [];
        const c20 = data.find(c => c[0].includes('09:20:00')) || data[0];
        if (c20 && c20[1] > 0) {{
          out[String(tok)] = Number(c20[1]);
        }}
      }} catch (_) {{}}
    }}
    console.log(JSON.stringify(out));
  }} catch (err) {{
    console.log(JSON.stringify({{}}));
  }}
}})();
"""
    try:
        proc = subprocess.run(['node', '-e', node_script], capture_output=True, text=True, cwd='.', timeout=35)
        if proc.returncode == 0 and proc.stdout.strip():
            return json.loads(proc.stdout.strip())
    except Exception as e:
        print(f"[options_helper] Error fetching option 09:20 candles: {e}", file=sys.stderr)
    return {}


def fetch_live_gift_nifty():
    """Fetches live GIFT NIFTY (NSE IFSC) quote."""
    import urllib.request, json
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
        req = urllib.request.Request('https://groww.in/indices/global-indices/sgx-nifty', headers=headers)
        html = urllib.request.urlopen(req, timeout=6).read().decode('utf-8')
        idx = html.find('__NEXT_DATA__')
        if idx != -1:
            s = html[idx:]
            s1 = s.find('>')
            s2 = s.find('</script>')
            d = json.loads(s[s1+1:s2])
            pd = d.get('props', {}).get('pageProps', {}).get('globalIndicesData', {}).get('priceData', {})
            val = float(pd.get('value') or 0.0)
            if val > 10000:
                chg = float(pd.get('dayChange') or 0.0)
                pct = float(pd.get('dayChangePerc') or 0.0)
                cls = float(pd.get('close') or (val - chg))
                return {
                    'symbol': 'GIFT NIFTY',
                    'price': val,
                    'change': chg,
                    'changePct': pct,
                    'close': cls,
                    'status': 'LIVE'
                }
    except Exception as e:
        pass
    return None
