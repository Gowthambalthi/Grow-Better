import os, glob, json, math, time, sys
sys.path.insert(0, os.path.abspath('.'))
import numpy as np
import pandas as pd
from scripts.optimize_profitability import load_all_candles
from strategies.mine.patterns import detect_cup_and_handle, detect_ascending_triangle, detect_multi_month_base
from strategies.mine.config import CONFIG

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

data = load_all_candles()

def test_filters(min_rs=5.0, min_vol=1.5, rsi_min=52.0, t1=11.0, t2=22.0):
    signals = []
    for sym, d in data.items():
        dates, opens, highs, lows, closes, vols = d['dates'], d['opens'], d['highs'], d['lows'], d['closes'], d['vols']
        n = len(dates)
        rsi = calculate_wilder_rsi(closes, 14)
        vol_sma = pd.Series(vols).rolling(20).mean().values

        for i in range(150, n - 1):
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue
            if rsi[i] < rsi_min or rsi[i] > 75.0: continue
            if i < 60: continue
            
            s_gain = (closes[i] - closes[i - 60]) / closes[i - 60] * 100.0
            n_cur = n_map[dt]['close']
            n_prev = n_map.get(dates[i - 60], {}).get('close', n_cur)
            n_gain = (n_cur - n_prev) / n_prev * 100.0 if n_prev else 0.0
            if (s_gain - n_gain) < min_rs: continue

            if math.isnan(vol_sma[i]) or vols[i] < vol_sma[i] * min_vol: continue

            rng = highs[i] - lows[i]
            if rng > 0 and (highs[i] - max(opens[i], closes[i])) / rng > 0.35: continue

            pat = (detect_cup_and_handle(highs[:i+1], lows[:i+1], closes[:i+1], vols[:i+1]) or
                   detect_ascending_triangle(highs[:i+1], lows[:i+1], closes[:i+1]) or
                   detect_multi_month_base(highs[:i+1], lows[:i+1], closes[:i+1]))
            if pat:
                tight_stop = float(np.min(lows[max(0, i - 3) : i + 1]) * 0.995)
                signals.append({
                    'sym': sym, 'idx': i, 'date': dt, 'pat': pat, 'close': closes[i],
                    'tight_stop': tight_stop, 'pivot': float(pat['level'])
                })

    trades = []
    fric_half = 0.0028 / 2.0
    for s in signals:
        d = data[s['sym']]
        dates, opens, highs, lows, closes = d['dates'], d['opens'], d['highs'], d['lows'], d['closes']
        i = s['idx']
        n = len(dates)
        if i + 1 >= n: continue

        cur_c = s['close']
        stop_price = s['tight_stop']
        risk_pct = (cur_c - stop_price) / cur_c * 100.0
        if risk_pct < 1.8 or risk_pct > 5.5: continue

        next_o = opens[i + 1]
        if next_o > s['pivot'] * 1.03: continue
        entry_p = next_o
        entry_fric = entry_p * (1.0 + fric_half)

        t1_p = entry_fric * (1.0 + t1 / 100.0)
        t2_p = entry_fric * (1.0 + t2 / 100.0)
        t1_hit = False
        cur_s = stop_price

        pnl = None
        exit_d = None

        for k in range(i + 1, min(i + 1 + 30, n)):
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
                cur_s = max(cur_s, entry_fric * 1.03) # lock +3% on runner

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
            last_k = min(i + 30, n - 1)
            exit_p = closes[last_k]
            exit_net = exit_p * (1.0 - fric_half)
            if t1_hit:
                pnl = 0.5 * ((t1_p * (1.0 - fric_half) - entry_fric) / entry_fric) + \
                      0.5 * ((exit_net - entry_fric) / entry_fric)
            else:
                pnl = (exit_net - entry_fric) / entry_fric
            exit_d = dates[last_k]

        trades.append({
            'sym': s['sym'], 'entry_date': dates[i + 1], 'exit_date': exit_d,
            'pnl_pct': pnl * 100.0, 'win': pnl > 0
        })

    trades.sort(key=lambda x: x['entry_date'])
    active = []
    portfolio = []
    for t in trades:
        active = [p for p in active if p['exit_date'] > t['entry_date']]
        if len(active) < 20:
            active.append(t)
            portfolio.append(t)

    tot = len(portfolio)
    wins = [t for t in portfolio if t['win']]
    losses = [t for t in portfolio if not t['win']]
    wr = len(wins) / tot * 100.0 if tot else 0
    pnls = [t['pnl_pct'] for t in portfolio]
    gg = sum(p for p in pnls if p > 0)
    gl = abs(sum(p for p in pnls if p < 0))
    pf = (gg / gl) if gl > 0 else 999.0
    aw = np.mean([p for p in pnls if p > 0]) if wins else 0
    al = np.mean([p for p in pnls if p < 0]) if losses else 0
    exp = (wr/100.0 * aw) - ((100.0 - wr)/100.0 * abs(al))
    return {'trades': tot, 'wr': wr, 'pf': pf, 'aw': aw, 'al': al, 'payoff': abs(aw/al) if al else 0, 'net_pnl': sum(pnls), 'exp': exp}

print("\n" + "=" * 115)
print("TESTING QUALITY FILTERS FOR MAXIMUM PROFITABILITY:")
print("=" * 115)
for min_rs in [5.0, 7.5, 10.0]:
    for min_vol in [1.5, 1.8]:
        for rsi_min in [50.0, 53.0]:
            r = test_filters(min_rs, min_vol, rsi_min)
            print(f"RS: >={min_rs:4.1f}% | Vol: >={min_vol:3.1f}x | RSI: >={rsi_min:4.1f} | Trades: {r['trades']:3d} | WR: {r['wr']:5.1f}% | PF: {r['pf']:4.2f} | AvgWin: +{r['aw']:5.2f}% | AvgLoss: {r['al']:5.2f}% | Payoff: {r['payoff']:4.2f}x | NetPnL: {r['net_pnl']:+6.1f}%")
