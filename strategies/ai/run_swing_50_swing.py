import json, os
from collections import defaultdict

# Load successful symbols
with open('data/oct_2026_daily/_summary.json') as f:
    summary = json.load(f)

successful_symbols = [r['symbol'] for r in summary['results'] if r['candles'] > 0]
# Test first 50 symbols
test_symbols = successful_symbols[:50]

FETCHED_DIR = 'data/oct_2026_daily'
LOCAL_DIR = 'data/ohlcv_1m_full'

COST_BPS = 41.5578
SMA_TREND = 50
SMA_PULLBACK = 20
SWING_LOOKBACK = 10
RISK_REWARD = 2.0
MAX_HOLD_DAYS = 30

def load_local_daily(sym):
    path = os.path.join(LOCAL_DIR, sym + '.json')
    if not os.path.exists(path): 
        return None
    with open(path, 'r') as f: 
        data = json.load(f)
    candles = data.get('candles', [])
    if not candles: 
        return None
    daily = defaultdict(list)
    for c in candles:
        date = c[0].split()[0]
        daily[date].append(c)
    daily_bars = []
    for date, bars in sorted(daily.items()):
        o = bars[0][1]; h = max(b[2] for b in bars); l = min(b[3] for b in bars)
        c = bars[-1][4]; v = sum(b[5] for b in bars)
        daily_bars.append({'date': date, 'o': o, 'h': h, 'l': l, 'c': c, 'v': v})
    return daily_bars

def load_fetched_daily(sym):
    path = os.path.join(FETCHED_DIR, sym + '.json')
    if not os.path.exists(path): 
        return None
    with open(path, 'r') as f: 
        data = json.load(f)
    candles = data.get('candles', [])
    if not candles: 
        return None
    daily_bars = []
    for c in candles:
        date = c[0].split('T')[0]
        daily_bars.append({'date': date, 'o': c[1], 'h': c[2], 'l': c[3], 'c': c[4], 'v': c[5]})
    return daily_bars

def merge_daily(local_bars, fetched_bars):
    if not local_bars:
        return fetched_bars
    if not fetched_bars:
        return local_bars
    last_local_date = local_bars[-1]['date']
    merged = local_bars[:]
    for bar in fetched_bars:
        if bar['date'] > last_local_date:
            merged.append(bar)
    return merged

def sma(vals, p):
    if len(vals) < p: 
        return None
    return sum(vals[-p:]) / p

def find_swings(bars, lb):
    swings = {'highs': [], 'lows': []}
    for i in range(lb, len(bars) - lb):
        if all(bars[i]['h'] > bars[j]['h'] for j in range(i-lb, i+lb+1) if j != i):
            swings['highs'].append((i, bars[i]['h']))
        if all(bars[i]['l'] < bars[j]['l'] for j in range(i-lb, i+lb+1) if j != i):
            swings['lows'].append((i, bars[i]['l']))
    return swings

