import os, json
import numpy as np
import pandas as pd

FRICTION = 0.0028 # 0.28% roundtrip Zerodha delivery friction

oct_setups = [
    {'date': '2026-10-06', 'symbol': 'FINEORG'},
    {'date': '2026-10-06', 'symbol': 'ICIL'},
    {'date': '2026-10-06', 'symbol': 'TATVA'},
    {'date': '2026-10-07', 'symbol': 'PANAMAPET'},
    {'date': '2026-10-13', 'symbol': 'NETWEB'},
    {'date': '2026-10-15', 'symbol': 'ORIENTHOT'},
    {'date': '2026-10-16', 'symbol': 'NITINSPIN'},
    {'date': '2026-10-28', 'symbol': 'CANTABIL'},
    {'date': '2026-10-29', 'symbol': 'GESHIP'},
    {'date': '2026-10-29', 'symbol': 'ZENSARTECH'},
]

# November signals
nov_setups = [
    {'date': '2026-11-03', 'symbol': 'CEIGALL'},
    {'date': '2026-11-03', 'symbol': 'MCX'},
    {'date': '2026-11-04', 'symbol': 'BEML'},
    {'date': '2026-11-04', 'symbol': 'HAL'},
    {'date': '2026-11-05', 'symbol': 'ANANDRATHI'},
    {'date': '2026-11-05', 'symbol': 'BSE'},
    {'date': '2026-11-05', 'symbol': 'LUMAXTECH'},
]

def evaluate_setup(setup, is_open_trade=False):
    sym = setup['symbol']
    sig_date = setup['date']
    fpath = f'data/ohlcv_angel/{sym}.json'
    if not os.path.exists(fpath):
        return {'symbol': sym, 'error': 'No angel file'}
    
    data = json.load(open(fpath))
    candles = data['candles']
    dates = [c[0] for c in candles]
    if sig_date not in dates:
        return {'symbol': sym, 'error': f'Signal date {sig_date} not in dates'}
    
    idx = dates.index(sig_date)
    if idx + 1 >= len(dates):
        # Trade triggered on the very last session (e.g. today 2026-11-05)
        # Entry will be tomorrow's open or currently holding
        c_bar = candles[idx]
        return {
            'symbol': sym,
            'signal_date': sig_date,
            'entry_date': 'Pending (Next Session)',
            'status': 'TRIGGERED_TODAY',
            'ltp': c_bar[4],
            'pnl_pct': 0.0,
            'bars_held': 0,
            'exit_reason': 'PENDING_NEXT_OPEN'
        }
    
    entry_bar = candles[idx + 1]
    entry_date = dates[idx + 1]
    entry_price = float(entry_bar[1]) # next day open
    entry_price_fric = entry_price * (1.0 + FRICTION / 2.0)
    
    # Calculate SL: lowest low of recent 10 bars or 4.5% risk floor
    recent_lows = [float(candles[k][3]) for k in range(max(0, idx - 10), idx + 1)]
    base_sl = min(recent_lows) * 0.995
    cur_stop = max(base_sl, entry_price_fric * 0.955)
    
    t1 = entry_price_fric * 1.065
    t2 = entry_price_fric * 1.160
    t1_hit = False
    
    exit_date = None
    exit_price = None
    exit_reason = None
    bars_held = 0
    
    for k in range(idx + 1, len(dates)):
        bars_held += 1
        d_k = dates[k]
        o_k = float(candles[k][1])
        h_k = float(candles[k][2])
        l_k = float(candles[k][3])
        c_k = float(candles[k][4])
        
        # Day 1 intraday stop
        if k == idx + 1:
            if l_k <= cur_stop:
                exit_price = min(cur_stop, c_k)
                exit_date = d_k
                exit_reason = 'STOP_LOSS'
                break
            continue
            
        # Gap down stop
        if o_k < cur_stop:
            exit_price = o_k
            exit_date = d_k
            exit_reason = 'GAP_STOP'
            break
            
        # Intraday stop
        if l_k <= cur_stop:
            exit_price = cur_stop
            exit_date = d_k
            exit_reason = 'STOP_LOSS'
            break
            
        # Target 1 hit: move stop to breakeven
        if not t1_hit and h_k >= t1:
            t1_hit = True
            cur_stop = max(cur_stop, entry_price_fric * 1.005)
            
        # Target 2 hit: full exit
        if t1_hit and h_k >= t2:
            exit_price = t2
            exit_date = d_k
            exit_reason = 'TARGET_2'
            break
            
        if bars_held >= 25:
            exit_price = c_k
            exit_date = d_k
            exit_reason = 'TIME_EXIT'
            break

    # If still active at end of data (today 2026-11-05)
    if exit_price is None:
        last_c = float(candles[-1][4])
        net_pnl = (last_c * (1.0 - FRICTION / 2.0) - entry_price_fric) / entry_price_fric
        return {
            'symbol': sym,
            'signal_date': sig_date,
            'entry_date': entry_date,
            'entry_price': entry_price,
            'exit_date': 'OPEN (' + dates[-1] + ')',
            'exit_price': last_c,
            'status': 'ACTIVE',
            'bars_held': bars_held,
            'exit_reason': 'STILL_OPEN',
            'pnl_pct': round(net_pnl * 100, 2),
            'win': net_pnl > 0
        }
        
    net_pnl = (exit_price * (1.0 - FRICTION / 2.0) - entry_price_fric) / entry_price_fric
    return {
        'symbol': sym,
        'signal_date': sig_date,
        'entry_date': entry_date,
        'entry_price': entry_price,
        'exit_date': exit_date,
        'exit_price': exit_price,
        'status': 'CLOSED',
        'bars_held': bars_held,
        'exit_reason': exit_reason,
        'pnl_pct': round(net_pnl * 100, 2),
        'win': net_pnl > 0
    }

