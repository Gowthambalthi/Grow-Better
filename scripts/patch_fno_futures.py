with open('backend_py/engine/fno_engine.py', 'r', encoding='utf-8') as f:
    text = f.read()

idx = text.find('def get_futures')
idx2 = text.find('def get_oi_movie', idx)

old_block = text[idx:idx2]

new_block = '''def get_futures(self, underlying: str = "NIFTY") -> Dict[str, Any]:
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
            },
            {
                "symbol": f"{u}25JAN",
                "expiry": "2027-01-30",
                "expiryLabel": "Far (30 Jan)",
                "ltp": round(spot + (prem * 6.0), 2),
                "open": round(spot - chg + (prem * 5.0), 2),
                "high": round(spot + (prem * 6.5), 2),
                "low": round(spot - chg + (prem * 4.0), 2),
                "close": round(spot + (prem * 6.0), 2),
                "change": round(chg * 1.04, 2),
                "pChange": p_chg,
                "oi": 850000,
                "oiChange": 45000,
                "oiChangePct": 5.59,
                "basis": round(prem * 6.0, 2),
                "volume": int(q.get("volume", 5000000) * 0.08),
                "vwap": round(spot + (prem * 5.5), 2)
            }
        ]

        return {
            "success": True,
            "underlying": u,
            "futures": futures
        }

    def get_day_changes(self, symbols: str) -> Dict[str, Any]:
        from backend_py.engine.market_engine import MarketEngine
        me = MarketEngine.get_instance()
        sym_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]
        changes = {}
        for s in sym_list:
            q = me.get_quote(s)
            changes[s] = {
                "ltp": float(q.get("ltp") or 1000.0),
                "change": float(q.get("change") or 0.0),
                "pChange": float(q.get("pChange") or 0.0),
                "high": float(q.get("high") or 1010.0),
                "low": float(q.get("low") or 990.0)
            }

        return {
            "success": True,
            "changes": changes
        }

    '''

text = text[:idx] + new_block + text[idx2:]
with open('backend_py/engine/fno_engine.py', 'w', encoding='utf-8') as f:
    f.write(text)
print("Updated get_futures and get_day_changes in fno_engine.py")
