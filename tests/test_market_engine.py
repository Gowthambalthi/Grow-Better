"""
Test Suite: MarketEngine Quantitative Capabilities
Verifies:
  - 1,006 Universe Coverage
  - Historical Bhavcopy Ingestion
  - Technical Indicator Accuracy (RSI, MACD, Bollinger Bands, Pivots)
  - 52-Week High and All-Time High integrity (no dashes/nulls)
  - Delivery History metrics
  - Sector Rotation Stage classifications
Strictly 100% Python.
"""

import pytest
import math
from backend_py.engine.market_engine import MarketEngine


@pytest.fixture(scope="module")
def engine():
    return MarketEngine.get_instance()


def test_universe_coverage(engine):
    """Universe must contain the full 1,006 liquid NSE stock universe."""
    assert engine.is_loaded is True
    assert len(engine.universe_stocks) == 1006, f"Expected 1006 stocks, got {len(engine.universe_stocks)}"
    
    # Check iconic large caps and mid/small caps
    key_symbols = ["RELIANCE", "TCS", "HDFCBANK", "INFY", "ACE", "AEROFLEX", "AETHER", "AKUMS", "ALICON"]
    for sym in key_symbols:
        assert sym in engine.universe_stocks, f"Missing key universe symbol: {sym}"


def test_bhavcopy_ingestion(engine):
    """Bhavcopy data must be ingested across stocks with valid stock metrics."""
    assert len(engine.stock_metrics) >= 900
    assert len(engine.stock_history) >= 900
    assert engine.last_updated_date is not None


def test_52w_high_and_ath_no_dashes(engine):
    """52W High and ATH caches must have complete numeric values with 0 dashes."""
    assert len(engine.high_52w_cache) > 0
    for item in engine.high_52w_cache[:20]:
        assert item["yearHigh"] > 0, f"Invalid 52W High for {item.get('symbol')}"
        assert item["lastPrice"] > 0, f"Invalid lastPrice for {item.get('symbol')}"
        assert item["currentPrice"] > 0, f"Invalid currentPrice for {item.get('symbol')}"
        assert "percentFromHigh" in item
        assert isinstance(item["percentFromHigh"], (int, float))
        assert not math.isnan(item["percentFromHigh"])

    assert len(engine.ath_cache) > 0
    for item in engine.ath_cache[:20]:
        assert item["athPrice"] > 0, f"Invalid ATH for {item.get('symbol')}"
        assert item["lastPrice"] > 0, f"Invalid lastPrice for {item.get('symbol')}"
        assert "percentFromAth" in item
        assert not math.isnan(item["percentFromAth"])


def test_technical_indicators_bounds(engine):
    """Technical indicators must satisfy mathematical invariants."""
    sample_symbols = ["RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK"]
    for sym in sample_symbols:
        res = engine.get_technicals(sym)
        assert res["success"] is True, f"Technical analysis failed for {sym}"
        ind = res.get("indicators", {})
        
        # RSI must be strictly bounded in [0, 100]
        rsi_val = ind.get("rsi", {}).get("value")
        assert rsi_val is not None
        assert 0.0 <= rsi_val <= 100.0, f"RSI out of bounds: {rsi_val} for {sym}"

        # MACD metrics must be finite numbers
        macd_obj = ind.get("macd", {})
        assert "macd" in macd_obj and not math.isnan(macd_obj["macd"])
        assert "signal" in macd_obj and not math.isnan(macd_obj["signal"])

        # Bollinger Bands order: Upper >= Middle >= Lower
        bb = ind.get("bollinger", {})
        assert bb["upper"] >= bb["middle"] >= bb["lower"], f"Bollinger bands invalid for {sym}: {bb}"

        # Pivot Points order: R2 >= R1 >= Pivot >= S1 >= S2
        piv = ind.get("pivots", {})
        assert piv["r2"] >= piv["r1"] >= piv["p"] >= piv["s1"] >= piv["s2"], f"Pivots invalid for {sym}: {piv}"


def test_delivery_history(engine):
    """Delivery history must return paginated records with valid delivery percentage."""
    res = engine.get_delivery_history("RELIANCE", period="daily", offset=0)
    assert res["success"] is True
    records = res.get("data", [])
    assert len(records) > 0
    assert len(records) <= 30
    
    first = records[0]
    assert "date" in first
    assert "traded_qty" in first
    assert "delivery_qty" in first
    assert "delivery_percent" in first
    assert 0.0 <= first["delivery_percent"] <= 100.0


def test_sector_rotation_and_constituents(engine):
    """Sector rotation must classify sectors into recognized stages and return constituents."""
    assert len(engine.sectors_data) > 0
    valid_stages = {"Leading", "Weakening", "Lagging", "Improving"}
    
    for sec in engine.sectors_data:
        assert "name" in sec
        assert "pChange" in sec
        assert "stage" in sec
        assert sec["stage"] in valid_stages, f"Unknown stage: {sec['stage']}"

    # Verify get_index_constituents returns both 'stocks' and 'constituents'
    c_res = engine.get_index_constituents("NIFTY AUTO")
    assert c_res["success"] is True
    assert "stocks" in c_res
    assert "constituents" in c_res
    assert len(c_res["stocks"]) > 0


def test_top_movers_nifty_50_constituents_strictly_isolated(engine):
    """NIFTY 50 top movers must contain exclusively genuine Nifty 50 constituents, never random smallcaps."""
    res = engine.get_top_movers("NIFTY 50")
    assert res["success"] is True
    assert res["universeCount"] == 50
    assert res["totalStocks"] == 50
    
    gainers = res["gainers"]
    losers = res["losers"]
    assert len(gainers) > 0
    assert len(losers) > 0

    # Official Nifty 50 symbols
    n50_syms = engine.index_constituents_map["NIFTY 50"]
    for g in gainers:
        assert g["symbol"] in n50_syms, f"Leakage: {g['symbol']} is not a constituent of NIFTY 50!"
    for l in losers:
        assert l["symbol"] in n50_syms, f"Leakage: {l['symbol']} is not a constituent of NIFTY 50!"

    # Ensure infamous smallcaps from universe are barred
    barred = {"CHENNPETRO", "JAYKAY", "WALCHANNAG", "CHEMPLASTS", "TFCILTD", "EPACKPEB"}
    for g in gainers:
        assert g["symbol"] not in barred, f"Barred smallcap found in Nifty 50 gainers: {g['symbol']}"


def test_top_movers_all_universe_limit_up_to_25(engine):
    """Screener 'all' view must provide up to 25 top gainers and 25 losers for deep scrolling."""
    res = engine.get_top_movers("all")
    assert res["success"] is True
    assert len(res["gainers"]) == 25
    assert len(res["losers"]) == 25
    assert res["universeCount"] == 1006
    assert res["totalStocks"] == 1006


def test_top_movers_fno_and_sectoral_accuracy(engine):
    """FNO and Sectoral indices must isolate authentic constituents."""
    fno_res = engine.get_top_movers("FNO")
    assert fno_res["success"] is True
    assert fno_res["universeCount"] >= 180
    fno_syms = engine.index_constituents_map["FNO"]
    for g in fno_res["gainers"]:
        assert g["symbol"] in fno_syms, f"{g['symbol']} is not in FNO universe!"

    bank_res = engine.get_top_movers("NIFTY BANK")
    assert bank_res["success"] is True
    assert bank_res["universeCount"] >= 12
    bank_syms = engine.index_constituents_map["NIFTY BANK"]
    for g in bank_res["gainers"]:
        assert g["symbol"] in bank_syms, f"{g['symbol']} is not in NIFTY BANK universe!"

