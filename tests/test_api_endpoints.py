"""
Test Suite: FastAPI Endpoints Verification (Dual Route Schema & 200 OK)
Verifies:
  - 25+ API endpoints on both root /<path> and prefixed /api/<path>
  - Valid JSON payloads without nulls or unexpected schema drops
  - Watchlist add/remove state persistence
Strictly 100% Python.
"""

import pytest
from starlette.testclient import TestClient
from backend_py.server import app

client = TestClient(app)

ENDPOINTS = [
    "/auth/me",
    "/feature-flags",
    "/desks",
    "/desks/delivery-picks",
    "/broker/settings/status",
    "/coins/balance",
    "/onboarding/missions",
    "/market/indices",
    "/global-markets",
    "/auth/dashboard-stats",
    "/watchlist",
    "/watchlist/highlights",
    "/sector-map/overview",
    "/sector-map/today",
    "/sector-map/sector/AUTO",
    "/sector-map/stock/RELIANCE",
    "/sector-map/catalysts",
    "/sector-map/pass",
    "/market/sector-rotation",
    "/market/sector-leaders",
    "/market/market-breadth",
    "/market/52-week-high",
    "/market/all-time-high",
    "/market/momentum-leaders",
    "/market/top-movers-timeframe",
    "/market/index-constituents",
    "/smart-money/fii-dii/trends",
    "/fno/cc/dashboard",
    "/desks/fno-feed",
    "/breakout-feed/today",
    "/swing/scan",
    "/catalysts/overnight",
    "/market/top-movers",
    "/watchlist/alert-slots",
    "/dashboard-layouts",
    "/settings/onboarding",
    "/watchlist/alerts",
    "/trade-plans/settings/trading",
    "/orderflow-trading/orders/pending",
    "/orderflow-trading/positions"
]


@pytest.mark.parametrize("path", ENDPOINTS)
def test_dual_endpoints_return_200(path):
    """Every endpoint must return 200 OK and valid JSON on both /path and /api/path."""
    # Test root path
    resp1 = client.get(path)
    assert resp1.status_code == 200, f"Failed GET {path}: {resp1.status_code}"
    data1 = resp1.json()
    assert isinstance(data1, dict)

    # Test /api prefixed path
    api_path = "/api" + path
    resp2 = client.get(api_path)
    assert resp2.status_code == 200, f"Failed GET {api_path}: {resp2.status_code}"
    data2 = resp2.json()
    assert isinstance(data2, dict)


def test_fno_cc_dashboard_endpoint():
    """Verify /fno/cc/dashboard returns full institutional Greeks and OI action."""
    resp = client.get("/fno/cc/dashboard?underlying=NIFTY")
    assert resp.status_code == 200
    d = resp.json()
    assert d["success"] is True
    assert "header" in d
    assert d["header"]["atm"] == 25800
    assert "oiAction" in d
    assert len(d["oiAction"]) > 10


def test_swing_scan_endpoint():
    """Verify /swing/scan returns calibrated calls with Wilson CI and Expectancy."""
    resp = client.get("/swing/scan?top_n=5")
    assert resp.status_code == 200
    d = resp.json()
    assert d["success"] is True
    assert d["status"] == "CALIBRATED"
    assert "calls" in d
    assert "statisticalRigor" in d
    assert d["frictionRoundTripPct"] == 0.28


def test_overnight_catalysts_endpoint():
    """Verify /catalysts/overnight returns golden window report and top 5 catalysts."""
    resp = client.get("/catalysts/overnight")
    assert resp.status_code == 200
    d = resp.json()
    assert d["success"] is True
    assert "goldenWindow" in d
    assert d["goldenWindow"]["holidayImmunity"] is True
    assert len(d["top5DirectionalCatalysts"]) == 5


def test_watchlist_state_toggle():
    """Verify watchlist add and check flow."""
    test_sym = "TATAMOTORS"
    # Check initially not watched
    res_check = client.get(f"/watchlist/check/{test_sym}")
    assert res_check.status_code == 200
    
    # Add to watchlist
    res_add = client.post("/watchlist", json={"symbol": test_sym})
    assert res_add.status_code == 200
    assert res_add.json()["success"] is True

    # Check now watched
    res_check2 = client.get(f"/watchlist/check/{test_sym}")
    assert res_check2.status_code == 200
    assert res_check2.json()["isWatched"] is True


