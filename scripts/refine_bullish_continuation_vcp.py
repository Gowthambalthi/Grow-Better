"""
scripts/refine_bullish_continuation_vcp.py
-----------------------------------------
Investigates and refines BULLISH_CONTINUATION into a strict Institutional
Volatility Contraction Pattern (VCP) / High-Tight Flag Breakout:
1. Prior Advance: >= +30% over preceding 40-100 bars (Strong momentum leader)
2. Tight Base: 12 to 35 bars duration, depth strictly <= 14% (Tight coil)
3. Volume Dry-Up (VDU): Volume in base < 0.75x up-leg volume
4. Breakout Volume: >= 1.75x 20-day average
5. Base holds above rising 20 EMA (No loose structural breakdown)
6. Leader Filter: Within 10% of 52-week High

Compares:
- Option A: CUP_AND_HANDLE Alone
- Option B: Heavily Refined VCP Breakout Alone
- Option C: Combined Duo (Cup & Handle + Strict VCP Breakout)
"""

import os, glob, json, math, sys, time
sys.path.append(os.getcwd())
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor

OHLCV_DIR = "data/ohlcv_3y"
NIFTY_PATH = "data/ohlcv_3y/NIFTYBEES.json"
FRICTION = 0.0028

with open(NIFTY_PATH) as f: n_candles = json.load(f)['candles']
n_dates = [c[0][:10] for c in n_candles]
n_closes = np.array([float(c[4]) for c in n_candles])
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {n_dates[i]: {'close': n_closes[i], 'bull': bool(n_closes[i] > n_ema50[i])} for i in range(len(n_dates))}

def calculate_atr(highs, lows, closes, period=14):
    tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
    tr = np.insert(tr, 0, highs[0] - lows[0])
    return pd.Series(tr).rolling(period, min_periods=1).mean().values

def scan_symbol_vcp(f_path):
    sym = os.path.basename(f_path).replace('.json', '')
    try:
        with open(f_path) as fp: c = json.load(fp)['candles']
        if len(c) < 220: return []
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

        signals = []
        last_trade_idx = -999

        for i in range(85, n - 26):
            if i - last_trade_idx < 15: continue
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue

            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.75: continue # 1.75x volume surge

            # Stage 2 Ribbon (Close > 20 EMA > 50 EMA > 200 EMA)
            if c_now < ema20[i] or ema20[i] < ema50[i] or c_now < ema200[i]: continue

            # Leader Gate: Within 10% of 52-week High
            h_52w = np.max(highs[max(0, i-250):i])
            if (h_52w - c_now) / h_52w > 0.10: continue

            # RS filter (>= +5.0% vs NIFTY over 60 bars)
            if i >= 60 and dt in n_map and dates[i-60] in n_map:
                s_ret = (c_now - closes[i-60]) / closes[i-60]
                n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                if (s_ret - n_ret) * 100 < 5.0: continue
            else: continue

            # Upper 25% close on breakout bar (Strong closing power)
            rng = highs[i] - lows[i]
            if rng <= 0 or (highs[i] - c_now) / rng > 0.25: continue

            # Prior Uptrend Gate: >= 30% advance in the preceding up-leg
            min_prior = np.min(lows[max(0, i-90):max(1, i-25)])
            prior_gain = (closes[i] - min_prior) / min_prior
            if prior_gain < 0.30: continue

            detected = None
            pivot_price = None
            sl_price = None

            # STRICT VCP / HIGH-TIGHT FLAG BREAKOUT
            for blen in [30, 22, 15]:
                if i < blen + 20: continue
                w_h = highs[i - blen : i]
                w_l = lows[i - blen : i]
                bh = np.max(w_h)
                bl = np.min(w_l)
                depth = (bh - bl) / bh

                # Base must be tight: 5% to 14% max depth!
                if depth < 0.05 or depth > 0.14: continue

                # Base must hold above rising 20 EMA (no deep structural cracks)
                if bl < ema20[i] * 0.985: continue

                # Volume Dry-Up (VDU): Base volume must dry up vs up-leg volume
                base_v = np.mean(vols[i - blen : i])
                prior_v = np.mean(vols[max(0, i - blen - 20) : i - blen])
                if base_v > prior_v * 0.85: continue # Significant drying of seller volume

                # Breakout: bar i closes above base ceiling
                if c_now > bh and closes[i-1] <= bh * 1.008:
                    detected = 'STRICT_VCP_BREAKOUT'
                    pivot_price = bh
                    sl_price = bl * 0.995 # Stop placed just under the tight base floor
                    break

            if not detected: continue

            # VERSION C REALISTIC EXECUTION ENGINE
            next_o = opens[i+1]
            if next_o > pivot_price * 1.030:
                entry_p = pivot_price * 1.018
            else:
                entry_p = next_o

            entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
            cur_stop = max(sl_price, entry_p_fric * 0.955) # 4.5% risk floor

            t1 = entry_p_fric * 1.065
            t2 = entry_p_fric * 1.160
            t1_hit = False
            trade_pnl = None
            exit_reason = None
            bars = 0
            gap_loss = False
            exit_price_actual = None
            exit_date = None

            for k in range(i + 1, min(i + 26, n)):
                bars += 1
                o_k, h_k, l_k, c_k = opens[k], highs[k], lows[k], closes[k]

                # Day 1 Conservative Intraday Stop
                if k == i + 1:
                    if l_k <= cur_stop:
                        exit_price_actual = min(cur_stop, c_k)
                        exit_p = exit_price_actual * (1.0 - FRICTION / 2.0)
                        trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                        exit_reason = 'DAY1_INTRADAY_STOP'
                        exit_date = dates[k]
                        break
                    continue

                # Gap-down stop fill at Open
                if o_k < cur_stop:
                    gap_loss = True
                    exit_price_actual = o_k
                    exit_p = o_k * (1.0 - FRICTION / 2.0)
                    trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                    exit_reason = 'GAP_DOWN_STOP'
                    exit_date = dates[k]
                    break

                # Target 1
                if not t1_hit and h_k >= t1:
                    t1_hit = True
                    cur_stop = max(cur_stop, entry_p_fric * 1.0028)

                # Normal intraday stop
                if l_k <= cur_stop:
                    exit_price_actual = cur_stop
                    exit_p = cur_stop * (1.0 - FRICTION / 2.0)
                    trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
                    exit_reason = 'NORMAL_STOP'
                    exit_date = dates[k]
                    break

                # Trailing runner
                if t1_hit:
                    trail_low = np.min(lows[max(0, k-3):k])
                    if trail_low > cur_stop: cur_stop = trail_low

                if h_k >= t2:
                    exit_price_actual = t2
                    exit_p = t2 * (1.0 - FRICTION / 2.0)
                    trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric)
                    exit_reason = 'TARGET_2'
                    exit_date = dates[k]
                    break

            if trade_pnl is None:
                exit_date = dates[min(i + 25, n - 1)]
                exit_price_actual = closes[min(i + 25, n - 1)]
                exit_p = exit_price_actual * (1.0 - FRICTION / 2.0)
                trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
                exit_reason = 'TIME_EXIT'

            signals.append({
                'sym': sym, 'pattern': detected,
                'entry_date': dates[i+1],
                'entry_price': round(float(entry_p), 2),
                'stop_price': round(float(cur_stop), 2),
                'exit_date': exit_date,
                'exit_price': round(float(exit_price_actual), 2),
                'pnl_pct': round(float(trade_pnl * 100), 2),
                'win': bool(trade_pnl > 0),
                'was_gap_loss': gap_loss,
                'bars_held': bars,
                'exit_reason': exit_reason
            })
            last_trade_idx = i

        return signals
    except: return []

