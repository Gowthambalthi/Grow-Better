"""
scripts/luxalgo_smc_engine.py
-----------------------------
Python implementation of LuxAlgo Smart Money Concepts (SMC) [v5].
Faithfully recreates:
1. Swing Structure (Pivots, BOS, CHoCH, Strong/Weak Highs/Lows)
2. Internal Structure (5-period micro BOS / CHoCH)
3. Order Blocks (Bullish & Bearish OB creation on structure breaks, unmitigated tracking)
4. Fair Value Gaps (FVG imbalance voids with Consequent Encroachment)
5. Equal Highs & Equal Lows (EQH / EQL liquidity pools)
6. Premium, Equilibrium, and Discount Zones
"""

import numpy as np
import math

BULLISH_LEG = 1
BEARISH_LEG = 0
BULLISH = 1
BEARISH = -1

class OrderBlock:
    def __init__(self, bar_high, bar_low, bar_index, date, bias):
        self.bar_high = float(bar_high)
        self.bar_low = float(bar_low)
        self.bar_index = int(bar_index)
        self.date = str(date)
        self.bias = int(bias) # 1 = BULLISH, -1 = BEARISH
        self.mitigated = False
        self.mitigated_bar = None

    @property
    def midpoint(self):
        return (self.bar_high + self.bar_low) / 2.0

class FairValueGap:
    def __init__(self, top, bottom, bar_index, date, bias):
        self.top = float(top)
        self.bottom = float(bottom)
        self.bar_index = int(bar_index)
        self.date = str(date)
        self.bias = int(bias)
        self.mitigated = False

    @property
    def ce(self): # Consequent Encroachment (midpoint)
        return (self.top + self.bottom) / 2.0

class PivotPoint:
    def __init__(self, level=np.nan, bar_index=0, date=''):
        self.current_level = level
        self.last_level = np.nan
        self.crossed = False
        self.bar_index = bar_index
        self.date = date

