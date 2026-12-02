import json

wire = json.load(open('data/news/unified_clean_wire.json'))

candidates = []
for item in wire:
    sym = item.get("symbol")
    ltp = float(item.get("ltp") or 0.0)
    vol = int(item.get("volume") or 0)
    turnover = float(item.get("turnoverCr") or 0.0)
    
    # Liquidity check
    if ltp < 30.0 or vol < 15000 or turnover < 1.0:
        continue
    if not item.get("takeTrade"):
        continue
    
    badge = item.get("badge") or ""
    if any(n in badge for n in ("Routine", "Noise", "Untradeable", "Watch", "Already Moved", "Already Dumped")):
        continue

    day_move = float(item.get("dayMovePct") or 0.0)
    post_move = float(item.get("postNewsMovePct") or 0.0)
    
    # STRICT OVER-MOVED GATE: Disqualify any stock with move >= 4.0% or <= -3.8%
    if abs(day_move) >= 4.0 or abs(post_move) >= 4.0:
        continue

    conf = float(item.get("confidence") or 85)
    category = item.get("category") or "MARKET_NEWS"

    # Actionable freshness score:
    pocket_bonus = 20.0 if (0.1 <= abs(day_move) <= 3.0) else 5.0
    cat_bonus = 25.0 if category in ("MAJOR_ORDER_WIN", "STRATEGIC_MA", "DIVIDEND_DECLARATION", "DIVIDEND_CAPITAL", "CYBER_SECURITY_BREACH", "REGULATORY_INVESTIGATION") else 5.0
    is_pre = item.get("isPreMarket", False)
    freshness_bonus = 15.0 if not is_pre else 0.0

    score = conf + pocket_bonus + cat_bonus + freshness_bonus + min(turnover / 50.0, 5.0)
    
    c = dict(item)
    c["actionableScore"] = round(score, 2)
    candidates.append(c)

by_sym = {}
for c in candidates:
    s = c["symbol"]
    if s not in by_sym or c["actionableScore"] > by_sym[s]["actionableScore"]:
        by_sym[s] = c

sorted_candidates = sorted(by_sym.values(), key=lambda x: x["actionableScore"], reverse=True)

# Select strictly 5 with max 2 per category to guarantee broad diversity
top5 = []
cat_counts = {}

for c in sorted_candidates:
    cat = c.get("category", "MARKET_NEWS")
    if cat_counts.get(cat, 0) >= 2:
        continue
    cat_counts[cat] = cat_counts.get(cat, 0) + 1
    top5.append(c)
    if len(top5) >= 5:
        break

# Backfill if needed
if len(top5) < 5:
    for c in sorted_candidates:
        if c not in top5:
            top5.append(c)
            if len(top5) >= 5:
                break

print(f"Selected {len(top5)} Actionable Catalysts (DIVERSE & FRESH):")
for i, c in enumerate(top5, 1):
    print(f" {i}. [{c.get('category')}] {c.get('symbol')} ({c.get('badge')}) | LTP: ₹{c.get('ltp')} (Move: {c.get('dayMovePct'):+.2f}%) | Turnover: ₹{c.get('turnoverCr')} Cr | {c.get('title')[:65]}")
