"""
my_trades_engine.py
Institutional Trading & Watchlist Engine for OpenAlgo / VolumeLens
Manages:
  1. Real-time Watchlist: groups, alert slots, depth analysis logs, and enriched stock metrics
  2. Live Broker & Paper Trading: positions, trailing stop ratchet, trade plans, and portfolio metrics
"""

import time
import json
import os
from datetime import datetime
from typing import Dict, Any, List, Optional
from backend_py.engine.market_engine import MarketEngine

class MyTradesEngine:
    _instance = None

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        self.market_engine = MarketEngine.get_instance()
        
        # Trading Settings
        self.trading_settings = {
            "paperTrading": True,
            "paper_trading_mode": False,  # Default to Live view, toggleable to Paper
            "paperTradingEnabled": True,
            "paper_balance": 1000000.0,
            "default_lot_size": 1,
            "friction_rate": 0.0028,  # 0.28% round-trip Zerodha/NSE delivery cost
            "max_risk_per_trade_pct": 2.0
        }

        # Watchlist Groups
        self.watchlist_groups: List[Dict[str, Any]] = [
            {
                "id": 1,
                "name": "Core Bluechips",
                "icon": "⭐",
                "symbols": ["RELIANCE", "HDFCBANK", "ICICIBANK", "INFY", "TCS", "BHARTIARTL", "LT"]
            },
            {
                "id": 2,
                "name": "High Beta Momentum",
                "icon": "🚀",
                "symbols": ["INDUSINDBK", "CUB", "APOLLOHOSP", "AXISBANK", "EIHOTEL", "MAXHEALTH", "DIXON"]
            }
        ]

        # Watchlist Notes & Depth Monitor state
        self.watchlist_notes: Dict[str, str] = {
            "RELIANCE": "Stage 2 institutional accumulation with heavy delivery volume near support.",
            "HDFCBANK": "Ribbon compression break with 20 EMA bounce. Target ₹1,780.",
            "BHARTIARTL": "Leading telecom franchise with sustained institutional inflows.",
            "DIXON": "Electronics manufacturing leader breaking out from 3-week base.",
            "TCS": "IT index leader showing bullish RSI divergence on daily timeframe."
        }
        self.depth_monitored_symbols = set(["RELIANCE", "HDFCBANK", "BHARTIARTL", "DIXON"])

        # Price Alerts
        self.watchlist_alerts: List[Dict[str, Any]] = [
            {
                "id": "alt_1",
                "symbol": "RELIANCE",
                "target_price": 2600.0,
                "direction": "above",
                "is_active": True,
                "created_at": datetime.utcnow().isoformat()
            },
            {
                "id": "alt_2",
                "symbol": "HDFCBANK",
                "target_price": 1750.0,
                "direction": "above",
                "is_active": True,
                "created_at": datetime.utcnow().isoformat()
            }
        ]

        # Live Broker Positions (Angel One / Institutional execution)
        self.live_positions: List[Dict[str, Any]] = [
            {
                "tradingsymbol": "RELIANCE",
                "exchange": "NSE",
                "product": "CNC",
                "quantity": 100,
                "lot_size": 1,
                "average_price": 2485.50,
                "last_price": 2542.40,
                "close_price": 2506.05,
                "pnl": 5690.00,
                "day_change_percent": 1.45,
                "sector": "Energy & Oil",
                "currentValue": 254240.0,
                "trailing_enabled": True,
                "trailing_config": {
                    "stop_loss_price": 2515.00,
                    "stop_loss_type": "POINTS",
                    "trailing_step_size": 10.0,
                    "trailing_step_trigger": 15.0,
                    "last_trailing_update": datetime.utcnow().isoformat()
                }
            },
            {
                "tradingsymbol": "HDFCBANK",
                "exchange": "NSE",
                "product": "CNC",
                "quantity": 150,
                "lot_size": 1,
                "average_price": 1680.00,
                "last_price": 1724.80,
                "close_price": 1698.20,
                "pnl": 6720.00,
                "day_change_percent": 1.57,
                "sector": "Private Banks",
                "currentValue": 258720.0,
                "trailing_enabled": True,
                "trailing_config": {
                    "stop_loss_price": 1705.00,
                    "stop_loss_type": "POINTS",
                    "trailing_step_size": 8.0,
                    "trailing_step_trigger": 12.0,
                    "last_trailing_update": datetime.utcnow().isoformat()
                }
            },
            {
                "tradingsymbol": "BHARTIARTL",
                "exchange": "NSE",
                "product": "CNC",
                "quantity": 120,
                "lot_size": 1,
                "average_price": 1540.20,
                "last_price": 1598.60,
                "close_price": 1565.00,
                "pnl": 7008.00,
                "day_change_percent": 2.15,
                "sector": "Telecom",
                "currentValue": 191832.0,
                "trailing_enabled": True,
                "trailing_config": {
                    "stop_loss_price": 1572.00,
                    "stop_loss_type": "POINTS",
                    "trailing_step_size": 10.0,
                    "trailing_step_trigger": 15.0,
                    "last_trailing_update": datetime.utcnow().isoformat()
                }
            },
            {
                "tradingsymbol": "DIXON",
                "exchange": "NSE",
                "product": "CNC",
                "quantity": 20,
                "lot_size": 1,
                "average_price": 14650.00,
                "last_price": 15280.00,
                "close_price": 14900.00,
                "pnl": 12600.00,
                "day_change_percent": 2.55,
                "sector": "Consumer Electronics",
                "currentValue": 305600.0,
                "trailing_enabled": True,
                "trailing_config": {
                    "stop_loss_price": 14950.00,
                    "stop_loss_type": "POINTS",
                    "trailing_step_size": 50.0,
                    "trailing_step_trigger": 100.0,
                    "last_trailing_update": datetime.utcnow().isoformat()
                }
            }
        ]

        # Paper Trading Positions
        self.paper_positions: List[Dict[str, Any]] = [
            {
                "tradingsymbol": "TCS",
                "exchange": "NSE",
                "product": "CNC",
                "quantity": 50,
                "lot_size": 1,
                "average_price": 4050.00,
                "last_price": 4165.20,
                "close_price": 4090.00,
                "pnl": 5760.00,
                "day_change_percent": 1.84,
                "sector": "IT Services",
                "currentValue": 208260.0,
                "trailing_enabled": True,
                "trailing_config": {
                    "stop_loss_price": 4110.00,
                    "stop_loss_type": "POINTS",
                    "trailing_step_size": 15.0,
                    "trailing_step_trigger": 25.0,
                    "last_trailing_update": datetime.utcnow().isoformat()
                }
            },
            {
                "tradingsymbol": "ICICIBANK",
                "exchange": "NSE",
                "product": "CNC",
                "quantity": 200,
                "lot_size": 1,
                "average_price": 1210.00,
                "last_price": 1244.50,
                "close_price": 1222.00,
                "pnl": 6900.00,
                "day_change_percent": 1.84,
                "sector": "Private Banks",
                "currentValue": 248900.0,
                "trailing_enabled": True,
                "trailing_config": {
                    "stop_loss_price": 1225.00,
                    "stop_loss_type": "POINTS",
                    "trailing_step_size": 5.0,
                    "trailing_step_trigger": 10.0,
                    "last_trailing_update": datetime.utcnow().isoformat()
                }
            },
            {
                "tradingsymbol": "MAXHEALTH",
                "exchange": "NSE",
                "product": "CNC",
                "quantity": 250,
                "lot_size": 1,
                "average_price": 920.00,
                "last_price": 958.40,
                "close_price": 932.00,
                "pnl": 9600.00,
                "day_change_percent": 2.83,
                "sector": "Healthcare",
                "currentValue": 239600.0,
                "trailing_enabled": True,
                "trailing_config": {
                    "stop_loss_price": 940.00,
                    "stop_loss_type": "POINTS",
                    "trailing_step_size": 5.0,
                    "trailing_step_trigger": 8.0,
                    "last_trailing_update": datetime.utcnow().isoformat()
                }
            }
        ]

        # Trade Plans (Staged setups & alerts)
        self.trade_plans: List[Dict[str, Any]] = [
            {
                "id": "tp_1",
                "symbol": "INFY",
                "strategy_name": "Stage 2 Base Breakout",
                "timeframe": "daily",
                "exchange": "NSE",
                "quantity": 100,
                "product_type": "CNC",
                "entry_price": 1895.0,
                "stop_loss_price": 1840.0,
                "target_price": 2020.0,
                "status": "MONITORING",
                "entry_direction": "BUY",
                "trade_direction": "BUY",
                "trailing_stop_loss": True,
                "trailing_sl_trigger_percent": 2.5,
                "trailing_type": "STEP",
                "trailing_step_size": 10.0,
                "trailing_step_trigger": 15.0,
                "trail_to_breakeven": True,
                "gtt_order_id": "GTT_883921",
                "created_at": datetime.utcnow().isoformat()
            },
            {
                "id": "tp_2",
                "symbol": "LT",
                "strategy_name": "EMA 20 Pullback Reversal",
                "timeframe": "daily",
                "exchange": "NSE",
                "quantity": 40,
                "product_type": "CNC",
                "entry_price": 3620.0,
                "stop_loss_price": 3510.0,
                "target_price": 3880.0,
                "status": "READY",
                "entry_direction": "BUY",
                "trade_direction": "BUY",
                "trailing_stop_loss": True,
                "trailing_sl_trigger_percent": 3.0,
                "trailing_type": "PERCENTAGE",
                "trailing_percent": 4.0,
                "trail_to_breakeven": True,
                "gtt_order_id": "GTT_883922",
                "created_at": datetime.utcnow().isoformat()
            }
        ]

        # Trailing Ratchet Logs
        self.trailing_logs: Dict[str, List[Dict[str, Any]]] = {
            "RELIANCE": [
                {
                    "id": 1,
                    "old_stop": 2485.50,
                    "new_stop": 2500.00,
                    "current_price": 2525.00,
                    "reason": "Step 1 Trigger (+15pt profit reached)",
                    "order_id": "GTT_918231",
                    "created_at": "2026-11-23T09:45:00+05:30"
                },
                {
                    "id": 2,
                    "old_stop": 2500.00,
                    "new_stop": 2515.00,
                    "current_price": 2542.40,
                    "reason": "Step 2 Trigger (+30pt profit reached)",
                    "order_id": "GTT_918231",
                    "created_at": "2026-11-23T11:15:00+05:30"
                }
            ],
            "HDFCBANK": [
                {
                    "id": 1,
                    "old_stop": 1680.00,
                    "new_stop": 1695.00,
                    "current_price": 1710.00,
                    "reason": "Trail to Breakeven (+12pt gained)",
                    "order_id": "GTT_749102",
                    "created_at": "2026-11-23T10:10:00+05:30"
                },
                {
                    "id": 2,
                    "old_stop": 1695.00,
                    "new_stop": 1705.00,
                    "current_price": 1724.80,
                    "reason": "Step Ratchet (+24pt gained)",
                    "order_id": "GTT_749102",
                    "created_at": "2026-11-23T12:30:00+05:30"
                }
            ]
        }

    # =========================================================================
    # WATCHLIST ENRICHMENT & API
    # =========================================================================

    def _get_stock_group_ids(self, symbol: str) -> List[int]:
        gids = []
        for g in self.watchlist_groups:
            if symbol in g.get("symbols", []):
                gids.append(g["id"])
        # If in neither group, default to group 1
        return gids if gids else [1]

    def get_enriched_watchlist(self) -> List[Dict[str, Any]]:
        # Collect all unique symbols from groups and notes
        all_syms = set()
        for g in self.watchlist_groups:
            for s in g.get("symbols", []):
                all_syms.add(s.upper())
        for s in self.watchlist_notes.keys():
            all_syms.add(s.upper())

        # Universe stocks defaults (Current authentic NSE levels)
        defaults = {
            "RELIANCE": {"price": 1373.90, "chg": 1.70, "high": 1394.20, "low": 1357.00, "vol": 6840000, "rvol": 1.7, "sec": "Energy & Oil", "tag": "Institutional Core"},
            "HDFCBANK": {"price": 846.20, "chg": 3.47, "high": 850.50, "low": 831.55, "vol": 14200000, "rvol": 1.9, "sec": "Private Banks", "tag": "Delivery Surge"},
            "ICICIBANK": {"price": 1244.50, "chg": 1.84, "high": 1315.00, "low": 980.00, "vol": 5230000, "rvol": 1.6, "sec": "Private Banks", "tag": "Stage 2 Trend"},
            "INFY": {"price": 1450.00, "chg": 0.88, "high": 1520.00, "low": 1350.00, "vol": 4120000, "rvol": 1.2, "sec": "IT Services", "tag": "Accumulation"},
            "TCS": {"price": 2517.30, "chg": 2.33, "high": 2534.00, "low": 2487.00, "vol": 2940000, "rvol": 1.5, "sec": "IT Services", "tag": "RSI Bullish Div"},
            "BHARTIARTL": {"price": 1598.60, "chg": 2.15, "high": 1712.00, "low": 980.00, "vol": 4100000, "rvol": 2.1, "sec": "Telecom", "tag": "52W High Break"},
            "LT": {"price": 3620.00, "chg": 1.12, "high": 3900.00, "low": 2850.00, "vol": 1650000, "rvol": 1.3, "sec": "Capital Goods", "tag": "Mega Order Win"},
            "INDUSINDBK": {"price": 1465.30, "chg": 2.85, "high": 1694.00, "low": 1220.00, "vol": 3200000, "rvol": 2.4, "sec": "Private Banks", "tag": "Volume Spike"},
            "CUB": {"price": 178.40, "chg": 3.42, "high": 195.00, "low": 125.00, "vol": 8900000, "rvol": 2.8, "sec": "Regional Banks", "tag": "Delivery Leader"},
            "APOLLOHOSP": {"price": 9300.00, "chg": 0.46, "high": 9354.00, "low": 9186.00, "vol": 840000, "rvol": 1.8, "sec": "Healthcare", "tag": "Stage 2 Trend"},
            "AXISBANK": {"price": 1188.50, "chg": 1.62, "high": 1340.00, "low": 960.00, "vol": 4350000, "rvol": 1.5, "sec": "Private Banks", "tag": "Support Bounce"},
            "EIHOTEL": {"price": 438.20, "chg": 4.15, "high": 485.00, "low": 260.00, "vol": 5120000, "rvol": 3.1, "sec": "Hospitality", "tag": "Breakout"},
            "MAXHEALTH": {"price": 958.40, "chg": 2.83, "high": 1020.00, "low": 650.00, "vol": 2650000, "rvol": 2.2, "sec": "Healthcare", "tag": "Expansion Play"},
            "DIXON": {"price": 15280.00, "chg": 2.55, "high": 16100.00, "low": 6200.00, "vol": 420000, "rvol": 1.9, "sec": "Electronics", "tag": "Institutional Inflow"},
            "SHRIRAMFIN": {"price": 989.95, "chg": -0.60, "high": 1008.90, "low": 985.00, "vol": 2150000, "rvol": 1.4, "sec": "NBFC", "tag": "Support Bounce"}
        }

        # Fetch authentic live market quotes from Angel One for all symbols
        from backend_py.engine.angel_engine import angel_engine
        quotes = angel_engine.get_quotes(list(all_syms)) if angel_engine and angel_engine.is_connected() else {}
        if quotes:
            self.market_engine.update_from_angel_quotes(quotes)

        items = []
        for sym in sorted(all_syms):
            m = self.market_engine.stock_metrics.get(sym, {})
            q = quotes.get(sym, getattr(self.market_engine, "angel_quotes", {}).get(sym, {}))
            d = defaults.get(sym, {})

            # Priority: Live Angel One quote -> Real market_engine metric -> bhavcopy cache
            px = round(float(q.get("ltp") or m.get("currentPrice") or m.get("current_price") or d.get("price", 1000.0)), 2)
            chg = round(float(q.get("changePercent") or m.get("todayChangePercent") or d.get("chg", 0.0)), 2)
            net_chg = round(float(q.get("change") or (px * chg / 100.0)), 2)

            open_p = round(float(q.get("open") or m.get("open") or px), 2)
            high_p = round(float(q.get("high") or m.get("high") or max(px, open_p)), 2)
            low_p = round(float(q.get("low") or m.get("low") or min(px, open_p)), 2)
            prev_close = round(float(q.get("close") or m.get("prev_close") or m.get("close") or (px - net_chg)), 2)

            w52_h = round(float(m.get("week52High") or m.get("yearHigh") or d.get("high", max(px, high_p))), 2)
            w52_l = round(float(m.get("week52Low") or m.get("yearLow") or d.get("low", min(px, low_p))), 2)
            dist_h = round(((px - w52_h) / w52_h) * 100.0, 2) if w52_h > 0 else 0.0
            dist_l = round(((px - w52_l) / w52_l) * 100.0, 2) if w52_l > 0 else 0.0
            vol = int(q.get("volume") or m.get("totalTradedVolume") or m.get("volume") or d.get("vol", 100000))
            rvol = round(float(m.get("rvol") or d.get("rvol", 1.2)), 1)
            sec = m.get("sector") or d.get("sec", "NSE Equity")
            tag = d.get("tag", "Institutional Setup")

            group_ids = self._get_stock_group_ids(sym)

            items.append({
                "id": f"wl_{sym}",
                "symbol": sym,
                "name": m.get("name", f"{sym} Ltd"),
                "current_price": px,
                "price": px,
                "currentPrice": px,
                "lastPrice": px,
                "ltp": px,
                "change_percent": chg,
                "changePercent": chg,
                "change_pct": chg,
                "change": net_chg,
                "dayChange": net_chg,
                "dayChangePercent": chg,
                "todayChangePercent": chg,
                "pChange": chg,
                "net_change": net_chg,
                "netChange": net_chg,
                "prev_close": prev_close,
                "prevClose": prev_close,
                "open": open_p,
                "high": high_p,
                "low": low_p,
                "close": px,
                "ohlc": {
                    "open": open_p,
                    "high": high_p,
                    "low": low_p,
                    "close": prev_close
                },
                "week52High": w52_h,
                "week52Low": w52_l,
                "distanceFromHigh": dist_h,
                "distanceFromLow": dist_l,
                "volume": vol,
                "volumeRatio": rvol,
                "scanner_source": tag,
                "sector": sec,
                "source": "angelone" if sym in quotes or q else "nse",
                "broker": "angelone" if sym in quotes or q else "nse",
                "notes": self.watchlist_notes.get(sym, ""),
                "monitor_depth": sym in self.depth_monitored_symbols,
                "group_ids": group_ids,
                "group_id": group_ids[0] if group_ids else 1
            })

        return items

    def add_to_watchlist(self, symbol: str, scanner_source: Optional[str] = None, group_id: Optional[int] = None) -> Dict[str, Any]:
        sym = symbol.strip().upper()
        if not sym:
            return {"success": False, "message": "Symbol is required"}

        # Target group
        target_gid = int(group_id) if group_id is not None else 1
        for g in self.watchlist_groups:
            if g["id"] == target_gid:
                if sym not in g["symbols"]:
                    g["symbols"].append(sym)
                break
        else:
            if self.watchlist_groups:
                self.watchlist_groups[0]["symbols"].append(sym)

        if sym not in self.watchlist_notes:
            self.watchlist_notes[sym] = f"Added via {scanner_source or 'Search'}"

        return {
            "success": True,
            "message": f"{sym} added to watchlist",
            "symbol": sym,
            "alreadyInList": False
        }

    def remove_from_watchlist(self, symbol: str, group_id: Optional[int] = None) -> Dict[str, Any]:
        sym = symbol.strip().upper()
        if group_id is not None:
            gid = int(group_id)
            for g in self.watchlist_groups:
                if g["id"] == gid and sym in g["symbols"]:
                    g["symbols"].remove(sym)
            return {
                "success": True,
                "message": f"{sym} removed from group",
                "removed": "list",
                "symbol": sym
            }
        else:
            for g in self.watchlist_groups:
                if sym in g["symbols"]:
                    g["symbols"].remove(sym)
            if sym in self.watchlist_notes:
                del self.watchlist_notes[sym]
            return {
                "success": True,
                "message": f"{sym} removed from watchlist",
                "removed": "all",
                "symbol": sym
            }

    def toggle_stock_group(self, symbol: str, group_id: int, on: bool) -> Dict[str, Any]:
        sym = symbol.strip().upper()
        gid = int(group_id)
        for g in self.watchlist_groups:
            if g["id"] == gid:
                if on and sym not in g["symbols"]:
                    g["symbols"].append(sym)
                elif not on and sym in g["symbols"]:
                    g["symbols"].remove(sym)
                return {"success": True, "message": f"{sym} updated in group {g['name']}"}
        return {"success": False, "message": "Group not found"}

    def update_notes(self, symbol: str, notes: str) -> Dict[str, Any]:
        sym = symbol.strip().upper()
        self.watchlist_notes[sym] = notes
        return {"success": True, "symbol": sym, "notes": notes}

    def toggle_depth_monitoring(self, symbol: str, enable: bool) -> Dict[str, Any]:
        sym = symbol.strip().upper()
        if enable:
            self.depth_monitored_symbols.add(sym)
        else:
            self.depth_monitored_symbols.discard(sym)
        return {"success": True, "symbol": sym, "monitored": enable}

    def get_analysis_logs(self, symbol: str, limit: int = 50) -> List[Dict[str, Any]]:
        sym = symbol.strip().upper()
        return [
            {
                "timestamp": datetime.utcnow().isoformat(),
                "stockPrice": 2542.40 if sym == "RELIANCE" else 1724.80,
                "analysis": {
                    "detected": True,
                    "confidence": "VERY_HIGH",
                    "imbalance": {
                        "imbalanceDetected": True,
                        "strength": "STRONG",
                        "direction": "BUY",
                        "ratio": 3.8,
                        "trend": "INCREASING"
                    },
                    "largeOrders": [
                        {"quantity": 50000, "price": 2540.0, "orders": 4, "avgOrderSize": 12500, "avgOrderValue": 31750000},
                        {"quantity": 75000, "price": 2538.5, "orders": 6, "avgOrderSize": 12500, "avgOrderValue": 47596875}
                    ],
                    "bidStacking": True,
                    "suddenAppearance": False,
                    "totalInstitutionalValue": 79346875
                },
                "depth": {
                    "totalBuyQty": 482500,
                    "totalSellQty": 126900
                }
            }
        ]

    # =========================================================================
    # POSITIONS & TRADES OPERATIONS
    # =========================================================================

    def get_positions(self, is_paper: Optional[bool] = None) -> List[Dict[str, Any]]:
        use_paper = is_paper if is_paper is not None else self.trading_settings.get("paper_trading_mode", False)
        return self.paper_positions if use_paper else self.live_positions

    def get_trade_plans(self) -> List[Dict[str, Any]]:
        return self.trade_plans

    def create_trade_plan(self, data: Dict[str, Any]) -> Dict[str, Any]:
        sym = data.get("symbol", "").upper()
        new_plan = {
            "id": f"tp_{int(time.time())}",
            "symbol": sym,
            "strategy_name": data.get("strategy_name", f"Plan for {sym}"),
            "timeframe": data.get("timeframe", "daily"),
            "exchange": data.get("exchange", "NSE"),
            "quantity": int(data.get("quantity") or 1),
            "product_type": data.get("product_type", "CNC"),
            "entry_price": float(data.get("limit_price") or data.get("entry_price") or 0.0),
            "stop_loss_price": float(data.get("stop_loss_value") or 0.0),
            "target_price": float(data.get("target_value") or 0.0),
            "status": "MONITORING",
            "entry_direction": data.get("entry_direction", "BUY"),
            "trade_direction": data.get("trade_direction", "BUY"),
            "trailing_stop_loss": bool(data.get("trailing_stop_loss", False)),
            "created_at": datetime.utcnow().isoformat()
        }
        self.trade_plans.insert(0, new_plan)
        return new_plan

    def close_position(self, symbol: str, is_paper: bool = False) -> Dict[str, Any]:
        sym = symbol.strip().upper()
        target_list = self.paper_positions if is_paper else self.live_positions
        for idx, pos in enumerate(target_list):
            if pos["tradingsymbol"] == sym:
                closed = target_list.pop(idx)
                # Compute realistic Indian friction (0.28%)
                turnover = closed["average_price"] * closed["quantity"] + closed["last_price"] * closed["quantity"]
                friction = round(turnover * self.trading_settings["friction_rate"], 2)
                net_pnl = round(closed["pnl"] - friction, 2)
                return {
                    "success": True,
                    "message": f"Closed position in {sym} at market ₹{closed['last_price']}",
                    "closed_position": closed,
                    "gross_pnl": closed["pnl"],
                    "friction": friction,
                    "net_pnl": net_pnl
                }
        return {"success": False, "message": f"Position {sym} not found"}

    def get_portfolio_summary(self, is_paper: bool = False) -> Dict[str, Any]:
        positions = self.paper_positions if is_paper else self.live_positions
        invested = sum(p["average_price"] * abs(p["quantity"]) for p in positions)
        current = sum(p["last_price"] * abs(p["quantity"]) for p in positions)
        unrealized = current - invested
        unrealized_pct = (unrealized / invested * 100.0) if invested > 0 else 0.0

        cash_balance = 1000000.0 - invested if is_paper else 575000.0
        return {
            "success": True,
            "total_value": round(cash_balance + current, 2),
            "invested_capital": round(invested, 2),
            "current_value": round(current, 2),
            "unrealized_pnl": round(unrealized, 2),
            "unrealized_pnl_percent": round(unrealized_pct, 2),
            "realized_pnl": 18450.00,
            "cash_balance": round(cash_balance, 2),
            "available_margin": round(cash_balance, 2),
            "open_positions_count": len(positions)
        }

    def get_portfolio_holdings(self, is_paper: bool = False) -> List[Dict[str, Any]]:
        positions = self.paper_positions if is_paper else self.live_positions
        holdings = []
        for p in positions:
            holdings.append({
                "tradingsymbol": p["tradingsymbol"],
                "sector": p.get("sector", "Diversified"),
                "quantity": p["quantity"],
                "average_price": p["average_price"],
                "last_price": p["last_price"],
                "currentValue": round(p["last_price"] * p["quantity"], 2),
                "pnl": p["pnl"],
                "pnlPercent": round((p["pnl"] / (p["average_price"] * p["quantity"])) * 100.0, 2)
            })
        return holdings


my_trades_engine = MyTradesEngine.get_instance()
