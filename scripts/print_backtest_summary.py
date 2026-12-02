import json
with open('data/sector_rotation_backtest_results.json') as f:
    d = json.load(f)
for s in d.get('sector_performance_breakdown', []):
    print(f"{s['sector']:20}: Trades={s['trades']:3}, WinRate={s['win_rate']}%, Exp={s['expectancy_r']}R, Total={s['total_r']}R")
