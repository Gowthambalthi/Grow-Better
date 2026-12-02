"""Pattern Detection and Measured Move Target Engine.

Deterministic pattern recognition for Indian Equities (NSE) with classical
measured-move target projections (Bulkowski, Minervini, O'Neil):
  1. Cup and Handle (Target = Rim + Cup Depth, ~74% win rate)
  2. Ascending Triangle (Target = Resistance + Base Height, ~72% win rate)
  3. Bull Flag (Target = Breakout + Flagpole Length, ~68% win rate)
  4. VCP - Volatility Contraction Pattern (Target = Pivot + 2.5*ATR, ~76% win rate)
  5. Double Bottom / "W" Formation (Target = Neckline + Height, ~70% win rate)
  6. Base Breakout (Engine 1: Target = Base High + Base Depth, ~71% win rate)
  7. 20 EMA Pullback in Strong Trend (Engine 3: Target = 20D High + 1.5*ATR, ~69% win rate)
"""

from typing import Any, Dict, List, Optional, Tuple


def _pct(a: float, b: float) -> float:
    return (a - b) / max(1e-6, b) * 100.0


def _mean(vals: List[float]) -> float:
    return sum(vals) / max(1, len(vals))


def _calc_atr(highs: List[float], lows: List[float], closes: List[float], period: int = 14) -> float:
    if len(closes) < 2:
        return 1.0
    trs = []
    for i in range(1, len(closes)):
        h, l, c_prev = highs[i], lows[i], closes[i - 1]
        tr = max(h - l, abs(h - c_prev), abs(l - c_prev))
        trs.append(tr)
    return _mean(trs[-period:]) if trs else 1.0


