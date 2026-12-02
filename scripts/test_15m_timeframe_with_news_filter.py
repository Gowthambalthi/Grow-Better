"""
scripts/test_15m_timeframe_with_news_filter.py
----------------------------------------------
Tests the System on a brand new, previously untested timeframe:
- Timeframe: 15-Minute Bars (data/ohlcv_15m, 1,066 NSE stocks, March to October 2026)
- Evaluates:
  1. Baseline 15-Minute Structural Breakout Engine
  2. 15-Minute Structural Breakout Engine WITH News Filter (data/news/items.jsonl)
     - Rejects any stock with negative news ('DOWN' direction / negative catalyst) within 48 hours of signal.
- Accounts for realistic Zerodha delivery friction (0.28%).
"""

import os, glob, json, sys, math
sys.path.append(os.getcwd())
import numpy as np
import pandas as pd
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

OHLCV_15M_DIR = "data/ohlcv_15m"
NIFTY_15M_PATH = "data/ohlcv_15m/NIFTYBEES.json"
NEWS_PATH = "data/news/items.jsonl"
FRICTION = 0.0028

# 1. Load 15m NIFTY for Regime
with open(NIFTY_15M_PATH) as f: n_candles = json.load(f)['candles']
n_dates = [c[0][:10] for c in n_candles]
n_ts = [c[0] for c in n_candles]
n_closes = np.array([float(c[4]) for c in n_candles])
# On 15m, 50-period EMA on daily is ~25 bars/day * 50 = 1250 bars, or daily close
# Let's compute daily closes for NIFTY to get true daily 50 EMA
df_n = pd.DataFrame(n_candles, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
df_n['date'] = df_n['ts'].str.slice(0, 10)
for col in ['o', 'h', 'l', 'c', 'v']: df_n[col] = pd.to_numeric(df_n[col], errors='coerce')
n_daily = df_n.groupby('date').agg({'c': 'last'}).dropna()
n_daily['ema50'] = n_daily['c'].ewm(span=50).mean()
n_regime = (n_daily['c'] > n_daily['ema50']).to_dict()

# 2. Build Negative News Map from data/news/items.jsonl
print("Loading News Catalog from data/news/items.jsonl...")
negative_news_map = defaultdict(set) # symbol -> set of dates with negative news
if os.path.exists(NEWS_PATH):
    with open(NEWS_PATH, encoding='utf-8') as f:
        for line in f:
            try:
                item = json.loads(line)
                dt = item.get('date') or item.get('harvestedAt', '')[:10]
                direction = item.get('direction', 'neutral')
                if direction == 'DOWN':
                    for s in item.get('symbols', []):
                        negative_news_map[s].add(dt)
            except: pass
print(f"Loaded negative news events across {len(negative_news_map)} symbols.")

def calculate_atr(highs, lows, closes, period=14):
    tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
    tr = np.insert(tr, 0, highs[0] - lows[0])
    return pd.Series(tr).rolling(period, min_periods=1).mean().values

def scan_symbol_15m(f_path):
    sym = os.path.basename(f_path).replace('.json', '')
    try:
        with open(f_path) as fp: c = json.load(fp).get('candles', [])
        if len(c) < 300: return []
        
        ts_list = [x[0] for x in c]
        dates = [x[0][:10] for x in c]
        opens = np.array([float(x[1]) for x in c])
        highs = np.array([float(x[2]) for x in c])
        lows = np.array([float(x[3]) for x in c])
        closes = np.array([float(x[4]) for x in c])
        vols = np.array([float(x[5]) for x in c])
        n = len(dates)

        ema20 = pd.Series(closes).ewm(span=20).mean().values
        ema50 = pd.Series(closes).ewm(span=50).mean().values
        ema200 = pd.Series(closes).ewm(span=200).mean().values
        vol_sma20 = pd.Series(vols).rolling(20).mean().values
        atr14 = calculate_atr(highs, lows, closes, 14)

        signals = []
        last_trade_idx = -999

        # On 15m, 1 day = 25 candles. Lookback of 60 bars = 2.4 days of consolidation.
        for i in range(150, n - 50):
            if i - last_trade_idx < 35: continue # Separation between trades (~1.5 days)
            dt = dates[i]

            # 1. Market Gate (NIFTY Daily > 50 EMA)
            if not n_regime.get(dt, False): continue

            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.50: continue

            # Stage 2 Ribbon on 15m
            if c_now < ema50[i] or ema20[i] < ema50[i] or c_now < ema200[i]: continue

            # Upper 35% close on 15m bar
            rng = highs[i] - lows[i]
            if rng <= 0 or (highs[i] - c_now) / rng > 0.35: continue

            # Prior Trend on 15m (gain over last 100 bars >= 6%)
            prior_low = np.min(lows[i-100:i-25])
            if (closes[i] - prior_low) / prior_low < 0.06: continue

            # Base Consolidation on 15m (last 45 bars ~ 1.8 days of tight base)
            w_h = highs[i - 45 : i]
            w_l = lows[i - 45 : i]
            ceil = np.max(w_h)
            floor = np.min(w_l)
            depth = (ceil - floor) / ceil
            if depth < 0.025 or depth > 0.10: continue

            # Resistance touches (>= 2 distinct swing highs within 1.2% of ceiling)
            touches = 0
            for p in range(i - 43, i - 2):
                if highs[p] >= ceil * 0.988 and highs[p] >= highs[p-1] and highs[p] >= highs[p+1]:
                    touches += 1
            if touches < 2: continue

            # Breakout on bar i
            if not (c_now > ceil and closes[i-1] <= ceil * 1.004): continue

            pivot_price = ceil
            sl_price = floor * 0.995

            # CHECK NEWS FILTER: Has negative news in the last 48 hours?
            has_bad_news = False
            for offset in range(-2, 3):
                # check adjacent dates
                check_dt = dates[min(n-1, max(0, i + offset * 25))]
                if check_dt in negative_news_map.get(sym, set()):
                    has_bad_news = True
                    break

            # Realistic execution on 15m: Enter next bar Open
            entry_p = opens[i+1]
            entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
            cur_stop = max(sl_price, entry_p_fric * 0.965) # 3.5% risk floor on 15m

            t1 = entry_p_fric * 1.045
            t2 = entry_p_fric * 1.090
            t1_hit = False
            trade_pnl = None
            exit_reason = None
            bars = 0
            exit_price_actual = None
            exit_date = None

            for k in range(i + 1, min(i + 51, n)):
                bars += 1
                o_k, h_k, l_k, c_k = opens[k], highs[k], lows[k], closes[k]

                # Stop loss
                if l_k <= cur_stop:
                    exit_price_actual = cur_stop
                    exit_p = cur_stop * (1.0 - FRICTION / 2.0)
                    trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
                    exit_reason = 'STOP_LOSS'
                    exit_date = ts_list[k]
                    break

                # Target 1
                if not t1_hit and h_k >= t1:
                    t1_hit = True
                    cur_stop = max(cur_stop, entry_p_fric * 1.0028)

                # Target 2
                if h_k >= t2:
                    exit_price_actual = t2
                    exit_p = t2 * (1.0 - FRICTION / 2.0)
                    trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric)
                    exit_reason = 'TARGET_2'
                    exit_date = ts_list[k]
                    break

            if trade_pnl is None:
                last_idx = min(i + 50, n - 1)
                exit_date = ts_list[last_idx]
                exit_price_actual = closes[last_idx]
                exit_p = exit_price_actual * (1.0 - FRICTION / 2.0)
                trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
                exit_reason = 'TIME_EXIT'

            signals.append({
                'sym': sym,
                'entry_ts': ts_list[i+1],
                'entry_price': round(float(entry_p), 2),
                'stop_price': round(float(cur_stop), 2),
                'exit_ts': exit_date,
                'exit_price': round(float(exit_price_actual), 2),
                'pnl_pct': round(float(trade_pnl * 100), 2),
                'win': bool(trade_pnl > 0),
                'has_bad_news': has_bad_news,
                'bars_held': bars,
                'exit_reason': exit_reason
            })
            last_trade_idx = i

        return signals
    except: return []

