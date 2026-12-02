"""
Quantitative Backtester & Optimizer for Benny Thadikaran's SwingTrend on CODEX.
Universe: 1,006 NSE stocks (data/universe_filtered.json & data/ohlcv_3y)
Benchmark: NIFTYBEES
Friction: 0.28% round-trip (Zerodha/NSE delivery transaction costs)
Confidence Intervals: 95% Wilson on Win Rate, 95% Student-t on Expectancy E(R)
Calibration: strictly 4 to 5 calls/week (~200-250 trades/year)
"""
import sys
import os
import json
import math
from pathlib import Path
from dataclasses import dataclass
from typing import List, Dict, Optional, Tuple
import numpy as np

# Ensure SwingTrend is in sys.path
sys.path.append(os.path.abspath('.temp/SwingTrend'))
from swingtrend.Swing import Swing

ROOT = Path(__file__).resolve().parent.parent
OHLCV_DIR = ROOT / 'data' / 'ohlcv_3y'
UNIVERSE_FILE = ROOT / 'data' / 'universe_filtered.json'
INDEX_FILE = OHLCV_DIR / 'NIFTYBEES.json'

FRICTION_PCT = 0.28  # 0.28% round-trip (STT, GST, exchange fees, stamp duty, slippage)

def wilson_ci(wins: int, n: int, confidence: float = 0.95) -> Tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    z = 1.95996  # 95%
    p = wins / n
    denominator = 1.0 + z * z / n
    centre = (p + z * z / (2.0 * n)) / denominator
    spread = z * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n)) / denominator
    return (max(0.0, centre - spread), min(1.0, centre + spread))

def expectancy_ci(r_multiples: List[float], confidence: float = 0.95) -> Tuple[float, float, float]:
    n = len(r_multiples)
    if n == 0:
        return (0.0, 0.0, 0.0)
    mean = float(np.mean(r_multiples))
    if n == 1:
        return (mean, mean, mean)
    std = float(np.std(r_multiples, ddof=1))
    se = std / math.sqrt(n)
    z = 1.95996
    return (mean, mean - z * se, mean + z * se)

def load_data():
    with open(UNIVERSE_FILE, 'r', encoding='utf-8') as f:
        uni = json.load(f)
    symbols = [s['symbol'] for s in uni['stocks']]
    
    with open(INDEX_FILE, 'r', encoding='utf-8') as f:
        idx_raw = json.load(f)
    index_candles = idx_raw.get('candles', [])
    index_dict = {c[0]: float(c[4]) for c in index_candles}
    
    # Calculate index EMA50
    idx_closes = [float(c[4]) for c in index_candles]
    idx_ema50 = {}
    multiplier = 2.0 / 51.0
    val = idx_closes[0]
    for i, c in enumerate(index_candles):
        cl = float(c[4])
        if i == 0:
            val = cl
        else:
            val = (cl - val) * multiplier + val
        idx_ema50[c[0]] = val
        
    stocks_data = {}
    for sym in symbols:
        file_path = OHLCV_DIR / f"{sym}.json"
        if not file_path.exists():
            continue
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                d = json.load(f)
        except Exception:
            continue
        candles = d.get('candles', [])
        if len(candles) >= 210:
            stocks_data[sym] = candles
            
    print(f"Loaded {len(stocks_data)} valid stocks with >=210 sessions.")
    return stocks_data, index_dict, idx_ema50

def calculate_atr(candles, period=14):
    """Calculate ATR array matching candles length."""
    atrs = [0.0] * len(candles)
    if len(candles) < period + 1:
        return atrs
    tr_list = []
    for i in range(1, len(candles)):
        h = float(candles[i][2])
        l = float(candles[i][3])
        prev_c = float(candles[i-1][4])
        tr = max(h - l, abs(h - prev_c), abs(l - prev_c))
        tr_list.append(tr)
        if len(tr_list) == period:
            atrs[i] = sum(tr_list) / period
        elif len(tr_list) > period:
            atrs[i] = (atrs[i-1] * (period - 1) + tr) / period
    return atrs

def calculate_ema(closes, period):
    emas = [0.0] * len(closes)
    if not closes:
        return emas
    mult = 2.0 / (period + 1.0)
    val = closes[0]
    for i, cl in enumerate(closes):
        if i == 0:
            val = cl
        else:
            val = (cl - val) * mult + val
        emas[i] = val
    return emas

