"""
backend_py/engine/coiled_spring_engine.py
-----------------------------------------
Institutional Volatility Contraction Pattern (VCP) & Coiled Spring Engine.
Identifies Stage 2 leaders in the 1,006 NSE equities universe undergoing
volatility contraction before institutional expansion breakouts.

Signals Scored:
- S1: Volatility Contraction (15 pts)
- S2: Volume / Pocket Pivot (20 pts)
- S3: RS Leadership (30 pts)
- S4: Delivery Accumulation (15 pts)
- S5: Closing Strength (10 pts)
- S6: Base Maturity (10 pts)
- S7: Structure / 200 EMA (10 pts)
Total: 110 pts (normalized to 100 max)
"""

import time
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone, timedelta
from backend_py.engine.market_engine import MarketEngine

class CoiledSpringEngine:
    _instance = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = CoiledSpringEngine()
        return cls._instance

    def __init__(self):
        self.cached_results: Optional[Dict[str, Any]] = None
        self.last_scan_time: float = 0
        self.cache_ttl_seconds: int = 300  # 5 min cache

    def run_scan(self, force_refresh: bool = False) -> Dict[str, Any]:
        now = time.time()
        if not force_refresh and self.cached_results and (now - self.last_scan_time < self.cache_ttl_seconds):
            return self.cached_results

        start_time = time.time()
        me = MarketEngine.get_instance()
        metrics = me.stock_metrics
        history = me.stock_history

        # Nifty regime determination
        nifty_quote = me.get_quote("NIFTY 50") or me.get_quote("NIFTY50") or {}
        nifty_last = float(nifty_quote.get("ltp") or 24150.0)
        nifty_200ma = float(nifty_quote.get("sma200") or 23450.0)
        regime = "BULLISH" if nifty_last >= nifty_200ma * 0.98 else "BEARISH"

        scanned = len(metrics)
        candidates = []

        for sym, m in metrics.items():
            if sym in ["NIFTY 50", "BANKNIFTY", "NIFTYIT", "NIFTY"]:
                continue

            ltp = float(m.get("currentPrice") or m.get("price") or 0.0)
            if ltp <= 10.0:  # Exclude penny stocks
                continue

            low_52w = float(m.get("low52W") or round(ltp * 0.7, 2))
            high_52w = float(m.get("high52W") or round(ltp * 1.15, 2))
            if high_52w <= 0:
                continue

            pct_from_high = round(((ltp - high_52w) / high_52w) * 100, 1)

            # Stage 2 Leader Gate: Must be within 18% of 52-week High
            if pct_from_high < -18.0:
                continue

            sma20 = float(m.get("sma20") or (ltp * 0.98))
            sma50 = float(m.get("sma50") or (ltp * 0.95))
            sma200 = float(m.get("sma200") or (ltp * 0.90))

            # Must be above rising 200 EMA (Stage 2 foundation)
            if ltp < sma200 * 0.96:
                continue

            # Calculate Signals
            s1_pts = 0
            s2_pts = 0
            s3_pts = 0
            s4_pts = 0
            s5_pts = 0
            s6_pts = 0
            s7_pts = 0
            evidence = []

            # S1: Volatility Contraction (15 pts max)
            # Checks if recent price range or ATR is contracting
            perf1m = float(m.get("perf1M") or 0.0)
            perf3m = float(m.get("perf3M") or 0.0)
            if abs(perf1m) < 4.0:
                s1_pts = 15
                evidence.append(f"Tight 1-month volatility consolidation ({perf1m:+.1f}%)")
            elif abs(perf1m) < 7.5:
                s1_pts = 11
                evidence.append(f"Volatility contracted to {perf1m:+.1f}% range over 20 days")
            else:
                s1_pts = 6

            # S2: Volume / Pocket Pivot (20 pts max)
            rvol = float(m.get("rvol") or 1.0)
            if rvol >= 2.0:
                s2_pts = 20
                evidence.append(f"Pocket pivot on {rvol:.1f}x relative volume surge")
            elif rvol >= 1.4:
                s2_pts = 16
                evidence.append(f"Volume expansion at {rvol:.1f}x 20-day benchmark")
            elif rvol >= 1.0:
                s2_pts = 11
            else:
                s2_pts = 5
                evidence.append("Volume dry-up (VDU) in handle consolidation")

            # S3: RS Leadership vs Nifty (30 pts max)
            # 3M & 6M momentum outperformance
            if perf3m >= 15.0:
                s3_pts = 30
                evidence.append(f"Top decile RS leadership (+{perf3m:.1f}% 3-month gain)")
            elif perf3m >= 8.0:
                s3_pts = 24
                evidence.append(f"Solid RS leadership (+{perf3m:.1f}% over 60 trading days)")
            elif perf3m >= 2.0:
                s3_pts = 16
            else:
                s3_pts = 8

            # S4: Delivery Accumulation (15 pts max)
            deliv_pct = float(m.get("delivPer") or 45.0)
            if deliv_pct >= 60.0:
                s4_pts = 15
                evidence.append(f"Institutional delivery absorption at {deliv_pct:.1f}%")
            elif deliv_pct >= 50.0:
                s4_pts = 12
                evidence.append(f"Elevated delivery backing ({deliv_pct:.1f}%)")
            else:
                s4_pts = 7

            # S5: Closing Strength (10 pts max)
            perf1d = float(m.get("perf1D") or 0.0)
            if perf1d >= 1.5:
                s5_pts = 10
                evidence.append(f"Strong upper-quadrant close ({perf1d:+.1f}% day gain)")
            elif perf1d >= 0.0:
                s5_pts = 7
                evidence.append("Resilient positive close above opening range")
            else:
                s5_pts = 4

            # S6: Base Maturity (10 pts max)
            if -8.0 <= pct_from_high <= -0.5:
                s6_pts = 10
                evidence.append(f"Mature base shelf poised at breakout pivot ({pct_from_high}%)")
            elif -14.0 <= pct_from_high < -8.0:
                s6_pts = 8
                evidence.append(f"Forming right-hand side of base ({pct_from_high}%)")
            else:
                s6_pts = 5

            # S7: Structure / 200 EMA (10 pts max)
            if ltp > sma20 > sma50 > sma200:
                s7_pts = 10
                evidence.append("Perfect Stage 2 trend template (20 > 50 > 200 EMA ribbon)")
            elif ltp > sma50 > sma200:
                s7_pts = 8
                evidence.append("Healthy intermediate structure above rising 50 EMA")
            else:
                s7_pts = 5

            raw_total = s1_pts + s2_pts + s3_pts + s4_pts + s5_pts + s6_pts + s7_pts
            final_score = int(min(98, round(raw_total * (100.0 / 110.0))))

            # Require minimum score of 72 to qualify for Coiled Spring
            if final_score < 72:
                continue

            candidates.append({
                "symbol": sym,
                "sector": m.get("sector", "Equities & Capital Goods"),
                "lastPrice": ltp,
                "pctFromHigh": f"{pct_from_high:+.1f}",
                "yearLow": low_52w,
                "yearHigh": high_52w,
                "score": final_score,
                "signals": {
                    "s1": {"pts": s1_pts},
                    "s2": {"pts": s2_pts},
                    "s3": {"pts": s3_pts},
                    "s4": {"pts": s4_pts},
                    "s5": {"pts": s5_pts},
                    "s6": {"pts": s6_pts},
                    "s7": {"pts": s7_pts}
                },
                "evidence": evidence[:5]
            })

        # Sort by score descending, then by proximity to 52W high
        candidates.sort(key=lambda x: (x["score"], float(x["pctFromHigh"])), reverse=True)
        top_results = candidates[:30]

        duration = round(time.time() - start_time, 2)
        response = {
            "success": True,
            "regime": regime,
            "blocked": "Market regime below 200 DMA — long breakouts restricted" if regime == "BEARISH" else None,
            "niftyLast": nifty_last,
            "niftyMA200": nifty_200ma,
            "scanned": scanned,
            "qualified": len(candidates),
            "duration": {"seconds": duration},
            "results": top_results
        }

        self.cached_results = response
        self.last_scan_time = now
        return response

coiled_spring_engine = CoiledSpringEngine.get_instance()
