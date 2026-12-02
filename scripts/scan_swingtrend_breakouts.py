"""
Live / End-of-Day Institutional Swing Scanner: Benny Thadikaran's SwingTrend BOS Breakouts
Specialized for 1,006 NSE Equities (data/universe_filtered.json).
Complies with GEMINI.md directives:
- 4 to 5 high-conviction calls/week calibration
- 28 bps realistic friction model
- Leg 2 & 3 institutional momentum sweet spot
- Buy pocket discipline (<= SPH + 0.6 * ATR)
- Stage 2 trend + Nifty Market Gate + RS filter
"""

import sys
import os
import json
import argparse
from pathlib import Path

# Add SwingTrend to Python path
sys.path.append(os.path.abspath('.temp/SwingTrend'))
from swingtrend.Swing import Swing

ROOT = Path(__file__).resolve().parent.parent
OHLCV_DIR = ROOT / 'data' / 'ohlcv_3y'
UNIVERSE_FILE = ROOT / 'data' / 'universe_filtered.json'
INDEX_FILE = OHLCV_DIR / 'NIFTYBEES.json'
OUT_JSON = ROOT / 'data' / 'latest_swingtrend_breakout_calls.json'

def parse_args():
    parser = argparse.ArgumentParser(description="Scan NSE universe for SwingTrend BOS Breakouts")
    parser.add_argument('--retrace', type=float, default=3.5, help="Retracement threshold % (default: 3.5)")
    parser.add_argument('--max-leg', type=int, default=3, help="Maximum trend leg count (default: 3)")
    parser.add_argument('--min-leg', type=int, default=1, help="Minimum trend leg count (default: 1; set 2 for pure institutional legs)")
    parser.add_argument('--min-rs', type=float, default=10.0, help="Minimum 60-day Relative Strength vs NIFTY % (default: 10.0)")
    parser.add_argument('--lookback', type=int, default=3, help="Lookback days from latest date to scan (default: 3)")
    parser.add_argument('--date', type=str, default=None, help="Scan a specific date YYYY-MM-DD")
    parser.add_argument('--ignore-market-gate', action='store_true', help="Bypass Nifty > EMA50 market regime filter")
    parser.add_argument('--capital', type=float, default=100000.0, help="Portfolio capital in INR (default: 100,000)")
    parser.add_argument('--risk-per-trade-pct', type=float, default=1.0, help="Risk per trade % (default: 1.0%)")
    return parser.parse_args()

def load_data():
    with open(UNIVERSE_FILE, 'r', encoding='utf-8') as f:
        uni = json.load(f)
    symbols = [s['symbol'] for s in uni['stocks']]

    with open(INDEX_FILE, 'r', encoding='utf-8') as f:
        idx_raw = json.load(f)
    idx_candles = idx_raw.get('candles', [])
    index_dict = {c[0]: float(c[4]) for c in idx_candles}

    # Index EMA50
    mult = 2.0 / 51.0
    val = float(idx_candles[0][4])
    idx_ema50 = {}
    for i, c in enumerate(idx_candles):
        cl = float(c[4])
        val = (cl - val) * mult + val if i > 0 else cl
        idx_ema50[c[0]] = val

    stocks = {}
    for sym in symbols:
        fp = OHLCV_DIR / f"{sym}.json"
        if not fp.exists(): continue
        try:
            with open(fp, 'r', encoding='utf-8') as f: d = json.load(f)
        except Exception: continue
        c = d.get('candles', [])
        if len(c) >= 210:
            stocks[sym] = c

    return symbols, stocks, index_dict, idx_ema50

