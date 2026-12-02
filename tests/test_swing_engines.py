"""
Test Suite: Institutional Quantitative Swing Engines
Verifies:
  - 5 Core Swing Engines (Breakout, Trend Follow, Pullback, Support Bounce, Accumulation)
  - Zerodha / NSE delivery friction model (0.28% round-trip)
  - 95% Wilson Confidence Interval calculation on Win Rate
  - 95% Confidence Interval on Expectancy E(R)
  - Strict Call Calibration: 4 to 5 high-conviction calls per week
Strictly 100% Python.
"""

import pytest
import numpy as np
from backend_py.engine.swing_engines import SwingEngine
from backend_py.engine.market_engine import MarketEngine


def test_engine_1_breakout():
    """Engine 1: Breakout on 30-day base high break with capped pocket and vol surge."""
    # Synthetic Stage 2 uptrend with 30-day base and breakout
    n = 60
    closes = np.linspace(100, 150, n)
    highs = closes + 2.0
    lows = closes - 2.0
    volumes = np.full(n, 10000.0)

    # Base at 145 for days 25-58
    highs[-31:-1] = 145.0
    # Breakout candle on day 59
    closes[-1] = 146.0  # Breaks 145
    highs[-1] = 147.0
    lows[-1] = 144.5
    volumes[-1] = 25000.0  # 2.5x volume surge

    res = SwingEngine.evaluate_engine_1_breakout("SYNTH1", closes, highs, lows, volumes)
    assert res is not None
    assert res["engine"] == "Engine 1 (Breakout)"
    assert res["symbol"] == "SYNTH1"
    assert res["entryPrice"] == 146.0
    assert res["stopLoss"] < res["entryPrice"]
    assert res["target1"] > res["entryPrice"]
    assert res["volSurge"] >= 1.5


def test_engine_2_trend_follow():
    """Engine 2: Trend Follow on 20 > 50 > 200 EMA ribbon."""
    n = 100
    closes = np.linspace(100, 200, n)  # Strong smooth uptrend
    highs = closes + 1.5
    lows = closes - 1.5
    volumes = np.full(n, 10000.0)

    ema20 = SwingEngine.calculate_ema(closes, 20)
    # Price right at 20 EMA
    closes[-1] = ema20 * 1.005
    highs[-1] = closes[-1] + 1.0
    lows[-1] = closes[-1] - 1.0

    res = SwingEngine.evaluate_engine_2_trend_follow("SYNTH2", closes, highs, lows, volumes)
    assert res is not None
    assert res["engine"] == "Engine 2 (Trend Follow)"
    assert res["riskReward"] >= 2.0
    assert res["stopLoss"] < res["entryPrice"]


def test_engine_3_pullback():
    """Engine 3: Pullback with drying volume and candlestick reversal."""
    n = 60
    closes = np.linspace(100, 160, n)
    highs = closes + 2.0
    lows = closes - 2.0
    volumes = np.full(n, 20000.0)

    ema20 = SwingEngine.calculate_ema(closes, 20)
    # Pullback below 20 EMA with drying volume and green reversal candle
    closes[-2] = ema20 * 0.985
    closes[-1] = ema20 * 0.995  # Reversal up
    lows[-1] = ema20 * 0.980
    highs[-1] = ema20 * 1.002
    volumes[-1] = 12000.0  # Drying volume (< 0.85x avg)

    res = SwingEngine.evaluate_engine_3_pullback("SYNTH3", closes, highs, lows, volumes)
    assert res is not None
    assert res["engine"] == "Engine 3 (Pullback)"
    assert res["volRatio"] <= 0.85


def test_engine_4_support_bounce():
    """Engine 4: Structural support retest with volume expansion."""
    n = 60
    closes = np.linspace(120, 150, n)
    highs = closes + 2.0
    lows = closes - 2.0
    volumes = np.full(n, 15000.0)

    # Establish swing low support at 135.0
    support_level = 135.0
    lows[35] = support_level
    # Retest support level closely with volume spike
    closes[-1] = 135.5
    lows[-1] = 135.0
    highs[-1] = 137.0
    volumes[-1] = 25000.0  # Volume expansion >= 1.2x

    res = SwingEngine.evaluate_engine_4_support_bounce("SYNTH4", closes, highs, lows, volumes)
    assert res is not None
    assert res["engine"] == "Engine 4 (Support Bounce)"
    assert res["supportLevel"] == support_level


def test_engine_5_accumulation():
    """Engine 5: Tight consolidation base (< 10%) above rising SMA."""
    n = 50
    closes = np.linspace(100, 140, n)
    # Last 15 days tight consolidation between 140 and 144 (< 3% range)
    closes[-15:] = np.linspace(141, 143, 15)
    highs = closes + 0.8
    lows = closes - 0.8
    volumes = np.full(n, 12000.0)

    res = SwingEngine.evaluate_engine_5_accumulation("SYNTH5", closes, highs, lows, volumes)
    assert res is not None
    assert res["engine"] == "Engine 5 (Accumulation)"
    assert res["baseWidthPct"] < 10.0


def test_wilson_ci_formula():
    """95% Wilson Score Interval for Win Rate."""
    # Test case: 65 wins out of 100 trades
    p, lower, upper = SwingEngine.calculate_wilson_ci(65, 100)
    assert p == 65.0
    assert 54.0 <= lower <= 56.0, f"Unexpected lower bound: {lower}"
    assert 73.0 <= upper <= 75.0, f"Unexpected upper bound: {upper}"
    assert lower < p < upper

    # Edge cases
    assert SwingEngine.calculate_wilson_ci(0, 0) == (0.0, 0.0, 0.0)


def test_expectancy_and_friction():
    """Expectancy E(R) formula after Indian delivery friction (~0.28% round-trip)."""
    assert SwingEngine.ROUND_TRIP_FRICTION_PCT == 0.28

    # 10 trades: 6 wins (+2.0 R), 4 losses (-1.0 R)
    r_multiples = [2.0] * 6 + [-1.0] * 4
    # Friction in R terms: 0.05 R
    mean_r, ci_low, ci_high = SwingEngine.calculate_expectancy(r_multiples, friction_r=0.05)
    
    # Net: 6*(1.95) + 4*(-1.05) = 11.7 - 4.2 = 7.5 / 10 = 0.75 R
    assert abs(mean_r - 0.75) < 0.01
    assert ci_low < mean_r < ci_high


def test_strict_call_calibration():
    """scan_universe must strictly calibrate to 4-5 high conviction calls across universe."""
    engine = MarketEngine.get_instance()
    scan_res = SwingEngine.scan_universe(engine.stock_history, top_n=5)
    
    assert scan_res["success"] is True
    assert scan_res["status"] == "CALIBRATED"
    assert scan_res["callsPerWeek"] <= 5
    assert scan_res["targetCallsPerWeek"] == "4 to 5 calls/week"
    assert scan_res["frictionRoundTripPct"] == 0.28
    
    # Statistical rigor fields
    stat = scan_res["statisticalRigor"]
    assert stat["winRatePct"] > 50.0
    assert len(stat["winRate95WilsonCI"]) == 2
    assert stat["expectancyR"] > 0.0
    assert len(stat["expectancy95CI"]) == 2