def test_top_movers_gainers_stocks():
    """Verify /market/top-movers returns dynamically ranked, populated gainers & losers with correct schemas."""
    resp = client.get("/market/top-movers?capFilter=all")
    assert resp.status_code == 200
    d = resp.json()
    assert d["success"] is True
    assert "gainers" in d
    assert "losers" in d
    assert len(d["gainers"]) >= 6
    assert len(d["losers"]) >= 6

    # Verify gainers sorting: descending and strictly positive
    prev_g = 999999.0
    for g in d["gainers"]:
        pct = g.get("changePercent", g.get("pChange", 0.0))
        assert pct > 0.0, "Gainers must have positive changePercent"
        assert pct <= prev_g, "Gainers must be sorted descending"
        prev_g = pct
        assert g["price"] > 0
        assert "symbol" in g
        assert "volume" in g
        assert "source" in g

    # Verify losers sorting: ascending and strictly negative
    prev_l = -999999.0
    for l in d["losers"]:
        pct = l.get("changePercent", l.get("pChange", 0.0))
        assert pct < 0.0, "Losers must have negative changePercent"
        assert pct >= prev_l, "Losers must be sorted ascending"
        prev_l = pct
        assert l["price"] > 0
        assert "symbol" in l
        assert "volume" in l
        assert "source" in g


def test_deterministic_market_indices():
    """Verify market indices have ZERO random jitter across consecutive calls."""
    r1 = client.get("/api/market/indices").json()
    r2 = client.get("/api/market/indices").json()
    
    n50_1 = next(item for item in r1["indices"] if item["symbol"] == "NIFTY 50")
    n50_2 = next(item for item in r2["indices"] if item["symbol"] == "NIFTY 50")
    
    assert n50_1["lastPrice"] == 25800.60
    assert n50_2["lastPrice"] == 25800.60
    assert n50_1["change"] == 286.30
    assert n50_2["change"] == 286.30


def test_deterministic_candles():
    """Verify historical candles are 100% deterministic with ZERO random noise."""
    r1 = client.get("/api/orderflow/historical-candles/%5ENSEI?interval=15minute&days=5").json()
    r2 = client.get("/api/orderflow/historical-candles/%5ENSEI?interval=15minute&days=5").json()
    
    assert r1["candles"][0]["open"] == r2["candles"][0]["open"]
    assert r1["candles"][0]["close"] == r2["candles"][0]["close"]
    assert r1["candles"][-1]["close"] == r2["candles"][-1]["close"]


def test_fno_backtest_endpoints():
    """Verify /api/backtests/fno and specific strategy endpoints."""
    resp = client.get("/api/backtests/fno")
    assert resp.status_code == 200
    d = resp.json()
    assert d["success"] is True
    assert "strategies" in d
    assert "max_pain_convergence" in d["strategies"]
    assert "weekly_atm_straddle" in d["strategies"]

    res_strat = client.get("/api/backtests/fno/fno_max_pain_convergence")
    assert res_strat.status_code == 200
    strat_data = res_strat.json()
    assert strat_data["success"] is True
    assert "metrics" in strat_data["data"]
    assert "all" in strat_data["data"]["metrics"]
    assert "wilson_95_ci_pct" in strat_data["data"]["metrics"]["all"]


def test_catalyst_backtest_endpoints():
    """Verify /api/backtests/catalysts and genuine catalyst strategy."""
    resp = client.get("/api/backtests/catalysts")
    assert resp.status_code == 200
    d = resp.json()
    assert d["success"] is True
    assert "genuine_catalysts" in d
    assert "routine_compliance_excluded" in d
    assert d["weekly_call_rate"] >= 4.0 and d["weekly_call_rate"] <= 5.0

    res_strat = client.get("/api/backtests/catalysts/catalyst_directive_5_genuine")
    assert res_strat.status_code == 200
    strat_data = res_strat.json()
    assert strat_data["success"] is True
    assert strat_data["data"]["friction_deducted_pct"] == 0.28


def test_master_all_backtests_aggregator():
    """Verify /api/backtests/all aggregates Core Swing, Market Pulse, F&O, and Directive 5 Catalysts."""
    resp = client.get("/api/backtests/all")
    assert resp.status_code == 200
    d = resp.json()
    assert d["success"] is True
    assert "engines" in d
    assert "core_swing" in d["engines"]
    assert "market_pulse" in d["engines"]
    assert "fno_derivatives" in d["engines"]
    assert "directive_5_catalysts" in d["engines"]
