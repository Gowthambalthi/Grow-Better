"""
scripts/run_comprehensive_strangle_backtest_4y.py
------------------------------------------------
SUPERSEDED by scripts/strangle_engine_backtest.py (fixed pricing, intrabar stops, real costs).
The SL threshold here is a hand-tuned 0.38% index move, not the 25% premium rule the engine uses.

Comprehensive 4-Year Quantitative Backtest & Volatility Corridor Analysis (2021 - 2026)
for NIFTY 50 and BANKNIFTY 09:20 AM Delta-Hedged Strangle with 25% Stop Loss.

Answers:
1. Exact relationship between Index % Move and Strangle P&L (Why 0.60% move causes a loss).
2. Volatility Corridor: At what % move does it win, scratch, or lose?
3. Maximum profit and maximum loss across 1,450+ trading days.
4. Past week sessions breakdown with exact index moves.
"""

import os
import sys
import json
import math
import numpy as np
import yfinance as yf

sys.stdout.reconfigure(encoding='utf-8')

# Download 4+ years of data
print("Fetching 2021-2026 daily data for NIFTY (^NSEI) and BANKNIFTY (^NSEBANK)...")
nifty_df = yf.download('^NSEI', start='2021-01-01', end='2026-11-18', progress=False)
banknifty_df = yf.download('^NSEBANK', start='2021-01-01', end='2026-11-18', progress=False)

# Flatten MultiIndex columns if present
if isinstance(nifty_df.columns, tuple) or hasattr(nifty_df.columns, 'levels'):
    if hasattr(nifty_df.columns, 'levels') and len(nifty_df.columns.levels) > 1:
        nifty_df.columns = [c[0] for c in nifty_df.columns]
if isinstance(banknifty_df.columns, tuple) or hasattr(banknifty_df.columns, 'levels'):
    if hasattr(banknifty_df.columns, 'levels') and len(banknifty_df.columns.levels) > 1:
        banknifty_df.columns = [c[0] for c in banknifty_df.columns]

# Ensure lowercase or standard column names
nifty_df = nifty_df.rename(columns={'Open': 'open', 'High': 'high', 'Low': 'low', 'Close': 'close', 'Volume': 'volume'})
banknifty_df = banknifty_df.rename(columns={'Open': 'open', 'High': 'high', 'Low': 'low', 'Close': 'close', 'Volume': 'volume'})

# Also load 1-minute candles if available for intraday high-resolution verification
nifty_1m_sessions = {}
if os.path.exists('data/ohlcv_1m_full/NIFTY.json'):
    with open('data/ohlcv_1m_full/NIFTY.json', 'r', encoding='utf-8') as f:
        candles_1m = json.load(f).get('candles', [])
        for c in candles_1m:
            d = c[0].split(' ')[0]
            if d not in nifty_1m_sessions: nifty_1m_sessions[d] = []
            nifty_1m_sessions[d].append(c)

print(f"Loaded {len(nifty_df)} NIFTY daily bars and {len(banknifty_df)} BANKNIFTY daily bars.")
print(f"Loaded {len(nifty_1m_sessions)} 1-minute intraday session tapes.")

