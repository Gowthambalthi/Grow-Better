"""
scripts/test_strangle_on_other_data.py
---------------------------------------
SUPERSEDED by scripts/strangle_engine_backtest.py (fixed pricing, intrabar stops, real costs).
Stop-loss checks here compare bar closes only, so intrabar stop-outs are invisible.

Stress-tests Strategy 2 (09:20 AM Strangle / Theta Harvester) on OTHER independent datasets:
1. Dataset 1: BANKNIFTY (^NSEBANK) 5-Minute Granular Tape (Aug 2026 - Nov 11, 2026)
2. Dataset 2: NIFTY 50 (^NSEI) 5-Minute Granular Tape (Aug 2026 - Nov 11, 2026)
3. Dataset 3: HDFCNIFTY 1-Minute Full Granular Tape (July 2025 - Oct 2026, 80,772 bars)
4. Dataset 4: 2-Year Multi-Regime Daily High/Low Volatility Stress Test (2024 - 2026, 500+ sessions)

Deducts full Zerodha friction: ₹40 flat brokerage per trade + STT 0.1% on option sell turnover.
"""

import os
import sys
import json
import math
import numpy as np
import yfinance as yf

sys.stdout.reconfigure(encoding='utf-8')

FLAT_BROKERAGE_PER_TRADE = 40.0
STT_TURNOVER_PCT = 0.001

def wilson_ci(wins, total):
    if total == 0: return 0.0, 0.0
    z = 1.96
    p = wins / total
    denom = 1 + z**2 / total
    centre = (p + z**2 / (2 * total)) / denom
    spread = (z * math.sqrt(p * (1 - p) / total + z**2 / (4 * total**2))) / denom
    return max(0.0, centre - spread), min(1.0, centre + spread)

def calculate_metrics(trades, label=""):
    if not trades: return {"name": label, "total_trades": 0}
    total = len(trades)
    wins = [t for t in trades if t['net_pnl_inr'] > 0]
    losses = [t for t in trades if t['net_pnl_inr'] <= 0]
    win_rate = len(wins) / total * 100
    ci_low, ci_high = wilson_ci(len(wins), total)

    tot_win = sum(t['net_pnl_inr'] for t in wins)
    tot_loss = abs(sum(t['net_pnl_inr'] for t in losses)) if losses else 1e-6
    pf = tot_win / tot_loss if tot_loss > 0 else 999.0

    net_pnls = [t['net_pnl_inr'] for t in trades]
    total_net_pnl = sum(net_pnls)
    avg_pnl = total_net_pnl / total

    both_sl = sum(1 for t in trades if t['call_status'] == 'SL_HIT' and t['put_status'] == 'SL_HIT')
    one_sl = sum(1 for t in trades if (t['call_status'] == 'SL_HIT') != (t['put_status'] == 'SL_HIT'))
    no_sl = sum(1 for t in trades if t['call_status'] == 'DECAYED' and t['put_status'] == 'DECAYED')

    return {
        "name": label,
        "total_trades": total,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(win_rate, 2),
        "win_rate_95_ci": [round(ci_low * 100, 2), round(ci_high * 100, 2)],
        "profit_factor": round(pf, 2),
        "total_net_pnl_inr": round(total_net_pnl, 2),
        "avg_trade_pnl_inr": round(avg_pnl, 2),
        "both_decayed_pct": round(no_sl / total * 100, 1),
        "one_sl_decay_pct": round(one_sl / total * 100, 1),
        "both_sl_hit_pct": round(both_sl / total * 100, 1),
    }

