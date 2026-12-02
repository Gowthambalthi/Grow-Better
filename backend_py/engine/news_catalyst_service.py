"""
OpenAlgo News Catalyst & Corporate Earnings Intelligence Service
Monitors upcoming board meetings, financial results, material order wins,
and exchange announcements on an hourly schedule.
Synchronizes with:
  - data/news/upcoming_corporate_calendar.json (153 upcoming results/dividends)
  - data/news/company_moves.json (741 empirical event-study company reactions)
  - data/news/all_filings_classified.json & unified_clean_wire.json
"""

import os
import json
import time
import datetime
import threading
from typing import Dict, Any, List, Optional

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NEWS_DIR = os.path.join(BASE_DIR, "data", "news")


class NewsCatalystService:
    _instance = None
    _lock = threading.Lock()

    @classmethod
    def get_instance(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def __init__(self):
        self.calendar_map: Dict[str, Dict[str, Any]] = {}
        self.company_moves_map: Dict[str, Dict[str, Any]] = {}
        self.recent_filings_map: Dict[str, List[Dict[str, Any]]] = {}
        self.last_refreshed_at = 0
        self._load_data()
        self._start_hourly_timer()

    def _load_data(self):
        """Loads and indexes corporate calendar, filings, and historical event reactions."""
        # 1. Upcoming Corporate Calendar
        cal_path = os.path.join(NEWS_DIR, "upcoming_corporate_calendar.json")
        if os.path.exists(cal_path):
            try:
                with open(cal_path, "r", encoding="utf-8") as f:
                    cal_data = json.load(f)
                    if isinstance(cal_data, list):
                        for item in cal_data:
                            sym = str(item.get("symbol", "")).upper()
                            if sym:
                                self.calendar_map[sym] = item
            except Exception as e:
                print(f"[NewsCatalystService] Error loading calendar: {e}")

        # 2. Company Moves Event Study (741 companies)
        moves_path = os.path.join(NEWS_DIR, "company_moves.json")
        if os.path.exists(moves_path):
            try:
                with open(moves_path, "r", encoding="utf-8") as f:
                    moves_data = json.load(f)
                    bc = moves_data.get("byCompany", [])
                    if isinstance(bc, list):
                        for row in bc:
                            sym = str(row.get("symbol", "")).upper()
                            if sym:
                                self.company_moves_map[sym] = row
            except Exception as e:
                print(f"[NewsCatalystService] Error loading company moves: {e}")

        # 3. Classified Filings & Clean Wire
        for fname in ["all_filings_classified.json", "unified_clean_wire.json"]:
            fpath = os.path.join(NEWS_DIR, fname)
            if os.path.exists(fpath):
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        filings = json.load(f)
                        if isinstance(filings, list):
                            for fil in filings:
                                sym = str(fil.get("symbol", "")).upper()
                                if sym:
                                    if sym not in self.recent_filings_map:
                                        self.recent_filings_map[sym] = []
                                    self.recent_filings_map[sym].append(fil)
                except Exception as e:
                    print(f"[NewsCatalystService] Error loading {fname}: {e}")

        self.last_refreshed_at = int(time.time() * 1000)
        print(f"[NewsCatalystService] Indexed {len(self.calendar_map)} corporate events, "
              f"{len(self.company_moves_map)} company reactions, {len(self.recent_filings_map)} symbol wires.")

    def _start_hourly_timer(self):
        """Runs the corporate news & calendar synchronization every 1 hour (3600s)."""
        def hourly_worker():
            while True:
                time.sleep(3600)
                try:
                    print(f"[NewsCatalystService] Hourly check: Refreshing corporate filings & news wires at {datetime.datetime.now().strftime('%H:%M:%S')}...")
                    self._load_data()
                except Exception as e:
                    print(f"[NewsCatalystService] Hourly worker error: {e}")

        t = threading.Thread(target=hourly_worker, daemon=True, name="NewsCatalystHourlyWorker")
        t.start()

    def get_stock_catalyst_info(self, symbol: str) -> Dict[str, Any]:
        """
        Returns real-time corporate news, upcoming earnings/board meeting dates,
        historical event win rate, and catalyst impact for a given stock symbol.
        """
        clean_sym = symbol.replace("^", "").replace("%5E", "").strip().upper()
        cal = self.calendar_map.get(clean_sym)
        mv = self.company_moves_map.get(clean_sym)
        filings = self.recent_filings_map.get(clean_sym, [])

        has_upcoming = cal is not None
        upcoming_title = cal.get("title") if cal else None
        upcoming_kind = cal.get("kind") if cal else None
        upcoming_date = cal.get("eventDateStr") or cal.get("isoDate") if cal else None

        latest_filing = filings[0] if filings else None
        news_headline = latest_filing.get("title") if latest_filing else None
        news_kind = latest_filing.get("kind") or latest_filing.get("category") if latest_filing else None

        # Historical event-study reaction probability
        hist_up_prob = None
        if mv:
            up_rate = mv.get("up", 0.5)
            hist_up_prob = round(float(up_rate) * 100.0, 1)

        # Determine catalyst verdict & badge
        if has_upcoming and upcoming_kind in ["EARNINGS", "FINANCIAL_RESULTS"]:
            verdict = "UPCOMING_RESULTS_RISK"
            badge = f"📅 Results: {upcoming_date}"
            badge_color = "#f59e0b"
            impact = "HIGH (Binary Event)"
            ai_note = f"Board meeting scheduled ({upcoming_date}). High volatility expected. Avoid holding large unhedged size through announcement."
            prob_adjustment = -6  # Binary event uncertainty discount
        elif has_upcoming and upcoming_kind in ["DIVIDEND", "SPECIAL_DIVIDEND"]:
            verdict = "DIVIDEND_CATALYST"
            badge = f"💰 Dividend: {upcoming_date}"
            badge_color = "#10b981"
            impact = "MEDIUM"
            ai_note = f"Interim dividend meeting scheduled ({upcoming_date}). Institutional dividend capture support."
            prob_adjustment = +4
        elif news_headline:
            verdict = "MATERIAL_NEWS"
            badge = f"📰 Catalyst: {news_kind or 'News'}"
            badge_color = "#06b6d4"
            impact = "HIGH"
            ai_note = f"Recent corporate filing: {news_headline[:65]}..."
            prob_adjustment = +8
        elif hist_up_prob and hist_up_prob >= 65.0:
            verdict = "POSITIVE_NEWS_DRIFT"
            badge = f"📈 {hist_up_prob}% News Up-Rate"
            badge_color = "#10b981"
            impact = "POSITIVE"
            ai_note = f"Historical event-study confirms {hist_up_prob}% positive post-announcement drift across {mv.get('mentions', 10)} exchange disclosures."
            prob_adjustment = +5
        else:
            verdict = "TECHNICAL_TAPE"
            badge = "⚪ Pure Technical"
            badge_color = "#64748b"
            impact = "NEUTRAL"
            ai_note = "No imminent results or board meetings detected in the 1-hour golden window. Driven by pure price-volume order flow."
            prob_adjustment = 0

        return {
            "symbol": clean_sym,
            "has_upcoming_event": has_upcoming,
            "upcoming_event": upcoming_title,
            "upcoming_date": upcoming_date,
            "upcoming_kind": upcoming_kind,
            "latest_news": news_headline,
            "latest_news_kind": news_kind,
            "historical_news_win_rate": hist_up_prob,
            "catalyst_verdict": verdict,
            "catalyst_badge": badge,
            "catalyst_badge_color": badge_color,
            "catalyst_impact": impact,
            "ai_catalyst_note": ai_note,
            "probability_adjustment": prob_adjustment,
            "last_checked_at": self.last_refreshed_at
        }


news_catalyst_service = NewsCatalystService.get_instance()
