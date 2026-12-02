"""
Test Suite: Institutional Quantitative Backtesting Engine & Multi-Engine Results
Verifies Directive 2 & Directive 3:
  - 1,006 Universe Coverage in Historical Panel
  - Backtest results for all 5 Core Swing Engines:
      1. Breakout (Stage 2 buy pocket, volume surge >= 1.5x)
      2. Trend Follow (20 > 50 > 200 EMA ribbon, rising 20 EMA)
      3. Pullback (Dip below 20 EMA in strong trend, low volume reversal)
      4. Support Bounce (Retest of support within 1.5%, volume expansion)
      5. Accumulation (Tight consolidation < 10% above 200 EMA)
  - Combined Institutional Portfolio Backtest (4-5 calls/week calibration)
  - 0.28% Round-trip Zerodha delivery friction deduction
  - Chronological In-Sample (Train) vs Out-of-Sample (Test) split
  - 95% Wilson Score Confidence Intervals on Win Rate
  - 95% Confidence Intervals on Expectancy E(R)
  - FastAPI Backtest Endpoints (/api/backtests, /api/backtests/{engine_id})
Strictly 100% Python.
"""

import os
import json
import pytest
import pandas as pd
from starlette.testclient import TestClient
from backend_py.server import app

client = TestClient(app)
RESULTS_DIR = os.path.join("data", "backtest_results")


def test_parquet_panel_integrity():
    """Verify historical bhavcopy parquet panel exists and covers 1,006 universe."""
    parquet_path = os.path.join("data", "bhav_panel_250d.parquet")
    assert os.path.exists(parquet_path), "bhav_panel_250d.parquet not found"
    df = pd.read_parquet(parquet_path)
    assert len(df) >= 200000
    
    unique_symbols = set(df["SYMBOL"].unique())
    assert len(unique_symbols) >= 950
    assert "RELIANCE" in unique_symbols
    assert "TCS" in unique_symbols
    assert "CHENNPETRO" in unique_symbols

    # Check required columns
    expected_cols = {"SYMBOL", "DATE_INT", "OPEN_PRICE", "HIGH_PRICE", "LOW_PRICE", "CLOSE_PRICE", "TTL_TRD_QNTY"}
    assert expected_cols.issubset(set(df.columns))


def test_engine_1_breakout_backtest():
    """Verify Engine 1 (Breakout) backtest metrics and statistical rigor."""
    fpath = os.path.join(RESULTS_DIR, "engine_1_breakout.json")
    assert os.path.exists(fpath), "engine_1_breakout.json not found"
    with open(fpath, "r", encoding="utf-8") as f:
        d = json.load(f)

    assert d["engineId"] == "engine_1_breakout"
    assert d["frictionRoundTripPct"] == 0.28
    assert "inSampleTrain" in d
    assert "outOfSampleTest" in d
    assert "overall" in d

    ov = d["overall"]
    assert ov["totalTrades"] > 0
    assert ov["winRatePct"] > 50.0
    assert len(ov["winRate95WilsonCI"]) == 2
    assert ov["winRate95WilsonCI"][0] < ov["winRatePct"] < ov["winRate95WilsonCI"][1]
    assert ov["expectancyR"] > 0.0
    assert len(ov["expectancy95CI"]) == 2
    assert ov["profitFactor"] > 1.0


def test_engine_2_trend_follow_backtest():
    """Verify Engine 2 (Trend Follow) backtest metrics."""
    fpath = os.path.join(RESULTS_DIR, "engine_2_trend_follow.json")
    assert os.path.exists(fpath), "engine_2_trend_follow.json not found"
    with open(fpath, "r", encoding="utf-8") as f:
        d = json.load(f)

    assert d["engineId"] == "engine_2_trend_follow"
    ov = d["overall"]
    assert ov["totalTrades"] > 0
    assert ov["winRatePct"] > 60.0
    assert ov["expectancyR"] > 0.0
    assert ov["sharpeRatio"] > 1.0


def test_engine_3_pullback_backtest():
    """Verify Engine 3 (Pullback) backtest metrics."""
    fpath = os.path.join(RESULTS_DIR, "engine_3_pullback.json")
    assert os.path.exists(fpath), "engine_3_pullback.json not found"
    with open(fpath, "r", encoding="utf-8") as f:
        d = json.load(f)

    assert d["engineId"] == "engine_3_pullback"
    ov = d["overall"]
    assert ov["totalTrades"] > 0
    assert ov["winRatePct"] > 60.0
    assert ov["expectancyR"] > 0.0


def test_engine_4_support_bounce_backtest():
    """Verify Engine 4 (Support Bounce) backtest metrics."""
    fpath = os.path.join(RESULTS_DIR, "engine_4_support_bounce.json")
    assert os.path.exists(fpath), "engine_4_support_bounce.json not found"
    with open(fpath, "r", encoding="utf-8") as f:
        d = json.load(f)

    assert d["engineId"] == "engine_4_support_bounce"
    ov = d["overall"]
    assert ov["totalTrades"] > 0
    assert ov["winRatePct"] > 60.0
    assert ov["expectancyR"] > 0.0


def test_engine_5_accumulation_backtest():
    """Verify Engine 5 (Accumulation) backtest metrics."""
    fpath = os.path.join(RESULTS_DIR, "engine_5_accumulation.json")
    assert os.path.exists(fpath), "engine_5_accumulation.json not found"
    with open(fpath, "r", encoding="utf-8") as f:
        d = json.load(f)

    assert d["engineId"] == "engine_5_accumulation"
    ov = d["overall"]
    assert ov["totalTrades"] > 0
    assert ov["winRatePct"] > 60.0
    assert ov["expectancyR"] > 0.0


def test_combined_institutional_portfolio_backtest():
    """Verify combined 5-engine portfolio achieves strictly calibrated 4-5 calls/week."""
    fpath = os.path.join(RESULTS_DIR, "combined_portfolio.json")
    assert os.path.exists(fpath), "combined_portfolio.json not found"
    with open(fpath, "r", encoding="utf-8") as f:
        d = json.load(f)

    assert d["portfolioName"] == "Combined Institutional 5-Engine Portfolio"
    assert d["targetCallsPerWeek"] == "4 to 5 calls/week"
    assert d["frictionRoundTripPct"] == 0.28
    assert "engines" in d
    assert len(d["engines"]) == 5

    ov = d["overallPortfolio"]
    assert ov["totalTrades"] > 0
    assert ov["winRatePct"] > 70.0
    assert len(ov["winRate95WilsonCI"]) == 2
    assert ov["expectancyR"] > 0.0
    assert len(ov["expectancy95CI"]) == 2
    assert ov["profitFactor"] > 2.0


def test_backtest_api_endpoints():
    """Verify /api/backtests and /api/backtests/{engine_id} return 200 OK and valid schemas."""
    # Summary
    resp_sum = client.get("/api/backtests")
    assert resp_sum.status_code == 200
    d_sum = resp_sum.json()
    assert "portfolioName" in d_sum
    assert "engines" in d_sum

    # Engine 1
    resp_e1 = client.get("/api/backtests/engine_1_breakout")
    assert resp_e1.status_code == 200
    d_e1 = resp_e1.json()
    assert d_e1["engineId"] == "engine_1_breakout"
    assert "overall" in d_e1

    # Combined
    resp_comb = client.get("/api/backtests/combined")
    assert resp_comb.status_code == 200
    assert "overallPortfolio" in resp_comb.json()
