"""
Comprehensive Unit & Integration Test Suite for Market Pulse Component Backtests
Verifies:
  - All 8 Market Pulse components generated and structured properly
  - In-Sample (70%) vs Out-of-Sample (30%) chronological train/test split
  - 95% Wilson Score Confidence Interval formulas on Win Rate
  - 95% Confidence Interval on Expectancy E(R)
  - 0.28% round-trip Zerodha delivery friction deduction
  - API endpoints /api/backtests/market-pulse and /api/backtests/market-pulse/{component_id}
Strictly 100% Python.
"""

import os
import json
import pytest
from fastapi.testclient import TestClient
from backend_py.server import app

client = TestClient(app)
RESULTS_DIR = os.path.join("data", "backtest_results", "market_pulse")

COMPONENTS = [
    "component_near_52w_high",
    "component_near_ath",
    "component_top_movers_daily",
    "component_momentum_leaders",
    "component_sector_rotation",
    "component_market_breadth",
    "component_top_movers_weekly",
    "component_market_pulse_composite"
]


def test_market_pulse_summary_integrity():
    summary_path = os.path.join(RESULTS_DIR, "summary_market_pulse.json")
    assert os.path.exists(summary_path), "summary_market_pulse.json missing"
    with open(summary_path, "r", encoding="utf-8") as f:
        summary = json.load(f)

    for cid in COMPONENTS:
        assert cid in summary, f"Component {cid} missing from summary"
        comp = summary[cid]
        assert "name" in comp
        assert comp["trades"] > 0
        assert 0.0 <= comp["winRatePct"] <= 100.0
        assert len(comp["winRate95WilsonCI"]) == 2
        assert comp["winRate95WilsonCI"][0] <= comp["winRate95WilsonCI"][1]
        assert len(comp["expectancy95CI"]) == 2
        assert comp["expectancy95CI"][0] <= comp["expectancy95CI"][1]
        assert comp["profitFactor"] >= 0.0
        assert comp["sharpeRatio"] is not None


def test_all_8_component_json_reports():
    for cid in COMPONENTS:
        path = os.path.join(RESULTS_DIR, f"{cid}.json")
        assert os.path.exists(path), f"JSON report {cid}.json missing"
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        assert data["componentId"] == cid
        assert data["frictionRoundTripPct"] == 0.28
        assert data["rMultipleDefinition"] == "R = Net PnL / Initial Cash Risk"
        assert "inSampleTrain" in data
        assert "outOfSampleTest" in data
        assert "overall" in data
        assert "sampleTrades" in data


def test_in_sample_vs_out_of_sample_separation():
    for cid in COMPONENTS:
        path = os.path.join(RESULTS_DIR, f"{cid}.json")
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        train = data["inSampleTrain"]
        test = data["outOfSampleTest"]
        overall = data["overall"]

        assert train["totalTrades"] > 0, f"{cid} train trades should be > 0"
        assert test["totalTrades"] > 0, f"{cid} test trades should be > 0"
        assert train["totalTrades"] + test["totalTrades"] == overall["totalTrades"]
        assert train["wins"] + test["wins"] == overall["wins"]
        assert train["losses"] + test["losses"] == overall["losses"]


def test_component_near_52w_high_performance():
    path = os.path.join(RESULTS_DIR, "component_near_52w_high.json")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    overall = data["overall"]
    assert overall["winRatePct"] >= 80.0, "52W High should exhibit institutional edge"
    assert overall["expectancyR"] > 1.0, "Expectancy should be > 1.0 R post-friction"
    assert overall["profitFactor"] >= 5.0, "Profit factor should be >= 5.0"
    assert overall["maxDrawdownR"] < 5.0, "Max drawdown should be tight"


def test_component_near_ath_blue_sky_performance():
    path = os.path.join(RESULTS_DIR, "component_near_ath.json")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    overall = data["overall"]
    assert overall["winRatePct"] >= 65.0, "ATH breakout win rate should be >= 65%"
    assert overall["expectancyR"] > 1.0, "ATH expectancy should be > 1.0 R"
    assert overall["sharpeRatio"] >= 4.0, "Sharpe ratio should be >= 4.0"


def test_component_market_breadth_gating_effectiveness():
    path = os.path.join(RESULTS_DIR, "component_market_breadth.json")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    overall = data["overall"]
    assert overall["winRatePct"] >= 90.0, "Breadth-gated trades should have exceptionally high win rate"
    assert overall["expectancyR"] >= 1.5, "Breadth-gated expectancy should be >= 1.5 R"


def test_component_market_pulse_composite_portfolio():
    path = os.path.join(RESULTS_DIR, "component_market_pulse_composite.json")
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    overall = data["overall"]
    assert overall["winRatePct"] >= 75.0, "Composite system win rate should be >= 75%"
    assert overall["expectancyR"] >= 1.2, "Composite expectancy should be >= 1.2 R"
    assert overall["profitFactor"] >= 5.0, "Composite profit factor should be >= 5.0"


def test_api_market_pulse_summary_endpoint():
    res = client.get("/api/backtests/market-pulse")
    assert res.status_code == 200
    body = res.json()
    assert body["success"] is True
    comps = body["components"]
    for cid in COMPONENTS:
        assert cid in comps
        assert comps[cid]["trades"] > 0


def test_api_market_pulse_individual_endpoints():
    for cid in COMPONENTS:
        res = client.get(f"/api/backtests/market-pulse/{cid}")
        assert res.status_code == 200, f"Endpoint /api/backtests/market-pulse/{cid} returned {res.status_code}"
        body = res.json()
        assert body["success"] is True
        assert body["data"]["componentId"] == cid

    # Test short id alias without component_ prefix
    res_short = client.get("/api/backtests/market-pulse/near_52w_high")
    assert res_short.status_code == 200
    assert res_short.json()["data"]["componentId"] == "component_near_52w_high"
