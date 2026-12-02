"""
Modular script to execute institutional multi-engine backtests across the 1,006 NSE universe.
Strictly 100% Python.
"""

import sys
import os
import time

# Ensure project root is in sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend_py.engine.backtest_engine import InstitutionalBacktester

def main():
    print("=" * 70)
    print("Institutional Quantitative Backtesting Suite for NSE Equities")
    print("=" * 70)
    t0 = time.time()
    
    # Initialize backtester on last 250 trading sessions (~1 year of continuous data)
    backtester = InstitutionalBacktester(data_days=250)
    backtester.load_data()
    
    # Run all 5 engines and combined portfolio
    results = backtester.run_all_engines_and_save("data/backtest_results")
    
    print("=" * 70)
    print(f"All backtests finished successfully in {round(time.time() - t0, 2)}s.")
    print("=" * 70)

if __name__ == "__main__":
    main()