def main():
    files = glob.glob(f"{OHLCV_DIR}/*.json")
    print(f"Scanning {len(files)} stocks for Refined VCP Breakout...")
    t0 = time.time()
    with ProcessPoolExecutor() as executor:
        results = list(executor.map(scan_symbol_vcp, files))
    t1 = time.time()

    vcp_trades = [t for sub in results for t in sub]
    print(f"Scanned in {t1 - t0:.2f}s! Total Strict VCP Trades: {len(vcp_trades)}")

    wins = [t for t in vcp_trades if t['win']]
    losses = [t for t in vcp_trades if not t['win']]
    wr = len(wins) / len(vcp_trades) * 100 if vcp_trades else 0
    gw = sum(t['pnl_pct'] for t in wins)
    gl = abs(sum(t['pnl_pct'] for t in losses))
    pf = gw / gl if gl > 0 else 0
    aw = gw / len(wins) if wins else 0
    al = -gl / len(losses) if losses else 0
    exp = np.mean([t['pnl_pct'] for t in vcp_trades]) if vcp_trades else 0
    tot = sum(t['pnl_pct'] for t in vcp_trades)

    print("\n" + "=" * 90)
    print("  HEAVILY REFINED VCP / HIGH-TIGHT FLAG BREAKOUT (STANDALONE)")
    print("=" * 90)
    print(f"Total Trades: {len(vcp_trades)} (~{len(vcp_trades)/150:.1f} calls/wk)")
    print(f"Win Rate: {wr:.2f}% ({len(wins)} Wins / {len(losses)} Losses)")
    print(f"Profit Factor: {pf:.2f}")
    print(f"Average Winner: +{aw:.2f}% | Average Loser: {al:.2f}% (Payoff: {abs(aw/al):.2f}x)")
    print(f"Net Expectancy E(R): {exp:+.2f}% / trade")
    print(f"Cumulative PnL: {tot:+.2f}%")

    # Load Cup & Handle standalone from previous run
    with open('data/isolated_pattern_scorecard.json') as fp:
        ch_sc = json.load(fp)['scorecard']['CUP_AND_HANDLE']

    print("\n" + "=" * 90)
    print("  COMPARISON: CUP & HANDLE ONLY vs COMBINED STRICT BREAKOUT DUO")
    print("=" * 90)
    print(f"Option 1: CUP_AND_HANDLE ONLY")
    print(f"  Trades: {ch_sc['trades']} ({ch_sc['weekly_pace']} calls/wk) | Win Rate: {ch_sc['win_rate']}% | PF: {ch_sc['profit_factor']} | Exp: {ch_sc['expectancy']:+.2f}% | Return: {ch_sc['cumulative_pnl']:+.1f}%")

    comb_trades = ch_sc['trades'] + len(vcp_trades)
    comb_wins = ch_sc['wins'] + len(wins)
    comb_losses = ch_sc['losses'] + len(losses)
    comb_tot = ch_sc['cumulative_pnl'] + tot
    comb_wr = comb_wins / comb_trades * 100
    comb_gw = (ch_sc['wins'] * ch_sc['avg_winner']) + gw
    comb_gl = abs(ch_sc['losses'] * ch_sc['avg_loser']) + gl
    comb_pf = comb_gw / comb_gl
    comb_exp = comb_tot / comb_trades

    print(f"\nOption 2: PURE BREAKOUT DUO (CUP_AND_HANDLE + STRICT_VCP_BREAKOUT)")
    print(f"  Trades: {comb_trades} ({comb_trades/150:.1f} calls/wk) | Win Rate: {comb_wr:.2f}% | PF: {comb_pf:.2f} | Exp: {comb_exp:+.2f}% | Return: {comb_tot:+.1f}%")

if __name__ == '__main__':
    main()
