import json
import os
import glob

print("--- SCANNER_BACKTEST_VERIFIED.JSON ---")
with open('data/scanner_backtest_verified.json', 'r') as f:
    d = json.load(f)
for k, v in d.items():
    cfg = v.get('config', {})
    m = v.get('metrics', {})
    name = cfg.get('name') or cfg.get('scanner_name') or cfg.get('strategy_name') or cfg.get('preset_id')
    filters = cfg.get('filters', [])
    t_count = len(v.get('trades', []))
    wr = m.get('win_rate', 0)
    pf = m.get('profit_factor', 0)
    pnl = m.get('net_pnl_pct', 0)
    print(f"[{k}] name: {name} | filters: {len(filters)} | trades: {t_count} | WR: {wr}% | PF: {pf} | Net PnL: {pnl}%")

print("\n--- BACKTEST_RESULTS DIRECTORY ---")
for p in glob.glob('data/backtest_results/*.json'):
    try:
        with open(p, 'r') as f:
            bj = json.load(f)
            t_count = len(bj.get('trades', []))
            wr = bj.get('win_rate') or bj.get('metrics', {}).get('win_rate')
            name = bj.get('strategy_name') or bj.get('name') or os.path.basename(p)
            print(f"{os.path.basename(p)} -> name: {name}, trades: {t_count}, WR: {wr}")
    except Exception as e:
        print(f"Error {p}: {e}")

print("\n--- CHECKING BACKEND_PY / PRESET BACKTEST CODE ---")
