with open('backend_py/engine/ai_mentor_engine.py', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('self.sessions: List[Dict[str, Any]] = [')
idx2 = text.find('    def get_sessions_data', idx)

new_sessions_block = '''self.sessions: List[Dict[str, Any]] = [
            {
                "id": "sess_nifty50_01",
                "symbol": "NIFTY 50",
                "timeframe": "day",
                "timeframeLabel": "Daily",
                "kind": "pa",
                "kindLabel": "Price Action",
                "at": int((time.time() - 3600 * 2) * 1000),
                "depth": "full",
                "language": "en",
                "points": [
                    "Stage 2 uptrend confirmed above rising 20 EMA (25,120) and 50 EMA (24,840) ribbon",
                    "Demand block holding firm at 24,950 with aggressive market order absorption",
                    "Clean pocket pivot breakout on 1.4x 20-day volume with 62.5 RSI momentum"
                ],
                "levels": [
                    {"label": "Demand Shelf", "text": "24,950.00", "price": 24950.0, "alert": {"status": "reached"}},
                    {"label": "Resistance Target", "text": "25,500.00", "price": 25500.0, "alert": {"status": "waiting"}}
                ],
                "movePct": -1.21
            },
            {
                "id": "sess_reliance_04",
                "symbol": "RELIANCE",
                "timeframe": "day",
                "timeframeLabel": "Daily",
                "kind": "of",
                "kindLabel": "Order Flow",
                "at": int((time.time() - 3600 * 4) * 1000),
                "depth": "full",
                "language": "en",
                "points": [
                    "Heavy institutional turnover: ₹2,079 cr traded with aggressive limit absorption at 1,335",
                    "Pullback into dynamic 20 EMA support zone with drying volume delta",
                    "Weekly EMA ribbon intact indicating multi-week continuation potential toward 1,420"
                ],
                "levels": [
                    {"label": "Structural Support", "text": "1,320.00", "price": 1320.0, "alert": {"status": "reached"}},
                    {"label": "Swing Target", "text": "1,410.00", "price": 1410.0, "alert": {"status": "waiting"}}
                ],
                "movePct": -1.92
            },
            {
                "id": "sess_tcs_02",
                "symbol": "TCS",
                "timeframe": "day",
                "timeframeLabel": "Daily",
                "kind": "pa",
                "kindLabel": "Price Action",
                "at": int((time.time() - 3600 * 8) * 1000),
                "depth": "full",
                "language": "en",
                "points": [
                    "IT leadership (+3.53%) with breakout above 2,420 base resistance",
                    "Aggressive bid delta surge +1.8M shares confirming strong institutional expansion",
                    "Stage 2 base breakout confirmed with rising delivery percentage above 58%"
                ],
                "levels": [
                    {"label": "Breakout Pivot", "text": "2,420.00", "price": 2420.0, "alert": {"status": "reached"}},
                    {"label": "Expansion Target", "text": "2,560.00", "price": 2560.0, "alert": {"status": "waiting"}}
                ],
                "movePct": 3.53
            },
            {
                "id": "sess_hdfcbank_03",
                "symbol": "HDFCBANK",
                "timeframe": "day",
                "timeframeLabel": "Daily",
                "kind": "of",
                "kindLabel": "Order Flow",
                "at": int((time.time() - 3600 * 12) * 1000),
                "depth": "quick",
                "language": "en",
                "points": [
                    "Banking pillar trading at ₹817.80 with sustained institutional absorption",
                    "Demand shelf anchored at 805 with low-volume tests",
                    "CVD indicates accumulation during morning session dips"
                ],
                "levels": [
                    {"label": "Demand Floor", "text": "805.00", "price": 805.0, "alert": {"status": "reached"}},
                    {"label": "Target 1", "text": "855.00", "price": 855.0, "alert": {"status": "waiting"}}
                ],
                "movePct": 0.75
            }
        ]

'''

text = text[:idx] + new_sessions_block + text[idx2:]
with open('backend_py/engine/ai_mentor_engine.py', 'w', encoding='utf-8') as f:
    f.write(text)
print("Replaced self.sessions in ai_mentor_engine.py successfully")