print("==========================================================================================")
print("     OFFICIAL REPLAY: THE 10 OCTOBER UNFILTERED SETUPS (GATE OFF DIAGNOSTIC)             ")
print("==========================================================================================")

oct_results = [evaluate_setup(s) for s in oct_setups]
for r in oct_results:
    res_str = f"WIN (+{r['pnl_pct']}%)" if r['win'] else f"LOSS ({r['pnl_pct']}%)"
    print(f"[{r['signal_date']}] {r['symbol'].ljust(12)} -> Entry: {r['entry_date']} @ Rs.{r['entry_price']:.2f} | Exit: {r['exit_date']} @ Rs.{r['exit_price']:.2f} | {r['exit_reason'].ljust(10)} | {res_str}")

oct_wins = [r for r in oct_results if r['win']]
oct_losses = [r for r in oct_results if not r['win']]
total_oct_pnl = sum(r['pnl_pct'] for r in oct_results)
gp = sum(r['pnl_pct'] for r in oct_wins)
gl = abs(sum(r['pnl_pct'] for r in oct_losses))
pf = gp / gl if gl > 0 else 0

print("------------------------------------------------------------------------------------------")
print(f"Total October Setups: {len(oct_results)}")
print(f"Win Rate            : {len(oct_wins)}/{len(oct_results)} ({len(oct_wins)/len(oct_results)*100:.1f}%)")
print(f"Profit Factor       : {pf:.2f}")
print(f"Net Cumulative PnL  : {total_oct_pnl:+.2f}%")
print("==========================================================================================\n")

print("==========================================================================================")
print("     OFFICIAL REPLAY: NOVEMBER SETUPS (WHEN REGIME GATE OPENED)                          ")
print("==========================================================================================")
nov_results = [evaluate_setup(s) for s in nov_setups]
for r in nov_results:
    if r['status'] == 'TRIGGERED_TODAY':
        print(f"[{r['signal_date']}] {r['symbol'].ljust(12)} -> TRIGGERED TODAY @ Rs.{r['ltp']:.2f} (Ready for next open)")
    else:
        res_str = f"WIN (+{r['pnl_pct']}%)" if r['win'] else f"LOSS ({r['pnl_pct']}%)"
        print(f"[{r['signal_date']}] {r['symbol'].ljust(12)} -> Entry: {r['entry_date']} @ Rs.{r['entry_price']:.2f} | Current: {r['exit_date']} @ Rs.{r['exit_price']:.2f} | {r['status']} | {res_str}")
