"""Final end-to-end pre-market wiring & bug audit for tomorrow (2026-12-29)."""
import datetime
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend_py.engine import strategy_live_tracker as slt

ROOT = Path(__file__).resolve().parent.parent
print("=== FINAL PRE-MARKET WIRING & BUG AUDIT ===")

# 1. angel_day_hl.json hygiene
hl = json.loads((ROOT / "data" / "angel_day_hl.json").read_text(encoding="utf-8"))
days = sorted(hl.get("days", {}).keys())
wk = [d for d in days if datetime.date.fromisoformat(d).weekday() >= 5]
dups = []
for i in range(1, len(days)):
    a, b = hl["days"][days[i - 1]], hl["days"][days[i]]
    same = sum(1 for k in a if a[k] == b.get(k))
    if same > 200:
        dups.append((days[i - 1], days[i], same))
print(f"[1] angel_day_hl.json: {len(days)} days ({days[0]} .. {days[-1]}) | weekends: {wk} | dup_days: {dups}")

# 2. strategy_live_tracker.py checks
src = (ROOT / "backend_py" / "engine" / "strategy_live_tracker.py").read_text(encoding="utf-8")
exact_ctx_body = src.split("def _exact_ctx(")[1].split("def ")[0]
verify_body = src.split("def _verify_angel_bar_sweep(")[1].split("def ")[0]
print(f"[2] _exact_ctx fallback removed: {'_exact_ctx_from_live_bars(sym, today_str)' not in exact_ctx_body}")
print(f"[3] _verify_angel_bar_sweep quote_bar fallback removed: {'isinstance(quote_bar, (list, tuple))' not in verify_body}")
print(f"[4] Remaining '11 * 60 + 30' cutoffs: {len(re.findall(r'11 \* 60 \+ 30', src))}")
print(f"[5] _angel_hl_ensure_loaded holiday sanitizer present: {'clean_days' in src}")

# 3. Backend meta vs RETIRED
meta = slt._strategy_meta_map()
leaked = [k for k in meta if k in slt.RETIRED_STRATEGY_IDS]
print(f"[6] Active backend meta strategies: {len(meta)} | Retired leaked: {leaked}")

# 4. Frontend HTML checks
html = (ROOT / "public" / "strategy-history.html").read_text(encoding="utf-8")
block = html.split("const SUMMARY_BOX_DEFS = [")[1].split("];")[0]
ids = re.findall(r"id:\s*'([^']+)'", block)
groups = sorted(set(re.findall(r"group:\s*'([^']+)'", block)))
dup_ids = sorted(set(x for x in ids if ids.count(x) > 1))
ret_html = [x for x in ids if x in slt.RETIRED_STRATEGY_IDS]
not_in_meta = [x for x in ids if not x.startswith("CAT:") and x not in meta]
print(f"[7] Frontend cards: {len(ids)} | groups: {groups} | dup_ids: {dup_ids}")
print(f"[8] Frontend retired IDs: {ret_html}")
print(f"[9] Frontend 9-col grid CSS present: {'repeat(9,minmax(0,1fr))' in html}")
print(f"[10] Display-only cards (NOT wired in backend meta): {not_in_meta}")

# 5. Live call count today
hist = json.loads((ROOT / "data" / "strategy_live_history.json").read_text(encoding="utf-8"))
rows = hist if isinstance(hist, list) else hist.get("calls", [])
today_rows = [r for r in rows if r.get("date") == "2026-12-28"]
from collections import Counter
print(f"[11] Today (2026-12-28) clean calls: {len(today_rows)} | by strategy: {dict(Counter(r.get('strategy_id') for r in today_rows))}")
print("=== AUDIT COMPLETE ===")
