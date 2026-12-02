"""
scripts/breakout_classifier.py
Institutional Multi-Tier Breakout Classifier for Indian Equities (NSE).

Classifies price action at resistance into:
1. REAL_BREAKOUT (🟢): Confirmed weekly/daily close clearly above resistance, strong volume, retest holding.
2. BREAKOUT_ATTEMPT_PROMISING (🟡🟢): Strong bullish impulse from support/base, high volume, testing ceiling (like TCS at Rs 2,500-2,550), waiting for confirmation above Rs 2,550.
3. BREAKOUT_ATTEMPT_REJECTED (🔴): Poked above resistance, but rejected hard with heavy upper wick (like KARURVYSYA at Rs 359 -> Rs 354).
4. FAKE_BREAKOUT (❌): Bull trap closing back inside the range on heavy selling.
5. NO_BREAKOUT: Below resistance zone.
"""

import numpy as np

def classify_breakout_candle(candle, prior_candle, ceiling_low, ceiling_high, vol_sma20, impulse_from_support=False):
    """
    Evaluates price action against a resistance zone [ceiling_low, ceiling_high].
    """
    o = float(candle.get('o', candle.get('open', 0)))
    h = float(candle.get('h', candle.get('high', 0)))
    l = float(candle.get('l', candle.get('low', 0)))
    c = float(candle.get('c', candle.get('close', 0)))
    v = float(candle.get('v', candle.get('volume', 0)))
    
    rng = max(h - l, 1e-4)
    close_loc = (c - l) / rng
    upper_wick = (h - max(o, c)) / rng
    is_green = c > o
    vol_surge = v / vol_sma20 if vol_sma20 > 0 else 1.0
    
    # -------------------------------------------------------------------------
    # 1. REAL BREAKOUT (🟢 Confirmed Acceptance)
    # -------------------------------------------------------------------------
    acceptance_above = c >= ceiling_high * 1.005 # Clearly cleared resistance
    if acceptance_above:
        closed_near_high = close_loc >= 0.70
        no_huge_wick = upper_wick <= 0.25
        volume_confirmed = vol_surge >= 1.5
        
        if is_green and closed_near_high and no_huge_wick and volume_confirmed:
            return {
                'status': 'REAL_BREAKOUT',
                'badge': '🟢 CONFIRMED REAL BREAKOUT',
                'action': 'BUY ON RETEST',
                'description': f'Confirmed close above Rs {ceiling_high:.2f} on strong volume ({vol_surge:.1f}x) and high close location ({close_loc:.2f}).',
                'metrics': {'close_loc': close_loc, 'upper_wick': upper_wick, 'vol_surge': vol_surge, 'close': c}
            }

    # -------------------------------------------------------------------------
    # 2. FAKE BREAKOUT / BULL TRAP (❌ Upthrust)
    # -------------------------------------------------------------------------
    poked_above = h >= ceiling_high
    failed_to_hold = c < ceiling_high
    if poked_above and failed_to_hold:
        if upper_wick >= 0.40 or close_loc <= 0.40 or not is_green:
            return {
                'status': 'BREAKOUT_ATTEMPT_REJECTED',
                'badge': '🔴 REJECTED / FAKE BREAKOUT',
                'action': 'DO NOT BUY / AVOID',
                'description': f'Bull trap / Rejection: High reached Rs {h:.2f}, but rejected back to Rs {c:.2f} (Upper wick: {upper_wick*100:.1f}%, CloseLoc: {close_loc:.2f}). Sellers defending Rs {ceiling_high:.2f}.',
                'metrics': {'close_loc': close_loc, 'upper_wick': upper_wick, 'vol_surge': vol_surge, 'close': c}
            }

    # -------------------------------------------------------------------------
    # 3. BREAKOUT ATTEMPT (Testing Resistance Zone [ceiling_low, ceiling_high])
    # -------------------------------------------------------------------------
    inside_resistance = (ceiling_low * 0.985 <= c <= ceiling_high * 1.005) or (h >= ceiling_low and c >= ceiling_low * 0.98)
    
    if inside_resistance:
        # Sub-divide into Promising vs Rejected based on Impulse & Volume
        is_promising = (is_green or close_loc >= 0.50) and vol_surge >= 1.2 and upper_wick <= 0.35
        
        if is_promising or impulse_from_support:
            return {
                'status': 'BREAKOUT_ATTEMPT_PROMISING',
                'badge': '🟡🟢 PROMISING BREAKOUT ATTEMPT',
                'action': 'WATCHLIST — WAIT FOR CLOSE > RESISTANCE + RETEST',
                'description': f'Strong impulse testing Rs {ceiling_low:.2f}–Rs {ceiling_high:.2f} (Close: Rs {c:.2f}, Vol: {vol_surge:.1f}x). Sellers appearing near Rs {ceiling_high:.2f}. Wait for confirmed close above Rs {ceiling_high:.2f}.',
                'metrics': {'close_loc': close_loc, 'upper_wick': upper_wick, 'vol_surge': vol_surge, 'close': c}
            }
        else:
            return {
                'status': 'BREAKOUT_ATTEMPT_REJECTED',
                'badge': '🔴 WEAK BREAKOUT ATTEMPT',
                'action': 'WATCHLIST / CAUTION',
                'description': f'Testing resistance Rs {ceiling_low:.2f}–Rs {ceiling_high:.2f}, but showing selling pressure (Upper wick: {upper_wick*100:.1f}%).',
                'metrics': {'close_loc': close_loc, 'upper_wick': upper_wick, 'vol_surge': vol_surge, 'close': c}
            }

    return {
        'status': 'NO_BREAKOUT',
        'badge': '⚪ NO BREAKOUT',
        'action': 'NONE',
        'description': f'Price (Rs {c:.2f}) is below resistance zone Rs {ceiling_low:.2f}.',
        'metrics': {'close': c}
    }

if __name__ == '__main__':
    # 1. Test KARURVYSYA (Weekly / Daily)
    karur = {'o': 351.50, 'h': 359.90, 'l': 351.00, 'c': 354.50, 'v': 409561}
    r_karur = classify_breakout_candle(karur, {}, 350.0, 360.0, 250000)
    print("=== KARURVYSYA ===")
    print(f"Badge: {r_karur['badge']}")
    print(f"Action: {r_karur['action']}")
    print(f"Desc: {r_karur['description']}\n")
    
    # 2. Test TCS (Latest 1W candle from user's screen)
    # Open: 2523, High: 2549.90, Low: 2492.90, Close: 2505.80, Vol: 3.285M
    tcs = {'o': 2523.00, 'h': 2549.90, 'l': 2492.90, 'c': 2505.80, 'v': 3285000}
    r_tcs = classify_breakout_candle(tcs, {}, 2500.0, 2550.0, 2000000, impulse_from_support=True)
    print("=== TCS ===")
    print(f"Badge: {r_tcs['badge']}")
    print(f"Action: {r_tcs['action']}")
    print(f"Desc: {r_tcs['desc'] if 'desc' in r_tcs else r_tcs['description']}")
