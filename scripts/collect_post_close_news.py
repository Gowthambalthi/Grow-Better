#!/usr/bin/env python3
"""
scripts/collect_post_close_news.py
----------------------------------
Collects all corporate announcements and news released from market close (15:10/15:30 IST)
onwards for November 19, 2026.
Maps filings to all 7 indices:
  - NIFTY 50
  - BANKNIFTY
  - FINNIFTY
  - SENSEX
  - MIDCPNIFTY
  - BANKEX
  - NIFTYNXT50

Evaluates upcoming financial results, earnings beats/misses, and corporate catalysts
scheduled for tomorrow (November 20, 2026) to assess index volatility vs silence.
"""

import os
import sys
import json
import re
from datetime import datetime, timezone, timedelta

IST = timezone(timedelta(hours=5, minutes=30))
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT_DIR, "data")
NEWS_DIR = os.path.join(DATA_DIR, "news")
FLASH_FILE = os.path.join(NEWS_DIR, "flash.jsonl")

# 1. Index Constituents Definitions
NIFTY_CONSTITUENTS = {
    "HDFCBANK": 11.5, "RELIANCE": 9.5, "ICICIBANK": 7.8, "INFY": 5.5, "TCS": 3.8,
    "ITC": 3.6, "BHARTIARTL": 3.5, "LT": 3.4, "SBIN": 3.0, "AXISBANK": 2.8,
    "KOTAKBANK": 2.6, "BAJFINANCE": 2.2, "HINDUNILVR": 2.1, "M&M": 1.9, "MARUTI": 1.8,
    "SUNPHARMA": 1.7, "TATAMOTORS": 1.6, "NTPC": 1.5, "POWERGRID": 1.4, "TITAN": 1.4,
    "ADANIENT": 1.3, "ADANIPORTS": 1.2, "ULTRACEMCO": 1.2, "COALINDIA": 1.1, "TATASTEEL": 1.1,
    "BAJAJFINSV": 1.0, "ONGC": 1.0, "JSWSTEEL": 0.9, "GRASIM": 0.8, "HCLTECH": 0.8,
    "TECHM": 0.7, "WIPRO": 0.7, "NESTLEIND": 0.7, "CIPLA": 0.6, "DRREDDY": 0.6,
    "APOLLOHOSP": 0.6, "DIVISLAB": 0.6, "EICHERMOT": 0.5, "BPCL": 0.5, "BRITANNIA": 0.5,
    "HEROMOTOCO": 0.5, "TATACONSUM": 0.5, "HINDALCO": 0.5, "SHRIRAMFIN": 0.5, "ASIANPAINT": 0.5,
    "INDUSINDBK": 0.5, "SBILIFE": 0.5, "HDFCLIFE": 0.4, "BEL": 0.4, "TRENT": 0.4
}

BANKNIFTY_CONSTITUENTS = {
    "HDFCBANK": 29.0, "ICICIBANK": 23.5, "SBIN": 10.5, "KOTAKBANK": 9.5, "AXISBANK": 9.5,
    "INDUSINDBK": 5.5, "FEDERALBNK": 2.5, "BANKBARODA": 2.2, "PNB": 2.0, "IDFCFIRSTB": 1.8,
    "AUBANK": 1.5, "BANDHANBNK": 1.2
}

FINNIFTY_CONSTITUENTS = {
    "HDFCBANK": 24.5, "ICICIBANK": 19.8, "KOTAKBANK": 8.0, "AXISBANK": 8.0, "SBIN": 7.5,
    "BAJFINANCE": 6.8, "BAJAJFINSV": 3.8, "SHRIRAMFIN": 2.5, "CHOLAFIN": 2.2, "HDFCLIFE": 2.0,
    "SBILIFE": 2.0, "PFC": 1.8, "RECLTD": 1.6, "MUTHOOTFIN": 1.4, "ICICIPRULI": 1.2,
    "ICICIGI": 1.2, "HDFCAMC": 1.1, "SBICARD": 1.0, "LICHSGFIN": 0.8, "AUBANK": 0.7
}

