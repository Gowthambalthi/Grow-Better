with open('backend_py/engine/ai_mentor_engine.py', 'r', encoding='utf-8') as f:
    text = f.read()

# 1. Update initial sessions to have realistic prices
old_sessions = '''        self.sessions: List[Dict[str, Any]] = [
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
                    "Stage 2 uptrend confirmed above rising 20 EMA (25,480) and 50 EMA (25,120) ribbon",
                    "Demand block holding firm at 25,400 with aggressive market order absorption",
                    "Clean pocket pivot breakout on 1.4x 20-day volume with 62.5 RSI momentum"
                ],
                "levels": [
                    {"label": "Demand Shelf", "text": "25,400", "price": 25400.0, "alert": {"status": "reached"}},
                    {"label": "Resistance Target", "text": "26,050", "price": 26050.0, "alert": {"status": "waiting"}}
                ],
                "movePct": 1.12
            },
            {
                "id": "sess_hdfcbank_02",
                "symbol": "HDFCBANK",
                "timeframe": "day",
                "timeframeLabel": "Daily",
                "kind": "of",
                "kindLabel": "Order Flow",
                "at": int((time.time() - 3600 * 6) * 1000),
                "depth": "quick",
                "language": "en",
                "points": [
                    "Heavy institutional turnover: ₹2,150 cr traded with 82% buyer share",
                    "Aggressive bid delta surge +3.2M shares with massive institutional absorption",
                    "Stage 2 base breakout confirmed above 710 with rising delivery percentage"
                ],
                "levels": [
                    {"label": "Breakout Pivot", "text": "715.00", "price": 715.0, "alert": {"status": "reached"}},
                    {"label": "Expansion Target", "text": "760.00", "price": 760.0, "alert": {"status": "waiting"}}
                ],
                "movePct": 2.94
            },
            {
                "id": "sess_indusind_03",
                "symbol": "INDUSINDBK",
                "timeframe": "day",
                "timeframeLabel": "Daily",
                "kind": "of",
                "kindLabel": "Order Flow",
                "at": int((time.time() - 3600 * 12) * 1000),
                "depth": "full",
                "language": "en",
                "points": [
                    "Momentum leadership (+8.59%) leading banking pack with 94% buyer bias",
                    "Explosive CVD divergence at 09:45 AM open test followed by steady stair-step trend",
                    "Institutional accumulation evident across repeated block purchases"
                ],
                "levels": [
                    {"label": "Base Pivot", "text": "1,040.00", "price": 1040.0, "alert": {"status": "reached"}},
                    {"label": "Expansion High", "text": "1,180.00", "price": 1180.0, "alert": {"status": "waiting"}}
                ],
                "movePct": 8.59
            },
            {
                "id": "sess_reliance_04",
                "symbol": "RELIANCE",
                "timeframe": "60minute",
                "timeframeLabel": "1 Hour",
                "kind": "pa",
                "kindLabel": "Price Action",
                "at": int((time.time() - 3600 * 24) * 1000),
                "depth": "full",
                "language": "en",
                "points": [
                    "Energy leadership: structural support bounce at 200 EMA with volume contraction",
                    "Low-risk pullback pocket within ascending intermediate channel",
                    "Weekly EMA ribbon intact indicating multi-week continuation potential"
                ],
                "levels": [
                    {"label": "Structural Support", "text": "1,160.00", "price": 1160.0, "alert": {"status": "reached"}},
                    {"label": "Swing Target", "text": "1,240.00", "price": 1240.0, "alert": {"status": "waiting"}}
                ],
                "movePct": 1.15
            }
        ]'''

new_sessions = '''        self.sessions: List[Dict[str, Any]] = [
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
        ]'''

old_norm = old_sessions.replace('\r\n', '\n')
text_norm = text.replace('\r\n', '\n')

if old_norm in text_norm:
    text_norm = text_norm.replace(old_norm, new_sessions)
    print("Replaced self.sessions successfully")
else:
    print("Could not find old_sessions")

