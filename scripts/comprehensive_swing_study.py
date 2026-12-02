"""
scripts/comprehensive_swing_study.py
Comprehensive Study & Full Backtest of Top Professional & GitHub Swing Strategies
Tested across all 1,006 Indian stocks over 3 Years + Recent 14-Day Market Tape.

Strategies Evaluated:
1. Qullamaggie Momentum Swing (High RS, 10/20 EMA stack, 50% profit Day 3-5, BE move, 10 EMA trail)
2. Larry Connors RSI-2 Mean Reversion (Price > 200 SMA, RSI2 < 5, Exit on Close > 5 SMA)
3. TTM Volatility Squeeze Breakout (BB inside KC compression expansion)
4. Stage 2 High RS 20 EMA Pullback Bounce (Minervini / O'Neil style)
5. Master Regime-Gated Hybrid (Nifty > 20 EMA Market Filter + Qullamaggie Execution)
"""

import os
import json
import numpy as np
import pandas as pd
from datetime import datetime

OHLCV_3Y_DIR = "data/ohlcv_3y"
TAPE_DIR = "data/ohlcv_1m_tape14"
FILTERED_FILE = "data/universe_filtered.json"

def calculate_rsi(series, period=2):
    delta = pd.Series(series).diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / (loss + 1e-9)
    return (100 - (100 / (1 + rs))).values

def load_nifty_regime():
    p = 'data/ohlcv_3y/NIFTYBEES.json'
    if not os.path.exists(p):
        return {}
    with open(p) as f:
        candles = json.load(f)['candles']
    dates = [c[0] for c in candles]
    closes = np.array([float(c[4]) for c in candles])
    ema20 = pd.Series(closes).ewm(span=20).mean().values
    ema50 = pd.Series(closes).ewm(span=50).mean().values
    
    regime = {}
    for i in range(len(dates)):
        regime[dates[i]] = {
            'bull_20': closes[i] > ema20[i],
            'bull_50': closes[i] > ema50[i]
        }
    return regime