def backtest_symbol(sym):
    local_bars = load_local_daily(sym)
    fetched_bars = load_fetched_daily(sym)
    bars = merge_daily(local_bars, fetched_bars)
    
    if not bars or len(bars) < SMA_TREND + 20: 
        return []
    closes = [b['c'] for b in bars]
    trades = []
    sma_trend = [sma(closes[:i+1], SMA_TREND) for i in range(len(closes))]
    sma_pull = [sma(closes[:i+1], SMA_PULLBACK) for i in range(len(closes))]
    swings = find_swings(bars, SWING_LOOKBACK)
    
    in_pos = False
    entry_idx = entry_price = stop_price = target_price = None
    direction = None
    for i in range(SMA_TREND + 10, len(bars)):
        bar = bars[i]
        if in_pos:
            if direction == 'LONG':
                if bar['l'] <= stop_price: exit_price = stop_price; reason = 'SL'
                elif bar['h'] >= target_price: exit_price = target_price; reason = 'TP'
                elif i - entry_idx >= MAX_HOLD_DAYS: exit_price = bar['c']; reason = 'TIME'
                else: continue
            else:
                if bar['h'] >= stop_price: exit_price = stop_price; reason = 'SL'
                elif bar['l'] <= target_price: exit_price = target_price; reason = 'TP'
                elif i - entry_idx >= MAX_HOLD_DAYS: exit_price = bar['c']; reason = 'TIME'
                else: continue
            pnl_pct = (exit_price - entry_price) / entry_price * 100 * (1 if direction == 'LONG' else -1)
            net_bps = pnl_pct * 100 - COST_BPS
            trades.append({'sym': sym, 'entry': entry_price, 'exit': exit_price, 'net_bps': net_bps, 'reason': reason, 'days': i - entry_idx, 'dir': direction})
            in_pos = False
            continue
        trend = sma_trend[i]; pull = sma_pull[i]
        if trend is None or pull is None: continue
        if bar['c'] > trend and bar['c'] < pull * 1.02:
            recent_lows = [l for idx, l in swings['lows'] if idx < i and idx > i - 20]
            if recent_lows:
                stop = min(recent_lows); risk = bar['c'] - stop
                if risk > 0:
                    in_pos = True; entry_idx = i; entry_price = bar['c']; stop_price = stop
                    target_price = bar['c'] + risk * RISK_REWARD; direction = 'LONG'
        elif bar['c'] < trend and bar['c'] > pull * 0.98:
            recent_highs = [h for idx, h in swings['highs'] if idx < i and idx > i - 20]
            if recent_highs:
                stop = max(recent_highs); risk = stop - bar['c']
                if risk > 0:
                    in_pos = True; entry_idx = i; entry_price = bar['c']; stop_price = stop
                    target_price = bar['c'] - risk * RISK_REWARD; direction = 'SHORT'
    return trades

all_trades = []
print('Testing ' + str(len(test_symbols)) + ' symbols with SWING POINT STOPS...')

for sym in test_symbols:
    try:
        trades = backtest_symbol(sym)
        all_trades.extend(trades)
        if trades: 
            print(sym + ': ' + str(len(trades)) + ' trades')
    except Exception as e:
        print('Error for ' + sym + ': ' + str(e))

if not all_trades: 
    print('NO TRADES!')
else:
    wins = [t for t in all_trades if t['net_bps'] > 0]
    losses = [t for t in all_trades if t['net_bps'] <= 0]
    print('\n=== SWING BACKTEST RESULTS (SWING POINT STOPS) ===')
    print('Total trades: ' + str(len(all_trades)))
    wins_pct = round(len(wins)/len(all_trades)*100, 1)
    print('Wins: ' + str(len(wins)) + ' (' + str(wins_pct) + ' pct)')
    print('Net PnL: ' + str(round(sum(t['net_bps'] for t in all_trades))) + ' bps')
    if wins: 
        print('Avg win: ' + str(round(sum(t['net_bps'] for t in wins)/len(wins))) + ' bps')
    if losses: 
        print('Avg loss: ' + str(round(sum(t['net_bps'] for t in losses)/len(losses))) + ' bps')
    if losses:
        pf = round(sum(t['net_bps'] for t in wins)/abs(sum(t['net_bps'] for t in losses)), 2)
        print('Profit Factor: ' + str(pf))
    by_reason = defaultdict(list)
    for t in all_trades: 
        by_reason[t['reason']].append(t)
    for reason, tlist in sorted(by_reason.items()):
        w = [t for t in tlist if t['net_bps'] > 0]
        wr = round(len(w)/len(tlist)*100, 1)
        print('  ' + reason + ': ' + str(len(tlist)) + ' (' + str(wr) + ' pct WR)')
    by_sym = defaultdict(list)
    for t in all_trades: 
        by_sym[t['sym']].append(t)
    print('\nTop symbols:')
    for sym, tlist in sorted(by_sym.items(), key=lambda x: sum(t['net_bps'] for t in x[1]), reverse=True)[:10]:
        w = [t for t in tlist if t['net_bps'] > 0]
        wr = round(len(w)/len(tlist)*100, 1)
        total = round(sum(t['net_bps'] for t in tlist))
        print('  ' + sym + ': ' + str(len(tlist)) + ' trades, ' + str(wr) + ' pct WR, ' + str(total) + ' bps')
