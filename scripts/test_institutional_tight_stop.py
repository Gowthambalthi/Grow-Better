import os, glob, json, math, time, sys
sys.path.insert(0, os.path.abspath('.'))
import numpy as np
import pandas as pd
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

# Import pattern detectors
from strategies.mine.patterns import detect_cup_and_handle, detect_ascending_triangle, detect_multi_month_base

def test_system(risk_mode='tight_pivot', target1=8.0, target2=18.0, max_hold=30):
    files = [f for f in glob.glob(os.path.join(OHLCV_DIR, "*.json")) if "NIFTYBEES" not in f]
    all_trades = []

    friction_half = 0.0028 / 2.0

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
            n = len(dates)

            rsi = calculate_wilder_rsi(closes, 14)
            vol_sma = pd.Series(vols).rolling(20).mean().values

            for i in range(150, n - 1):
                dt = dates[i]
                if dt not in n_map or not n_map[dt]['bull']: continue
                if rsi[i] < 50.0 or rsi[i] > 78.0: continue
                if i < 60: continue
                
                # RS >= +5% vs NIFTY
                s_gain = (closes[i] - closes[i - 60]) / closes[i - 60] * 100.0
                n_cur = n_map[dt]['close']
                n_prev = n_map.get(dates[i - 60], {}).get('close', n_cur)
                n_gain = (n_cur - n_prev) / n_prev * 100.0 if n_prev else 0.0
                if (s_gain - n_gain) < 5.0: continue

                # Volume surge >= 1.5x
                if math.isnan(vol_sma[i]) or vols[i] < vol_sma[i] * 1.50: continue

                # Upper wick <= 35%
                rng = highs[i] - lows[i]
                if rng > 0 and (highs[i] - max(opens[i], closes[i])) / rng > 0.35: continue

                # Pattern detection
                pat = (detect_cup_and_handle(highs[:i+1], lows[:i+1], closes[:i+1], vols[:i+1]) or
                       detect_ascending_triangle(highs[:i+1], lows[:i+1], closes[:i+1]) or
                       detect_multi_month_base(highs[:i+1], lows[:i+1], closes[:i+1]))
                if not pat: continue

                # TIGHT INSTITUTIONAL STOP:
                # Stop placed below recent 4-bar consolidation / breakout low
                if risk_mode == 'tight_pivot':
                    struct_stop = np.min(lows[max(0, i - 3) : i + 1]) * 0.995
                else:
                    struct_stop = pat['stop_level']

                # Measure risk
                cur_close = closes[i]
                risk_pct = ((cur_close - struct_stop) / cur_close) * 100.0
                if risk_pct < 2.0 or risk_pct > 6.0: continue # Strict 2% - 6% risk

                # Execution on next open
                next_o = opens[i + 1]
                pivot = pat['level']
                if next_o > pivot * 1.03: continue # Anti-chase
                entry_price = next_o
                entry_p_fric = entry_price * (1.0 + friction_half)

                # Simulate trade
                t1_p = entry_p_fric * (1.0 + target1 / 100.0)
                t2_p = entry_p_fric * (1.0 + target2 / 100.0)
                t1_hit = False
                cur_s = struct_stop
                pnl = None
                exit_d = None
                exit_p = None

                for k in range(i + 1, min(i + 1 + max_hold, n)):
                    o, h, l, cl = opens[k], highs[k], lows[k], closes[k]

                    # Day 1 stop
                    if k == i + 1:
                        if l <= cur_s:
                            exit_p = min(cur_s, cl)
                            pnl = (exit_p * (1.0 - friction_half) - entry_p_fric) / entry_p_fric
                            exit_d = dates[k]
                            break
                        continue

                    # Gap down stop
                    if o < cur_s:
                        exit_p = o
                        pnl = (exit_p * (1.0 - friction_half) - entry_p_fric) / entry_p_fric
                        exit_d = dates[k]
                        break

                    # Target 1 hit
                    if not t1_hit and h >= t1_p:
                        t1_hit = True
                        cur_s = max(cur_s, entry_p_fric * 1.0028) # Lock breakeven

                    # Stop hit
                    if l <= cur_s:
                        exit_p = cur_s
                        exit_net = exit_p * (1.0 - friction_half)
                        if t1_hit:
                            pnl = 0.5 * ((t1_p * (1.0 - friction_half) - entry_p_fric) / entry_p_fric) + \
                                  0.5 * ((exit_net - entry_p_fric) / entry_p_fric)
                        else:
                            pnl = (exit_net - entry_p_fric) / entry_p_fric
                        exit_d = dates[k]
                        break

                    # Trailing runner
                    if t1_hit and k >= i + 4:
                        trail = min(lows[k-3:k])
                        if trail > cur_s: cur_s = trail
                        if h >= t2_p:
                            pnl = 0.5 * ((t1_p * (1.0 - friction_half) - entry_p_fric) / entry_p_fric) + \
                                  0.5 * ((t2_p * (1.0 - friction_half) - entry_p_fric) / entry_p_fric)
                            exit_d = dates[k]
                            exit_p = t2_p
                            break

                if pnl is None:
                    last_k = min(i + max_hold, n - 1)
                    exit_p = closes[last_k]
                    exit_net = exit_p * (1.0 - friction_half)
                    if t1_hit:
                        pnl = 0.5 * ((t1_p * (1.0 - friction_half) - entry_p_fric) / entry_p_fric) + \
                              0.5 * ((exit_net - entry_p_fric) / entry_p_fric)
                    else:
                        pnl = (exit_net - entry_p_fric) / entry_p_fric
                    exit_d = dates[last_k]

                all_trades.append({
                    'sym': sym, 'entry_date': dates[i + 1], 'exit_date': exit_d,
                    'pnl_pct': pnl * 100.0, 'win': pnl > 0
                })
        except: pass

    all_trades.sort(key=lambda x: x['entry_date'])

    # 20 slots simulation
    active = []
    portfolio = []
    for t in all_trades:
        active = [p for p in active if p['exit_date'] > t['entry_date']]
        if len(active) < 20:
            active.append(t)
            portfolio.append(t)

    tot = len(portfolio)
    if tot == 0: return None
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
        'trades': tot, 'wr': wr, 'pf': pf, 'aw': aw, 'al': al,
        'payoff': abs(aw/al) if al else 0, 'exp': exp, 'net_pnl': sum(pnls)
    }

print("Running baseline vs tight pivot stop test...")
for mode in ['wide_baseline', 'tight_pivot']:
    for t1, t2 in [(6.5, 15.0), (8.0, 18.0), (10.0, 22.0)]:
        res = test_system(risk_mode=mode, target1=t1, target2=t2)
        if res:
            print(f"Mode: {mode:<14} | T1: {t1:4.1f}% | T2: {t2:4.1f}% | Trades: {res['trades']:3d} | WR: {res['wr']:5.2f}% | PF: {res['pf']:4.2f} | AvgWin: +{res['aw']:.2f}% | AvgLoss: {res['al']:.2f}% | NetPnL: {res['net_pnl']:+6.1f}%")
