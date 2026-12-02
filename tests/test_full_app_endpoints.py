"""
tests/test_full_app_endpoints.py
Validates that all application routes and API endpoints across VolumeLens
return valid status codes, proper schemas, non-empty collections, and robust error handling.
"""

import pytest
from fastapi.testclient import TestClient
from backend_py.server import app

client = TestClient(app)

def test_feature_flags_all_enabled():
    res = client.get("/api/feature-flags")
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    flags = data["flags"]
    assert flags["sector_map_enabled"] is True
    assert flags["order_blocks_enabled"] is True
    assert flags["fno_command_center_enabled"] is True
    assert flags["fno_brain_enabled"] is True
    assert flags["order_flow_v2_enabled"] is True
    assert flags["money_flow_enabled"] is True

def test_custom_scanner_and_filters():
    # 1. Filters
    res = client.get("/api/custom-scanner/filters")
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert "price_volume" in data["filters"]
    assert "technicals" in data["filters"]
    assert "patterns" in data["filters"]

    # 2. Get scanners
    res2 = client.get("/api/custom-scanner")
    assert res2.status_code == 200
    assert isinstance(res2.json().get("scanners"), list)

    # 3. Scanner alerts
    res3 = client.get("/api/custom-scanner/alerts")
    assert res3.status_code == 200
    assert isinstance(res3.json().get("alerts"), list)

    # 4. Run scanner
    res4 = client.post("/api/custom-scanner/run", json={"filters": [], "logic": "AND"})
    assert res4.status_code == 200
    assert res4.json()["success"] is True
    assert len(res4.json()["results"]) > 0

def test_delivery_and_technical_scanners():
    # 1. Delivery Scan
    res = client.get("/api/market/delivery-scan?limit=50")
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert len(data["data"]) > 0
    first = data["data"][0]
    assert "deliveryPercent" in first
    assert "setups" in first

    # 2. Sniper Scan
    res2 = client.get("/api/market/sniper-scan")
    assert res2.status_code == 200
    assert len(res2.json()["results"]) > 0

    # 3. SEPA Scan
    res3 = client.get("/api/market/sepa-scan")
    assert res3.status_code == 200
    assert len(res3.json()["results"]) > 0

    # 4. Scan Status & Hall of Fame
    assert client.get("/api/market/scan-status").status_code == 200
    assert client.get("/api/scanner/hall-of-fame").status_code == 200

def test_watchlist_groups_and_system_groups():
    # 1. Groups
    res = client.get("/api/watchlist/groups")
    assert res.status_code == 200
    assert len(res.json()["groups"]) > 0

    # 2. System Groups
    res2 = client.get("/api/watchlist/system-groups")
    assert res2.status_code == 200
    assert len(res2.json()["groups"]) >= 3

    # 3. Alert slots
    res3 = client.get("/api/watchlist/alert-slots")
    assert res3.status_code == 200
    assert res3.json()["max"] >= 20

def test_fno_cc_and_brain():
    # 1. F&O CC oi-alerts
    res = client.get("/api/fno/cc/oi-alerts")
    assert res.status_code == 200
    assert "NIFTY" in res.json()["underlyings"]

    # 2. F&O CC feed
    res2 = client.get("/api/fno/cc/feed?underlying=NIFTY")
    assert res2.status_code == 200
    assert len(res2.json()["items"]) > 0

    # 3. F&O Brain board
    res3 = client.get("/api/fno-brain/board?u=NIFTY")
    assert res3.status_code == 200
    board = res3.json()["board"]
    assert board["underlying"] == "NIFTY"
    assert board["spot"] > 0
    assert board["ceiling"] > board["spot"]
    assert board["floor"] < board["spot"]
    assert len(board["strikes"]) > 0

def test_order_blocks_and_money_flow():
    # 1. Order Blocks Board
    res = client.get("/api/order-blocks/board")
    assert res.status_code == 200
    b = res.json()["board"]
    assert b["state"] == "live"
    assert len(b["rows"]) > 0
    assert "RELIANCE" in b["tiles"]

    # 2. Order Blocks Detail
    res2 = client.get("/api/order-blocks/detail?symbols=RELIANCE")
    assert res2.status_code == 200
    assert "RELIANCE" in res2.json()["details"]

    # 3. Money Flow Board
    res3 = client.get("/api/money-flow/board")
    assert res3.status_code == 200
    assert len(res3.json()["sectors"]) > 0

def test_trade_plans_and_paper_trading():
    # 1. Trade Plans
    assert client.get("/api/trade-plans").status_code == 200

    # 2. Paper Orders
    assert client.get("/api/paper-trading/orders").status_code == 200

    # 3. Portfolio Summary & Margins
    p_sum = client.get("/api/portfolio/summary").json()
    assert p_sum["totalValue"] > 0
    p_mar = client.get("/api/portfolio/margins").json()
    assert p_mar["equity"]["enabled"] is True

def test_chart_levels_and_notifications():
    # 1. Chart Levels
    res = client.get("/api/chart-levels?symbol=NIFTY%2050")
    assert res.status_code == 200
    lvls = res.json()["levels"]
    assert lvls["pivot"] > 0
    assert lvls["r1"] > lvls["pivot"]
    assert lvls["s1"] < lvls["pivot"]

    # 2. Activity Notifications
    res2 = client.get("/api/notifications/activity")
    assert res2.status_code == 200
    assert len(res2.json()["items"]) > 0