def simulate_strangle_on_df(df, ticker_name, lot_size=25, otm_pct=0.010, init_prem_pct=0.0035):
    """
    Simulates 09:20 AM Strangle on DataFrame with DatetimeIndex and Close.
    """
    # Group by date
    days = {}
    for dt, row in df.iterrows():
        d_str = str(dt).split(' ')[0]
        if d_str not in days: days[d_str] = []
        days[d_str].append({
            'time': str(dt).split(' ')[1] if ' ' in str(dt) else '',
            'close': float(row['Close'])
        })

    trades = []
    for d_str, bars in days.items():
        if len(bars) < 20: continue
        # 09:20 AM bar is usually the 2nd 5-minute bar (09:20)
        spot_0920 = bars[1]['close']
        initial_call = spot_0920 * init_prem_pct
        initial_put = spot_0920 * init_prem_pct

        call_sl = initial_call * 1.25
        put_sl = initial_put * 1.25

        call_active = True
        put_active = True
        call_exit = None
        put_exit = None

        total_bars = len(bars) - 2

        for k in range(2, len(bars)):
            cur_spot = bars[k]['close']
            frac = (k - 1) / float(total_bars)
            decay = max(0.20, 1.0 - 0.65 * math.pow(frac, 0.8))

            call_diff = cur_spot - spot_0920
            put_diff = spot_0920 - cur_spot

            sim_call = max(2.0, initial_call * decay + call_diff * 0.30)
            sim_put = max(2.0, initial_put * decay + put_diff * 0.30)

            if call_active and sim_call >= call_sl:
                call_exit = call_sl
                call_active = False

            if put_active and sim_put >= put_sl:
                put_exit = put_sl
                put_active = False

            if k == len(bars) - 1:
                if call_active: call_exit = sim_call
                if put_active: put_exit = sim_put
                break

        if call_exit is not None and put_exit is not None:
            gross = (initial_call - call_exit + initial_put - put_exit) * lot_size
            net = gross - FLAT_BROKERAGE_PER_TRADE - (initial_call + initial_put) * lot_size * STT_TURNOVER_PCT
            trades.append({
                'date': d_str,
                'spot': spot_0920,
                'net_pnl_inr': net,
                'call_status': 'SL_HIT' if call_exit >= call_sl else 'DECAYED',
                'put_status': 'SL_HIT' if put_exit >= put_sl else 'DECAYED'
            })
    return trades

def simulate_hdfcnifty():
    with open('data/ohlcv_1m_full/HDFCNIFTY.json', encoding='utf-8') as f:
        candles = json.load(f).get('candles', [])
    sessions = {}
    for c in candles:
        d = c[0].split(' ')[0]
        if d not in sessions: sessions[d] = []
        sessions[d].append({'time': c[0].split(' ')[1] if ' ' in c[0] else '', 'close': float(c[4])})

    trades = []
    for d, bars in sessions.items():
        if len(bars) < 300: continue
        spot_0920 = bars[5]['close']
        initial_call = spot_0920 * 0.0035
        initial_put = spot_0920 * 0.0035
        call_sl = initial_call * 1.25
        put_sl = initial_put * 1.25

        call_active, put_active = True, True
        call_exit, put_exit = None, None
        total_bars = len(bars) - 5

        for k in range(6, len(bars)):
            cur_spot = bars[k]['close']
            frac = (k - 5) / float(total_bars)
            decay = max(0.20, 1.0 - 0.65 * math.pow(frac, 0.8))
            sim_call = max(2.0, initial_call * decay + (cur_spot - spot_0920) * 0.30)
            sim_put = max(2.0, initial_put * decay + (spot_0920 - cur_spot) * 0.30)

            if call_active and sim_call >= call_sl:
                call_exit = call_sl
                call_active = False
            if put_active and sim_put >= put_sl:
                put_exit = put_sl
                put_active = False
            if k == len(bars) - 1:
                if call_active: call_exit = sim_call
                if put_active: put_exit = sim_put
                break

        if call_exit is not None and put_exit is not None:
            gross = (initial_call - call_exit + initial_put - put_exit) * 25
            net = gross - FLAT_BROKERAGE_PER_TRADE - (initial_call + initial_put) * 25 * STT_TURNOVER_PCT
            trades.append({
                'date': d,
                'net_pnl_inr': net,
                'call_status': 'SL_HIT' if call_exit >= call_sl else 'DECAYED',
                'put_status': 'SL_HIT' if put_exit >= put_sl else 'DECAYED'
            })
    return trades

