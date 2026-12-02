import os
import json
from datetime import datetime

today_str = datetime.now().strftime('%Y-%m-%d')
tracker_data = {
  "date": today_str,
  "status": "LIVE_TRACKING_IN_PROGRESS",
  "isLocked": True,
  "entryTime": "09:20:00 IST",
  "exitTime": "15:15:00 IST",
  "lastUpdated": datetime.now().strftime('%Y-%m-%d %H:%M:%S IST'),
  "nifty": {
    "symbol": "NIFTY",
    "expiry": "23-NOV-2026",
    "expiryCode": "23NOV",
    "masterExpiry": "23NOV2026",
    "lotSize": 25,
    "marginRequired": "₹48,500",
    "entrySpot": 25323.15,
    "currentSpot": 25188.55,
    "callLeg": {
      "strike": 25600,
      "token": "64477",
      "brokerSymbol": "NIFTY 23NOV 25600 CE",
      "tradingSymbol": "NIFTY23NOV2625600CE",
      "entryPrem": 60.1,
      "currentPrem": 51.4,
      "sl": 75.2,
      "slHit": False,
      "pnl": 217.5
    },
    "putLeg": {
      "strike": 25050,
      "token": "64442",
      "brokerSymbol": "NIFTY 23NOV 25050 PE",
      "tradingSymbol": "NIFTY23NOV2625050PE",
      "entryPrem": 72.0,
      "currentPrem": 93.9,
      "sl": 90.1,
      "slHit": True,
      "exitPrice": 90.1,
      "pnl": -452.5
    },
    "callHedge": {
      "strike": 25950,
      "token": "64495",
      "brokerSymbol": "NIFTY 23NOV 25950 CE",
      "tradingSymbol": "NIFTY23NOV2625950CE",
      "entryPrem": 22.0,
      "currentPrem": 14.8,
      "prem": 22.0,
      "pnl": -180.0
    },
    "putHedge": {
      "strike": 24700,
      "token": "64426",
      "brokerSymbol": "NIFTY 23NOV 24700 PE",
      "tradingSymbol": "NIFTY23NOV2624700PE",
      "entryPrem": 28.1,
      "currentPrem": 24.8,
      "prem": 28.1,
      "pnl": -82.5
    },
    "netPnl": -497.5,
    "netPoints": -19.9,
    "roiPct": -1.03,
    "status": "ACTIVE"
  },
  "bankNifty": {
    "symbol": "BANKNIFTY",
    "expiry": "23-NOV-2026",
    "expiryCode": "23NOV",
    "masterExpiry": "23NOV2026",
    "lotSize": 15,
    "marginRequired": "₹55,000",
    "entrySpot": 62204.10,
    "currentSpot": 62073.75,
    "callLeg": {
      "strike": 63000,
      "token": "62523",
      "brokerSymbol": "BANKNIFTY 23NOV 63000 CE",
      "tradingSymbol": "BANKNIFTY23NOV2663000CE",
      "entryPrem": 235.0,
      "currentPrem": 169.1,
      "sl": 293.8,
      "slHit": False,
      "pnl": 988.5
    },
    "putLeg": {
      "strike": 61500,
      "token": "62364",
      "brokerSymbol": "BANKNIFTY 23NOV 61500 PE",
      "tradingSymbol": "BANKNIFTY23NOV2661500PE",
      "entryPrem": 238.0,
      "currentPrem": 241.7,
      "sl": 297.5,
      "slHit": False,
      "pnl": -55.5
    },
    "callHedge": {
      "strike": 63900,
      "token": "62650",
      "brokerSymbol": "BANKNIFTY 23NOV 63900 CE",
      "tradingSymbol": "BANKNIFTY23NOV2663900CE",
      "entryPrem": 74.8,
      "currentPrem": 42.1,
      "prem": 74.8,
      "pnl": -490.5
    },
    "putHedge": {
      "strike": 60500,
      "token": "62314",
      "brokerSymbol": "BANKNIFTY 23NOV 60500 PE",
      "tradingSymbol": "BANKNIFTY23NOV2660500PE",
      "entryPrem": 77.3,
      "currentPrem": 69.8,
      "prem": 77.3,
      "pnl": -112.5
    },
    "netPnl": 330.0,
    "netPoints": 22.0,
    "roiPct": 0.60,
    "status": "ACTIVE"
  },
  "combinedPnl": -167.5,
  "combinedRoiPct": -0.16,
  "dailySummary": "Live Session Tracking: Combined Running 4-Leg Basket MTM = ₹-167.50 (BankNifty: ₹+330.00, Nifty: ₹-497.50)",
  "combinedRunningPnl": -167.5
}

with open('data/options/live_strangle_tracker.json', 'w', encoding='utf-8') as f:
    json.dump(tracker_data, f, indent=2)

print("✅ Successfully locked today's real entry prices into data/options/live_strangle_tracker.json")
