"""
scripts/export_live_basket.py
Export the live order basket for the Top 3 High-Expectancy Setups:
- MANINDS, SHILPAMED, KIRIINDUS, IGPL, APLAPOLLO
- Sized for Rs 10,000 Risk per trade
- Target 1: Book 50% at +8%, Move Stop Loss to Breakeven
- Target 2: Trail runner with 10 EMA
"""

import json
import csv

RISK_PER_TRADE = 10000.0

candidates = [
    {
        "symbol": "MANINDS",
        "action": "BUY",
        "ltp": 800.00,
        "sl": 768.80,
        "risk_pct": 3.90,
        "target_1": 864.00,
        "target_runner": 976.00,
        "momentum_40d": "+53.3%",
        "setup": "Qullamaggie 10/20 EMA Pullback Bounce"
    },
    {
        "symbol": "SHILPAMED",
        "action": "BUY",
        "ltp": 933.90,
        "sl": 897.75,
        "risk_pct": 3.87,
        "target_1": 1008.60,
        "target_runner": 1139.35,
        "momentum_40d": "+42.5%",
        "setup": "Qullamaggie 10/20 EMA Pullback Bounce"
    },
    {
        "symbol": "KIRIINDUS",
        "action": "BUY",
        "ltp": 522.00,
        "sl": 509.55,
        "risk_pct": 2.39,
        "target_1": 563.75,
        "target_runner": 636.85,
        "momentum_40d": "+28.2%",
        "setup": "Qullamaggie 10/20 EMA Pullback Bounce"
    },
    {
        "symbol": "IGPL",
        "action": "BUY",
        "ltp": 536.00,
        "sl": 513.80,
        "risk_pct": 4.14,
        "target_1": 578.90,
        "target_runner": 653.90,
        "momentum_40d": "+23.9%",
        "setup": "Qullamaggie 10/20 EMA Pullback Bounce"
    },
    {
        "symbol": "APLAPOLLO",
        "action": "BUY",
        "ltp": 2195.00,
        "sl": 2097.15,
        "risk_pct": 4.46,
        "target_1": 2370.60,
        "target_runner": 2677.90,
        "momentum_40d": "+16.5%",
        "setup": "Qullamaggie 10/20 EMA Pullback Bounce"
    }
]

orders = []
csv_rows = []

for c in candidates:
    sym = c['symbol']
    ltp = c['ltp']
    sl = c['sl']
    risk_per_share = round(ltp - sl, 2)
    qty = int(RISK_PER_TRADE / risk_per_share) if risk_per_share > 0 else 1
    capital = round(qty * ltp, 2)
    profit_t1 = round(qty * 0.5 * (c['target_1'] - ltp), 2)
    profit_runner = round(qty * 0.5 * (c['target_runner'] - ltp), 2)

    order_info = {
        "symbol": sym,
        "exchange": "NSE",
        "action": "BUY",
        "ltp": ltp,
        "sl": sl,
        "risk_pct": c['risk_pct'],
        "target_1": c['target_1'],
        "target_runner": c['target_runner'],
        "quantity": qty,
        "capital_required": capital,
        "risk_budget": RISK_PER_TRADE,
        "profit_at_target_1": profit_t1,
        "total_profit_at_runner": profit_t1 + profit_runner,
        "execution_rules": "Sell 50% at Target 1, move SL to Cost Price, trail runner with 10 EMA"
    }
    orders.append(order_info)

    csv_rows.append({
        "Instrument": sym,
        "Exchange": "NSE",
        "Segment": "EQ",
        "OrderType": "LIMIT",
        "TransactionType": "BUY",
        "Product": "CNC",
        "Quantity": qty,
        "Price": ltp,
        "TriggerPrice": 0,
        "StopLossPrice": sl,
        "TargetPrice": c['target_1']
    })

with open("data/live_swing_orders_top3.json", "w") as f:
    json.dump({'orders': orders}, f, indent=2)

with open("data/live_swing_basket_top3.csv", "w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=[
        "Instrument", "Exchange", "Segment", "OrderType", "TransactionType",
        "Product", "Quantity", "Price", "TriggerPrice", "StopLossPrice", "TargetPrice"
    ])
    writer.writeheader()
    writer.writerows(csv_rows)

print("Exported live swing basket:")
print(f"JSON: data/live_swing_orders_top3.json")
print(f"CSV:  data/live_swing_basket_top3.csv")
print("\n" + "=" * 90)
print(f"{'Symbol':<12} {'Qty':<6} {'LTP':<9} {'Stop Loss':<11} {'Target 1 (+8%)':<16} {'Capital':<12} {'Target 1 Gain'}")
print("=" * 90)
for o in orders:
    print(f"{o['symbol']:<12} {o['quantity']:<6} {o['ltp']:<9.2f} Rs {o['sl']:<8.2f} Rs {o['target_1']:<12.2f} Rs {o['capital_required']:<9.0f} +Rs {o['profit_at_target_1']:<8.0f}")
print("=" * 90)
