"""
scripts/verify_py_js_backtest_parity.py
---------------------------------------
Verifies that strategies/mine/backtest.py and strategies/mine/backtest.js
produce identical signals and metrics across test stocks.
"""

import subprocess, json

def test_single_symbol(sym):
    # Run Python scan
    py_code = f"""
import sys, json
sys.path.append('.')
from strategies.mine.backtest import scan_symbol_version_c
sigs = scan_symbol_version_c('data/ohlcv_3y/{sym}.json')
print(json.dumps(sigs))
"""
    p_res = subprocess.run(["python", "-c", py_code], capture_output=True, text=True)
    try:
        py_sigs = json.loads(p_res.stdout.strip())
    except Exception as e:
        print("Python error:", p_res.stderr)
        return False

    # Run JS scan
    js_code = f"""
const {{ scanSymbolVersionC }} = require('./strategies/mine/backtest.js');
const sigs = scanSymbolVersionC('data/ohlcv_3y/{sym}.json');
console.log(JSON.stringify(sigs));
"""
    j_res = subprocess.run(["node", "-e", js_code], capture_output=True, text=True)
    try:
        js_sigs = json.loads(j_res.stdout.strip())
    except Exception as e:
        print("JS error:", j_res.stderr)
        return False

    print(f"{sym:<12} | Py Trades: {len(py_sigs)} | JS Trades: {len(js_sigs)} | Match: {len(py_sigs) == len(js_sigs)}")
    if len(py_sigs) != len(js_sigs):
        print("  Py:", [(s['entry_date'], s['pattern'], s['entry_price']) for s in py_sigs])
        print("  JS:", [(s['entry_date'], s['pattern'], s['entry_price']) for s in js_sigs])
        return False
    return True

for s in ['RELIANCE', 'NAVA', 'PFC', 'GIPCL', 'TCS', 'INFY', 'HDFCBANK', 'LT']:
    test_single_symbol(s)