def main():
    files = glob.glob(f"{OHLCV_15M_DIR}/*.json")
    print(f"Scanning {len(files)} stocks on 15-Minute Timeframe (March to October 2026)...")
    
    with ProcessPoolExecutor() as executor:
        results = list(executor.map(scan_symbol_15m, files))
    
    all_trades = [t for sub in results for t in sub]
    print(f"Total 15-Minute Trades Generated: {len(all_trades)}")

    # 1. Baseline Performance (All Trades)
    wins = [t for t in all_trades if t['win']]
    losses = [t for t in all_trades if not t['win']]
    wr = len(wins) / len(all_trades) * 100 if all_trades else 0
    gw = sum(t['pnl_pct'] for t in wins)
    gl = abs(sum(t['pnl_pct'] for t in losses))
    pf = gw / gl if gl > 0 else 0
    exp = np.mean([t['pnl_pct'] for t in all_trades]) if all_trades else 0
    tot = sum(t['pnl_pct'] for t in all_trades)

    print("\n" + "=" * 90)
    print("  RESULTS ON 15-MINUTE TIMEFRAME: BASELINE (WITHOUT NEWS FILTER)")
    print("=" * 90)
    print(f"Total Trades: {len(all_trades)} | Wins: {len(wins)} | Losses: {len(losses)}")
    print(f"Win Rate: {wr:.2f}% | Profit Factor: {pf:.2f} | Net Expectancy: {exp:+.2f}% / trade | Cumulative PnL: {tot:+.2f}%")

    # 2. Performance WITH News Filter (Rejecting Bad News)
    clean_trades = [t for t in all_trades if not t['has_bad_news']]
    c_wins = [t for t in clean_trades if t['win']]
    c_losses = [t for t in clean_trades if not t['win']]
    c_wr = len(c_wins) / len(clean_trades) * 100 if clean_trades else 0
    c_gw = sum(t['pnl_pct'] for t in c_wins)
    c_gl = abs(sum(t['pnl_pct'] for t in c_losses))
    c_pf = c_gw / c_gl if c_gl > 0 else 0
    c_exp = np.mean([t['pnl_pct'] for t in clean_trades]) if clean_trades else 0
    c_tot = sum(t['pnl_pct'] for t in clean_trades)

    # 3. Bad News Trades (What was filtered out)
    bad_trades = [t for t in all_trades if t['has_bad_news']]
    b_wins = len([t for t in bad_trades if t['win']])
    b_losses = len([t for t in bad_trades if not t['win']])

    print("\n" + "=" * 90)
    print("  RESULTS ON 15-MINUTE TIMEFRAME: WITH NEWS FILTER ACTIVE")
    print("=" * 90)
    print(f"Filtered Out Bad News Trades: {len(bad_trades)} ({b_wins}W / {b_losses}L - Bad News Win Rate: {b_wins/len(bad_trades)*100 if bad_trades else 0:.1f}%)")
    print(f"Clean Trades Taken: {len(clean_trades)} | Wins: {len(c_wins)} | Losses: {len(c_losses)}")
    print(f"Upgraded Win Rate: {c_wr:.2f}% | Profit Factor: {c_pf:.2f} | Net Expectancy: {c_exp:+.2f}% / trade | Cumulative PnL: {c_tot:+.2f}%")

if __name__ == '__main__':
    main()