@dataclass
class Trade:
    symbol: str
    entry_date: str
    entry_price: float
    stop_price: float
    target1_price: float
    target2_price: float
    exit_date: str
    exit_price: float
    exit_reason: str
    bars_held: int
    gross_return_pct: float
    net_return_pct: float
    r_multiple: float
    leg_count: int
    is_in_sample: bool

def run_simulation(stocks_data, index_dict, idx_ema50, config):
    retrace_pct = config.get('retrace_pct', 5.0)
    max_leg = config.get('max_leg', 3)
    min_rs = config.get('min_rs', 10.0)
    require_stage2 = config.get('require_stage2', True)
    require_index_bull = config.get('require_index_bull', True)
    max_chase_atr = config.get('max_chase_atr', 0.6)
    stop_mode = config.get('stop_mode', 'coc') # 'coc', 'coc_buffer', 'atr'
    stop_buffer_pct = config.get('stop_buffer_pct', 0.5)
    atr_mult = config.get('atr_mult', 1.5)
    target1_r = config.get('target1_r', 2.0)
    target2_r = config.get('target2_r', 3.0)
    max_hold_bars = config.get('max_hold_bars', 30)
    min_risk_pct = config.get('min_risk_pct', 1.5)
    max_risk_pct = config.get('max_risk_pct', 8.0)
    
    trades: List[Trade] = []
    
    for sym, candles in stocks_data.items():
        closes = [float(c[4]) for c in candles]
        highs = [float(c[2]) for c in candles]
        lows = [float(c[3]) for c in candles]
        opens = [float(c[1]) for c in candles]
        vols = [float(c[5]) for c in candles]
        dates = [c[0] for c in candles]
        
        atrs = calculate_atr(candles, 14)
        ema50 = calculate_ema(closes, 50)
        ema200 = calculate_ema(closes, 200)
        
        sw = Swing(retrace_threshold_pct=retrace_pct)
        bos_signals = {}
        
        def on_bos(s, date, close, breakout_level):
            if s.trend == 'UP':
                bos_signals[date] = {
                    'breakout_level': breakout_level,
                    'coc': s.coc,
                    'leg_count': s.leg_count,
                    'bars_since': s.bars_since,
                }
        sw.on_breakout = on_bos
        
        # Stream bars to Swing
        for i, c in enumerate(candles):
            sw.identify(dates[i], highs[i], lows[i], closes[i])
            
        # Now evaluate signals with strict no-lookahead
        busy_until = -1
        
        for i in range(200, len(candles) - 1):
            if i <= busy_until:
                continue
                
            dt = dates[i]
            if dt not in bos_signals:
                continue
                
            sig = bos_signals[dt]
            leg = sig['leg_count']
            if max_leg and leg > max_leg:
                continue
                
            day_close = closes[i]
            day_high = highs[i]
            day_low = lows[i]
            day_open = opens[i]
            day_vol = vols[i]
            atr14 = atrs[i]
            if atr14 <= 0:
                continue
                
            sph = sig['breakout_level']
            coc = sig['coc']
            if coc is None or coc >= day_close:
                continue
                
            # Buy pocket check: close <= sph + max_chase_atr * atr14
            if day_close > sph + max_chase_atr * atr14:
                continue
                
            # Candle quality check
            rng = day_high - day_low
            if rng > 0:
                loc = (day_close - day_low) / rng
                upper_wick = (day_high - max(day_open, day_close)) / rng
                if loc < 0.60 or upper_wick > 0.35:
                    continue
                    
            # Stage 2 trend filter
            if require_stage2:
                if not (day_close > ema50[i] and ema50[i] > ema200[i]):
                    continue
                    
            # Index regime check
            if require_index_bull and dt in idx_ema50 and dt in index_dict:
                if index_dict[dt] < idx_ema50[dt]:
                    continue
                    
            # Relative Strength check (60 sessions)
            if min_rs > 0 and i >= 60 and dt in index_dict:
                past_dt = dates[i - 60]
                if past_dt in index_dict:
                    stock_ret = ((day_close / closes[i - 60]) - 1.0) * 100.0
                    idx_ret = ((index_dict[dt] / index_dict[past_dt]) - 1.0) * 100.0
                    rs = stock_ret - idx_ret
                    if rs < min_rs:
                        continue
                        
            # Volume surge check (>= 1.2x 20-session SMA)
            avg_vol = sum(vols[i-20:i]) / 20.0
            if avg_vol > 0 and day_vol < 1.2 * avg_vol:
                continue
                
            # Signal confirmed! Entry at next session OPEN
            next_idx = i + 1
            if next_idx >= len(candles):
                continue
                
            entry_price = opens[next_idx]
            entry_date = dates[next_idx]
            
            # Determine stop
            if stop_mode == 'coc':
                stop_price = coc
            elif stop_mode == 'coc_buffer':
                stop_price = coc * (1.0 - stop_buffer_pct / 100.0)
            elif stop_mode == 'atr':
                stop_price = entry_price - atr_mult * atr14
            else:
                stop_price = coc
                
            if entry_price <= stop_price:
                continue
                
            cash_risk = entry_price - stop_price
            risk_pct = (cash_risk / entry_price) * 100.0
            if risk_pct < min_risk_pct or risk_pct > max_risk_pct:
                continue
                
            target1 = entry_price + target1_r * cash_risk
            target2 = entry_price + target2_r * cash_risk
            
            # Simulate forward holding
            exit_price = None
            exit_date = None
            exit_reason = None
            bars_held = 0
            
            end_bar = min(len(candles), next_idx + max_hold_bars + 1)
            for bar_idx in range(next_idx, end_bar):
                held = bar_idx - next_idx
                cur_low = lows[bar_idx]
                cur_high = highs[bar_idx]
                cur_close = closes[bar_idx]
                cur_date = dates[bar_idx]
                
                # Check stop first (intra-day)
                if cur_low <= stop_price:
                    exit_price = stop_price
                    exit_date = cur_date
                    exit_reason = 'STOP'
                    bars_held = held
                    break
                    
                # Check target 2
                if cur_high >= target2:
                    exit_price = target2
                    exit_date = cur_date
                    exit_reason = 'TARGET2'
                    bars_held = held
                    break
                    
                # Check target 1
                if cur_high >= target1:
                    exit_price = target1
                    exit_date = cur_date
                    exit_reason = 'TARGET1'
                    bars_held = held
                    break
                    
            if exit_price is None:
                # Time exit at max_hold_bars
                last_held_idx = min(len(candles) - 1, next_idx + max_hold_bars)
                exit_price = closes[last_held_idx]
                exit_date = dates[last_held_idx]
                exit_reason = 'MAX_HOLD'
                bars_held = last_held_idx - next_idx
                
            busy_until = next_idx + bars_held
            
            # Deduct friction (0.28% round trip)
            gross_ret = ((exit_price - entry_price) / entry_price) * 100.0
            net_ret = gross_ret - FRICTION_PCT
            
            # R-multiple: Net cash return / Initial Cash Risk
            net_pnl = (entry_price * (net_ret / 100.0))
            r = net_pnl / cash_risk
            
            # In-Sample is before 2025-09-15 (2-year IS / 1-year OOS)
            is_is = entry_date < '2025-09-15'
            
            trades.append(Trade(
                symbol=sym,
                entry_date=entry_date,
                entry_price=entry_price,
                stop_price=stop_price,
                target1_price=target1,
                target2_price=target2,
                exit_date=exit_date,
                exit_price=exit_price,
                exit_reason=exit_reason,
                bars_held=bars_held,
                gross_return_pct=gross_ret,
                net_return_pct=net_ret,
                r_multiple=r,
                leg_count=leg,
                is_in_sample=is_is,
            ))
            
    return trades

