import os, glob, json, time
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor
from test_strict_ch_definition import detect_strict_cup_and_handle

OHLCV_DIR = "data/ohlcv_3y"
NIFTY_PATH = "data/ohlcv_3y/NIFTYBEES.json"

with open(NIFTY_PATH) as f: n_candles = json.load(f)['candles']
n_dates = [c[0][:10] for c in n_candles]
n_closes = np.array([float(c[4]) for c in n_candles])
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {n_dates[i]: {'close': n_closes[i], 'bull': n_closes[i] > n_ema50[i]} for i in range(len(n_dates))}

def scan_symbol(f_path):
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

        ema50 = pd.Series(closes).ewm(span=50).mean().values
        trades = []
        last_trade_idx = -999

        for i in range(85, n - 26):
            if i - last_trade_idx < 18: continue
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue
            if closes[i] < ema50[i]: continue

            # Slice up to i
            sub_h = highs[:i+1]
            sub_l = lows[:i+1]
            sub_c = closes[:i+1]
            sub_v = vols[:i+1]

            pat = detect_strict_cup_and_handle(sub_h, sub_l, sub_c, sub_v)
            if not pat: continue

            # Simulate execution next day
            entry_p = opens[i+1]
            # Anti-chasing
            if entry_p > pat['level'] * 1.030:
                entry_p = pat['level'] * 1.018
            
            stop_p = pat['stop_level']
            # Friction
            entry_fric = entry_p * 1.0014
            risk_pct = (entry_fric - stop_p) / entry_fric * 100.0
            if risk_pct < 2.5 or risk_pct > 16.0: continue

            t1 = entry_p * 1.08
            t2 = entry_p * 1.15

            # Walk forward
            exit_date = None
            exit_p = None
            exit_reason = None
            bars = 0

            for k in range(i+1, min(n, i + 26)):
                bars += 1
                cur_dt = dates[k]
                o_k = opens[k]
                h_k = highs[k]
                l_k = lows[k]
                c_k = closes[k]

                # Day 1 intraday stop
                if k == i+1:
                    if l_k <= stop_p:
                        exit_p = stop_p * 0.9986
                        exit_date = cur_dt
                        exit_reason = "DAY1_INTRADAY_STOP"
                        break
                    if h_k >= t1:
                        exit_p = t1 * 0.9986
                        exit_date = cur_dt
                        exit_reason = "TARGET_1"
                        break
                    continue

                # Normal days
                if o_k < stop_p: # Gap down
                    exit_p = o_k * 0.9986
                    exit_date = cur_dt
                    exit_reason = "GAP_DOWN_STOP"
                    break
                elif l_k <= stop_p:
                    exit_p = stop_p * 0.9986
                    exit_date = cur_dt
                    exit_reason = "NORMAL_STOP"
                    break
                elif h_k >= t2:
                    exit_p = t2 * 0.9986
                    exit_date = cur_dt
                    exit_reason = "TARGET_2"
                    break
                elif h_k >= t1:
                    exit_p = t1 * 0.9986
                    exit_date = cur_dt
                    exit_reason = "TARGET_1"
                    break

            if not exit_p:
                exit_p = closes[min(n-1, i+25)] * 0.9986
                exit_date = dates[min(n-1, i+25)]
                exit_reason = "TIME_EXIT"

            pnl = (exit_p - entry_fric) / entry_fric * 100.0
            trades.append({
                'sym': sym,
                'pattern': 'CUP_AND_HANDLE',
                'entry_date': str(dates[i+1]),
                'entry_price': round(float(entry_p), 2),
                'stop_price': round(float(stop_p), 2),
                'exit_date': str(exit_date),
                'exit_price': round(float(exit_p), 2),
                'pnl_pct': round(float(pnl), 2),
                'win': bool(pnl > 0),
                'bars_held': int(bars),
                'exit_reason': str(exit_reason),
                'cup_depth_pct': float(pat['cup_depth_pct']),
                'handle_ratio': float(pat['handle_ratio']),
                'handle_len': int(pat['handle_len'])
            })
            last_trade_idx = i

        return trades
    except Exception as e:
        return []

def main():
    files = [f for f in glob.glob(os.path.join(OHLCV_DIR, "*.json")) if "NIFTYBEES" not in f]
    print(f"Scanning {len(files)} stocks with Strict Cup & Handle Validation...")
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=12) as ex:
        res = list(ex.map(scan_symbol, files))
    
    trades = [t for sub in res for t in sub]
    trades.sort(key=lambda x: x['entry_date'])
    print(f"Generated {len(trades)} Cup & Handle trades in {time.time()-t0:.2f}s")

    wins = [t for t in trades if t['win']]
    losses = [t for t in trades if not t['win']]
    wr = len(wins) / len(trades) * 100.0 if trades else 0.0

    pnls = [t['pnl_pct'] for t in trades]
    gg = sum(p for p in pnls if p > 0)
    gl = abs(sum(p for p in pnls if p < 0))
    pf = (gg / gl) if gl > 0 else 999.0
    aw = np.mean([p for p in pnls if p > 0]) if wins else 0
    al = np.mean([p for p in pnls if p < 0]) if losses else 0
    exp = (wr/100.0 * aw) - ((100.0 - wr)/100.0 * abs(al))

    print("\n" + "=" * 80)
    print("  STRICT CUP & HANDLE ENGINE RESULTS (0.28% FRICTION)")
    print("=" * 80)
    print(f"  Total Trades      : {len(trades)}")
    print(f"  Win Rate          : {wr:.2f}% ({len(wins)} Wins / {len(losses)} Losses)")
    print(f"  Profit Factor     : {pf:.2f}")
    print(f"  Average Winner    : +{aw:.2f}%")
    print(f"  Average Loser     : {al:.2f}%")
    print(f"  Net Expectancy    : +{exp:.2f}% per trade")
    print(f"  Cumulative Net PnL: +{sum(pnls):.1f}%")
    print("=" * 80)

    with open("data/strict_ch_trades.json", "w") as fp:
        json.dump(trades, fp, indent=2)

if __name__ == '__main__':
    main()
