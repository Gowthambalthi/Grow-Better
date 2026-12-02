"""
scripts/test_better_past_10d.py
Testing the BETTER Swing System on the Past 10 Days (2026-10-12 to 2026-10-29):
1. Stage 2 Trend Template: Close > EMA50 > EMA200
2. Wider Realistic Stop: 1.5x ATR (avoids noise stopouts)
3. Setups: 20d High Breakout + 20 EMA Pullback (RS Leaders only)
"""

import os
import sys
import json
import numpy as np
import pandas as pd
sys.path.append('scripts')
from backtest_past_10d import get_merged_daily_candles, LAST_10_SESSIONS, FILTERED_FILE

def calc_ema(arr, span):
    n = len(arr)
    res = np.zeros(n)
    k = 2.0 / (span + 1)
    res[0] = arr[0]
    for i in range(1, n):
        res[i] = arr[i] * k + res[i - 1] * (1.0 - k)
    return res

def test_better_past_10d():
    print("=== TESTING BETTER SWING SYSTEM ON PAST 10 TRADING DAYS ===", flush=True)

    with open(FILTERED_FILE, 'r') as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    # Benchmark: Nifty
    nifty = get_merged_daily_candles('HDFCNIFTY')
    nifty_by_date = {c['date']: c['c'] for c in nifty} if nifty else {}

    trades = []

    for sym in symbols:
        candles = get_merged_daily_candles(sym)
        if not candles or len(candles) < 220:
            continue

        n = len(candles)
        dates = [c['date'] for c in candles]
        closes = np.array([c['c'] for c in candles])
        highs = np.array([c['h'] for c in candles])
        lows = np.array([c['l'] for c in candles])
        opens = np.array([c['o'] for c in candles])
        vols = np.array([c['v'] for c in candles])

        tr = np.zeros(n)
        for i in range(1, n):
            tr[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        atr = np.zeros(n)
        atr[13] = np.mean(tr[:14])
        for i in range(14, n):
            atr[i] = (atr[i - 1] * 13 + tr[i]) / 14

        ema20 = calc_ema(closes, 20)
        ema50 = calc_ema(closes, 50)
        ema200 = calc_ema(closes, 200)

        vol_sma20 = np.zeros(n)
        csum = np.cumsum(vols)
        vol_sma20[19:] = (csum[19:] - csum[:-19] + vols[:-19]) / 20.0

        for dt in LAST_10_SESSIONS:
            if dt not in dates:
                continue
            i = dates.index(dt)
            if i < 200 or i >= n:
                continue

            c = closes[i]
            cur_atr = atr[i]
            rng = highs[i] - lows[i]
            if cur_atr <= 0 or rng <= 0 or c < 20:
                continue

            vol_mult = vols[i] / vol_sma20[i] if vol_sma20[i] > 0 else 1.0

            # 1. HARD GATE: Stage 2 Trend Template
            stage2 = (c > ema50[i]) and (ema50[i] > ema200[i]) and (c > ema200[i])
            if not stage2:
                continue

            # 2. RS vs Nifty over 40 bars >= 0
            if dt in nifty_by_date and dates[i - 40] in nifty_by_date:
                nifty_ret = (nifty_by_date[dt] - nifty_by_date[dates[i - 40]]) / nifty_by_date[dates[i - 40]]
                stock_ret = (c - closes[i - 40]) / closes[i - 40]
                if stock_ret < nifty_ret:
                    continue

            # 3. SETUP DETECTION:
            # A. 20-Day High Breakout
            prior_20h = highs[i - 20 : i]
            res_20 = np.max(prior_20h)
            is_breakout = (c > res_20) and (vol_mult >= 1.4)

            # B. 20 EMA Pullback in Trend
            touched_ema20 = (lows[i] <= ema20[i] * 1.01) and (c >= ema20[i] * 0.99)
            bullish_candle = (c > opens[i]) and ((c - lows[i]) / rng >= 0.50)
            is_pullback = touched_ema20 and bullish_candle

            if not is_breakout and not is_pullback:
                continue

            stype = "20D_BREAKOUT" if is_breakout else "EMA20_PULLBACK"
            
            # WIDER REALISTIC SWING STOP (1.5x ATR)
            stop = c - 1.5 * cur_atr
            risk = c - stop
            target2 = c + 2.0 * risk
            risk_pct = (risk / c) * 100

            # Simulate forward to Oct 29
            outcome = 'OPEN'
            exit_price = closes[-1]
            exit_date = dates[-1]
            hold_days = (n - 1) - i

            for k in range(i + 1, n):
                if lows[k] <= stop:
                    outcome = 'STOP_LOSS'
                    exit_price = stop
                    exit_date = dates[k]
                    hold_days = k - i
                    break
                if highs[k] >= target2:
                    outcome = 'TARGET_HIT'
                    exit_price = target2
                    exit_date = dates[k]
                    hold_days = k - i
                    break

            ret_pct = ((exit_price - c) / c) * 100
            r_net = ((exit_price - c) / risk) - 0.05

            trades.append({
                'symbol': sym,
                'setup_type': stype,
                'signal_date': dt,
                'entry_price': c,
                'stop_loss': stop,
                'target2': target2,
                'risk_pct': risk_pct,
                'vol_mult': vol_mult,
                'outcome': outcome,
                'exit_price': exit_price,
                'exit_date': exit_date,
                'hold_days': hold_days,
                'ret_pct': ret_pct,
                'r_net': r_net,
                'win': r_net > 0
            })

    print(f"Total Better Setups Triggered in Past 10 Days: {len(trades)}", flush=True)

    if not trades:
        print("No trades qualified under strict filters.")
        return

    df_trades = pd.DataFrame(trades)
    print("\n" + "="*85)
    print(f"{'Symbol':<12} {'Date':<11} {'Setup':<18} {'Entry':<9} {'Exit/LTP':<9} {'SL':<9} {'Tgt2':<9} {'P&L %':<8} {'Hold':<6} {'Outcome'}")
    print("="*85)
    for t in sorted(trades, key=lambda x: x['signal_date']):
        print(f"{t['symbol']:<12} {t['signal_date']:<11} {t['setup_type']:<18} {t['entry_price']:<9.2f} {t['exit_price']:<9.2f} {t['stop_loss']:<9.2f} {t['target2']:<9.2f} {t['ret_pct']:>+6.2f}% {str(t['hold_days'])+'d':<6} {t['outcome']}")

    wins = df_trades[df_trades['win']]
    losses = df_trades[~df_trades['win']]
    print("\n[Summary for Better System]")
    print(f"Win Rate     : {(len(wins)/len(df_trades))*100:.1f}%")
    print(f"Avg Return   : {df_trades['ret_pct'].mean():+.2f}%")
    print(f"Avg Net R    : {df_trades['r_net'].mean():+.2f}R")
    print(f"Outcomes     : {df_trades['outcome'].value_counts().to_dict()}")

if __name__ == '__main__':
    test_better_past_10d()
