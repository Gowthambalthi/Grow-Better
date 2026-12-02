import os, glob, json, math, time, sys
sys.path.insert(0, os.path.abspath('.'))
import numpy as np
import pandas as pd

from strategies.mine.config import CONFIG
from strategies.mine.patterns import detect_cup_and_handle, detect_ascending_triangle, detect_multi_month_base

OHLCV_DIR = CONFIG["OHLCV_DIR"]
NIFTY_PATH = CONFIG["NIFTY_PATH"]

with open(NIFTY_PATH) as f: n_candles = json.load(f)['candles']
n_dates = [c[0][:10] for c in n_candles]
n_closes = np.array([float(c[4]) for c in n_candles])
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {n_dates[i]: {'close': n_closes[i], 'bull': n_closes[i] > n_ema50[i]} for i in range(len(n_dates))}

def calculate_wilder_rsi(closes, period=14):
    n = len(closes)
    if n < period + 2: return np.full(n, 50.0)
    diff = np.diff(closes)
    gains = np.maximum(diff, 0)
    losses = np.maximum(-diff, 0)
    avg_g = pd.Series(gains).ewm(alpha=1.0/period, adjust=False).mean().values
    avg_l = pd.Series(losses).ewm(alpha=1.0/period, adjust=False).mean().values
    rs = np.divide(avg_g, avg_l, out=np.zeros_like(avg_g), where=avg_l != 0)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return np.insert(rsi, 0, 50.0)

def load_all_candles():
    files = [f for f in glob.glob(os.path.join(OHLCV_DIR, "*.json")) if "NIFTYBEES" not in f]
    data = {}
    for f in files:
        sym = os.path.basename(f).replace('.json', '')
        try:
            with open(f) as fp: c = json.load(fp)['candles']
            if len(c) < 220: continue
            dates = [x[0][:10] for x in c]
            opens = np.array([float(x[1]) for x in c])
            highs = np.array([float(x[2]) for x in c])
            lows = np.array([float(x[3]) for x in c])
            closes = np.array([float(x[4]) for x in c])
            vols = np.array([float(x[5]) for x in c])
            data[sym] = {
                'dates': dates, 'opens': opens, 'highs': highs,
                'lows': lows, 'closes': closes, 'vols': vols
            }
        except: pass
    return data

def precompute_signals(data):
    signals = []
    rs_lookback = 60
    min_rs = 5.0
    rsi_min = 50.0
    rsi_max = 78.0

    for sym, d in data.items():
        dates, opens, highs, lows, closes, vols = d['dates'], d['opens'], d['highs'], d['lows'], d['closes'], d['vols']
        n = len(dates)
        rsi = calculate_wilder_rsi(closes, 14)
        vol_sma = pd.Series(vols).rolling(20).mean().values

        for i in range(150, n - 1):
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue
            if rsi[i] < rsi_min or rsi[i] > rsi_max: continue
            if i < rs_lookback: continue
            
            s_gain = (closes[i] - closes[i - rs_lookback]) / closes[i - rs_lookback] * 100.0
            n_cur = n_map[dt]['close']
            n_prev = n_map.get(dates[i - rs_lookback], {}).get('close', n_cur)
            n_gain = (n_cur - n_prev) / n_prev * 100.0 if n_prev else 0.0
            if (s_gain - n_gain) < min_rs: continue

            if math.isnan(vol_sma[i]) or vols[i] < vol_sma[i] * 1.50: continue

            rng = highs[i] - lows[i]
            if rng > 0 and (highs[i] - max(opens[i], closes[i])) / rng > 0.35: continue

            pat = (detect_cup_and_handle(highs[:i+1], lows[:i+1], closes[:i+1], vols[:i+1]) or
                   detect_ascending_triangle(highs[:i+1], lows[:i+1], closes[:i+1]) or
                   detect_multi_month_base(highs[:i+1], lows[:i+1], closes[:i+1]))
            if pat:
                tight_stop = float(np.min(lows[max(0, i - 3) : i + 1]) * 0.995)
                signals.append({
                    'sym': sym, 'idx': i, 'date': dt, 'pat': pat, 'close': closes[i],
                    'tight_stop': tight_stop, 'pattern_stop': float(pat['stop_level']),
                    'pivot': float(pat['level'])
                })
    return signals

