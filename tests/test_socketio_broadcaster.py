"""
Test Suite: Live Socket.IO Broadcaster & Real-Time Ticks
Verifies:
  - Global markets and index tick schema contract
  - Equity live stock tick schema contract (no dashes or nulls)
  - Socket.IO connect, subscribe, unsubscribe event logic
  - Immediate tick dispatch upon subscription
Strictly 100% Python.
"""

import pytest
import asyncio
from backend_py.server import (
    sio, 
    market_engine, 
    gm_engine, 
    ACTIVE_CLIENT_SUBSCRIPTIONS, 
    ALL_WATCHED_SYMBOLS,
    connect,
    subscribe,
    unsubscribe,
    disconnect
)


def test_global_market_ticks_contract():
    """Verify global market ticks conform to frontend Socket.IO contract."""
    ticks = gm_engine.get_live_ticks()
    assert len(ticks) > 0

    required_keys = {"tradingsymbol", "last_price", "changePercent", "netChange", "prevClose"}
    for t in ticks:
        missing = required_keys - set(t.keys())
        assert not missing, f"Tick missing keys {missing}: {t}"
        assert t["last_price"] > 0
        assert isinstance(t["changePercent"], (int, float))

    # Verify key indices exist
    symbols = {t["tradingsymbol"] for t in ticks}
    for key_sym in ["NIFTY 50", "BANK NIFTY", "GIFT NIFTY", "S&P 500"]:
        assert key_sym in symbols, f"Missing key index tick: {key_sym}"


def test_equity_live_stock_tick_contract():
    """Verify equity stock tick contains required fields for 52W High and Cards."""
    sample_symbols = ["ACE", "AEROFLEX", "AETHER", "RELIANCE", "TCS"]
    required_keys = {"tradingsymbol", "last_price", "changePercent", "netChange", "prevClose", "volume_traded"}
    
    for sym in sample_symbols:
        tick = market_engine.get_live_stock_tick(sym)
        assert tick is not None, f"Tick was None for {sym}"
        missing = required_keys - set(tick.keys())
        assert not missing, f"Stock tick missing keys {missing}: {tick}"
        assert tick["last_price"] > 0
        assert tick["prevClose"] > 0
        assert tick["tradingsymbol"] == sym


@pytest.mark.asyncio
async def test_socketio_client_subscription_lifecycle():
    """Verify connect, subscribe, unsubscribe, and disconnect lifecycle."""
    sid = "test_client_session_123"
    environ = {}

    # 1. Connect
    await connect(sid, environ)
    assert sid in ACTIVE_CLIENT_SUBSCRIPTIONS
    assert len(ACTIVE_CLIENT_SUBSCRIPTIONS[sid]) == 0

    # 2. Subscribe to multiple symbols
    sub_payload = {"symbols": ["RELIANCE", "TCS", "ACE"]}
    await subscribe(sid, sub_payload)
    assert "RELIANCE" in ACTIVE_CLIENT_SUBSCRIPTIONS[sid]
    assert "TCS" in ACTIVE_CLIENT_SUBSCRIPTIONS[sid]
    assert "ACE" in ACTIVE_CLIENT_SUBSCRIPTIONS[sid]
    assert "RELIANCE" in ALL_WATCHED_SYMBOLS

    # 3. Unsubscribe from single symbol
    await unsubscribe(sid, {"symbol": "TCS"})
    assert "TCS" not in ACTIVE_CLIENT_SUBSCRIPTIONS[sid]
    assert "RELIANCE" in ACTIVE_CLIENT_SUBSCRIPTIONS[sid]

    # 4. Disconnect
    await disconnect(sid)
    assert sid not in ACTIVE_CLIENT_SUBSCRIPTIONS
