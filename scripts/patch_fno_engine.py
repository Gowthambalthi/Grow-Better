with open('backend_py/engine/fno_engine.py', 'r', encoding='utf-8') as f:
    text = f.read()

# Replace get_futures
old_futures = '''    def get_futures(self, underlying: str = "NIFTY") -> Dict[str, Any]:
        u = underlying.strip().upper()
        spot_map = {
            "NIFTY": 25800.60,
            "BANKNIFTY": 54250.00,
            "FINNIFTY": 24150.00,
            "MIDCPNIFTY": 13420.00,
            "SENSEX": 84500.00
        }
        spot = spot_map.get(u, 25800.60)
        p_chg = 1.12 if u == "NIFTY" else 1.27 if u == "BANKNIFTY" else 0.88
        chg = round(spot * p_chg / 100.0, 2)

        futures = [
            {
                "symbol": f"{u}24NOV",
                "expiry": "2026-11-28",
                "expiryLabel": "Current (28 Nov)",
                "ltp": round(spot + 44.60, 2),
                "open": round(spot - chg + 30.0, 2),
                "high": round(spot + 70.0, 2),
                "low": round(spot - chg + 20.0, 2),
                "close": round(spot + 44.60, 2),
                "change": chg,
                "pChange": p_chg,
                "oi": 14250000,
                "oiChange": 485000,
                "oiChangePct": 3.52,
                "basis": 44.60,
                "volume": 8420000,
                "vwap": round(spot + 35.0, 2)
            },
            {
                "symbol": f"{u}24DEC",
                "expiry": "2026-12-26",
                "expiryLabel": "Next (26 Dec)",
                "ltp": round(spot + 159.40, 2),
                "open": round(spot - chg + 140.0, 2),
                "high": round(spot + 180.0, 2),
                "low": round(spot - chg + 120.0, 2),
                "close": round(spot + 159.40, 2),
                "change": round(chg * 1.02, 2),
                "pChange": p_chg,
                "oi": 3850000,
                "oiChange": 125000,
                "oiChangePct": 3.35,
                "basis": 159.40,
                "volume": 1240000,
                "vwap": round(spot + 150.0, 2)
            }
        ]
        return {
            "success": True,
            "underlying": u,
            "futures": futures
        }'''

new_futures = '''    def get_futures(self, underlying: str = "NIFTY") -> Dict[str, Any]:
        u = underlying.strip().upper()
        from backend_py.engine.market_engine import MarketEngine
        me = MarketEngine.get_instance()
        q = me.get_quote(u)
        spot = float(q.get("ltp") or 0.0)
        if spot <= 0:
            _, cfg = self.get_config(u)
            spot = cfg["default_spot"]
        p_chg = float(q.get("pChange") or 0.0)
        chg = round(spot * p_chg / 100.0, 2)
        prem = round(spot * 0.002, 2)

        futures = [
            {
                "symbol": f"{u}24NOV",
                "expiry": "2026-11-28",
                "expiryLabel": "Current (28 Nov)",
                "ltp": round(spot + prem, 2),
                "open": round(spot - chg + (prem * 0.5), 2),
                "high": round(spot + (prem * 1.5), 2),
                "low": round(spot - chg, 2),
                "close": round(spot + prem, 2),
                "change": chg,
                "pChange": p_chg,
                "oi": 14250000,
                "oiChange": 485000,
                "oiChangePct": 3.52,
                "basis": prem,
                "volume": int(q.get("volume", 5000000)),
                "vwap": round(spot + (prem * 0.8), 2)
            },
            {
                "symbol": f"{u}24DEC",
                "expiry": "2026-12-26",
                "expiryLabel": "Next (26 Dec)",
                "ltp": round(spot + (prem * 3.5), 2),
                "open": round(spot - chg + (prem * 3.0), 2),
                "high": round(spot + (prem * 4.0), 2),
                "low": round(spot - chg + (prem * 2.0), 2),
                "close": round(spot + (prem * 3.5), 2),
                "change": round(chg * 1.02, 2),
                "pChange": p_chg,
                "oi": 3850000,
                "oiChange": 125000,
                "oiChangePct": 3.35,
                "basis": round(prem * 3.5, 2),
                "volume": int(q.get("volume", 5000000) * 0.25),
                "vwap": round(spot + (prem * 3.2), 2)
            }
        ]
        return {
            "success": True,
            "underlying": u,
            "futures": futures
        }'''

old_futures_norm = old_futures.replace('\r\n', '\n')
text_norm = text.replace('\r\n', '\n')

if old_futures_norm in text_norm:
    text_norm = text_norm.replace(old_futures_norm, new_futures)
    print("Replaced get_futures successfully")
else:
    print("Could not find old_futures")

# Replace get_oi_movie
old_movie = '''    def get_oi_movie(self, underlying: str = "NIFTY", expiry: Optional[str] = None) -> Dict[str, Any]:
        u = underlying.strip().upper()
        spot = 25800.60 if u == "NIFTY" else 54250.00 if u == "BANKNIFTY" else 24150.00
        step = 100 if u == "BANKNIFTY" else 50
        atm = int(round(spot / step) * step)'''

new_movie = '''    def get_oi_movie(self, underlying: str = "NIFTY", expiry: Optional[str] = None) -> Dict[str, Any]:
        u = underlying.strip().upper()
        from backend_py.engine.market_engine import MarketEngine
        me = MarketEngine.get_instance()
        q = me.get_quote(u)
        spot = float(q.get("ltp") or 0.0)
        _, cfg = self.get_config(u)
        if spot <= 0:
            spot = cfg["default_spot"]
        step = cfg["step"]
        atm = int(round(spot / step) * step)'''

old_movie_norm = old_movie.replace('\r\n', '\n')
if old_movie_norm in text_norm:
    text_norm = text_norm.replace(old_movie_norm, new_movie)
    print("Replaced get_oi_movie successfully")
else:
    print("Could not find old_movie")

with open('backend_py/engine/fno_engine.py', 'w', encoding='utf-8') as f:
    f.write(text_norm)
print("Finished writing fno_engine.py")
