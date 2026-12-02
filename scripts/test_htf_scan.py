import os
import sys
import json
import numpy as np
import pandas as pd

OHLCV_3Y_DIR = 'data/ohlcv_3y'
TAPE_DIR = 'data/ohlcv_1m_tape14'
FILTERED_FILE = 'data/universe_filtered.json'

with open(FILTERED_FILE) as f:
    symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

candidates = []
for sym in symbols:
    p_3y = f'{OHLCV_3Y_DIR}/{sym}.json'
    p_tape = f'{TAPE_DIR}/{sym}.json'
    if not os.path.exists(p_3y) or not os.path.exists(p_tape):
        continue
    try:
        with open(p_3y) as f: c_3y = json.load(f).get('candles', [])
        with open(p_tape) as f: c_tape = json.load(f).get('candles', [])
    except:
        continue
    if len(c_3y) < 200 or len(c_tape) < 50:
        continue

    closes = [float(c[4]) for c in c_3y]
    highs = [float(c[2]) for c in c_3y]
    lows = [float(c[3]) for c in c_3y]
    opens = [float(c[1]) for c in c_3y]
    vols = [float(c[5]) for c in c_3y]

    df_t = pd.DataFrame(c_tape, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
    df_t['date'] = pd.to_datetime(df_t['ts']).dt.strftime('%Y-%m-%d')
    for col in ['o', 'h', 'l', 'c', 'v']:
        df_t[col] = pd.to_numeric(df_t[col], errors='coerce')
    recent_daily = df_t.groupby('date').agg({'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'}).dropna()

    all_c = np.append(closes, recent_daily['c'].values)
    all_h = np.append(highs, recent_daily['h'].values)
    all_l = np.append(lows, recent_daily['l'].values)
    all_o = np.append(opens, recent_daily['o'].values)
    all_v = np.append(vols, recent_daily['v'].values)

    ltp = all_c[-1]
    today_h = all_h[-1]
    today_l = all_l[-1]
    today_o = all_o[-1]
    today_v = all_v[-1]

    ema20 = pd.Series(all_c).ewm(span=20).mean()
    ema50 = pd.Series(all_c).ewm(span=50).mean()
    ema200 = pd.Series(all_c).ewm(span=200).mean()

    tr = np.maximum(all_h[1:] - all_l[1:], np.maximum(abs(all_h[1:] - all_c[:-1]), abs(all_l[1:] - all_c[:-1])))
    tr = np.insert(tr, 0, all_h[0] - all_l[0])
    atr14 = pd.Series(tr).rolling(14).mean().iloc[-1]
    atr5 = pd.Series(tr).rolling(5).mean().iloc[-2]
    atr20 = pd.Series(tr).rolling(20).mean().iloc[-2]

    avgVol20 = pd.Series(all_v).rolling(20).mean().iloc[-1]
    volRatio = today_v / (avgVol20 + 1e-9)

    baseHigh = np.max(all_h[-31:-1])
    baseLow = np.min(all_l[-31:-1])
    baseRangePct = ((baseHigh - baseLow) / (baseLow + 1e-9)) * 100.0

    priorThrust60 = ((all_c[-2] - all_c[-62]) / all_c[-62]) * 100.0 if len(all_c) > 65 else 0.0
    ret20 = ((ltp - all_c[-20]) / all_c[-20]) * 100.0

    candleRange = today_h - today_l
    upperWick = today_h - max(today_o, ltp)
    wickPct = (upperWick / (candleRange + 1e-9)) * 100.0 if candleRange > 0 else 0.0

    isStage2 = (ltp > ema50.iloc[-1]) and (ema50.iloc[-1] > ema200.iloc[-1])
    bullishRibbon = (ema20.iloc[-1] > ema50.iloc[-1]) and (ema50.iloc[-1] > ema200.iloc[-1])

    # Check Setups:
    # 1. HTF Breakout
    isHTFBreakout = (priorThrust60 >= 28.0) and (baseRangePct <= 18.0) and (ltp > baseHigh * 1.002) and (ltp <= baseHigh + 0.6 * atr14) and (volRatio >= 1.3) and (wickPct <= 25.0)

    # 2. HTF Cheat Pivot (Coiling on 20 EMA inside tight flag)
    distEMA20 = abs(ltp - ema20.iloc[-1]) / ltp * 100.0
    isCheatPivot = (priorThrust60 >= 28.0) and (baseRangePct <= 18.0) and (distEMA20 <= 2.5) and (ltp >= ema20.iloc[-1]) and (volRatio <= 1.2) and bullishRibbon

    # 3. Breakout Retest
    past_5_highs = all_h[-6:-1]
    broke_recently = any(h > baseHigh for h in past_5_highs)
    isRetest = broke_recently and (ltp >= baseHigh * 0.985) and (ltp <= baseHigh * 1.04) and (volRatio < 1.4)

    # 4. Pure Trend Leader
    isTrendLeader = bullishRibbon and (ltp > ema20.iloc[-1]) and (ret20 >= 18.0) and (ema20.iloc[-1] > ema20.iloc[-5])

    setup_type = None
    score = 0
    if isHTFBreakout:
        setup_type = 'HTF BREAKOUT'
        score = 10
    elif isCheatPivot:
        setup_type = 'HTF CHEAT PIVOT'
        score = 10
    elif isRetest and isStage2:
        setup_type = 'BREAKOUT RETEST'
        score = 9
    elif isTrendLeader and isStage2:
        setup_type = 'TREND LEADER'
        score = 9

    if setup_type:
        recent_sl = np.min(all_l[-4:])
        sl_price = round(max(recent_sl * 0.995, ltp * 0.95), 2)
        risk = round(ltp - sl_price, 2)
        risk_pct = round((risk / ltp) * 100.0, 2)
        if 1.5 <= risk_pct <= 5.5:
            candidates.append({
                'symbol': sym, 'setup': setup_type, 'score': score,
                'ltp': ltp, 'sl': sl_price, 'risk_pct': risk_pct,
                'ret20': ret20, 'thrust60': priorThrust60, 'baseRange': baseRangePct,
                'volRatio': volRatio, 'wickPct': wickPct
            })

print(f'Total candidates matched: {len(candidates)}')
candidates.sort(key=lambda x: (x['score'], x['ret20']), reverse=True)
for c in candidates[:15]:
    s = c['symbol']
    setp = c['setup']
    ltp_s = f"{c['ltp']:.2f}"
    sl_s = f"{c['sl']:.2f}"
    risk_s = f"{c['risk_pct']:.2f}%"
    ret_s = f"{c['ret20']:.1f}%"
    th_s = f"{c['thrust60']:.1f}%"
    base_s = f"{c['baseRange']:.1f}%"
    print(f"{s:<12} | {setp:<18} | LTP: {ltp_s:<8} | SL: {sl_s:<8} ({risk_s:<6}) | 20D Ret: +{ret_s:<6} | Thrust60: +{th_s:<6} | Base: {base_s}")