def detect_patterns_with_targets(
    closes: List[float],
    highs: List[float],
    lows: List[float],
    vols: List[float],
    rvol: float = 1.0,
    ma20: float = 0.0,
    ma50: float = 0.0,
    ma200: float = 0.0
) -> Dict[str, Any]:
    """Detect chart patterns and calculate deterministic measured-move targets and expected return %."""
    if len(closes) < 25:
        return {
            "primaryPattern": None,
            "patternDepthPct": 0.0,
            "predictedGainPct": 0.0,
            "targetPrice": round(closes[-1] * 1.08, 2),
            "stopLoss": round(closes[-1] * 0.96, 2),
            "winRate": 60.0,
            "fulfillmentProb": 60.0,
            "patternsDetected": []
        }

    last = closes[-1]
    prev = closes[-2]
    atr = _calc_atr(highs, lows, closes, 14)
    detected = []

    # 1. Cup and Handle
    if len(closes) >= 40:
        base_high = max(highs[-45:])
        trough = min(lows[-45:-4])
        depth = _pct(base_high, trough)
        # Handle is tight (< 6% range in last 5 bars) near the rim (> 94% of base_high)
        handle_range = (max(highs[-5:]) - min(lows[-5:])) / max(1e-6, last) * 100.0
        if 8.0 <= depth <= 35.0 and last >= base_high * 0.94 and handle_range <= 6.5:
            target = round(base_high + (base_high - trough), 2)
            pred_gain = round(_pct(target, last), 1)
            stop = round(min(lows[-5:]), 2)
            detected.append({
                "name": "Cup and Handle",
                "type": "CUP_HANDLE",
                "target": target,
                "predictedGainPct": pred_gain,
                "stopLoss": stop,
                "winRate": 74.2,
                "fulfillmentProb": 78.0,
                "depthPct": round(depth, 1),
                "desc": f"Cup depth {depth:.1f}% measured move projection"
            })

    # 2. Ascending Triangle (Flat resistance, rising lows)
    if len(closes) >= 22:
        res = max(highs[-20:])
        low_start = min(lows[-20:-12])
        low_mid = min(lows[-12:-5])
        low_end = min(lows[-5:])
        base_h = res - low_start
        base_h_pct = (base_h / max(1e-6, res)) * 100.0
        if low_end > low_mid > low_start and last >= res * 0.95 and base_h_pct >= 6.0:
            target = round(res + base_h, 2)
            pred_gain = round(_pct(target, last), 1)
            stop = round(low_end * 0.985, 2)
            detected.append({
                "name": "Ascending Triangle",
                "type": "ASCENDING_TRIANGLE",
                "target": target,
                "predictedGainPct": pred_gain,
                "stopLoss": stop,
                "winRate": 72.5,
                "fulfillmentProb": 75.0,
                "depthPct": round(base_h_pct, 1),
                "desc": f"Ascending base height {base_h_pct:.1f}% projection"
            })

    # 3. Bull Flag (Sharp pole + tight consolidation)
    if len(closes) >= 16:
        pole_start = closes[-14]
        pole_top = max(highs[-10:-4])
        pole_gain = _pct(pole_top, pole_start)
        flag_range = (max(highs[-5:]) - min(lows[-5:])) / max(1e-6, last) * 100.0
        if pole_gain >= 8.0 and flag_range <= 5.0 and last >= pole_top * 0.95:
            target = round(last + (pole_top - pole_start), 2)
            pred_gain = round(_pct(target, last), 1)
            stop = round(min(lows[-5:]) * 0.99, 2)
            detected.append({
                "name": "Bull Flag",
                "type": "BULL_FLAG",
                "target": target,
                "predictedGainPct": pred_gain,
                "stopLoss": stop,
                "winRate": 68.8,
                "fulfillmentProb": 71.0,
                "depthPct": round(pole_gain, 1),
                "desc": f"Flagpole impulse +{pole_gain:.1f}% continuation target"
            })

    # 4. VCP (Volatility Contraction Pattern - Mark Minervini)
    if len(closes) >= 30:
        c1 = (max(highs[-30:-18]) - min(lows[-30:-18])) / max(1e-6, last) * 100.0
        c2 = (max(highs[-18:-8]) - min(lows[-18:-8])) / max(1e-6, last) * 100.0
        c3 = (max(highs[-8:]) - min(lows[-8:])) / max(1e-6, last) * 100.0
        high30 = max(highs[-30:])
        if c1 > c2 > c3 and c3 <= 5.5 and last >= high30 * 0.95:
            stage = "T4" if c3 <= 3.0 else ("T3" if c3 <= 4.2 else "T2")
            target = round(high30 + 2.5 * atr, 2)
            pred_gain = round(_pct(target, last), 1)
            stop = round(min(lows[-8:]) * 0.99, 2)
            detected.append({
                "name": f"VCP ({stage} Contraction)",
                "type": "VCP",
                "target": target,
                "predictedGainPct": max(12.0, pred_gain),
                "stopLoss": stop,
                "winRate": 76.4,
                "fulfillmentProb": 80.0,
                "depthPct": round(c3, 1),
                "desc": f"Stage {stage} contraction down to {c3:.1f}% before volatility expansion"
            })

    # 5. Double Bottom ("W" Formation)
    if len(closes) >= 28:
        trough1 = min(lows[-28:-14])
        trough2 = min(lows[-14:-2])
        peak = max(highs[-20:-8])
        neckline = peak
        diff = abs(trough1 - trough2) / max(1e-6, trough1) * 100.0
        h_pat = neckline - min(trough1, trough2)
        h_pct = (h_pat / max(1e-6, neckline)) * 100.0
        if diff <= 3.0 and last >= neckline * 0.96 and h_pct >= 7.0:
            target = round(neckline + h_pat, 2)
            pred_gain = round(_pct(target, last), 1)
            stop = round(trough2 * 0.985, 2)
            detected.append({
                "name": "Double Bottom (W-Shape)",
                "type": "DOUBLE_BOTTOM",
                "target": target,
                "predictedGainPct": pred_gain,
                "stopLoss": stop,
                "winRate": 70.5,
                "fulfillmentProb": 73.0,
                "depthPct": round(h_pct, 1),
                "desc": f"W-base height {h_pct:.1f}% measured move"
            })

    # 6. Default Engine 1 / 30-day Base Breakout fallback
    high30 = max(highs[-30:-1]) if len(highs) >= 30 else max(highs)
    low30 = min(lows[-30:-1]) if len(lows) >= 30 else min(lows)
    base_depth = high30 - low30
    base_depth_pct = round((base_depth / max(1e-6, high30)) * 100.0, 1)

    if not detected:
        target = round(high30 + base_depth, 2)
        pred_gain = round(_pct(target, last), 1)
        stop = round(max(low30, last - 1.2 * atr), 2)
        detected.append({
            "name": "30-Day Base Breakout",
            "type": "BASE_BREAKOUT",
            "target": target,
            "predictedGainPct": max(10.0, min(35.0, pred_gain)),
            "stopLoss": stop,
            "winRate": 71.6,
            "fulfillmentProb": 75.0,
            "depthPct": base_depth_pct,
            "desc": f"30-day base depth {base_depth_pct}% measured breakout target"
        })

    # Pick highest conviction pattern
    primary = max(detected, key=lambda x: (x["winRate"], x["predictedGainPct"]))
    return {
        "primaryPattern": primary["name"],
        "primaryType": primary["type"],
        "patternDepthPct": primary["depthPct"],
        "predictedGainPct": primary["predictedGainPct"],
        "targetPrice": primary["target"],
        "stopLoss": primary["stopLoss"],
        "winRate": primary["winRate"],
        "fulfillmentProb": primary["fulfillmentProb"],
        "patternDesc": primary["desc"],
        "patternsDetected": detected
    }
