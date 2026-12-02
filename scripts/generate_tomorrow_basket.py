"""
scripts/generate_tomorrow_basket.py
Generates tomorrow's executable Swing Orders Basket with:
- Multi-Timeframe High Targets (1Y / 52W High)
- 1H / 4H Structural Candle Stop Loss
- Exact position sizing for a calibrated risk (default Rs 10,000 per trade)
- Broker-importable CSV basket & JSON execution plan
"""

import json
import csv
import os

INPUT_JSON = "data/mtf_high_target_swings.json"
OUTPUT_JSON = "data/tomorrow_swing_orders.json"
OUTPUT_CSV = "data/tomorrow_swing_basket.csv"
RISK_PER_TRADE = 10000.0  # Rs 10,000 risk per trade

def generate_orders():
    with open(INPUT_JSON, "r") as f:
        data = json.load(f)

    candidates = data.get("candidates", [])

    # Curate the premier top setups:
    # Blend of high-conviction large caps and explosive midcaps
    primary_symbols = [
        "TCS", "INFY", "TATAELXSI", "PARAGMILK", 
        "LEMONTREE", "ITCHOTELS", "COHANCE", "MOBIKWIK"
    ]
    
    selected = []
    # Match symbols
    for s in primary_symbols:
        for c in candidates:
            if c["symbol"] == s:
                selected.append(c)
                break

    # If any not in primary, take top by RR
    if len(selected) < 8:
        for c in candidates:
            if c not in selected and len(selected) < 8:
                selected.append(c)

    order_plan = []
    csv_rows = []

    for c in selected:
        sym = c["symbol"]
        ltp = float(c["ltp"])
        sl = float(c["chosen_stop"])
        target = float(c["target_high"])
        risk_per_share = round(ltp - sl, 2)
        risk_pct = round(c["risk_pct"], 2)
        upside_pct = round(c["upside_pct"], 2)
        rr = round(c["rr"], 2)

        # Quantity sized strictly to risk Rs 10,000
        qty = int(RISK_PER_TRADE / risk_per_share) if risk_per_share > 0 else 1
        capital_req = round(qty * ltp, 2)
        upside_gain = round(qty * (target - ltp), 2)

        order_info = {
            "symbol": sym,
            "exchange": "NSE",
            "action": "BUY",
            "product": "CNC",
            "order_type": "LIMIT",
            "entry_range": [round(ltp * 0.997, 2), round(ltp * 1.005, 2)],
            "recommended_limit_price": ltp,
            "stop_loss_trigger": sl,
            "stop_loss_tf": c["stop_tf"],
            "target_limit": target,
            "target_thesis": c["target_thesis"],
            "risk_per_share": risk_per_share,
            "risk_pct": risk_pct,
            "upside_pct": upside_pct,
            "risk_to_reward": f"1:{rr}",
            "quantity": qty,
            "risk_budget": RISK_PER_TRADE,
            "capital_required": capital_req,
            "expected_profit_at_target": upside_gain,
            "hold_horizon": c["hold_horizon"],
            "trail_rule": "Exit on daily close below 20-day EMA after +12% advance"
        }
        order_plan.append(order_info)

        # Standard CSV format for broker basket import (Zerodha/AngelOne/Groww)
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
            "TargetPrice": target
        })

    # Save JSON
    with open(OUTPUT_JSON, "w") as f:
        json.dump({
            "generated_date": "2026-10-30",
            "execution_target_date": "Tomorrow Session",
            "risk_model_per_trade_inr": RISK_PER_TRADE,
            "total_orders": len(order_plan),
            "orders": order_plan
        }, f, indent=2)

    # Save CSV
    with open(OUTPUT_CSV, "w", newline="") as f:
        fieldnames = [
            "Instrument", "Exchange", "Segment", "OrderType", "TransactionType",
            "Product", "Quantity", "Price", "TriggerPrice", "StopLossPrice", "TargetPrice"
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(csv_rows)

    print(f"Generated {len(order_plan)} High-Target Swing Orders:")
    print(f"JSON: {OUTPUT_JSON}")
    print(f"CSV:  {OUTPUT_CSV}")
    print("\n" + "="*85)
    print(f"{'Symbol':<12} {'Qty':<6} {'LTP':<9} {'SL (Candle)':<12} {'Target (1Y)':<12} {'Risk(Rs)':<10} {'Gain(Rs)':<12} {'R:R':<8}")
    print("="*85)
    for o in order_plan:
        print(f"{o['symbol']:<12} {o['quantity']:<6} {o['recommended_limit_price']:<9.2f} {o['stop_loss_trigger']:<12.2f} {o['target_limit']:<12.2f} Rs {o['risk_budget']:<7.0f} Rs {o['expected_profit_at_target']:<9.0f} {o['risk_to_reward']:<8}")
    print("="*85)

if __name__ == '__main__':
    generate_orders()