def simulate_trade_fast(d, sig, stop_price, max_risk_pct, t1_pct, t2_pct, max_hold):
    dates, opens, highs, lows, closes = d['dates'], d['opens'], d['highs'], d['lows'], d['closes']
    i = sig['idx']
    n = len(dates)
    if i + 1 >= n: return None

    cur_c = sig['close']
    risk_pct = (cur_c - stop_price) / cur_c * 100.0
    if risk_pct < 1.8 or risk_pct > max_risk_pct: return None

    next_o = opens[i + 1]
    if next_o > sig['pivot'] * 1.03: return None # anti chase
    entry_p = next_o
    fric_half = 0.0028 / 2.0
    entry_fric = entry_p * (1.0 + fric_half)

    t1_p = entry_fric * (1.0 + t1_pct / 100.0)
    t2_p = entry_fric * (1.0 + t2_pct / 100.0)
    t1_hit = False
    cur_s = stop_price

    pnl = None
    exit_d = None

    for k in range(i + 1, min(i + 1 + max_hold, n)):
        o, h, l, c = opens[k], highs[k], lows[k], closes[k]

        if k == i + 1:
            if l <= cur_s:
                exit_p = min(cur_s, c)
                pnl = (exit_p * (1.0 - fric_half) - entry_fric) / entry_fric
                exit_d = dates[k]
                break
            continue

        if o < cur_s:
            exit_p = o
            pnl = (exit_p * (1.0 - fric_half) - entry_fric) / entry_fric
            exit_d = dates[k]
            break

        if not t1_hit and h >= t1_p:
            t1_hit = True
            cur_s = max(cur_s, entry_fric * 1.0028)

        if l <= cur_s:
            exit_p = cur_s
            exit_net = exit_p * (1.0 - fric_half)
            if t1_hit:
                pnl = 0.5 * ((t1_p * (1.0 - fric_half) - entry_fric) / entry_fric) + \
                      0.5 * ((exit_net - entry_fric) / entry_fric)
            else:
                pnl = (exit_net - entry_fric) / entry_fric
            exit_d = dates[k]
            break

        if t1_hit and k >= i + 4:
            trail = min(lows[k-3:k])
            if trail > cur_s: cur_s = trail
            if h >= t2_p:
                pnl = 0.5 * ((t1_p * (1.0 - fric_half) - entry_fric) / entry_fric) + \
                      0.5 * ((t2_p * (1.0 - fric_half) - entry_fric) / entry_fric)
                exit_d = dates[k]
                break

    if pnl is None:
        last_k = min(i + max_hold, n - 1)
        exit_p = closes[last_k]
        exit_net = exit_p * (1.0 - fric_half)
        if t1_hit:
            pnl = 0.5 * ((t1_p * (1.0 - fric_half) - entry_fric) / entry_fric) + \
                  0.5 * ((exit_net - entry_fric) / entry_fric)
        else:
            pnl = (exit_net - entry_fric) / entry_fric
        exit_d = dates[last_k]

    return {
        'sym': sig['sym'], 'entry_date': dates[i + 1], 'exit_date': exit_d,
        'pnl_pct': pnl * 100.0, 'win': pnl > 0
    }

def evaluate_setup(data, signals, use_tight_stop, max_risk_pct, t1, t2, max_hold):
    trades = []
    for s in signals:
        stop = s['tight_stop'] if use_tight_stop else s['pattern_stop']
        tr = simulate_trade_fast(data[s['sym']], s, stop, max_risk_pct, t1, t2, max_hold)
        if tr: trades.append(tr)

    trades.sort(key=lambda x: x['entry_date'])

    active = []
    portfolio = []
    for t in trades:
        active = [p for p in active if p['exit_date'] > t['entry_date']]
        if len(active) < 20:
            active.append(t)
            portfolio.append(t)

    tot = len(portfolio)
    if tot < 20: return None
    wins = [t for t in portfolio if t['win']]
    losses = [t for t in portfolio if not t['win']]
    wr = len(wins) / tot * 100.0
    pnls = [t['pnl_pct'] for t in portfolio]
    gg = sum(p for p in pnls if p > 0)
    gl = abs(sum(p for p in pnls if p < 0))
    pf = (gg / gl) if gl > 0 else 999.0
    aw = np.mean([p for p in pnls if p > 0]) if wins else 0
    al = np.mean([p for p in pnls if p < 0]) if losses else 0
    exp = (wr/100.0 * aw) - ((100.0 - wr)/100.0 * abs(al))

    return {
        'stop_type': 'TIGHT' if use_tight_stop else 'PATTERN',
        'max_risk': max_risk_pct, 't1': t1, 't2': t2, 'max_hold': max_hold,
        'trades': tot, 'wr': wr, 'pf': pf, 'aw': aw, 'al': al,
        'payoff': abs(aw/al) if al else 0, 'exp': exp, 'net_pnl': sum(pnls)
    }

def main():
    print("Loading candles...")
    data = load_all_candles()
    print("Precomputing signals...")
    signals = precompute_signals(data)
    print(f"Precomputed {len(signals)} signals.")

    results = []
    for use_tight in [True, False]:
        for max_risk in [4.5, 5.0, 5.5, 6.0, 7.5]:
            for t1 in [7.5, 9.0, 10.5, 12.0]:
                for t2 in [18.0, 22.0, 25.0]:
                    for max_hold in [25, 35]:
                        r = evaluate_setup(data, signals, use_tight, max_risk, t1, t2, max_hold)
                        if r: results.append(r)

    results.sort(key=lambda x: x['pf'], reverse=True)

    print("\n" + "=" * 115)
    print("TOP 20 MOST PROFITABLE STRATEGY CONFIGURATIONS:")
    print("=" * 115)
    print(f"{'StopMode':<8} | {'RiskCap':<7} | {'T1%':<5} | {'T2%':<5} | {'Hold':<4} | {'Trades':<6} | {'WinRate':<7} | {'PF':<5} | {'AvgWin':<7} | {'AvgLoss':<7} | {'Payoff':<6} | {'Expectancy':<10} | {'NetPnL':<8}")
    print("-" * 115)
    for r in results[:20]:
        print(f"{r['stop_type']:<8} | {r['max_risk']:<7.1f} | {r['t1']:<5.1f} | {r['t2']:<5.1f} | {r['max_hold']:<4d} | {r['trades']:<6d} | {r['wr']:<6.1f}% | {r['pf']:<5.2f} | {r['aw']:<6.2f}% | {r['al']:<6.2f}% | {r['payoff']:<5.2f}x | {r['exp']:<9.2f}% | {r['net_pnl']:<+7.1f}%")

if __name__ == '__main__':
    main()