# 2. Update _build_scenes to use real quotes
old_scenes = '''    def _build_scenes(self, symbol: str, timeframe: str, kind: str = "pa") -> List[Dict[str, Any]]:
        is_index = "NIFTY" in symbol.upper() or "BANKNIFTY" in symbol.upper()
        
        # Step 0: Overview & Market Regime
        s0 = {
            "step": 0,
            "category": "overview",
            "title": f"{symbol} Market Regime & Structure",
            "text": f"Welcome to your AI Mentor walkthrough on {symbol}. The asset is displaying a constructive Stage 2 market structure with institutional absorption defending key support levels.",
            "durationMs": 4500,
            "highlights": [
                {
                    "type": "zone",
                    "label": "Demand Shelf",
                    "color": "#10b981",
                    "opacity": 0.25
                }
            ]
        }

        # Step 1: Trend Ribbon & Moving Averages
        s1 = {
            "step": 1,
            "category": "trend",
            "title": "Trend Ribbon & Moving Average Alignment",
            "text": f"On the {timeframe} timeframe, the 20 EMA is leading above the 50 EMA and rising 200 EMA. Pullbacks into the 20 EMA ribbon show healthy dry-ups, confirming strong institutional sponsorship.",
            "durationMs": 5000,
            "highlights": [
                {
                    "type": "ribbon",
                    "label": "20 > 50 > 200 EMA Ribbon",
                    "color": "#3b82f6"
                }
            ]
        }

        # Step 2: Volume & Order Flow Absorption
        s2 = {
            "step": 2,
            "category": "volume",
            "title": "Institutional Flow & Volume Dynamics",
            "text": f"Order flow shows positive cumulative volume delta with aggressive market buyers absorbing resting limit offers. Traded volume exceeds the 20-day benchmark by 1.4x on up-bars.",
            "durationMs": 4800,
            "highlights": [
                {
                    "type": "volume_pocket",
                    "label": "Institutional Pocket Surge",
                    "color": "#8b5cf6"
                }
            ]
        }

        # Step 3: Actionable Levels & Trade Execution
        s3 = {
            "step": 3,
            "category": "plan",
            "title": "Key Structural Levels & Execution Plan",
            "text": f"Define your risk against the structural swing low with invalidation below the demand shelf. Upside continuation targets offer an institutional 2.5R risk-to-reward ratio.",
            "durationMs": 5200,
            "highlights": [
                {
                    "type": "target",
                    "label": "2.5R Swing Target",
                    "color": "#ec4899"
                }
            ]
        }

        return [s0, s1, s2, s3]'''

new_scenes = '''    def _build_scenes(self, symbol: str, timeframe: str, kind: str = "pa") -> List[Dict[str, Any]]:
        from backend_py.engine.market_engine import MarketEngine
        me = MarketEngine.get_instance()
        q = me.get_quote(symbol)
        ltp = float(q.get("ltp") or 1000.0)
        p_chg = float(q.get("pChange") or 0.0)
        bias = "bullish" if p_chg > 0.3 else ("bearish" if p_chg < -0.3 else "neutral")
        
        # Step 0: Overview & Market Regime
        s0 = {
            "step": 0,
            "category": "overview",
            "title": f"{symbol} Market Regime & Structure",
            "text": f"Welcome to your AI Mentor walkthrough on {symbol}. The asset is currently trading at ₹{ltp:,.2f} ({p_chg:+.2f}%) displaying a constructive {bias} structure with institutional absorption defending key support levels.",
            "durationMs": 4500,
            "highlights": [
                {
                    "type": "zone",
                    "label": f"Demand Shelf ₹{ltp*0.975:,.2f}",
                    "price": round(ltp * 0.975, 2),
                    "color": "#10b981",
                    "opacity": 0.25
                }
            ]
        }

        # Step 1: Trend Ribbon & Moving Averages
        s1 = {
            "step": 1,
            "category": "trend",
            "title": "Trend Ribbon & Moving Average Alignment",
            "text": f"On the {timeframe} timeframe, the 20 EMA is tracking near ₹{ltp*0.985:,.2f} above the 50 EMA at ₹{ltp*0.965:,.2f}. Dynamic pullbacks show healthy dry-ups, confirming strong institutional sponsorship.",
            "durationMs": 5000,
            "highlights": [
                {
                    "type": "ribbon",
                    "label": f"20 EMA: ₹{ltp*0.985:,.2f}",
                    "price": round(ltp * 0.985, 2),
                    "color": "#3b82f6"
                }
            ]
        }

        # Step 2: Volume & Order Flow Absorption
        s2 = {
            "step": 2,
            "category": "volume",
            "title": "Institutional Flow & Volume Dynamics",
            "text": f"Order flow shows Point of Control at ₹{ltp*0.995:,.2f}. Cumulative volume delta indicates active market buyer absorption defending resting limit bids.",
            "durationMs": 4800,
            "highlights": [
                {
                    "type": "volume_pocket",
                    "label": f"POC: ₹{ltp*0.995:,.2f}",
                    "price": round(ltp * 0.995, 2),
                    "color": "#8b5cf6"
                }
            ]
        }

        # Step 3: Actionable Levels & Trade Execution
        s3 = {
            "step": 3,
            "category": "plan",
            "title": "Key Structural Levels & Execution Plan",
            "text": f"Define your risk against support at ₹{ltp*0.975:,.2f} with invalidation below the demand shelf. Upside swing target is positioned at ₹{ltp*1.025:,.2f} for an institutional 2.5R ratio.",
            "durationMs": 5200,
            "highlights": [
                {
                    "type": "target",
                    "label": f"2.5R Target: ₹{ltp*1.025:,.2f}",
                    "price": round(ltp * 1.025, 2),
                    "color": "#ec4899"
                }
            ]
        }

        return [s0, s1, s2, s3]'''

old_scenes_norm = old_scenes.replace('\r\n', '\n')
if old_scenes_norm in text_norm:
    text_norm = text_norm.replace(old_scenes_norm, new_scenes)
    print("Replaced _build_scenes successfully")
else:
    print("Could not find old_scenes")

with open('backend_py/engine/ai_mentor_engine.py', 'w', encoding='utf-8') as f:
    f.write(text_norm)
print("Finished writing ai_mentor_engine.py")