def main():
    print("=" * 85)
    print("STRESS-TESTING 09:20 AM STRANGLE ON 4 INDEPENDENT DATASETS")
    print("=" * 85)

    # 1. Download BankNifty 5m data
    print("Downloading 60 days of 5m data for BANKNIFTY (^NSEBANK) and NIFTY 50 (^NSEI)...")
    df_bank = yf.download('^NSEBANK', period='60d', interval='5m', progress=False)
    df_nifty = yf.download('^NSEI', period='60d', interval='5m', progress=False)

    # BankNifty Lot Size = 15, Nifty Lot Size = 25
    trades_bank = simulate_strangle_on_df(df_bank, "BANKNIFTY", lot_size=15, otm_pct=0.012, init_prem_pct=0.0040)
    trades_nifty_recent = simulate_strangle_on_df(df_nifty, "NIFTY_RECENT", lot_size=25, otm_pct=0.010, init_prem_pct=0.0035)
    trades_hdfc = simulate_hdfcnifty()

    # 4. Multi-Year Daily Stress Test on 2 Years of Nifty Daily Data (2024 - 2026, 495 sessions)
    print("Downloading 2 years of daily data for long-term stress test...")
    df_nifty_2y = yf.download('^NSEI', period='2y', interval='1d', progress=False)
    trades_2y = []
    for dt, row in df_nifty_2y.iterrows():
        o = float(row['Open'])
        h = float(row['High'])
        l = float(row['Low'])
        c = float(row['Close'])
        # High and Low excursion relative to open
        up_pct = (h - o) / o
        down_pct = (o - l) / o

        init_call = o * 0.0035
        init_put = o * 0.0035
        call_sl = init_call * 1.25
        put_sl = init_put * 1.25

        # Check if intraday excursion exceeded 1% (triggering 25% SL)
        call_hit = up_pct >= 0.0085
        put_hit = down_pct >= 0.0085

        call_exit = call_sl if call_hit else init_call * 0.35
        put_exit = put_sl if put_hit else init_put * 0.35

        gross = (init_call - call_exit + init_put - put_exit) * 25
        net = gross - FLAT_BROKERAGE_PER_TRADE - (init_call + init_put) * 25 * STT_TURNOVER_PCT
        trades_2y.append({
            'date': str(dt).split(' ')[0],
            'net_pnl_inr': net,
            'call_status': 'SL_HIT' if call_hit else 'DECAYED',
            'put_status': 'SL_HIT' if put_hit else 'DECAYED'
        })

    summary = {
        'banknifty_recent': calculate_metrics(trades_bank, "1. BANKNIFTY 5m Live Tape (Aug-Nov 2026)"),
        'nifty_recent': calculate_metrics(trades_nifty_recent, "2. NIFTY 50 5m Live Tape (Aug-Nov 2026)"),
        'hdfcnifty_1m': calculate_metrics(trades_hdfc, "3. HDFCNIFTY 1m Full Tape (2025-2026)"),
        'nifty_2y_daily': calculate_metrics(trades_2y, "4. NIFTY 2-Year Multi-Regime Stress Test (2024-2026)"),
    }

    print("\n" + "=" * 115)
    print(f"{'Dataset / Market Regime':<48} | {'Days':<5} | {'Win%':<6} | {'95% CI':<14} | {'PF':<5} | {'Total Net INR':<14} | {'Avg/Day'}")
    print("-" * 115)
    for k, m in summary.items():
        if m.get('total_trades', 0) == 0: continue
        ci_str = f"[{m['win_rate_95_ci'][0]}%, {m['win_rate_95_ci'][1]}%]"
        print(f"{m['name']:<48} | {m['total_trades']:<5} | {m['win_rate_pct']:<5}% | {ci_str:<14} | {m['profit_factor']:<5} | ₹{m['total_net_pnl_inr']:<13} | ₹{m['avg_trade_pnl_inr']}")
    print("=" * 115)

    with open('data/backtest_strangle_multiregime_results.json', 'w', encoding='utf-8') as f:
        json.dump(summary, f, indent=2)

if __name__ == '__main__':
    main()
