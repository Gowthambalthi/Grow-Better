"""
scripts/test_updated_system_on_live_tape.py
Test the updated True Breakout & Multi-Engine rules on our LIVE October 2026 Tape Data
(14 sessions from 2026-10-01 to 2026-10-29 across all 1,313 stocks).

Friction accounted:
- 0.28% round-trip delivery costs (STT 0.1% buy + 0.1% sell + GST + turnover + stamp duty)
- 0.05% slippage on market orders
"""

import os
import sys
sys.path.append(os.getcwd())
import json
import numpy as np
import pandas as pd
from datetime import datetime
from scripts.institutional_nse_backtester import calculate_nse_charges

OHLCV_3Y_DIR = "data/ohlcv_3y"
TAPE_DIR = "data/ohlcv_1m_tape14"
FILTERED_FILE = "data/universe_filtered.json"

def test_live_tape():
    print("=" * 115)
    print("      TESTING UPDATED TRUE SWING BREAKOUT SYSTEM ON LIVE OCTOBER 2026 TAPE DATA      ")
    print("=" * 115, flush=True)

    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    # Load NIFTY tape for market regime
    with open(f"{TAPE_DIR}/NIFTYBEES.json") as f:
        n_tape = json.load(f)['candles']
    df_n = pd.DataFrame(n_tape, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
    df_n['date'] = pd.to_datetime(df_n['ts']).dt.strftime('%Y-%m-%d')
    for col in ['o', 'h', 'l', 'c', 'v']: df_n[col] = pd.to_numeric(df_n[col], errors='coerce')
    n_daily = df_n.groupby('date').agg({'c': 'last'}).dropna()
    n_daily['ema50'] = n_daily['c'].ewm(span=50).mean()
    nifty_bull_map = (n_daily['c'] > n_daily['ema50']).to_dict()

    trades_executed = []
    scanned_stocks = 0

    for sym in symbols:
        p_3y = f"{OHLCV_3Y_DIR}/{sym}.json"
        p_tape = f"{TAPE_DIR}/{sym}.json"
        if not os.path.exists(p_3y) or not os.path.exists(p_tape):
            continue

        try:
            with open(p_3y) as f: c_3y = json.load(f).get('candles', [])
            with open(p_tape) as f: c_tape = json.load(f).get('candles', [])
        except:
            continue

        if len(c_3y) < 200 or len(c_tape) < 100:
            continue
        scanned_stocks += 1

        closes_3y = [float(c[4]) for c in c_3y]
        highs_3y = [float(c[2]) for c in c_3y]
        lows_3y = [float(c[3]) for c in c_3y]
        vols_3y = [float(c[5]) for c in c_3y]

        # Resample 1m tape into daily sessions
        df_t = pd.DataFrame(c_tape, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
        df_t['date'] = pd.to_datetime(df_t['ts']).dt.strftime('%Y-%m-%d')
        for col in ['o', 'h', 'l', 'c', 'v']:
            df_t[col] = pd.to_numeric(df_t[col], errors='coerce')
        tape_daily = df_t.groupby('date').agg({
            'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'
        }).dropna()

        all_dates = [c[0] for c in c_3y] + list(tape_daily.index)
        all_c = np.append(closes_3y, tape_daily['c'].values)
        all_h = np.append(highs_3y, tape_daily['h'].values)
        all_l = np.append(lows_3y, tape_daily['l'].values)
        all_o = np.append([float(c[1]) for c in c_3y], tape_daily['o'].values)
        all_v = np.append(vols_3y, tape_daily['v'].values)

        ema20 = pd.Series(all_c).ewm(span=20).mean().values
        ema50 = pd.Series(all_c).ewm(span=50).mean().values
        ema200 = pd.Series(all_c).ewm(span=200).mean().values

        tr = np.maximum(all_h[1:] - all_l[1:], np.maximum(abs(all_h[1:] - all_c[:-1]), abs(all_l[1:] - all_c[:-1])))
        tr = np.insert(tr, 0, all_h[0] - all_l[0])
        atr14 = pd.Series(tr).rolling(14).mean().values
        atr5 = pd.Series(tr).rolling(5).mean().values
        atr20 = pd.Series(tr).rolling(20).mean().values

        avgVol20 = pd.Series(all_v).rolling(20).mean().values
        volRatio = all_v / (avgVol20 + 1e-9)

        base_high_30 = pd.Series(all_h).shift(1).rolling(30).max().values
        base_low_30 = pd.Series(all_l).shift(1).rolling(30).min().values

        # Only evaluate signals that triggered inside the October tape window (last 14 sessions)
        tape_start_idx = len(closes_3y)

        last_exit_bar = -10

        for i in range(tape_start_idx, len(all_c)):
            if i - last_exit_bar < 4:
                continue

            c_date = all_dates[i]
            curr_c = all_c[i]
            bH = base_high_30[i]
            bL = base_low_30[i]
            curr_atr = atr14[i]

            if np.isnan(bH) or bH <= 0 or np.isnan(bL) or bL <= 0 or np.isnan(curr_atr) or curr_atr <= 0:
                continue

            # 1. Base Tightness & Volatility Contraction Check
            base_range_pct = ((bH - bL) / bL) * 100.0
            coiling = atr5[i-1] / (atr20[i-1] + 1e-9)

            # Reject loose bases (> 25%) and expanding volatility before break (> 1.2x)
            if base_range_pct > 25.0 or coiling > 1.20:
                continue

            # 2. Breakout Signal & Buy Pocket
            # Must close above baseHigh by 0.5% and NOT be extended beyond 0.6x ATR
            in_pocket = (curr_c > bH * 1.005) and (curr_c <= bH + 0.6 * curr_atr)
            if not in_pocket:
                continue

            # 3. Candle Microstructure (No Upper Wick Dumping)
            c_range = all_h[i] - all_l[i]
            close_loc = (curr_c - all_l[i]) / (c_range + 1e-9) if c_range > 0 else 0.5
            upper_wick = (all_h[i] - max(all_o[i], curr_c)) / (c_range + 1e-9) if c_range > 0 else 0.0

            if close_loc < 0.70 or upper_wick > 0.22:
                continue

            # 4. Volume Surge
            if volRatio[i] < 1.4:
                continue

            # 5. Trend Filter: Stage 2
            if not (curr_c > ema50[i] and ema50[i] > ema200[i]):
                continue

            # 6. Stop Loss & Risk Sizing
            recent_sl = np.min(all_l[max(0, i-4):i+1])
            proposed_sl = round(max(recent_sl * 0.995, curr_c * 0.95), 2)
            risk = round(curr_c - proposed_sl, 2)
            risk_pct = (risk / curr_c) * 100.0

            if risk_pct < 1.5 or risk_pct > 5.5:
                continue

            # Trade Simulation inside the tape
            entry_p = curr_c
            curr_sl = proposed_sl
            t1_price = round(entry_p * 1.08, 2)
            p1_booked = False
            exit_p = all_c[-1] # default to last tape bar if still open
            exit_date = all_dates[-1]
            hold_days = 0
            exit_reason = "Open at Tape End"

            for d in range(1, len(all_c) - i):
                curr_idx = i + d
                hold_days = d

                # 3-Day Failure Rule: If closes below base pivot within 3 days, cut immediately!
                if d <= 3 and all_c[curr_idx] < bH * 0.995:
                    exit_p = all_c[curr_idx]
                    exit_date = all_dates[curr_idx]
                    exit_reason = "3-Day Failure Cut"
                    last_exit_bar = curr_idx
                    break

                # Target 1 (+8%): Book 50% & move SL to Breakeven
                if all_h[curr_idx] >= t1_price and not p1_booked:
                    p1_booked = True
                    curr_sl = max(curr_sl, entry_p * 1.002)

                # Stop Loss
                if all_l[curr_idx] <= curr_sl:
                    exit_p = curr_sl
                    exit_date = all_dates[curr_idx]
                    exit_reason = "Breakeven Hit" if p1_booked else "Initial SL Hit"
                    last_exit_bar = curr_idx
                    break

                # 20 EMA Trailing Exit
                if d >= 5 and p1_booked and all_c[curr_idx] < ema20[curr_idx]:
                    exit_p = all_c[curr_idx]
                    exit_date = all_dates[curr_idx]
                    exit_reason = "Runner 20 EMA Exit"
                    last_exit_bar = curr_idx
                    break

            qty = int(10000.0 / risk) if risk > 0 else 1
            buy_val = qty * entry_p
            if p1_booked:
                sell_val = (qty * 0.5 * t1_price) + (qty * 0.5 * exit_p)
            else:
                sell_val = qty * exit_p

            gross_pnl = sell_val - buy_val
            charges = calculate_nse_charges(buy_val, sell_val)
            net_pnl = gross_pnl - charges
            net_r = net_pnl / 10000.0
            net_ret_pct = (net_pnl / buy_val) * 100.0

            trades_executed.append({
                'symbol': sym,
                'entry_date': c_date,
                'exit_date': exit_date,
                'entry_p': entry_p,
                'exit_p': round(exit_p, 2),
                'risk_pct': round(risk_pct, 2),
                'net_pnl': round(net_pnl, 2),
                'net_r': round(net_r, 2),
                'net_ret': round(net_ret_pct, 2),
                'win': 1 if net_pnl > 0 else 0,
                'exit_reason': exit_reason,
                'days': hold_days
            })

    print(f"Scanned {scanned_stocks} valid stocks across the 14-session live tape.")
    print(f"Total Trades Triggered in October Tape: {len(trades_executed)}\n")

    if not trades_executed:
        print("No trades triggered - System was 100% in cash during October correction!")
        return

    df = pd.DataFrame(trades_executed)
    wins = df[df['win'] == 1]
    losses = df[df['win'] == 0]
    wr = len(wins) / len(df) * 100.0
    gw = wins['net_r'].sum()
    gl = abs(losses['net_r'].sum())
    pf = gw / gl if gl > 0 else 0.0
    tot_r = df['net_r'].sum()

    print("=" * 125)
    print("                     LIVE OCTOBER TAPE PERFORMANCE (WITH FULL REALISTIC FRICTION)                     ")
    print("=" * 125)
    print(f"Total Trades: {len(df)} | Win Rate: {wr:.1f}% ({len(wins)}W / {len(losses)}L) | Profit Factor: {pf:.2f} | Net Edge: {tot_r:+.2f} R")
    print("-" * 125)
    print(f"{'Symbol':<12} {'Entry Date':<12} {'Exit Date':<12} {'Entry':<9} {'Exit':<9} {'Net Return':<12} {'Net R':<8} {'Exit Reason'}")
    print("-" * 125)
    for t in trades_executed:
        print(f"{t['symbol']:<12} {t['entry_date']:<12} {t['exit_date']:<12} Rs {t['entry_p']:<6.1f} Rs {t['exit_p']:<6.1f} {t['net_ret']:<+11.2f}% {t['net_r']:<+7.2f}R {t['exit_reason']}")
    print("=" * 125)

    with open('data/live_october_tape_trade_audit.json', 'w') as f:
        json.dump(trades_executed, f, indent=2)

if __name__ == '__main__':
    test_live_tape()