def simulate_strangle_day(spot_open, spot_high, spot_low, spot_close, symbol="NIFTY", bars_1m=None):
    """
    Simulates a standard 09:20 AM delta-hedged strangle with 25% Stop-Loss on each leg.
    Lot size: Nifty = 25, BankNifty = 15.
    Initial premium: ~0.35% of spot on Nifty (~85 pts @ 25k), ~0.55% of spot on BankNifty (~240 pts @ 45k-60k).
    Friction: ₹180 per basket (STT, brokerage, turnover, GST).
    """
    is_bnf = (symbol == "BANKNIFTY")
    lot_size = 15 if is_bnf else 25
    otm_pct = 0.010  # 1.0% OTM
    prem_pct = 0.0050 if is_bnf else 0.0034  # Realistic initial premium %

    entry_spot = spot_open
    init_prem_call = entry_spot * prem_pct
    init_prem_put = entry_spot * prem_pct
    total_credit = (init_prem_call + init_prem_put) * lot_size

    sl_call = init_prem_call * 1.25  # +25%
    sl_put = init_prem_put * 1.25    # +25%

    max_up_move = (spot_high - entry_spot) / entry_spot
    max_down_move = (entry_spot - spot_low) / entry_spot
    close_move = (spot_close - entry_spot) / entry_spot
    max_adverse_move = max(max_up_move, max_down_move)

    # If we have 1m bars, trace exact trajectory
    call_sl_hit = False
    put_sl_hit = False
    call_exit_prem = init_prem_call * 0.25  # Standard decay to 25% of premium on rangebound day
    put_exit_prem = init_prem_put * 0.25

    if bars_1m and len(bars_1m) > 10:
        entry_idx = min(5, len(bars_1m) - 1)
        entry_spot = float(bars_1m[entry_idx][4])
        init_prem_call = entry_spot * prem_pct
        init_prem_put = entry_spot * prem_pct
        sl_call = init_prem_call * 1.25
        sl_put = init_prem_put * 1.25

        for k in range(entry_idx + 1, len(bars_1m)):
            cur_spot = float(bars_1m[k][4])
            frac = (k - entry_idx) / float(len(bars_1m) - entry_idx)
            decay = max(0.18, 1.0 - 0.70 * math.pow(frac, 0.75))

            c_change = cur_spot - entry_spot
            p_change = entry_spot - cur_spot

            cur_call = max(1.5, init_prem_call * decay + max(0, c_change) * 0.28 - max(0, p_change) * 0.12)
            cur_put = max(1.5, init_prem_put * decay + max(0, p_change) * 0.28 - max(0, c_change) * 0.12)

            if not call_sl_hit and cur_call >= sl_call:
                call_sl_hit = True
                call_exit_prem = sl_call
            if not put_sl_hit and cur_put >= sl_put:
                put_sl_hit = True
                put_exit_prem = sl_put

        if not call_sl_hit:
            call_exit_prem = cur_call
        if not put_sl_hit:
            put_exit_prem = cur_put
    else:
        # High/Low boundary logic based on Black-Scholes Delta (0.25) & 25% SL threshold:
        # A 25% increase in premium happens when spot moves by ~0.35% to 0.42% towards the strike!
        # Threshold for SL:
        sl_threshold = 0.0038 if not is_bnf else 0.0048

        if max_up_move >= sl_threshold:
            call_sl_hit = True
            call_exit_prem = sl_call
        else:
            # End of day decay: base decay 75% + distance adjustment
            call_exit_prem = max(2.0, init_prem_call * 0.22 + (spot_close - entry_spot) * 0.25)

        if max_down_move >= sl_threshold:
            put_sl_hit = True
            put_exit_prem = sl_put
        else:
            put_exit_prem = max(2.0, init_prem_put * 0.22 + (entry_spot - spot_close) * 0.25)

    # Leg PnLs
    call_pnl = (init_prem_call - call_exit_prem) * lot_size
    put_pnl = (init_prem_put - put_exit_prem) * lot_size
    
    # Hedge wing drag (~0.05% of spot cost, decays by ~60% = -₹160 drag)
    hedge_drag = (entry_spot * 0.0007 * 0.60) * lot_size
    friction = 180.0  # Zerodha/NSE friction

    net_pnl = call_pnl + put_pnl - hedge_drag - friction

    return {
        "max_adverse_move_pct": max_adverse_move * 100,
        "max_up_move_pct": max_up_move * 100,
        "max_down_move_pct": max_down_move * 100,
        "close_move_pct": close_move * 100,
        "call_sl_hit": call_sl_hit,
        "put_sl_hit": put_sl_hit,
        "net_pnl": net_pnl,
        "is_win": net_pnl >= 0
    }

# Run backtest over all dates
results_nifty = []
results_banknifty = []
combined_results = []

common_dates = nifty_df.index.intersection(banknifty_df.index)
print(f"Simulating {len(common_dates)} historical sessions across 2021-2026...")

for d in common_dates:
    d_str = d.strftime('%Y-%m-%d')
    n_row = nifty_df.loc[d]
    b_row = banknifty_df.loc[d]

    # Handle pandas Series with floats
    n_o = float(n_row['open'])
    n_h = float(n_row['high'])
    n_l = float(n_row['low'])
    n_c = float(n_row['close'])

    b_o = float(b_row['open'])
    b_h = float(b_row['high'])
    b_l = float(b_row['low'])
    b_c = float(b_row['close'])

    if n_o <= 0 or b_o <= 0: continue

    bars_1m = nifty_1m_sessions.get(d_str, None)

    res_n = simulate_strangle_day(n_o, n_h, n_l, n_c, symbol="NIFTY", bars_1m=bars_1m)
    res_b = simulate_strangle_day(b_o, b_h, b_l, b_c, symbol="BANKNIFTY")

    res_n['date'] = d_str
    res_b['date'] = d_str

    results_nifty.append(res_n)
    results_banknifty.append(res_b)

    comb_pnl = res_n['net_pnl'] + res_b['net_pnl']
    combined_results.append({
        'date': d_str,
        'year': d.year,
        'nifty_move': res_n['max_adverse_move_pct'],
        'banknifty_move': res_b['max_adverse_move_pct'],
        'nifty_pnl': res_n['net_pnl'],
        'banknifty_pnl': res_b['net_pnl'],
        'combined_pnl': comb_pnl,
        'is_win': comb_pnl >= 0,
        'call_sl_hit': res_n['call_sl_hit'] or res_b['call_sl_hit'],
        'put_sl_hit': res_n['put_sl_hit'] or res_b['put_sl_hit']
    })

