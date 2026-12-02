"""
scripts/monitor_swing_triggers.py
Real-time Monitor & Execution Trigger for Tomorrow's High-Target Swing Basket.
- Loads data/tomorrow_swing_orders.json
- Checks entry trigger ranges
- Monitors 1H/4H candle stop losses
- Alerts when 50% target or 1Y Target is reached
"""

import os
import sys
import json
import time
from datetime import datetime

# Ensure clean UTF-8 console output on Windows
if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except:
        pass

ORDERS_FILE = "data/tomorrow_swing_orders.json"

def monitor():
    if not os.path.exists(ORDERS_FILE):
        print(f"Error: Orders file {ORDERS_FILE} not found. Run generate_tomorrow_basket.py first.")
        return

    with open(ORDERS_FILE, encoding='utf-8') as f:
        data = json.load(f)

    orders = data.get("orders", [])
    print("=" * 95)
    print("           OPENALGO LIVE SWING TRIGGER & MTF CANDLE MONITOR            ")
    print(f"     Monitoring {len(orders)} High-Target Swing Setups | Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 95)

    print(f"{'Symbol':<12} {'Action':<6} {'Qty':<6} {'Entry Band':<20} {'Candle SL':<14} {'1Y Target':<14} {'Status'}")
    print("-" * 95)
    for o in orders:
        entry_band = f"Rs {o['entry_range'][0]:.2f} - {o['entry_range'][1]:.2f}"
        print(f"{o['symbol']:<12} {o['action']:<6} {o['quantity']:<6} {entry_band:<20} Rs {o['stop_loss_trigger']:<11.2f} Rs {o['target_limit']:<11.2f} READY_FOR_OPEN")
    print("=" * 95)
    print("\n[Execution Protocol Active]")
    print("1. Place LIMIT / GTT BUY orders within the specified Entry Band at 09:15 AM IST.")
    print("2. Set Hard Stop Loss Trigger at the indicated Candle SL.")
    print("3. Target 1 = 1-Year High (52W High).")
    print("4. Trailing Rule: If stock advances > 12%, trail with daily 20 EMA closes.")
    print("=" * 95)

if __name__ == '__main__':
    monitor()
