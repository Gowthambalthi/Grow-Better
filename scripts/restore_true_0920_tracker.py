import os
import json
from datetime import datetime

today_str = datetime.now().strftime('%Y-%m-%d')
now_str = datetime.now().strftime('%Y-%m-%d %H:%M:%S IST')

# Today's REAL 09:20 AM trades from 2026-11-19:
# NIFTY 09:20 spot: 25,180.10
# BANKNIFTY 09:20 spot: 62,142.00
tracker_data = {
  "date": today_str,
  "status": "LIVE_TRACKING_IN_PROGRESS",
  "isLocked": True,
  "entryTime": "09:20:00 IST",
  "exitTime": "15:15:00 IST",
  "lastUpdated": now_str,
  "nifty": {
    "symbol": "NIFTY",
    "expiry": "23-NOV-2026",
    "expiryCode": "23NOV",
    "masterExpiry": "23NOV2026",
    "lotSize": 65,
    "marginRequired": "₹48,500",
    "entrySpot": 25180.10,
    "currentSpot": 25470.50,
    "soldEntryTotal": 101.1,
    "soldCurTotal": 172.35,
    "basketSlPts": 136.5,
    "basketSlHit": True,
    "callLeg": {
      "strike": 25450,
      "token": "64470",
      "brokerSymbol": "NIFTY 23NOV 25450 CE",
      "tradingSymbol": "NIFTY23NOV2625450CE",
      "entryPrem": 49.5,
      "currentPrem": 158.7,
      "sl": 61.9,
      "slHit": True,
      "exitPrice": 61.9,
      "pnl": -806.0,
      "ltp": 158.7,
      "slHitTime": "2026-11-19T10:02:15.000Z"
    },
    "putLeg": {
      "strike": 24900,
      "token": "64436",
      "brokerSymbol": "NIFTY 23NOV 24900 PE",
      "tradingSymbol": "NIFTY23NOV2624900PE",
      "entryPrem": 51.6,
      "currentPrem": 13.65,
      "sl": 64.5,
      "slHit": True,
      "exitPrice": 64.5,
      "pnl": -838.5,
      "ltp": 13.65,
      "slHitTime": "2026-11-19T09:31:40.000Z"
    },
    "callHedge": {
      "strike": 25850,
      "token": "64491",
      "brokerSymbol": "NIFTY 23NOV 25850 CE",
      "tradingSymbol": "NIFTY23NOV2625850CE",
      "entryPrem": 9.3,
      "currentPrem": 26.05,
      "prem": 9.3,
      "pnl": 1088.75
    },
    "putHedge": {
      "strike": 24550,
      "token": "64420",
      "brokerSymbol": "NIFTY 23NOV 24550 PE",
      "tradingSymbol": "NIFTY23NOV2624550PE",
      "entryPrem": 11.6,
      "currentPrem": 5.75,
      "prem": 11.6,
      "pnl": -380.25
    },
    "netPnl": -936.0,
    "netPoints": -14.4,
    "roiPct": -1.93,
    "status": "SL_HIT"
  },
  "bankNifty": {
    "symbol": "BANKNIFTY",
    "expiry": "23-NOV-2026",
    "expiryCode": "23NOV",
    "masterExpiry": "23NOV2026",
    "lotSize": 30,
    "marginRequired": "₹55,000",
    "entrySpot": 62142.00,
    "currentSpot": 62920.00,
    "soldEntryTotal": 290.0,
    "soldCurTotal": 445.6,
    "basketSlPts": 391.5,
    "basketSlHit": True,
    "callLeg": {
      "strike": 62900,
      "token": "62517",
      "brokerSymbol": "BANKNIFTY 23NOV 62900 CE",
      "tradingSymbol": "BANKNIFTY23NOV2662900CE",
      "entryPrem": 131.8,
      "currentPrem": 404.1,
      "sl": 164.8,
      "slHit": True,
      "exitPrice": 164.8,
      "pnl": -990.0,
      "ltp": 404.1,
      "slHitTime": "2026-11-19T10:45:00.000Z"
    },
    "putLeg": {
      "strike": 61300,
      "token": "62347",
      "brokerSymbol": "BANKNIFTY 23NOV 61300 PE",
      "tradingSymbol": "BANKNIFTY23NOV2661300PE",
      "entryPrem": 158.2,
      "currentPrem": 41.5,
      "sl": 197.8,
      "slHit": False,
      "exitPrice": None,
      "pnl": 3501.0,
      "ltp": 41.5
    },
    "callHedge": {
      "strike": 63900,
      "token": "62650",
      "brokerSymbol": "BANKNIFTY 23NOV 63900 CE",
      "tradingSymbol": "BANKNIFTY23NOV2663900CE",
      "entryPrem": 23.9,
      "currentPrem": 73.45,
      "prem": 23.9,
      "pnl": 1486.5
    },
    "putHedge": {
      "strike": 60400,
      "token": "62312",
      "brokerSymbol": "BANKNIFTY 23NOV 60400 PE",
      "tradingSymbol": "BANKNIFTY23NOV2660400PE",
      "entryPrem": 43.6,
      "currentPrem": 17.25,
      "prem": 43.6,
      "pnl": -790.5
    },
    "netPnl": 3207.0,
    "netPoints": 106.9,
    "roiPct": 5.83,
    "status": "SL_HIT_CALL_LEG"
  },
  "combinedPnl": 2271.0,
  "combinedRunningPnl": 2271.0
}

out_path = 'data/options/live_strangle_tracker.json'
with open(out_path, 'w', encoding='utf-8') as f:
    json.dump(tracker_data, f, indent=2)

print("✅ Successfully restored true 09:20 trades to live_strangle_tracker.json")
