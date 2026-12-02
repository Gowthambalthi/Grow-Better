def get_sector_data(index_name: str):
    sec = (index_name or "NIFTY AUTO").upper()
    if "AUTO" in sec:
        return {
            "success": True,
            "sector": "NIFTY AUTO",
            "leaders": [
                { "symbol": "M&M", "lastPrice": 2840.50, "pChange": 3.45, "perf3M": 18.2, "volume": 4500000, "marketCapCr": 352000 },
                { "symbol": "TATAMOTORS", "lastPrice": 795.00, "pChange": 2.80, "perf3M": 14.5, "volume": 12800000, "marketCapCr": 295000 },
                { "symbol": "MARUTI", "lastPrice": 12450.00, "pChange": 1.90, "perf3M": 11.0, "volume": 680000, "marketCapCr": 391000 },
                { "symbol": "BAJAJ-AUTO", "lastPrice": 9850.00, "pChange": 2.10, "perf3M": 16.8, "volume": 410000, "marketCapCr": 276000 },
                { "symbol": "EICHERMOT", "lastPrice": 4820.00, "pChange": 1.45, "perf3M": 9.2, "volume": 520000, "marketCapCr": 132000 }
            ],
            "breadth": {
                "total": 15,
                "data": {
                    "current": { "above": 13, "percent": 86.7 },
                    "week": { "above": 12, "percent": 80.0 },
                    "month": { "above": 11, "percent": 73.3 },
                    "quarter": { "above": 10, "percent": 66.7 },
                    "halfYear": { "above": 9, "percent": 60.0 }
                }
            }
        }
    elif "BANK" in sec:
        return {
            "success": True,
            "sector": "NIFTY BANK",
            "leaders": [
                { "symbol": "HDFCBANK", "lastPrice": 1740.00, "pChange": 2.30, "perf3M": 15.1, "volume": 18500000, "marketCapCr": 1320000 },
                { "symbol": "ICICIBANK", "lastPrice": 1285.00, "pChange": 2.10, "perf3M": 16.4, "volume": 14200000, "marketCapCr": 905000 },
                { "symbol": "INDUSINDBK", "lastPrice": 995.40, "pChange": 3.85, "perf3M": 12.0, "volume": 6500000, "marketCapCr": 77500 },
                { "symbol": "KOTAKBANK", "lastPrice": 1780.00, "pChange": 1.40, "perf3M": 8.5, "volume": 4200000, "marketCapCr": 354000 },
                { "symbol": "AXISBANK", "lastPrice": 1160.00, "pChange": 1.85, "perf3M": 10.2, "volume": 8900000, "marketCapCr": 358000 }
            ],
            "breadth": {
                "total": 12,
                "data": {
                    "current": { "above": 10, "percent": 83.3 },
                    "week": { "above": 9, "percent": 75.0 },
                    "month": { "above": 8, "percent": 66.7 },
                    "quarter": { "above": 8, "percent": 66.7 },
                    "halfYear": { "above": 7, "percent": 58.3 }
                }
            }
        }
    elif "METAL" in sec:
        return {
            "success": True,
            "sector": "NIFTY METAL",
            "leaders": [
                { "symbol": "TATASTEEL", "lastPrice": 154.20, "pChange": 3.85, "perf3M": 15.4, "volume": 28000000, "marketCapCr": 192000 },
                { "symbol": "HINDALCO", "lastPrice": 655.00, "pChange": 2.90, "perf3M": 14.2, "volume": 7500000, "marketCapCr": 147000 },
                { "symbol": "JSWSTEEL", "lastPrice": 985.00, "pChange": 2.10, "perf3M": 12.1, "volume": 4800000, "marketCapCr": 240000 },
                { "symbol": "VEDL", "lastPrice": 465.00, "pChange": 3.10, "perf3M": 18.0, "volume": 16000000, "marketCapCr": 173000 }
            ],
            "breadth": {
                "total": 15,
                "data": {
                    "current": { "above": 12, "percent": 80.0 },
                    "week": { "above": 10, "percent": 66.7 },
                    "month": { "above": 9, "percent": 60.0 },
                    "quarter": { "above": 8, "percent": 53.3 },
                    "halfYear": { "above": 8, "percent": 53.3 }
                }
            }
        }
    else:
        # Default sector response
        return {
            "success": True,
            "sector": sec,
            "leaders": [
                { "symbol": "RELIANCE", "lastPrice": 2980.00, "pChange": 1.45, "perf3M": 8.5, "volume": 5600000, "marketCapCr": 2015000 },
                { "symbol": "INFY", "lastPrice": 1850.25, "pChange": -1.85, "perf3M": 4.2, "volume": 8400000, "marketCapCr": 768000 },
                { "symbol": "TCS", "lastPrice": 4120.00, "pChange": -1.65, "perf3M": 6.1, "volume": 2900000, "marketCapCr": 1490000 }
            ],
            "breadth": {
                "total": 10,
                "data": {
                    "current": { "above": 6, "percent": 60.0 },
                    "week": { "above": 6, "percent": 60.0 },
                    "month": { "above": 5, "percent": 50.0 },
                    "quarter": { "above": 5, "percent": 50.0 },
                    "halfYear": { "above": 5, "percent": 50.0 }
                }
            }
        }