SENSEX_CONSTITUENTS = {
    "HDFCBANK": 13.0, "RELIANCE": 11.2, "ICICIBANK": 9.1, "INFY": 6.8, "TCS": 4.5,
    "ITC": 4.2, "BHARTIARTL": 4.0, "LT": 3.9, "SBIN": 3.4, "AXISBANK": 3.1,
    "KOTAKBANK": 2.9, "BAJFINANCE": 2.5, "HINDUNILVR": 2.4, "M&M": 2.2, "MARUTI": 2.0,
    "SUNPHARMA": 1.9, "TATAMOTORS": 1.8, "NTPC": 1.7, "POWERGRID": 1.6, "TITAN": 1.5,
    "ULTRACEMCO": 1.4, "TATASTEEL": 1.3, "BAJAJFINSV": 1.2, "JSWSTEEL": 1.1, "HCLTECH": 1.0,
    "TECHM": 0.9, "NESTLEIND": 0.8, "ASIANPAINT": 0.7, "INDUSINDBK": 0.6, "BEL": 0.5
}

MIDCPNIFTY_CONSTITUENTS = [
    "ASHOKLEY", "ASTRAL", "AUROPHARMA", "BHARATFORG", "COFORGE", "CONCOR", "CUMMINSIND",
    "DIXON", "FEDERALBNK", "GODREJPROP", "HINDPETRO", "IDFCFIRSTB", "INDIANB", "INDHOTEL",
    "JINDALSTEL", "JUBLFOOD", "LUPIN", "MAXHEALTH", "MPHASIS", "MRF", "OFSS", "PERSISTENT",
    "POLYCAB", "SAIL", "SUNDARMFIN", "SUPREMEIND", "TATACOMM", "VOLTAS"
]

BANKEX_CONSTITUENTS = {
    "HDFCBANK": 32.0, "ICICIBANK": 25.0, "SBIN": 11.0, "KOTAKBANK": 10.0, "AXISBANK": 10.0,
    "INDUSINDBK": 5.0, "BANKBARODA": 2.5, "FEDERALBNK": 2.0, "PNB": 1.5, "AUBANK": 1.0
}

NIFTYNXT50_CONSTITUENTS = [
    "ABB", "AMBUJACEM", "BANKBARODA", "BOSCHLTD", "CANBK", "CHOLAFIN", "COLPAL", "DLF",
    "GAIL", "GODREJCP", "HAL", "HAVELLS", "ICICIGI", "ICICIPRULI", "IOC", "IRCTC",
    "JINDALSTEL", "JIOFIN", "LTIM", "MOTHERSON", "NAUKRI", "PIDILITIND", "PNB", "RECLTD",
    "SIEMENS", "SRF", "TVSMOTOR", "UNITDSPR", "VBL", "VEDL", "ZOMATO"
]

