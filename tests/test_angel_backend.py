"""
Unit and Integration Tests for Angel One Backend & Backtests
Tests:
  1. AngelEngine token loading, session caching, and live quote resolution
  2. Broker status endpoints reporting active Angel One connection
  3. Live Angel One quotes & historical candle API endpoints
  4. Institutional Angel One backtest endpoints with 0.28% friction, Wilson CI, & Expectancy CI
"""

import os
import json
import pytest
from fastapi.testclient import TestClient

from backend_py.server import app
from backend_py.engine.angel_engine import angel_engine
from backend_py.engine.angel_backtest_runner import angel_backtest_runner

client = TestClient(app)

def test_angel_engine_initialization_and_status():
    """Verify AngelEngine initializes, loads tokens, and reports active status."""
    assert len(angel_engine.symbol_to_token) > 1000
    assert "RELIANCE" in angel_engine.symbol_to_token
    assert "TCS" in angel_engine.symbol_to_token
    assert "CHENNPETRO" in angel_engine.symbol_to_token
    assert "JAYKAY" in angel_engine.symbol_to_token

    status = angel_engine.get_status()
    assert status["broker"] == "angelone"
    assert status["clientCode"] == "AACA154788"
    assert status["hasCredentials"] is True
    assert status["authType"] == "TOTP_SMARTAPI"
    assert status["connected"] is True

def test_api_broker_settings_status():
    """Verify /broker/settings/status returns active Angel One broker credentials."""
    resp = client.get("/broker/settings/status")
    assert resp.status_code == 200
    data = resp.json()
    assert data["connected"] is True
    assert data["broker"] == "angelone"
    assert data["clientCode"] == "AACA154788"
    assert data["hasCredentials"] is True
    assert data["expired"] is False

def test_api_broker_angelone_endpoints():
    """Verify dedicated Angel One endpoints."""
    # 1. Status
    r_stat = client.get("/broker/angelone/status")
    assert r_stat.status_code == 200
    assert r_stat.json()["success"] is True
    assert r_stat.json()["data"]["broker"] == "angelone"

    # 2. Quotes
    r_quote = client.get("/broker/angelone/quotes?symbols=RELIANCE,TCS,CHENNPETRO,JAYKAY")
    assert r_quote.status_code == 200
    q_data = r_quote.json()
    assert q_data["success"] is True
    assert "quotes" in q_data
    assert len(q_data["quotes"]) > 0
    for sym in ["RELIANCE", "TCS"]:
        if sym in q_data["quotes"]:
            q = q_data["quotes"][sym]
            assert "ltp" in q
            assert "change" in q
            assert "changePercent" in q
            assert "volume" in q

    # 3. Candles
    r_candles = client.get("/broker/angelone/candles?symbol=TCS&from_date=2024-11-01&to_date=2024-11-20")
    assert r_candles.status_code == 200
    c_data = r_candles.json()
    assert c_data["success"] is True
    assert c_data["count"] > 0
    assert len(c_data["candles"]) > 0
    first_c = c_data["candles"][0]
    assert "open" in first_c
    assert "high" in first_c
    assert "low" in first_c
    assert "close" in first_c
    assert "volume" in first_c

def test_api_positions_and_holdings():
    """Verify /positions and /holdings return valid responses."""
    r_pos = client.get("/positions")
    assert r_pos.status_code == 200
    assert r_pos.json()["success"] is True

    r_hold = client.get("/holdings")
    assert r_hold.status_code == 200
    assert r_hold.json()["success"] is True

def test_api_backtests_angelone():
    """Verify Angel One backtest results follow all institutional constraints."""
    # 1. Summary
    r_sum = client.get("/backtests/angelone/summary")
    assert r_sum.status_code == 200
    summary = r_sum.json()["summary"]
    assert "engine_1_breakout" in summary
    assert "engine_2_trend_follow" in summary
    assert "engine_3_pullback" in summary
    assert "engine_4_support_bounce" in summary
    assert "engine_5_accumulation" in summary

    # Verify each engine's metrics and statistical rigor
    for eid, e_metrics in summary.items():
        assert e_metrics["trades"] > 0
        assert 0.0 <= e_metrics["winRatePct"] <= 100.0
        assert len(e_metrics["winRate95WilsonCI"]) == 2
        assert e_metrics["winRate95WilsonCI"][0] <= e_metrics["winRate95WilsonCI"][1]
        assert len(e_metrics["expectancy95CI"]) == 2
        assert e_metrics["expectancy95CI"][0] <= e_metrics["expectancy95CI"][1]
        assert e_metrics["profitFactor"] > 0.0

    # 2. Portfolio
    r_port = client.get("/backtests/angelone/portfolio")
    assert r_port.status_code == 200
    portfolio = r_port.json()["portfolio"]
    assert portfolio["frictionRoundTripPct"] == 0.28
    assert portfolio["targetCallsPerWeek"] == "4 to 5 calls/week"
    assert portfolio["universeCovered"] == 1006
    assert portfolio["rMultipleDefinition"] == "R = Net PnL / Initial Cash Risk"
    assert "overallPortfolio" in portfolio

    # 3. Individual Engine Detail
    r_eng = client.get("/backtests/angelone/engine/engine_1_breakout")
    assert r_eng.status_code == 200
    eng_detail = r_eng.json()["data"]
    assert eng_detail["frictionRoundTripPct"] == 0.28
    assert "inSampleTrain" in eng_detail
    assert "outOfSampleTest" in eng_detail
    assert "overall" in eng_detail
    assert len(eng_detail["sampleTrades"]) > 0

def test_api_backtests_all_summary_includes_angelone():
    """Verify /backtests/all includes angelone_validated backtests."""
    resp = client.get("/backtests/all")
    assert resp.status_code == 200
    data = resp.json()
    assert "engines" in data
    assert "angelone_validated" in data["engines"]
    assert "angelone_composite" in data["engines"]