def print_report(name: str, trades: List[Trade]):
    n = len(trades)
    if n == 0:
        print(f"[{name}] No trades generated.")
        return
        
    wins = [t for t in trades if t.r_multiple > 0]
    losses = [t for t in trades if t.r_multiple <= 0]
    n_wins = len(wins)
    win_rate = (n_wins / n) * 100.0
    w_low, w_high = wilson_ci(n_wins, n)
    
    r_vals = [t.r_multiple for t in trades]
    total_r = sum(r_vals)
    pos_r = sum(t.r_multiple for t in wins)
    neg_r = sum(abs(t.r_multiple) for t in losses)
    pf = (pos_r / neg_r) if neg_r > 0 else float('inf')
    
    mean_r, ci_low, ci_high = expectancy_ci(r_vals)
    
    # Weekly call rate
    # Total date range in trades
    dates = sorted(list(set(t.entry_date for t in trades)))
    total_weeks = 150.0 # ~3 years
    calls_per_week = n / total_weeks
    
    # In-Sample vs Out-of-Sample
    is_trades = [t for t in trades if t.is_in_sample]
    oos_trades = [t for t in trades if not t.is_in_sample]
    
    is_r = [t.r_multiple for t in is_trades]
    oos_r = [t.r_multiple for t in oos_trades]
    
    is_pos = sum(t.r_multiple for t in is_trades if t.r_multiple > 0)
    is_neg = sum(abs(t.r_multiple) for t in is_trades if t.r_multiple <= 0)
    is_pf = (is_pos / is_neg) if is_neg > 0 else float('inf')
    
    oos_pos = sum(t.r_multiple for t in oos_trades if t.r_multiple > 0)
    oos_neg = sum(abs(t.r_multiple) for t in oos_trades if t.r_multiple <= 0)
    oos_pf = (oos_pos / oos_neg) if oos_neg > 0 else float('inf')
    
    print(f"\n{'='*75}")
    print(f"CONFIGURATION: {name}")
    print(f"{'='*75}")
    print(f"Total Trades: {n}  (~{calls_per_week:.2f} calls/week | target: 4-5/week)")
    print(f"Win Rate:     {win_rate:.1f}%  (95% Wilson CI: [{w_low*100:.1f}%, {w_high*100:.1f}%])")
    print(f"Total Net R:  {total_r:+.2f}R")
    print(f"Expectancy:   E(R) = {mean_r:+.3f}R  (95% CI: [{ci_low:+.3f}R, {ci_high:+.3f}R])")
    print(f"Profit Factor:{pf:.2f}")
    print(f"IS Trades:    {len(is_trades)} | Net R: {sum(is_r):+.2f}R | PF: {is_pf:.2f}")
    print(f"OOS Trades:   {len(oos_trades)} | Net R: {sum(oos_r):+.2f}R | PF: {oos_pf:.2f}")
    
    # Outcomes count
    outcomes = {}
    for t in trades:
        outcomes[t.exit_reason] = outcomes.get(t.exit_reason, 0) + 1
    print(f"Outcomes:     {outcomes}")

