"""
Executes the Institutional Market Pulse Backtesting Suite across the 1,006 Universe
and writes out detailed component reports to data/backtest_results/market_pulse/
Strictly 100% Python.
"""

import sys
import os

# Ensure project root is in sys.path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import json
import time
from backend_py.engine.market_pulse_backtest_engine import MarketPulseBacktester


def main():
    print("=" * 78)
    print("  INSTITUTIONAL QUANTITATIVE BACKTEST: MARKET PULSE COMPONENTS")
    print("  Universe: 1,006 NSE Equities | Friction: 0.28% | In-Sample / Out-of-Sample")
    print("=" * 78)
    t0 = time.time()

    backtester = MarketPulseBacktester(data_days=250)
    backtester.load_data()
    summary = backtester.run_all_components()

    print("\n" + "=" * 78)
    print("  MARKET PULSE COMPONENT BACKTEST SUMMARY")
    print("=" * 78)
    for cid, metrics in summary.items():
        print(f"\n[{cid}] - {metrics['name']}")
        print(f"  Trades: {metrics['trades']} | Win Rate: {metrics['winRatePct']}% (95% Wilson CI: {metrics['winRate95WilsonCI']}%)")
        print(f"  Expectancy E(R): {metrics['expectancyR']:+.3f} R (95% CI: {metrics['expectancy95CI']} R)")
        print(f"  Profit Factor: {metrics['profitFactor']} | Max DD: {metrics['maxDrawdownR']} R | Sharpe: {metrics['sharpeRatio']}")

    print(f"\n[Done] All 8 Market Pulse component backtests completed in {round(time.time() - t0, 2)}s.")


if __name__ == "__main__":
    main()
