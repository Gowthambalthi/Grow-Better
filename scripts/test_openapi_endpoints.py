import urllib.request
import json
import time

BASE = "http://localhost:4000"

req = urllib.request.urlopen(f"{BASE}/openapi.json")
spec = json.loads(req.read().decode("utf-8"))
paths = spec.get("paths", {})

print(f"Loaded {len(paths)} paths from OpenAPI spec.")

results = []
passed = 0
failed = 0

# Sample parameter map for path parameters
param_map = {
    "{symbol}": "RELIANCE",
    "{symbol:path}": "RELIANCE",
    "{sym:path}": "RELIANCE",
    "{underlying}": "NIFTY",
    "{sector}": "AUTO",
    "{strategy_id}": "fno_short_straddle",
    "{component_id}": "adv_dec",
    "{id:path}": "notif_1",
    "{id}": "1",
    "{scan_id}": "1",
    "{group_id}": "1",
    "{date}": "2026-11-20",
    "{desk}": "fno",
    "{deskId}": "fno",
    "{full_path}": "dashboard.html"
}

# Only test GET methods for safety
for raw_path, methods in sorted(paths.items()):
    if "get" not in methods:
        continue
    
    # Replace path parameters
    test_path = raw_path
    skip = False
    for p_var, p_val in param_map.items():
        if p_var in test_path:
            test_path = test_path.replace(p_var, p_val)
    
    if "{" in test_path:
        # Unknown path param, skip
        continue

    url = f"{BASE}{test_path}"
    timeout = 20 if "run" in test_path else 6
    t0 = time.time()
    try:
        r = urllib.request.urlopen(url, timeout=timeout)
        dur = round((time.time() - t0) * 1000, 1)
        passed += 1
        results.append((test_path, r.status, dur, "PASS", None))
    except urllib.error.HTTPError as e:
        dur = round((time.time() - t0) * 1000, 1)
        failed += 1
        results.append((test_path, e.code, dur, "FAIL", f"HTTP {e.code}: {e.reason}"))
    except Exception as e:
        dur = round((time.time() - t0) * 1000, 1)
        failed += 1
        results.append((test_path, 0, dur, "FAIL", str(e)))

print(f"\n--- OpenAPI Test Results ---")
print(f"Tested: {passed + failed} GET routes")
print(f"Passed: {passed}")
print(f"Failed: {failed}")

if failed > 0:
    print("\nFailures:")
    for path, status, dur, res, err in results:
        if res == "FAIL":
            print(f"  {path} -> {status} ({err})")
else:
    print("\nALL TESTED GET ENDPOINTS RETURNED 200 OK!")