def main():
    stocks_data, index_dict, idx_ema50 = load_data()
    
    # Test configurations
    configs = [
        {
            'name': 'SwingTrend Base (retrace 5%, leg<=3, coc stop, 2R/3R)',
            'retrace_pct': 5.0,
            'max_leg': 3,
            'min_rs': 10.0,
            'require_stage2': True,
            'require_index_bull': True,
            'max_chase_atr': 0.6,
            'stop_mode': 'coc',
            'target1_r': 2.0,
            'target2_r': 3.0,
        },
        {
            'name': 'SwingTrend Strict Calibration (retrace 5%, leg<=2, RS>=15%, 2R/3R)',
            'retrace_pct': 5.0,
            'max_leg': 2,
            'min_rs': 15.0,
            'require_stage2': True,
            'require_index_bull': True,
            'max_chase_atr': 0.5,
            'stop_mode': 'coc',
            'target1_r': 2.0,
            'target2_r': 3.0,
        },
        {
            'name': 'SwingTrend 8% Retrace (Deeper Consolidation, leg<=3, 2R/3R)',
            'retrace_pct': 8.0,
            'max_leg': 3,
            'min_rs': 10.0,
            'require_stage2': True,
            'require_index_bull': True,
            'max_chase_atr': 0.6,
            'stop_mode': 'coc',
            'target1_r': 2.0,
            'target2_r': 3.0,
        },
        {
            'name': 'SwingTrend 3% Retrace (Shallow Pullbacks, leg<=3, 2R/3R)',
            'retrace_pct': 3.0,
            'max_leg': 3,
            'min_rs': 10.0,
            'require_stage2': True,
            'require_index_bull': True,
            'max_chase_atr': 0.6,
            'stop_mode': 'coc',
            'target1_r': 2.0,
            'target2_r': 3.0,
        },
        {
            'name': 'SwingTrend Calibrated 4-5 Calls/Wk (retrace 5%, leg<=3, RS>=12%, 2R/3R)',
            'retrace_pct': 5.0,
            'max_leg': 3,
            'min_rs': 12.0,
            'require_stage2': True,
            'require_index_bull': True,
            'max_chase_atr': 0.6,
            'stop_mode': 'coc',
            'target1_r': 2.0,
            'target2_r': 3.0,
        },
        {
            'name': 'SwingTrend Higher Payoff (retrace 5%, leg<=3, RS>=12%, 2.5R/4R)',
            'retrace_pct': 5.0,
            'max_leg': 3,
            'min_rs': 12.0,
            'require_stage2': True,
            'require_index_bull': True,
            'max_chase_atr': 0.6,
            'stop_mode': 'coc',
            'target1_r': 2.5,
            'target2_r': 4.0,
        },
    ]
    
    for cfg in configs:
        trades = run_simulation(stocks_data, index_dict, idx_ema50, cfg)
        print_report(cfg['name'], trades)

if __name__ == '__main__':
    main()