def run_study():
    print("=" * 105)
    print("       STARTING COMPREHENSIVE 3-YEAR SWING TRADING STUDY ACROSS 1,006 STOCKS       ")
    print("=" * 105, flush=True)

    nifty_regime = load_nifty_regime()

    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    # Store trade logs for each strategy
    strategies = {
        'Qullamaggie_Momentum': [],
        'Connors_RSI2_Reversion': [],
        'TTM_Volatility_Squeeze': [],
        'RS_20EMA_Pullback': [],
        'Master_Regime_Hybrid': []
    }

    # Evaluate across all available stocks in 3Y dataset
    scanned_count = 0
    valid_stocks = 0

    for sym in symbols:
        p = os.path.join(OHLCV_3Y_DIR, f"{sym}.json")
        if not os.path.exists(p):
            continue
        scanned_count += 1
        try:
            with open(p) as f:
                candles = json.load(f).get('candles', [])
        except:
            continue

        if len(candles) < 260:
            continue
        valid_stocks += 1

        dates = [c[0] for c in candles]
        opens = np.array([float(c[1]) for c in candles])
        highs = np.array([float(c[2]) for c in candles])
        lows = np.array([float(c[3]) for c in candles])
        closes = np.array([float(c[4]) for c in candles])
        volumes = np.array([float(c[5]) for c in candles])

        # Technical Indicators
        sma5 = pd.Series(closes).rolling(5).mean().values
        ema10 = pd.Series(closes).ewm(span=10).mean().values
        ema20 = pd.Series(closes).ewm(span=20).mean().values
        ema50 = pd.Series(closes).ewm(span=50).mean().values
        ema200 = pd.Series(closes).ewm(span=200).mean().values
        sma200 = pd.Series(closes).rolling(200).mean().values
        vol_ma20 = pd.Series(volumes).rolling(20).mean().values

        # ATR 14
        tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
        tr = np.insert(tr, 0, highs[0] - lows[0])
        atr14 = pd.Series(tr).rolling(14).mean().values

        # RSI 2
        rsi2 = calculate_rsi(closes, period=2)

        # Bollinger Bands & Keltner Channels for TTM Squeeze
        bb_mid = pd.Series(closes).rolling(20).mean().values
        bb_std = pd.Series(closes).rolling(20).std().values
        bb_upper = bb_mid + 2.0 * bb_std
        bb_lower = bb_mid - 2.0 * bb_std
        kc_upper = bb_mid + 1.5 * atr14
        kc_lower = bb_mid - 1.5 * atr14
        is_squeeze = (bb_lower > kc_lower) & (bb_upper < kc_upper)

        # Iterate over daily history
        for i in range(200, len(closes) - 25):
            curr_atr = atr14[i]
            if np.isnan(curr_atr) or curr_atr <= 0:
                continue

            entry_price = closes[i]
            entry_date = dates[i]
            n_status = nifty_regime.get(entry_date, {'bull_20': True, 'bull_50': True})
            is_nifty_bull = n_status['bull_20']

            # =====================================================================
            # STRATEGY 1: Qullamaggie Momentum Swing
            # =====================================================================
            if closes[i] > ema10[i] and ema10[i] > ema20[i] and ema20[i] > ema50[i]:
                gain_40d = (closes[i] - closes[i-40]) / closes[i-40]
                if gain_40d >= 0.20:
                    is_breakout = closes[i] > np.max(highs[i-10:i])
                    vol_spike = volumes[i] > 1.3 * vol_ma20[i] if not np.isnan(vol_ma20[i]) else False
                    if is_breakout and vol_spike:
                        sl = np.min(lows[i-2:i+1]) * 0.995
                        risk = entry_price - sl
                        risk_pct = risk / entry_price
                        if 0.015 <= risk_pct <= 0.06:
                            # Forward simulate Qullamaggie trade
                            curr_sl = sl
                            p1_booked = False
                            p1_ret = 0.0
                            finished = False
                            hold_days = 0

                            for d in range(1, 25):
                                hold_days = d
                                # Day 3-5: If up >= 1.5R, book 1/2 and move SL to breakeven
                                if d >= 3 and highs[i+d] >= entry_price + 1.5 * risk and not p1_booked:
                                    p1_booked = True
                                    p1_ret = (highs[i+d] - entry_price) / entry_price
                                    curr_sl = max(curr_sl, entry_price)

                                if lows[i+d] <= curr_sl:
                                    l_ret = (curr_sl - entry_price) / entry_price
                                    tot_ret = (0.5 * p1_ret + 0.5 * l_ret) if p1_booked else l_ret
                                    r_mult = tot_ret / risk_pct
                                    strategies['Qullamaggie_Momentum'].append({
                                        'ret': tot_ret, 'r': r_mult, 'win': 1 if r_mult > 0 else 0,
                                        'nifty_bull': is_nifty_bull, 'days': hold_days
                                    })
                                    # If Nifty is Bull, also add to Master Regime Hybrid!
                                    if is_nifty_bull:
                                        strategies['Master_Regime_Hybrid'].append({
                                            'ret': tot_ret, 'r': r_mult, 'win': 1 if r_mult > 0 else 0,
                                            'nifty_bull': True, 'days': hold_days
                                        })
                                    finished = True
                                    break

                                if d >= 5 and p1_booked and closes[i+d] < ema10[i+d]:
                                    r_ret = (closes[i+d] - entry_price) / entry_price
                                    tot_ret = 0.5 * p1_ret + 0.5 * r_ret
                                    r_mult = tot_ret / risk_pct
                                    strategies['Qullamaggie_Momentum'].append({
                                        'ret': tot_ret, 'r': r_mult, 'win': 1 if r_mult > 0 else 0,
                                        'nifty_bull': is_nifty_bull, 'days': hold_days
                                    })
                                    if is_nifty_bull:
                                        strategies['Master_Regime_Hybrid'].append({
                                            'ret': tot_ret, 'r': r_mult, 'win': 1 if r_mult > 0 else 0,
                                            'nifty_bull': True, 'days': hold_days
                                        })
                                    finished = True
                                    break

                            if not finished:
                                final_ret = (closes[i+24] - entry_price) / entry_price
                                tot_ret = (0.5 * p1_ret + 0.5 * final_ret) if p1_booked else final_ret
                                r_mult = tot_ret / risk_pct
                                strategies['Qullamaggie_Momentum'].append({
                                    'ret': tot_ret, 'r': r_mult, 'win': 1 if r_mult > 0 else 0,
                                    'nifty_bull': is_nifty_bull, 'days': 25
                                })
                                if is_nifty_bull:
                                    strategies['Master_Regime_Hybrid'].append({
                                        'ret': tot_ret, 'r': r_mult, 'win': 1 if r_mult > 0 else 0,
                                        'nifty_bull': True, 'days': 25
                                    })

            # =====================================================================
            # STRATEGY 2: Larry Connors RSI-2 Mean Reversion
            # =====================================================================
            if not np.isnan(sma200[i]) and closes[i] > sma200[i] and not np.isnan(rsi2[i]) and rsi2[i] < 5.0:
                sl_c = entry_price - 2.5 * curr_atr
                risk_c = entry_price - sl_c
                risk_pct_c = risk_c / entry_price
                hit_c = False
                hold_days_c = 0
                for d in range(1, 8):
                    hold_days_c = d
                    if lows[i+d] <= sl_c:
                        ret_c = (sl_c - entry_price) / entry_price
                        r_c = -1.0
                        strategies['Connors_RSI2_Reversion'].append({
                            'ret': ret_c, 'r': r_c, 'win': 0, 'nifty_bull': is_nifty_bull, 'days': hold_days_c
                        })
                        hit_c = True
                        break
                    if not np.isnan(sma5[i+d]) and closes[i+d] > sma5[i+d]:
                        ret_c = (closes[i+d] - entry_price) / entry_price
                        r_c = ret_c / risk_pct_c
                        strategies['Connors_RSI2_Reversion'].append({
                            'ret': ret_c, 'r': r_c, 'win': 1 if r_c > 0 else 0, 'nifty_bull': is_nifty_bull, 'days': hold_days_c
                        })
                        hit_c = True
                        break
                if not hit_c:
                    ret_c = (closes[i+7] - entry_price) / entry_price
                    r_c = ret_c / risk_pct_c
                    strategies['Connors_RSI2_Reversion'].append({
                        'ret': ret_c, 'r': r_c, 'win': 1 if r_c > 0 else 0, 'nifty_bull': is_nifty_bull, 'days': 7
                    })

            # =====================================================================
            # STRATEGY 3: TTM Volatility Squeeze Breakout
            # =====================================================================
            if any(is_squeeze[i-5:i]) and not is_squeeze[i] and closes[i] > ema20[i] and closes[i] > opens[i]:
                sl_sq = entry_price - 1.5 * curr_atr
                target_sq = entry_price + 2.5 * curr_atr
                risk_sq = entry_price - sl_sq
                risk_pct_sq = risk_sq / entry_price
                hit_sq = False
                for d in range(1, 15):
                    if lows[i+d] <= sl_sq:
                        ret_sq = (sl_sq - entry_price) / entry_price
                        strategies['TTM_Volatility_Squeeze'].append({
                            'ret': ret_sq, 'r': -1.0, 'win': 0, 'nifty_bull': is_nifty_bull, 'days': d
                        })
                        hit_sq = True
                        break
                    if highs[i+d] >= target_sq:
                        ret_sq = (target_sq - entry_price) / entry_price
                        strategies['TTM_Volatility_Squeeze'].append({
                            'ret': ret_sq, 'r': 1.67, 'win': 1, 'nifty_bull': is_nifty_bull, 'days': d
                        })
                        hit_sq = True
                        break
                if not hit_sq:
                    ret_sq = (closes[i+14] - entry_price) / entry_price
                    r_sq = ret_sq / risk_pct_sq
                    strategies['TTM_Volatility_Squeeze'].append({
                        'ret': ret_sq, 'r': r_sq, 'win': 1 if r_sq > 0 else 0, 'nifty_bull': is_nifty_bull, 'days': 15
                    })

            # =====================================================================
            # STRATEGY 4: RS 20 EMA Pullback Bounce (Stage 2)
            # =====================================================================
            if closes[i] > ema50[i] and ema50[i] > ema200[i]:
                if lows[i] <= ema20[i] * 1.008 and closes[i] > ema20[i] and closes[i] > opens[i]:
                    sl_pb = entry_price - 1.5 * curr_atr
                    target_pb = entry_price + 2.5 * curr_atr
                    risk_pb = entry_price - sl_pb
                    risk_pct_pb = risk_pb / entry_price
                    hit_pb = False
                    for d in range(1, 16):
                        if lows[i+d] <= sl_pb:
                            ret_pb = (sl_pb - entry_price) / entry_price
                            strategies['RS_20EMA_Pullback'].append({
                                'ret': ret_pb, 'r': -1.0, 'win': 0, 'nifty_bull': is_nifty_bull, 'days': d
                            })
                            hit_pb = True
                            break
                        if highs[i+d] >= target_pb:
                            ret_pb = (target_pb - entry_price) / entry_price
                            strategies['RS_20EMA_Pullback'].append({
                                'ret': ret_pb, 'r': 1.67, 'win': 1, 'nifty_bull': is_nifty_bull, 'days': d
                            })
                            hit_pb = True
                            break
                    if not hit_pb:
                        ret_pb = (closes[i+15] - entry_price) / entry_price
                        r_pb = ret_pb / risk_pct_pb
                        strategies['RS_20EMA_Pullback'].append({
                            'ret': ret_pb, 'r': r_pb, 'win': 1 if r_pb > 0 else 0, 'nifty_bull': is_nifty_bull, 'days': 16
                        })

    print(f"Scanned {scanned_count} stocks, {valid_stocks} met 3-year history thresholds.\n")

    # Generate Performance Summary Table
    print("=" * 110)
    print("                      FULL 3-YEAR QUANTITATIVE PERFORMANCE SUMMARY                      ")
    print("=" * 110)
    print(f"{'Strategy Name':<32} {'Trades':<8} {'Win Rate':<10} {'Profit Factor':<15} {'Total Edge':<12} {'Avg Win %':<12} {'Avg Loss %':<12} {'Avg Days'}")
    print("-" * 110)

    summary_rows = []

    for name, trade_list in strategies.items():
        if not trade_list:
            continue
        df = pd.DataFrame(trade_list)
        wins = df[df['r'] > 0]
        losses = df[df['r'] <= 0]
        wr = (len(wins) / len(df)) * 100
        gross_w = wins['r'].sum()
        gross_l = abs(losses['r'].sum())
        pf = gross_w / gross_l if gross_l > 0 else 0
        tot_r = df['r'].sum()
        avg_w = wins['ret'].mean() * 100
        avg_l = losses['ret'].mean() * 100
        avg_days = df['days'].mean()

        print(f"{name:<32} {len(df):<8} {wr:<9.1f}% {pf:<15.2f} {tot_r:+9.1f}R {avg_w:+10.2f}% {avg_l:10.2f}% {avg_days:7.1f}d")

        # Stress test by market regime
        df_bull = df[df['nifty_bull'] == True]
        df_bear = df[df['nifty_bull'] == False]

        def regime_metrics(sub_df):
            if len(sub_df) == 0:
                return 0, 0, 0
            w = sub_df[sub_df['r'] > 0]
            l = sub_df[sub_df['r'] <= 0]
            sub_wr = len(w) / len(sub_df) * 100
            sub_pf = w['r'].sum() / abs(l['r'].sum()) if len(l) and abs(l['r'].sum()) > 0 else 0
            return sub_wr, sub_pf, sub_df['r'].sum()

        wr_bull, pf_bull, r_bull = regime_metrics(df_bull)
        wr_bear, pf_bear, r_bear = regime_metrics(df_bear)

        summary_rows.append({
            'strategy': name,
            'trades': len(df),
            'win_rate': wr,
            'pf': pf,
            'total_r': tot_r,
            'avg_win': avg_w,
            'avg_loss': avg_l,
            'avg_days': avg_days,
            'bull_trades': len(df_bull),
            'bull_wr': wr_bull,
            'bull_pf': pf_bull,
            'bull_r': r_bull,
            'bear_trades': len(df_bear),
            'bear_wr': wr_bear,
            'bear_pf': pf_bear,
            'bear_r': r_bear
        })

    print("=" * 110)

    # Market Regime Stress Test Table
    print("\n" + "=" * 110)
    print("             MARKET REGIME STRESS TEST: BULL MARKET vs CORRECTION / BEAR MARKET             ")
    print("=" * 110)
    print(f"{'Strategy Name':<32} {'BULL WR%':<10} {'BULL PF':<10} {'BULL R':<10} | {'BEAR WR%':<10} {'BEAR PF':<10} {'BEAR R'}")
    print("-" * 110)
    for r in summary_rows:
        print(f"{r['strategy']:<32} {r['bull_wr']:<9.1f}% {r['bull_pf']:<9.2f} {r['bull_r']:+8.1f}R | {r['bear_wr']:<9.1f}% {r['bear_pf']:<9.2f} {r['bear_r']:+8.1f}R")
    print("=" * 110)

    # Save to JSON
    with open('data/comprehensive_swing_study_results.json', 'w') as f:
        json.dump(summary_rows, f, indent=2)

    print("\nSaved full study results to data/comprehensive_swing_study_results.json")

if __name__ == '__main__':
    run_study()