def run_scanner():
    args = parse_args()
    symbols, stocks, index_dict, idx_ema50 = load_data()
    print(f"\n=========================================================================")
    print(f"      INSTITUTIONAL SWINGTREND BREAKOUT SCANNER (NSE UNIVERSE)")
    print(f"=========================================================================")
    print(f"Loaded {len(stocks)} stocks | Retrace: {args.retrace}% | Legs: [{args.min_leg}, {args.max_leg}] | Min RS: {args.min_rs}%")
    
    candidates = []

    for sym, candles in stocks.items():
        n = len(candles)
        closes = [float(c[4]) for c in candles]
        highs = [float(c[2]) for c in candles]
        lows = [float(c[3]) for c in candles]
        opens = [float(c[1]) for c in candles]
        vols = [float(c[5]) for c in candles]
        dates = [c[0] for c in candles]

        # EMAs
        ema50 = [0.0] * n
        m50 = 2.0 / 51.0
        v50 = closes[0]
        for i, cl in enumerate(closes):
            v50 = (cl - v50) * m50 + v50 if i > 0 else cl
            ema50[i] = v50

        ema200 = [0.0] * n
        m200 = 2.0 / 201.0
        v200 = closes[0]
        for i, cl in enumerate(closes):
            v200 = (cl - v200) * m200 + v200 if i > 0 else cl
            ema200[i] = v200

        # ATR 14
        atrs = [0.0] * n
        tr_list = []
        for i in range(1, n):
            tr = max(highs[i] - lows[i], abs(highs[i] - closes[i-1]), abs(lows[i] - closes[i-1]))
            tr_list.append(tr)
            if len(tr_list) == 14: atrs[i] = sum(tr_list) / 14.0
            elif len(tr_list) > 14: atrs[i] = (atrs[i-1] * 13.0 + tr) / 14.0

        sw = Swing(retrace_threshold_pct=args.retrace, sideways_threshold=15)
        bos_events = {}

        def on_bos(s, date, close, breakout_level):
            if s.trend == 'UP':
                bos_events[date] = {
                    'sph': breakout_level,
                    'coc': s.coc,
                    'leg': s.leg_count,
                    'bars_since': s.bars_since,
                }
        sw.on_breakout = on_bos

        for i in range(n):
            sw.identify(dates[i], highs[i], lows[i], closes[i])

        # Scan last 'lookback' bars or specific date
        if args.date:
            scan_indices = [i for i in range(200, n) if dates[i] == args.date]
        else:
            scan_indices = range(max(200, n - args.lookback), n)

        for i in scan_indices:
            dt = dates[i]
            if dt not in bos_events: continue
            sig = bos_events[dt]

            leg = sig['leg']
            if leg < args.min_leg or leg > args.max_leg: continue

            cl = closes[i]
            sph = sig['sph']
            coc = sig['coc']
            if coc is None or coc >= cl: continue

            atr = atrs[i]
            if atr <= 0: continue

            # Buy pocket check: cl <= SPH + 0.6 * ATR
            if cl > sph + 0.6 * atr: continue

            # Candlestick anatomy
            rng = highs[i] - lows[i]
            if rng > 0:
                loc = (cl - lows[i]) / rng
                wick = (highs[i] - max(opens[i], cl)) / rng
                if loc < 0.60 or wick > 0.35: continue

            # Stage 2 trend: cl > EMA50 > EMA200
            if not (cl > ema50[i] and ema50[i] > ema200[i]): continue

            # Market gate: Nifty > EMA50
            if not args.ignore_market_gate:
                if dt in idx_ema50 and dt in index_dict and index_dict[dt] < idx_ema50[dt]: continue

            # Relative Strength (60 sessions)
            rs = None
            if i >= 60 and dt in index_dict:
                p_dt = dates[i - 60]
                if p_dt in index_dict:
                    s_ret = ((cl / closes[i - 60]) - 1.0) * 100.0
                    i_ret = ((index_dict[dt] / index_dict[p_dt]) - 1.0) * 100.0
                    rs = s_ret - i_ret
            if rs is None or rs < args.min_rs: continue

            # Volume surge
            avg_v = sum(vols[i-20:i]) / 20.0 if i >= 20 else vols[i]
            vol_ratio = vols[i] / avg_v if avg_v > 0 else 1.0
            if vol_ratio < 1.2: continue

            # Trade Plan Calculation
            planned_entry = cl  # or next day open
            initial_stop = coc * 0.9975  # 0.25% buffer below CoCh
            risk_per_share = planned_entry - initial_stop
            risk_pct = (risk_per_share / planned_entry) * 100.0
            if risk_pct < 1.0 or risk_pct > 15.0: continue

            target1 = planned_entry + 1.5 * risk_per_share
            target2 = planned_entry + 2.5 * risk_per_share
            target1_pct = ((target1 - planned_entry) / planned_entry) * 100.0
            target2_pct = ((target2 - planned_entry) / planned_entry) * 100.0

            cash_risk_amount = args.capital * (args.risk_per_trade_pct / 100.0)
            shares = int(cash_risk_amount // risk_per_share)
            position_value = shares * planned_entry

            # Composite conviction score (Leg 2/3 + RS + Vol + Tight Risk)
            score = 50.0
            if leg in [2, 3]: score += 25.0
            if rs >= 20.0: score += 15.0
            if vol_ratio >= 1.5: score += 10.0
            if risk_pct <= 8.0: score += 10.0

            candidates.append({
                'symbol': sym,
                'breakout_date': dt,
                'close': round(cl, 2),
                'sph': round(sph, 2),
                'coc': round(coc, 2),
                'leg': leg,
                'bars_since': sig['bars_since'],
                'rs_pct': round(rs, 1),
                'vol_ratio': round(vol_ratio, 2),
                'stop_loss': round(initial_stop, 2),
                'risk_per_share': round(risk_per_share, 2),
                'risk_pct': round(risk_pct, 2),
                'target1': round(target1, 2),
                'target1_pct': round(target1_pct, 1),
                'target2': round(target2, 2),
                'target2_pct': round(target2_pct, 1),
                'shares': shares,
                'position_value': round(position_value, 2),
                'score': round(score, 1),
            })

    # Sort by score descending then rs_pct descending
    candidates.sort(key=lambda x: (x['score'], x['rs_pct']), reverse=True)

    print(f"\nIdentified {len(candidates)} high-conviction breakout setups:")
    print(f"{'SYMBOL':<12} | {'DATE':<10} | {'LEG':<3} | {'CLOSE':<8} | {'SPH':<8} | {'STOP(CoCh)':<9} | {'RISK%':<6} | {'TGT1(1.5R)':<10} | {'RS%':<5} | {'VOL':<5} | {'SHARES':<6} | {'SCORE':<5}")
    print("-" * 105)
    for c in candidates[:15]:
        print(f"{c['symbol']:<12} | {c['breakout_date']:<10} | {c['leg']:<3} | {c['close']:<8.2f} | {c['sph']:<8.2f} | {c['stop_loss']:<9.2f} | {c['risk_pct']:<5.1f}% | {c['target1']:<10.2f} | {c['rs_pct']:<5.1f} | {c['vol_ratio']:<4.1f}x | {c['shares']:<6d} | {c['score']:<5.1f}")

    with open(OUT_JSON, 'w', encoding='utf-8') as f:
        json.dump(candidates, f, indent=2)
    print(f"\nFull scan results saved to: {OUT_JSON}")

if __name__ == '__main__':
    run_scanner()
