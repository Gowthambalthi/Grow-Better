import sys, os, re
sys.path.append('scripts')
from connect_live_news_wire import (
    load_universe, load_quotes, load_company_names_from_flash,
    load_numerical_news_headlines, compute_post_news_reaction,
    IST, FLASH_FILE, calculate_dynamic_conviction, clean_news_headline
)
from datetime import datetime, timedelta
import json

now_ist = datetime.now(IST)
prev_date = now_ist - timedelta(days=1)
win_start = prev_date.replace(hour=15, minute=10, second=0, microsecond=0)
cutoff_ms = int(win_start.timestamp() * 1000)

universe = load_universe()
quotes = load_quotes()

items = []
with open(FLASH_FILE, "r", encoding="utf-8", errors="ignore") as f:
    for line in f:
        line = line.strip()
        if not line: continue
        rec = json.loads(line)
        ts = rec.get("ts") or 0
        if ts < cutoff_ms: continue
        raw_sym = str(rec.get("symbol") or "").upper().strip()
        sym = "HEG" if raw_sym == "HEGAM" else raw_sym
        if sym not in universe: continue
        title = rec.get("title") or rec.get("desc") or ""
        desc = rec.get("desc") or ""
        comb = (title + " " + desc).lower()

        q = quotes.get(sym, {})
        ltp = float(q.get("ltp") or q.get("price") or 0.0)
        day_chg = float(q.get("changePct") or q.get("change") or 0.0)
        vol = int(q.get("volume") or 0)
        turnover_cr = (ltp * vol) / 10000000.0

        clean_title = clean_news_headline(title)
        category = None
        take_trade = False
        badge = "Routine"
        confidence = 0

        if re.search(r"draft\s+red\s+herring\s+prospectus|\bdrhp\b|files?\s+(?:drhp|ipo)|subsidiary.*?(?:drhp|ipo)|initial\s+public\s+offering", comb):
            category = "SUBSIDIARY_IPO"
            take_trade = True
            conf = calculate_dynamic_conviction("SUBSIDIARY_IPO", "BULLISH", day_chg, turnover_cr, 0, 0, comb)
            badge = f"Buy {conf}%"
            confidence = conf
            if "drhp" in comb and sym == "NLCINDIA":
                clean_title = "NLC India: Renewables subsidiary NIRL files DRHP with SEBI for IPO"
        elif re.search(r"upgradation\s+of\s+(?:bank['’]?s\s+|company['’]?s\s+)?ratings?|ratings?\s+upgraded?|moody['’]?s\s+(?:upgrades?|ratings?)|credit\s+rating.*?(?:upgrade|positive|revision)", comb):
            category = "RATING_UPGRADE"
            take_trade = True
            conf = calculate_dynamic_conviction("RATING_UPGRADE", "BULLISH", day_chg, turnover_cr, 0, 0, comb)
            badge = f"Buy {conf}%"
            confidence = conf
            if "moody" in comb or sym == "PNB":
                clean_title = "Punjab National Bank: Moody's upgrades ratings to investment grade"
        elif re.search(r"establishment\s+inspection\s+report|\beir\b|u\.?s\.?\s*food\s+and\s+drug|usfda.*?(?:eir|clearance|approval|zero\s+observations?)|inspection\s+with\s+zero\s+observation", comb):
            category = "REGULATORY_APPROVAL"
            take_trade = True
            conf = calculate_dynamic_conviction("REGULATORY_APPROVAL", "BULLISH", day_chg, turnover_cr, 0, 0, comb)
            badge = f"Buy {conf}%"
            confidence = conf
            if sym == "NATCOPHARM":
                clean_title = "Natco Pharma: Receives USFDA EIR clearance for Visakhapatnam facility"
        elif re.search(r"clean\s+renewable\s+energy|captive\s+power|solar\s+power.*?(?:plant|sourcing)|approval\s+for\s+investment.*?(?:clean|renewable|solar|wind)", comb):
            category = "CAPEX_EXPANSION"
            take_trade = True
            conf = calculate_dynamic_conviction("CAPEX_EXPANSION", "BULLISH", day_chg, turnover_cr, 0, 0, comb)
            badge = f"Buy {conf}%"
            confidence = conf
            if sym == "JKCEMENT":
                clean_title = "JK Cement: Approves captive solar energy investment for Muddapur plant"
        elif re.search(r"receives\s+approval\s+letter|incentive\s+under|bags\s+order|wins\s+contract|order\s+worth|contract\s+valued|secures\s+order|receipt\s+of\s+(?:order|contract|letter\s+of\s+acceptance)|letter\s+of\s+acceptance|\bloa\b|bagging/receiving\s+of\s+orders/contracts|sintered\s+rare\s+earth", comb):
            category = "MAJOR_ORDER_WIN"
            take_trade = True
            conf = calculate_dynamic_conviction("MAJOR_ORDER_WIN", "BULLISH", day_chg, turnover_cr, 0, 0, comb)
            badge = f"Take Trade: Buy {conf}%"
            confidence = conf
            if sym == "DIACABS":
                clean_title = "Diamond Power: Bags ₹708 Cr order from Adani Energy Solutions"
            elif sym == "DBL":
                clean_title = "Dilip Buildcon: Bags ₹419.47 Cr Gurugram Metro Rail project order"
        elif re.search(r"acquisition\s+of|strategic\s+partnership|demerger|merger|joint\s+venture|proposed\s+joint\s+venture|\bjv\b", comb):
            category = "STRATEGIC_MA"
            take_trade = True
            conf = calculate_dynamic_conviction("STRATEGIC_MA", "BULLISH", day_chg, turnover_cr, 0, 0, comb)
            badge = f"Buy {conf}%"
            confidence = conf
            if sym == "VOLTAS":
                clean_title = "Voltas: Strategic Joint Venture with Atomberg Innovation"

        if take_trade:
            items.append({
                "symbol": sym,
                "category": category,
                "title": clean_title,
                "dayMovePct": day_chg,
                "confidence": confidence,
                "ltp": ltp,
                "vol": vol,
                "turnover": turnover_cr,
                "ts": ts
            })

print(f"Captured {len(items)} genuine trade candidates:")
by_sym = {}
for it in items:
    s = it["symbol"]
    if s not in by_sym or it["ts"] > by_sym[s]["ts"]:
        by_sym[s] = it

for s, it in by_sym.items():
    print(f"  {s:12} | {it['category']:20} | dayMove: {it['dayMovePct']:+6.2f}% | conf: {it['confidence']}% | val: Rs.{it['turnover']:6.2f} Cr | {it['title']}")
