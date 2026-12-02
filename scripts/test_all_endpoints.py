import urllib.request
import urllib.parse
import json
import time
import sys

BASE_URL = "http://localhost:4000"

def test_endpoint(method, path, body=None, expected_status=200):
    url = f"{BASE_URL}{path}"
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            dur = (time.time() - t0) * 1000.0
            status = resp.status
            content = resp.read().decode("utf-8")
            try:
                parsed = json.loads(content)
            except Exception:
                parsed = content[:100]
            return {
                "path": path,
                "method": method,
                "status": status,
                "success": (status == expected_status),
                "duration_ms": round(dur, 1),
                "response": parsed,
                "error": None
            }
    except urllib.error.HTTPError as e:
        dur = (time.time() - t0) * 1000.0
        return {
            "path": path,
            "method": method,
            "status": e.code,
            "success": False,
            "duration_ms": round(dur, 1),
            "response": None,
            "error": f"HTTPError {e.code}: {e.reason}"
        }
    except Exception as e:
        dur = (time.time() - t0) * 1000.0
        return {
            "path": path,
            "method": method,
            "status": 0,
            "success": False,
            "duration_ms": round(dur, 1),
            "response": None,
            "error": str(e)
        }

endpoints = [
    # 1. System & Authentication & Feature Flags
    ("GET", "/api/auth/me", None),
    ("GET", "/auth/me", None),
    ("GET", "/api/feature-flags", None),
    ("GET", "/api/desks", None),
    ("GET", "/api/settings/onboarding", None),

    # 2. Market Pulse & Top Movers & Heatmap
    ("GET", "/api/market/status", None),
    ("GET", "/api/market/market-status", None),
    ("GET", "/api/market/top-movers?marketFilter=all", None),
    ("GET", "/api/market/top-movers-timeframe?timeframe=daily&limit=25", None),
    ("GET", "/api/market/market-pulse", None),
    ("GET", "/api/market/market-pulse/summary", None),
    ("GET", "/api/market/pulse-tape", None),
    ("GET", "/api/market/market-breadth", None),
    ("GET", "/api/market/heatmap", None),
    ("GET", "/api/sector-map", None),
    ("GET", "/api/sector-map/performance", None),

    # 3. Chart Data & Analysis
    ("GET", "/api/chart-data?symbol=NIFTY%2050&interval=1D", None),
    ("GET", "/api/chart-data?symbol=NIFTY%2050&interval=5m", None),
    ("GET", "/api/chart-data?symbol=RELIANCE&interval=1D", None),
    ("GET", "/api/chart-levels?symbol=NIFTY%2050", None),
    ("GET", "/api/chart-panel/delivery?symbol=RELIANCE", None),
    ("GET", "/api/pattern-overlay?symbol=NIFTY%2050", None),
    ("GET", "/api/search/symbols?q=NIFTY", None),
    ("GET", "/api/search/symbols?q=RELIANCE", None),

    # 4. F&O Command Center & Strategy Builder & Option Chain
    ("GET", "/api/fno/cc/dashboard?underlying=NIFTY", None),
    ("GET", "/api/fno/cc/dashboard?underlying=BANKNIFTY", None),
    ("GET", "/api/fno/cc/dashboard?underlying=FINNIFTY", None),
    ("GET", "/api/fno/cc/dashboard?underlying=MIDCPNIFTY", None),
    ("GET", "/api/fno/cc/dashboard?underlying=SENSEX", None),
    ("GET", "/api/fno/option-chain?underlying=NIFTY", None),
    ("GET", "/api/fno/option-chain?underlying=BANKNIFTY", None),
    ("GET", "/api/fno/option-chain?underlying=FINNIFTY", None),
    ("GET", "/api/fno/option-chain?underlying=MIDCPNIFTY", None),
    ("GET", "/api/fno/expiries?underlying=NIFTY", None),
    ("GET", "/api/fno/cc/expiries?underlying=NIFTY", None),
    ("GET", "/api/fno/cc/feed", None),
    ("GET", "/api/fno/cc/oi-alerts", None),
    ("POST", "/fno/cc/builder/analyze", {
        "underlying": "NIFTY",
        "legs": [
            {"side": "SELL", "type": "CE", "strike": 25800, "lots": 1},
            {"side": "SELL", "type": "PE", "strike": 25800, "lots": 1}
        ],
        "targetDte": 5
    }),
    ("POST", "/api/fno/cc/builder/analyze", {
        "underlying": "FINNIFTY",
        "legs": [
            {"side": "BUY", "type": "CE", "strike": 23850, "lots": 1},
            {"side": "SELL", "type": "CE", "strike": 24000, "lots": 1}
        ],
        "targetDte": 4
    }),
    ("POST", "/fno/builder/analyze", {
        "underlying": "MIDCPNIFTY",
        "legs": [
            {"side": "BUY", "type": "PE", "strike": 13150, "lots": 1},
            {"side": "SELL", "type": "PE", "strike": 13200, "lots": 1},
            {"side": "SELL", "type": "CE", "strike": 13300, "lots": 1},
            {"side": "BUY", "type": "CE", "strike": 13350, "lots": 1}
        ],
        "targetDte": 3
    }),

    # 5. F&O Brain
    ("GET", "/api/fno-brain/board", None),
    ("GET", "/api/fno-brain/pins", None),
    ("GET", "/api/fno-brain/follows", None),

    # 6. Swing Engines & Scanners
    ("GET", "/api/swing/scan?top_n=5", None),
    ("GET", "/api/scanners/delivery", None),
    ("GET", "/api/scanners/sniper", None),
    ("GET", "/api/scanners/sepa", None),
    ("GET", "/api/custom-scanners", None),
    ("GET", "/api/scanner/hall-of-fame", None),

    # 7. Smart Money & Order Blocks
    ("GET", "/api/order-blocks/board", None),
    ("GET", "/api/order-blocks/tiles", None),
    ("GET", "/api/order-blocks/detail?symbol=RELIANCE", None),
    ("GET", "/api/order-blocks/smc", None),
    ("GET", "/api/order-blocks/rules", None),
    ("GET", "/api/money-flow/board", None),
    ("GET", "/api/smart-money/clusters", None),

    # 8. Overnight Corporate Catalysts (Golden Window)
    ("GET", "/api/catalysts/overnight", None),

    # 9. Broker Integration & Paper Trading & Portfolio
    ("GET", "/api/broker/status", None),
    ("GET", "/api/broker/angelone/status", None),
    ("GET", "/api/broker/angelone/holdings", None),
    ("GET", "/api/broker/angelone/positions", None),
    ("GET", "/api/portfolio/summary", None),
    ("GET", "/api/portfolio/margins", None),
    ("GET", "/api/portfolio/holdings", None),
    ("GET", "/api/portfolio/positions", None),
    ("GET", "/api/paper-trading/orders", None),
    ("GET", "/api/watchlist/groups", None),
    ("GET", "/api/watchlist/system-groups", None),

    # 10. Quantitative Backtest Summaries
    ("GET", "/api/backtests/summary", None),
    ("GET", "/api/backtests/fno/summary", None),
    ("GET", "/api/backtests/swing/summary", None)
]

print(f"Executing comprehensive battery of {len(endpoints)} endpoint tests...")
results = []
failures = []

for method, path, body in endpoints:
    res = test_endpoint(method, path, body)
    results.append(res)
    mark = "PASS" if res["success"] else "FAIL"
    print(f"[{mark}] {res['method']} {res['path']} -> {res['status']} ({res['duration_ms']}ms)")
    if not res["success"]:
        failures.append(res)
        print(f"   Error: {res['error']}")

print("\n" + "=" * 60)
print(f"SUMMARY: {len(results) - len(failures)}/{len(results)} PASSED, {len(failures)} FAILED.")
if failures:
    print(f"Failed endpoints: {[f['path'] for f in failures]}")
else:
    print("ALL TESTED ENDPOINTS PASSED CLEANLY (100% SUCCESS)!")
print("=" * 60)