def calculate_smc(candles, swing_length=20, internal_length=5):
    """
    candles: list of [date, open, high, low, close, volume]
    Returns dictionary with all SMC states, active order blocks, FVGs, and structure tags.
    """
    n = len(candles)
    if n < max(swing_length, internal_length) + 10:
        return None

    dates = [c[0] for c in candles]
    opens = np.array([c[1] for c in candles], dtype=np.float64)
    highs = np.array([c[2] for c in candles], dtype=np.float64)
    lows = np.array([c[3] for c in candles], dtype=np.float64)
    closes = np.array([c[4] for c in candles], dtype=np.float64)
    volumes = np.array([c[5] for c in candles], dtype=np.float64)

    # ATR 200 / 14 for volatility measure
    tr = np.maximum(highs[1:] - lows[1:], np.maximum(np.abs(highs[1:] - closes[:-1]), np.abs(lows[1:] - closes[:-1])))
    tr = np.insert(tr, 0, highs[0] - lows[0])
    atr = np.zeros(n)
    atr[0] = tr[0]
    for i in range(1, n):
        period = min(i + 1, 14)
        atr[i] = (atr[i-1] * (period - 1) + tr[i]) / period

    # Parsed highs/lows for volatility filter (LuxAlgo: highVolBar = (H-L) >= 2*ATR)
    high_vol = (highs - lows) >= (2.0 * atr)
    parsed_highs = np.where(high_vol, lows, highs)
    parsed_lows = np.where(high_vol, highs, lows)

    # State variables
    swing_high = PivotPoint()
    swing_low = PivotPoint()
    internal_high = PivotPoint()
    internal_low = PivotPoint()

    swing_trend = 0 # 1 Bullish, -1 Bearish
    internal_trend = 0

    trailing_top = highs[0]
    trailing_bottom = lows[0]
    trailing_top_idx = 0
    trailing_bottom_idx = 0

    swing_order_blocks = []
    internal_order_blocks = []
    fair_value_gaps = []

    structure_events = [] # {bar_index, date, type: 'BOS'/'CHOCH', tier: 'SWING'/'INTERNAL', bias: 'BULLISH'/'BEARISH', price}
    equal_highs = []
    equal_lows = []

    # Run bar by bar
    # Leg tracking
    swing_leg = 0
    prev_swing_leg = 0
    internal_leg = 0
    prev_internal_leg = 0

    for i in range(n):
        # Update trailing extremes
        if highs[i] > trailing_top:
            trailing_top = highs[i]
            trailing_top_idx = i
        if lows[i] < trailing_bottom:
            trailing_bottom = lows[i]
            trailing_bottom_idx = i

        # 1. Fair Value Gaps detection (bars i-2, i-1, i)
        if i >= 2:
            # Bullish FVG: low[i] > high[i-2] and close[i-1] > open[i-1] and close[i-1] > high[i-2]
            if lows[i] > highs[i-2] and closes[i-1] > highs[i-2] and closes[i-1] > opens[i-1]:
                delta_pct = (closes[i-1] - opens[i-1]) / opens[i-1]
                if delta_pct > 0.005: # significant imbalance (>0.5% gap body)
                    fvg = FairValueGap(top=lows[i], bottom=highs[i-2], bar_index=i-1, date=dates[i-1], bias=BULLISH)
                    fair_value_gaps.append(fvg)
            # Bearish FVG: high[i] < low[i-2] and close[i-1] < open[i-1] and close[i-1] < low[i-2]
            elif highs[i] < lows[i-2] and closes[i-1] < lows[i-2] and closes[i-1] < opens[i-1]:
                delta_pct = (opens[i-1] - closes[i-1]) / opens[i-1]
                if delta_pct > 0.005:
                    fvg = FairValueGap(top=lows[i-2], bottom=highs[i], bar_index=i-1, date=dates[i-1], bias=BEARISH)
                    fair_value_gaps.append(fvg)

        # Check FVG mitigation
        for fvg in fair_value_gaps:
            if not fvg.mitigated:
                if fvg.bias == BULLISH and lows[i] < fvg.bottom:
                    fvg.mitigated = True
                elif fvg.bias == BEARISH and highs[i] > fvg.top:
                    fvg.mitigated = True

        # Check Order Block mitigation
        for ob in swing_order_blocks:
            if not ob.mitigated:
                if ob.bias == BULLISH and lows[i] < ob.bar_low:
                    ob.mitigated = True
                    ob.mitigated_bar = i
                elif ob.bias == BEARISH and highs[i] > ob.bar_high:
                    ob.mitigated = True
                    ob.mitigated_bar = i

        for ob in internal_order_blocks:
            if not ob.mitigated:
                if ob.bias == BULLISH and lows[i] < ob.bar_low:
                    ob.mitigated = True
                    ob.mitigated_bar = i
                elif ob.bias == BEARISH and highs[i] > ob.bar_high:
                    ob.mitigated = True
                    ob.mitigated_bar = i

        # 2. Swing Structure Leg & Pivots
        if i >= swing_length:
            pivot_idx = i - swing_length
            sub_highs = highs[pivot_idx + 1 : i + 1]
            sub_lows = lows[pivot_idx + 1 : i + 1]
            new_leg_high = highs[pivot_idx] > np.max(sub_highs)
            new_leg_low = lows[pivot_idx] < np.min(sub_lows)

            prev_swing_leg = swing_leg
            if new_leg_high:
                swing_leg = BEARISH_LEG
            elif new_leg_low:
                swing_leg = BULLISH_LEG

            # Check for new swing pivot
            if swing_leg != prev_swing_leg:
                if swing_leg - prev_swing_leg == 1: # startOfBullishLeg -> pivotLow formed
                    # Check Equal Lows with prior swingLow
                    if not np.isnan(swing_low.current_level):
                        if abs(swing_low.current_level - lows[pivot_idx]) < 0.15 * atr[pivot_idx]:
                            equal_lows.append({'price': lows[pivot_idx], 'bar_index': pivot_idx, 'date': dates[pivot_idx]})
                    swing_low.last_level = swing_low.current_level
                    swing_low.current_level = lows[pivot_idx]
                    swing_low.crossed = False
                    swing_low.bar_index = pivot_idx
                    swing_low.date = dates[pivot_idx]
                elif swing_leg - prev_swing_leg == -1: # startOfBearishLeg -> pivotHigh formed
                    # Check Equal Highs with prior swingHigh
                    if not np.isnan(swing_high.current_level):
                        if abs(swing_high.current_level - highs[pivot_idx]) < 0.15 * atr[pivot_idx]:
                            equal_highs.append({'price': highs[pivot_idx], 'bar_index': pivot_idx, 'date': dates[pivot_idx]})
                    swing_high.last_level = swing_high.current_level
                    swing_high.current_level = highs[pivot_idx]
                    swing_high.crossed = False
                    swing_high.bar_index = pivot_idx
                    swing_high.date = dates[pivot_idx]

        # 3. Internal Structure Leg & Pivots
        if i >= internal_length:
            int_pivot_idx = i - internal_length
            sub_highs_int = highs[int_pivot_idx + 1 : i + 1]
            sub_lows_int = lows[int_pivot_idx + 1 : i + 1]
            new_int_high = highs[int_pivot_idx] > np.max(sub_highs_int)
            new_int_low = lows[int_pivot_idx] < np.min(sub_lows_int)

            prev_internal_leg = internal_leg
            if new_int_high:
                internal_leg = BEARISH_LEG
            elif new_int_low:
                internal_leg = BULLISH_LEG

            if internal_leg != prev_internal_leg:
                if internal_leg - prev_internal_leg == 1:
                    internal_low.last_level = internal_low.current_level
                    internal_low.current_level = lows[int_pivot_idx]
                    internal_low.crossed = False
                    internal_low.bar_index = int_pivot_idx
                    internal_low.date = dates[int_pivot_idx]
                elif internal_leg - prev_internal_leg == -1:
                    internal_high.last_level = internal_high.current_level
                    internal_high.current_level = highs[int_pivot_idx]
                    internal_high.crossed = False
                    internal_high.bar_index = int_pivot_idx
                    internal_high.date = dates[int_pivot_idx]

        # 4. Check Swing Structure Breaks (BOS / CHoCH)
        if not np.isnan(swing_high.current_level) and not swing_high.crossed:
            if closes[i] > swing_high.current_level and (i > 0 and closes[i-1] <= swing_high.current_level):
                tag = 'CHOCH' if swing_trend == BEARISH else 'BOS'
                swing_high.crossed = True
                swing_trend = BULLISH
                structure_events.append({
                    'bar_index': i, 'date': dates[i], 'type': tag, 'tier': 'SWING',
                    'bias': 'BULLISH', 'level': swing_high.current_level, 'close': closes[i]
                })
                # Store Swing Bullish Order Block (find lowest low candle between pivot and now)
                start_b = swing_high.bar_index
                end_b = i + 1
                if end_b > start_b:
                    slice_lows = parsed_lows[start_b:end_b]
                    min_idx = start_b + int(np.argmin(slice_lows))
                    ob = OrderBlock(parsed_highs[min_idx], parsed_lows[min_idx], min_idx, dates[min_idx], BULLISH)
                    swing_order_blocks.append(ob)

        if not np.isnan(swing_low.current_level) and not swing_low.crossed:
            if closes[i] < swing_low.current_level and (i > 0 and closes[i-1] >= swing_low.current_level):
                tag = 'CHOCH' if swing_trend == BULLISH else 'BOS'
                swing_low.crossed = True
                swing_trend = BEARISH
                structure_events.append({
                    'bar_index': i, 'date': dates[i], 'type': tag, 'tier': 'SWING',
                    'bias': 'BEARISH', 'level': swing_low.current_level, 'close': closes[i]
                })
                # Store Swing Bearish Order Block (find highest high candle between pivot and now)
                start_b = swing_low.bar_index
                end_b = i + 1
                if end_b > start_b:
                    slice_highs = parsed_highs[start_b:end_b]
                    max_idx = start_b + int(np.argmax(slice_highs))
                    ob = OrderBlock(parsed_highs[max_idx], parsed_lows[max_idx], max_idx, dates[max_idx], BEARISH)
                    swing_order_blocks.append(ob)

        # 5. Check Internal Structure Breaks
        if not np.isnan(internal_high.current_level) and not internal_high.crossed:
            if closes[i] > internal_high.current_level and (i > 0 and closes[i-1] <= internal_high.current_level):
                tag = 'CHOCH' if internal_trend == BEARISH else 'BOS'
                internal_high.crossed = True
                internal_trend = BULLISH
                structure_events.append({
                    'bar_index': i, 'date': dates[i], 'type': tag, 'tier': 'INTERNAL',
                    'bias': 'BULLISH', 'level': internal_high.current_level, 'close': closes[i]
                })
                start_b = internal_high.bar_index
                end_b = i + 1
                if end_b > start_b:
                    slice_lows = parsed_lows[start_b:end_b]
                    min_idx = start_b + int(np.argmin(slice_lows))
                    ob = OrderBlock(parsed_highs[min_idx], parsed_lows[min_idx], min_idx, dates[min_idx], BULLISH)
                    internal_order_blocks.append(ob)

        if not np.isnan(internal_low.current_level) and not internal_low.crossed:
            if closes[i] < internal_low.current_level and (i > 0 and closes[i-1] >= internal_low.current_level):
                tag = 'CHOCH' if internal_trend == BULLISH else 'BOS'
                internal_low.crossed = True
                internal_trend = BEARISH
                structure_events.append({
                    'bar_index': i, 'date': dates[i], 'type': tag, 'tier': 'INTERNAL',
                    'bias': 'BEARISH', 'level': internal_low.current_level, 'close': closes[i]
                })
                start_b = internal_low.bar_index
                end_b = i + 1
                if end_b > start_b:
                    slice_highs = parsed_highs[start_b:end_b]
                    max_idx = start_b + int(np.argmax(slice_highs))
                    ob = OrderBlock(parsed_highs[max_idx], parsed_lows[max_idx], max_idx, dates[max_idx], BEARISH)
                    internal_order_blocks.append(ob)

    # Current Price & Zone Analysis at last bar
    current_price = closes[-1]
    eq_level = (trailing_top + trailing_bottom) / 2.0
    range_total = max(1e-4, trailing_top - trailing_bottom)
    zone_pos_pct = ((current_price - trailing_bottom) / range_total) * 100.0

    if zone_pos_pct <= 45.0:
        zone_label = "DISCOUNT (Institutional Buy Zone)"
    elif zone_pos_pct >= 55.0:
        zone_label = "PREMIUM (Institutional Sell Zone)"
    else:
        zone_label = "EQUILIBRIUM (Fair Value Zone)"

    # Filter unmitigated Order Blocks (both Swing and Internal per LuxAlgo defaults)
    active_bullish_obs = [ob for ob in swing_order_blocks if not ob.mitigated and ob.bias == BULLISH]
    active_bearish_obs = [ob for ob in swing_order_blocks if not ob.mitigated and ob.bias == BEARISH]
    active_internal_bullish_obs = [ob for ob in internal_order_blocks if not ob.mitigated and ob.bias == BULLISH]
    active_internal_bearish_obs = [ob for ob in internal_order_blocks if not ob.mitigated and ob.bias == BEARISH]
    active_bullish_fvgs = [fvg for fvg in fair_value_gaps if not fvg.mitigated and fvg.bias == BULLISH]

    # Strong / Weak High/Low:
    # If swingTrend == BULLISH: trailing.bottom is Strong Low, trailing.top is Weak High (target)
    # If swingTrend == BEARISH: trailing.top is Strong High, trailing.bottom is Weak Low
    strong_low = trailing_bottom if swing_trend == BULLISH else np.nan
    weak_high = trailing_top if swing_trend == BULLISH else np.nan

    return {
        'current_price': float(current_price),
        'swing_trend': 'BULLISH' if swing_trend == BULLISH else ('BEARISH' if swing_trend == BEARISH else 'NEUTRAL'),
        'internal_trend': 'BULLISH' if internal_trend == BULLISH else ('BEARISH' if internal_trend == BEARISH else 'NEUTRAL'),
        'trailing_top': float(trailing_top),
        'trailing_bottom': float(trailing_bottom),
        'equilibrium': float(eq_level),
        'zone_pos_pct': float(zone_pos_pct),
        'zone_label': zone_label,
        'strong_low': float(strong_low) if not np.isnan(strong_low) else None,
        'weak_high': float(weak_high) if not np.isnan(weak_high) else None,
        'active_bullish_obs': active_bullish_obs,
        'active_bearish_obs': active_bearish_obs,
        'active_internal_bullish_obs': active_internal_bullish_obs,
        'active_internal_bearish_obs': active_internal_bearish_obs,
        'active_bullish_fvgs': active_bullish_fvgs,
        'recent_events': structure_events[-10:] if structure_events else [],
        'equal_highs': equal_highs[-5:],
        'equal_lows': equal_lows[-5:],
        'atr14': float(atr[-1]),
    }
