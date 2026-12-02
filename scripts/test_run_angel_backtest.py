import sys
import os
sys.path.insert(0, os.getcwd())

from backend_py.engine.angel_backtest_runner import angel_backtest_runner

print("Testing AngelBacktestRunner execution...")
summary = angel_backtest_runner.run_all_engines()
print("\n--- Angel One Backtest Summary ---")
for k, v in summary.items():
    print(f"{k}: {v['name']} | Trades={v['trades']} | WR={v['winRatePct']}% {v['winRate95WilsonCI']} | E(R)={v['expectancyR']} {v['expectancy95CI']} | PF={v['profitFactor']}")