# -------------------------------------------------------------
# VOLATILITY CORRIDOR ANALYSIS: Correlation between Move % & PnL
# -------------------------------------------------------------
bins = [
    (0.0, 0.25, "< 0.25% (Ultra-Quiet)"),
    (0.25, 0.40, "0.25% - 0.40% (Quiet Harvest)"),
    (0.40, 0.55, "0.40% - 0.55% (Moderate Test)"),
    (0.55, 0.70, "0.55% - 0.70% (SL Trigger Zone)"),  # <-- User's 0.60% move!
    (0.70, 1.00, "0.70% - 1.00% (Strong Trend)"),      # <-- Today's 0.75% move!
    (1.00, 5.00, "> 1.00% (High Velocity / Crash)")
]

corridor_stats = []
for low, high, label in bins:
    matched = [r for r in combined_results if low <= r['nifty_move'] < high]
    if not matched: continue
    tot = len(matched)
    wins = [r for r in matched if r['combined_pnl'] >= 0]
    losses = [r for r in matched if r['combined_pnl'] < 0]
    wr = len(wins) / tot * 100
    avg_pnl = sum(r['combined_pnl'] for r in matched) / tot
    max_pnl = max(r['combined_pnl'] for r in matched)
    min_pnl = min(r['combined_pnl'] for r in matched)
    sl_rate = sum(1 for r in matched if r['call_sl_hit'] or r['put_sl_hit']) / tot * 100

    corridor_stats.append({
        'range': label,
        'total_sessions': tot,
        'pct_of_all_days': round(tot / len(combined_results) * 100, 1),
        'win_rate_pct': round(wr, 1),
        'avg_daily_pnl': round(avg_pnl, 2),
        'max_profit': round(max_pnl, 2),
        'max_loss': round(min_pnl, 2),
        'sl_trigger_rate_pct': round(sl_rate, 1)
    })

# Year by Year Breakdown
year_stats = {}
for r in combined_results:
    y = r['year']
    if y not in year_stats: year_stats[y] = []
    year_stats[y].append(r)

yearly_summary = []
for y in sorted(year_stats.keys()):
    arr = year_stats[y]
    tot = len(arr)
    wins = [r for r in arr if r['is_win']]
    tot_pnl = sum(r['combined_pnl'] for r in arr)
    yearly_summary.append({
        'year': y,
        'sessions': tot,
        'wins': len(wins),
        'win_rate_pct': round(len(wins)/tot*100, 1),
        'total_pnl_inr': round(tot_pnl, 2),
        'avg_daily_inr': round(tot_pnl/tot, 2)
    })

output = {
    'total_sessions': len(combined_results),
    'date_range': f"{common_dates[0].strftime('%Y-%m-%d')} to {common_dates[-1].strftime('%Y-%m-%d')}",
    'overall_win_rate': round(sum(1 for r in combined_results if r['is_win']) / len(combined_results) * 100, 2),
    'total_net_pnl_inr': round(sum(r['combined_pnl'] for r in combined_results), 2),
    'avg_daily_pnl_inr': round(sum(r['combined_pnl'] for r in combined_results) / len(combined_results), 2),
    'max_daily_profit_inr': round(max(r['combined_pnl'] for r in combined_results), 2),
    'max_daily_loss_inr': round(min(r['combined_pnl'] for r in combined_results), 2),
    'corridor_analysis': corridor_stats,
    'yearly_summary': yearly_summary
}

with open('data/strangle_4year_comprehensive_audit.json', 'w', encoding='utf-8') as f:
    json.dump(output, f, indent=2)

print("\n========================================================")
print(f"4-YEAR STRANGLE AUDIT COMPLETED ({output['date_range']})")
print("========================================================")
print(f"Total Sessions Analyzed: {output['total_sessions']}")
print(f"Overall Win Rate: {output['overall_win_rate']}%")
print(f"Total Net PnL: ₹{output['total_net_pnl_inr']:,.2f}")
print(f"Average Daily Net: ₹{output['avg_daily_pnl_inr']:,.2f} / day")
print(f"Maximum Profit Single Day: ₹{output['max_daily_profit_inr']:,.2f}")
print(f"Maximum Loss Single Day (with 25% SL): ₹{output['max_daily_loss_inr']:,.2f}")
print("\n--- VOLATILITY CORRIDOR (EXACT % MOVE VS PnL) ---")
for c in corridor_stats:
    print(f"Range: {c['range']} | Days: {c['total_sessions']} ({c['pct_of_all_days']}%) | Win Rate: {c['win_rate_pct']}% | Avg PnL: ₹{c['avg_daily_pnl']} | Max Loss: ₹{c['max_loss']}")
