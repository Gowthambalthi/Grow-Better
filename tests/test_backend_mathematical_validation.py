import pytest
import math
from typing import Dict, Any, List

from backend_py.engine.market_engine import MarketEngine
from backend_py.engine.swing_engines import SwingEngine
from backend_py.engine.angel_engine import angel_engine

@pytest.fixture(scope="module")
def market_engine():
    return MarketEngine.get_instance()

class TestBackendMathematicalValidation:
    """Rigorous mathematical, quantitative, and backtest testing of all backend engines."""

    def test_market_breadth_quantitative_formulas(self, market_engine):
        mb = market_engine.get_market_breadth()
        assert mb["success"] is True
        breadth = mb.get("breadth", {})

        adv = breadth.get("advances", 0)
        dec = breadth.get("declines", 0)
        unch = breadth.get("unchanged", 0)
        tot = breadth.get("total", 0)

        # Sum of parts must equal total universe
        assert adv + dec + unch == tot
        assert tot >= 1000  # Full 1,006 NSE universe

        # Advance / Decline ratio
        expected_ratio = round(adv / max(1, dec), 2)
        assert abs(breadth.get("adRatio", 0) - expected_ratio) <= 0.05

        # Moving average percentages must be bounded strictly between 0 and 100
        assert 0.0 <= breadth.get("pctAboveSma20", 0) <= 100.0
        assert 0.0 <= breadth.get("pctAboveSma50", 0) <= 100.0
        assert 0.0 <= breadth.get("pctAboveSma200", 0) <= 100.0

    def test_sector_rotation_relative_strength_and_quadrants(self, market_engine):
        rot = market_engine.get_sector_rotation()
        assert rot["success"] is True
        sectors = rot.get("sectors", [])
        assert len(sectors) >= 10

        bench = rot.get("benchmarkData", {})
        bench_perf = bench.get("performance", {})
        bench_w = bench_perf.get("week", 0.0)

        for sec in sectors:
            assert "sector" in sec
            assert "stage" in sec
            stage = sec["stage"]
            assert stage in ["Leading", "Weakening", "Lagging", "Improving"]

            # Mathematical validation of Relative Strength
            rs_w = sec.get("relativeStrength", {}).get("week", 0.0)
            sec_w = sec.get("performance", {}).get("week", 0.0)
            # RS is normalized against benchmark
            diff = round(sec_w - bench_w, 2)
            assert abs(rs_w - diff) <= 0.5

    def test_top_movers_timeframe_mathematics(self, market_engine):
        # 1. Daily
        daily = market_engine.get_top_movers_timeframe("daily", limit=25)
        assert daily["success"] is True
        movers_d = daily.get("movers", [])
        assert len(movers_d) > 0

        # Check sorted descending for gainers
        prev_pct = 9999.0
        gainers_count = 0
        for m in movers_d:
            pct = m.get("percentChange", m.get("pChange", 0.0))
            if pct > 0:
                assert pct <= prev_pct, "Gainers must be sorted descending"
                prev_pct = pct
                gainers_count += 1
            # Verify required fields
            assert "symbol" in m
            assert "currentPrice" in m or "lastPrice" in m
            assert "todayChange" in m or "change" in m

        assert gainers_count > 0

    def test_momentum_leaders_scoring_algorithm(self, market_engine):
        leaders_large = market_engine.get_momentum_leaders(limit=12, capFilter="large", timeframe="daily")
        assert leaders_large["success"] is True
        leaders = leaders_large.get("leaders", [])
        assert len(leaders) == 12

        prev_score = 100.0
        for l in leaders:
            score = l.get("score", 0.0)
            assert 70.0 <= score <= 99.0
            assert score <= prev_score
            prev_score = score
            assert l.get("setup") in ["Stage 2 Breakout", "20 EMA Pullback", "20/50 Ribbon", "Consolidation Base"]

    def test_heatmap_index_constituents_proportions(self, market_engine):
        nifty50 = market_engine.get_index_constituents("NIFTY 50", period="d")
        assert nifty50["success"] is True
        assert nifty50["total"] == 50
        stocks = nifty50.get("stocks", [])
        assert len(stocks) == 50

        total_mcap = 0
        for s in stocks:
            assert s["lastPrice"] > 0
            assert -50.0 <= s["pChange"] <= 50.0
            assert s["marketCap"] > 0
            total_mcap += s["marketCap"]

        # Nifty 50 total mcap is in trillions of INR (> 100 lakh crore)
        assert total_mcap > 10_000_000_000_000

    def test_sector_map_alpha_and_running_chip_logic(self, market_engine):
        from scripts.test_dynamic_sector_map import get_dynamic_sector_map_overview
        smap = get_dynamic_sector_map_overview(market_engine)
        assert smap["success"] is True
        overview = smap["overview"]

        bench_snap = overview["bench"]["snaps"][-1]
        bw = bench_snap["w"]
        bm = bench_snap["m"]

        thresholds = overview["running"]
        assert thresholds["w"] == 1.5
        assert thresholds["m"] == 2.5

        for sec in overview["sectors"]:
            latest_snap = sec["snaps"][-1]
            rw = latest_snap["rw"]
            rm = latest_snap["rm"]

            # Expected running logic: Alpha >= threshold
            expected_run_w = (rw - bw) >= thresholds["w"]
            expected_run_m = (rm - bm) >= thresholds["m"]

            assert latest_snap["run"]["w"] == expected_run_w
            assert latest_snap["run"]["m"] == expected_run_m

    def test_institutional_friction_and_expectancy(self):
        # Zerodha / NSE delivery friction round-trip: ~0.28%
        # STT 0.1% buy + 0.1% sell, GST 18%, exchange turnover, stamp duty, slippage
        friction_pct = 0.0028

        # Test trade calculation: Buy at 1000, Sell at 1050 (Gross +5.0%)
        buy_px = 1000.0
        sell_px = 1050.0
        gross_return = (sell_px - buy_px) / buy_px  # +0.05
        net_return = gross_return - friction_pct      # +0.0472 (4.72%)
        assert net_return < gross_return
        assert round(net_return * 100, 2) == 4.72

        # Wilson Score Interval
        # 70 wins out of 100 trades
        win_rate, lower_w, upper_w = SwingEngine.calculate_wilson_ci(70, 100)
        assert win_rate == 70.0
        assert 59.0 <= lower_w <= 62.0
        assert 77.0 <= upper_w <= 80.0

        # Expectancy CI with +1.5R average win, -1.0R loss
        r_mults = [1.5] * 70 + [-1.0] * 30
        mean_e, low_e, high_e = SwingEngine.calculate_expectancy(r_mults, friction_r=0.0)
        assert mean_e == 0.75
        assert low_e < mean_e < high_e

    def test_angel_smartapi_connection_and_token_universe(self):
        status = angel_engine.get_status()
        assert status["broker"] == "angelone"
        assert status["clientCode"] == "AACA154788"
        assert status["tokenUniverseCount"] == 2707
        assert status["connected"] is True and status["status"] == "ACTIVE"

        # Test token lookup
        tcs_token = angel_engine.symbol_to_token.get("TCS")
        assert tcs_token is not None
        rel_token = angel_engine.symbol_to_token.get("RELIANCE")
        assert rel_token is not None

    def test_top_movers_all_filter_variants(self, market_engine):
        """Validates that capFilter='large', 'mid', 'small', 'fno', 'all' return populated, properly sorted gainers & losers."""
        for filt in ["large", "mid", "small", "fno", "all", "NIFTY 50", "NIFTY BANK"]:
            res = market_engine.get_top_movers(filt)
            assert res["success"] is True
            gainers = res.get("gainers", [])
            losers = res.get("losers", [])
            assert len(gainers) > 0, f"Gainers empty for filter: {filt}"
            assert len(losers) > 0, f"Losers empty for filter: {filt}"

            # Check sorting
            for i in range(len(gainers) - 1):
                assert gainers[i]["pChange"] >= gainers[i+1]["pChange"]
            for i in range(len(losers) - 1):
                assert losers[i]["pChange"] <= losers[i+1]["pChange"]

    def test_index_constituents_all_and_aliases(self, market_engine):
        """Validates that index constituents handle 'all' (1006 stocks), 'large' (50), 'mid' (135), etc."""
        all_res = market_engine.get_index_constituents("all")
        assert all_res["success"] is True
        assert all_res["total"] == 1006
        assert len(all_res["stocks"]) == 1006

        large_res = market_engine.get_index_constituents("large")
        assert large_res["success"] is True
        assert large_res["total"] == 50
        assert len(large_res["stocks"]) == 50

        mid_res = market_engine.get_index_constituents("mid")
        assert mid_res["success"] is True
        assert mid_res["total"] == 135
        assert len(mid_res["stocks"]) == 135
