"""
Test Suite: Institutional F&O Command Center Engine
Verifies:
  - ATM Strike calculation with exact index steps (NIFTY 50, BANKNIFTY 100, SENSEX 100)
  - Black-Scholes Expected Move % (sigma * sqrt(t))
  - Option Max Pain algorithm (minimizing option writer payout)
  - Put-Call Ratio (PCR) calculation
  - Snapshot structure for all underlying indices
Strictly 100% Python.
"""

import pytest
import math
from backend_py.engine.fno_engine import FnoEngine


def test_atm_strike_rounding():
    """ATM strike rounding must strictly follow index step sizes."""
    # NIFTY: Step 50
    assert FnoEngine.get_atm_strike("NIFTY", 25800.60) == 25800
    assert FnoEngine.get_atm_strike("NIFTY", 25824.90) == 25800
    assert FnoEngine.get_atm_strike("NIFTY", 25826.00) == 25850
    assert FnoEngine.get_atm_strike("NIFTY", 25849.00) == 25850

    # BANKNIFTY: Step 100
    assert FnoEngine.get_atm_strike("BANKNIFTY", 64635.20) == 64600
    assert FnoEngine.get_atm_strike("BANKNIFTY", 64651.00) == 64700

    # SENSEX: Step 100
    assert FnoEngine.get_atm_strike("SENSEX", 83919.71) == 83900
    assert FnoEngine.get_atm_strike("SENSEX", 83955.00) == 84000


def test_black_scholes_expected_move():
    """Expected Move % = IV * sqrt(DTE / 365)."""
    # 13.5% IV, 6 days to expiry
    exp_move = FnoEngine.calculate_expected_move(25800.0, 13.5, 6)
    expected = round((13.5 / 100.0) * math.sqrt(6.0 / 365.0) * 100.0, 2)
    assert exp_move == expected
    assert 1.0 <= exp_move <= 2.5


def test_max_pain_algorithm():
    """Max Pain strike must minimize the option writer's cumulative cash payout."""
    strikes = [25600, 25700, 25800, 25900, 26000]
    # Symmetrical OI centered at 25800
    ce_oi = [100000, 300000, 1000000, 2500000, 4000000]
    pe_oi = [4200000, 2600000, 1100000, 250000, 80000]

    max_pain = FnoEngine.calculate_max_pain(strikes, ce_oi, pe_oi)
    assert max_pain == 25800

    # Calculate pain at 25800 vs other strikes to verify it is truly minimal
    def compute_pain(settle):
        total = 0
        for k, c, p in zip(strikes, ce_oi, pe_oi):
            total += max(0, settle - k) * c + max(0, k - settle) * p
        return total

    pain_at_25800 = compute_pain(25800)
    for s in strikes:
        assert pain_at_25800 <= compute_pain(s)


def test_dashboard_snapshot_nifty():
    """NIFTY snapshot must contain ATM, Expected Move, Straddle, Max Pain, PCR, and OI action."""
    res = FnoEngine.generate_dashboard_snapshot("NIFTY")
    assert res["success"] is True
    assert res["underlying"] == "NIFTY"
    
    header = res["header"]
    assert header["atm"] == 25800
    assert header["spot"] > 20000
    assert "straddle" in header
    assert header["straddle"]["price"] > 0
    assert header["straddle"]["expectedMovePct"] > 0
    assert header["pcr"] > 0
    assert header["maxPain"] in [25750, 25800, 25850]

    inst = res["instruments"]
    assert inst["lotSize"] == 25
    assert inst["fut"] == "NIFTY FUT"

    fut = res["futures"]
    assert fut["price"] >= header["spot"]
    assert fut["basis"] >= 0

    oi_action = res["oiAction"]
    assert len(oi_action) >= 20
    # Bell curve peak sanity check
    mid_idx = len(oi_action) // 2
    assert oi_action[mid_idx]["ceOi"] > 1000000
    assert oi_action[mid_idx]["peOi"] > 1000000


def test_dashboard_snapshot_banknifty():
    """BANKNIFTY snapshot must use step 100, lot size 15."""
    res = FnoEngine.generate_dashboard_snapshot("BANKNIFTY")
    assert res["success"] is True
    assert res["instruments"]["lotSize"] == 15
    assert res["instruments"]["fut"] == "BANKNIFTY FUT"
    assert res["header"]["atm"] % 100 == 0


def test_dashboard_snapshot_sensex():
    """SENSEX snapshot must use step 100, lot size 10."""
    res = FnoEngine.generate_dashboard_snapshot("SENSEX")
    assert res["success"] is True
    assert res["instruments"]["lotSize"] == 10
    assert res["instruments"]["fut"] == "SENSEX FUT"
    assert res["header"]["atm"] % 100 == 0