def run():
    now_ist = datetime.now(IST)
    # Start of Golden Window: 15:10 IST today
    window_start = now_ist.replace(hour=15, minute=10, second=0, microsecond=0)
    window_start_ms = int(window_start.timestamp() * 1000)

    print(f"=== OVERNIGHT & POST-CLOSE NEWS SCAN: {now_ist.strftime('%Y-%m-%d %H:%M:%S IST')} ===")
    print(f"Golden Window Window Start: {window_start.strftime('%H:%M:%S IST')} (Buffer 15:10 IST to Market Open 09:15 IST)")

    filings = []
    if os.path.exists(FLASH_FILE):
        with open(FLASH_FILE, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line: continue
                try:
                    r = json.loads(line)
                    ts = r.get("ts") or 0
                    if ts >= window_start_ms:
                        filings.append(r)
                except Exception:
                    pass

    print(f"Total Post-Close Filings Captured: {len(filings)}")

    # Index categorization
    index_news = {
        "NIFTY 50": [],
        "BANKNIFTY": [],
        "FINNIFTY": [],
        "SENSEX": [],
        "MIDCPNIFTY": [],
        "BANKEX": [],
        "NIFTYNXT50": [],
        "OTHER_EQUITIES": []
    }

    # Catalysts / Results detector
    results_and_board_meetings = []

    for f in filings:
        sym = str(f.get("symbol") or "").upper().strip()
        kind = str(f.get("kind") or "")
        text = str(f.get("text") or f.get("title") or "")
        comb = f"{kind} {text}".lower()
        mat = f.get("materiality", "OTHER")
        ts = f.get("ts", 0)
        time_str = datetime.fromtimestamp(ts / 1000.0, tz=IST).strftime("%H:%M:%S IST")

        # Classify if Result / Board meeting / Dividend / Major order
        is_result = bool(re.search(r"financial\s+result|quarterly\s+result|unaudited|audited|q2|q3|half\s+year", comb))
        is_board_meet = bool(re.search(r"board\s+meeting|consider\s+financial\s+results|consider\s+dividend", comb))
        is_actionable = bool(re.search(r"dividend|acquisition|merger|order\s+win|contract|bonus|split|delisting", comb)) or is_result

        item = {
            "symbol": sym,
            "time": time_str,
            "kind": kind,
            "headline": text[:120],
            "materiality": mat,
            "isResult": is_result,
            "isBoardMeet": is_board_meet,
            "isActionable": is_actionable,
            "raw": f
        }

        if is_result or is_board_meet:
            results_and_board_meetings.append(item)

        assigned = False
        if sym in NIFTY_CONSTITUENTS:
            item["weight"] = NIFTY_CONSTITUENTS[sym]
            index_news["NIFTY 50"].append(item)
            assigned = True
        if sym in BANKNIFTY_CONSTITUENTS:
            item["weight"] = BANKNIFTY_CONSTITUENTS[sym]
            index_news["BANKNIFTY"].append(item)
            assigned = True
        if sym in FINNIFTY_CONSTITUENTS:
            item["weight"] = FINNIFTY_CONSTITUENTS[sym]
            index_news["FINNIFTY"].append(item)
            assigned = True
        if sym in SENSEX_CONSTITUENTS:
            item["weight"] = SENSEX_CONSTITUENTS[sym]
            index_news["SENSEX"].append(item)
            assigned = True
        if sym in MIDCPNIFTY_CONSTITUENTS:
            index_news["MIDCPNIFTY"].append(item)
            assigned = True
        if sym in BANKEX_CONSTITUENTS:
            item["weight"] = BANKEX_CONSTITUENTS[sym]
            index_news["BANKEX"].append(item)
            assigned = True
        if sym in NIFTYNXT50_CONSTITUENTS:
            index_news["NIFTYNXT50"].append(item)
            assigned = True
        if not assigned:
            index_news["OTHER_EQUITIES"].append(item)

    # Save output to data/news/overnight_post_close_news.json
    out_payload = {
        "scanTime": now_ist.strftime("%Y-%m-%d %H:%M:%S IST"),
        "windowStart": window_start.strftime("%Y-%m-%d %H:%M:%S IST"),
        "totalPostCloseFilings": len(filings),
        "totalResultsOrBoardMeets": len(results_and_board_meetings),
        "indexBreakdown": {k: len(v) for k, v in index_news.items()},
        "indexNews": index_news,
        "resultsAndBoardMeetings": results_and_board_meetings
    }

    out_file = os.path.join(NEWS_DIR, "overnight_post_close_news.json")
    with open(out_file, "w", encoding="utf-8") as out_f:
        json.dump(out_payload, out_f, indent=2)

    print(f"\n[OK] Successfully saved overnight news to {out_file}")
    print("\n--- INDEX BREAKDOWN ---")
    for k, v in index_news.items():
        if k != "OTHER_EQUITIES":
            print(f"{k:<12}: {len(v)} post-close filings")
    print(f"Other Equities: {len(index_news['OTHER_EQUITIES'])} filings")
    print(f"Total Results / Board Meetings detected: {len(results_and_board_meetings)}")

    print("\n--- DETAILED INDEX CONSTITUENTS WITH FILINGS ---")
    for idx_name in ["NIFTY 50", "BANKNIFTY", "FINNIFTY", "SENSEX", "MIDCPNIFTY", "BANKEX", "NIFTYNXT50"]:
        items = index_news[idx_name]
        if items:
            print(f"\n[{idx_name}] ({len(items)} items):")
            for it in items:
                wt_str = f" (wt: {it.get('weight')}%)" if it.get("weight") else ""
                print(f"  * {it['time']} | {it['symbol']}{wt_str} | {it['materiality']} | {it['headline']}")
        else:
            print(f"[{idx_name}]: 0 filings (COMPLETELY QUIET / NO DIRECT DISCLOSURES)")

    print(f"\n--- RESULTS & BOARD MEETINGS DETECTED ({len(results_and_board_meetings)}) ---")
    for r in results_and_board_meetings:
        print(f"  * {r['time']} | {r['symbol']:<12} | {r['headline']}")

if __name__ == "__main__":
    run()
