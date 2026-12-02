# tests/test_smart_money_and_pulse.py
import pytest
import re
from fastapi.testclient import TestClient
from backend_py.server import app

client = TestClient(app)

def test_market_breadth_exact_schema():
    res = client.get("/market/market-breadth")
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    b = data["breadth"]
    assert "advancing" in b
    assert "declining" in b
    assert "adRatio" in b
    assert "advancingPercent" in b
    assert "decliningPercent" in b
    assert "unchangedPercent" in b
    assert "total" in b
    assert b["advancing"] > 0
    assert b["declining"] > 0
    assert b["total"] == 1006
    assert b["adRatio"] > 0

def test_header_date_format():
    res = client.get("/market/indices")
    assert res.status_code == 200
    data = res.json()
    assert "lastUpdated" in data
    # Must be YYYY-MM-DD so frontend new Date(lastUpdated + "T00:00:00") parses cleanly
    assert re.match(r"^\d{4}-\d{2}-\d{2}$", data["lastUpdated"]) is not None

def test_momentum_leaders_caps_and_timeframes():
    for cap in ["large", "mid", "small"]:
        for tf in ["daily", "weekly", "monthly"]:
            res = client.get(f"/market/momentum-leaders?limit=12&capFilter={cap}&timeframe={tf}")
            assert res.status_code == 200
            data = res.json()
            assert data["success"] is True
            leaders = data["leaders"]
            assert len(leaders) == 12
            for s in leaders:
                assert "symbol" in s
                assert "lastPrice" in s and s["lastPrice"] > 0
                assert "pChange" in s
                assert "yearHigh" in s and s["yearHigh"] >= s["lastPrice"] * 0.95
                assert "momentumScore" in s and 50 <= s["momentumScore"] <= 100
                assert "setup" in s

def test_heatmap_index_constituents_period_and_mktcap():
    for period in ["d", "w", "m", "3m", "6m", "1y"]:
        res = client.get(f"/market/index-constituents?index=NIFTY%2050&period={period}")
        assert res.status_code == 200
        data = res.json()
        assert data["success"] is True
        assert len(data["stocks"]) == 50
        for s in data["stocks"]:
            assert "symbol" in s
            assert "lastPrice" in s
            assert "marketCap" in s and s["marketCap"] > 0
            assert "pChange" in s

def test_smart_money_fii_dii_trends_pressure_oi():
    # 1. Trends
    res = client.get("/smart-money/fii-dii/trends?days=10")
    assert res.status_code == 200
    data = res.json()
    assert "trends" in data
    assert len(data["trends"]) == 10
    top = data["trends"][0]
    assert "fii_net" in top
    assert "dii_net" in top
    assert "total" in top
    assert "date" in top

    # 2. Pressure
    res = client.get("/smart-money/fii-dii/pressure?days=10")
    assert res.status_code == 200
    data = res.json()
    assert "analysis" in data
    a = data["analysis"]
    assert "fii_total_net" in a
    assert "dii_total_net" in a
    assert "combined_net" in a
    assert "overall_sentiment" in a

    # 3. OI
    res = client.get("/smart-money/fii-dii/oi?days=30")
    assert res.status_code == 200
    data = res.json()
    assert "data" in data
    assert len(data["data"]) == 30
    oi0 = data["data"][-1]
    assert "FII" in oi0 and "net_index_futures" in oi0["FII"]
    assert "DII" in oi0 and "net_index_futures" in oi0["DII"]
    assert "Client" in oi0 and "net_index_futures" in oi0["Client"]
    assert "Pro" in oi0 and "net_index_futures" in oi0["Pro"]
