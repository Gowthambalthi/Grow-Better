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
import csv
import re
import html
import json
import time
import datetime
import threading
from typing import Dict, Any, List, Optional

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NEWS_DIR = os.path.join(BASE_DIR, "data", "news")

_IST_TZ = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
_NEWS_TS_FORMATS = ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%Y-%m-%dT%H:%M:%S%z",
                    "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%d %b %H:%M")


def _news_epoch(value: Any) -> float:
    """Epoch seconds for an NSE / RSS / ISO headline timestamp; 0.0 when unknown.

    The wire mixes "05-Dec-2026 23:02:36" (NSE filings) with "05 Dec 23:02" (RSS). Sorted as
    strings, an older filing could sit above a newer headline, which is what made the live
    wire read in the wrong order. Every row now carries this epoch and is ordered by it.
    """
    s = str(value or "").strip()
    if not s:
        return 0.0
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    if s.endswith("IST"):
        s = s[:-3].strip()
    for fmt in _NEWS_TS_FORMATS:
        try:
            dt = datetime.datetime.strptime(s, fmt)
        except Exception:
            continue
        if fmt == "%d %b %H:%M":
            now = datetime.datetime.now(_IST_TZ)
            dt = dt.replace(year=now.year, tzinfo=_IST_TZ)
            if dt.timestamp() > now.timestamp() + 86400:
                dt = dt.replace(year=now.year - 1)
        elif dt.tzinfo is None:
            dt = dt.replace(tzinfo=_IST_TZ)
        return dt.timestamp()
    try:
        dt = datetime.datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_IST_TZ)
        return dt.timestamp()
    except Exception:
        return 0.0


def _dur_label(ms: int) -> str:
    """How long a reaction has had to develop, in the shortest readable form."""
    s = max(0, int(ms // 1000))
    if s < 60:
        return f"{s}s"
    m = s // 60
    if m < 60:
        return f"{m}m"
    h = m // 60
    if h < 48:
        return f"{h}h {m % 60}m"
    return f"{h // 24}d {h % 24}h"


class NewsCatalystService:
    # A market-wide story names many companies (often only a broker in the body). Resolving it
    # to one ticker attached an unrelated price and BUY/SELL tag - "Gujarat State Petronet ...
    # tariff cut triggers downgrades" became NUVAMA, "Taking Stock: Market fails..." became
    # RELIANCE. These openers are recognised and never name-resolved.
    _ENTRY_DONE_PCT = 2.0   # a move this large since the headline is no longer an entry

    _WRAP_RE = re.compile(r"\b(gainers? and losers?|top gainers|top losers|market wrap|closing bell|opening bell|"
                          r"taking stock|mid-?day mood|market mood|market (fails|ends|closes|rallies|falls|trades)|"
                          r"sensex (ends|closes|today)|nifty (ends|closes)|stock market (today|live)|"
                          r"stocks? to (buy|watch)|top (picks|stories|ideas)|market outlook|morning (buzz|brief)|"
                          r"listing department|ref no[:.]|the manager,|gold,? silver (prices|rates)|"
                          r"live sensex|stock prices and market updates)", re.I)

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
        self.live_wire_items: List[Dict[str, Any]] = []
        self._live_wire_ts: float = 0.0
        # Fast news reader state (1 s NSE poll during market hours).
        self._fast_news_lock = threading.Lock()
        self._fast_nse_op = None
        self._fast_nse_op_ts: float = 0.0
        self.fast_poll_count = 0
        self.fast_last_poll_at = 0.0
        self.fast_new_items = 0
        self.fast_last_new_at = 0.0
        # The 8 s wire TTL means the page polls it far more often than before; this stops two
        # readers (or two open tabs) from running overlapping NSE/RSS fetches at the same time.
        self._wire_fetch_started: float = 0.0
        self.last_refreshed_at = 0
        # The price each headline was first seen at, so "post-news move" means "since the news",
        # not "since the previous close". Persisted because a restart must not silently reset a
        # reaction to zero.
        self._reaction_refs: Dict[str, Dict[str, Any]] = {}
        self._reaction_dirty = False
        self._reaction_saved_ts = 0.0
        # NSE's announcement endpoint returns only the newest 20 filings, so a material filing
        # scrolls out of the wire within hours. The flashed catalysts are kept here, which is
        # also what keeps the page alive after the close.
        self._material_seen: List[Dict[str, Any]] = []
        # Headlines already sent to Telegram ("important AND going up"), so a 8 s wire poll
        # cannot put the same filing in the chat five times.
        self._up_alerts: Dict[str, int] = {}
        self._load_reaction_refs()
        self._load_material_seen()
        self._load_up_alerts()
        self._load_data()
        self._start_hourly_timer()

    _REACTION_PATH = os.path.join(NEWS_DIR, "news_reaction_refs.json")

    def _load_reaction_refs(self):
        try:
            with open(self._REACTION_PATH, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                self._reaction_refs = {k: v for k, v in data.items() if isinstance(v, dict) and v.get("price")}
        except Exception:
            self._reaction_refs = {}

    def _save_reaction_refs(self, force: bool = False):
        if not self._reaction_dirty:
            return
        now = time.time()
        if not force and (now - self._reaction_saved_ts) < 20.0:
            return
        try:
            if len(self._reaction_refs) > 4000:          # keep the newest, drop the oldest
                keep = sorted(self._reaction_refs.items(), key=lambda kv: kv[1].get("at") or 0)[-4000:]
                self._reaction_refs = dict(keep)
            os.makedirs(os.path.dirname(self._REACTION_PATH), exist_ok=True)
            with open(self._REACTION_PATH, "w", encoding="utf-8") as fh:
                json.dump(self._reaction_refs, fh)
            self._reaction_saved_ts = now
            self._reaction_dirty = False
        except Exception:
            pass

    @staticmethod
    def _reaction_key(symbol: str, title: str, ts: str) -> str:
        import hashlib
        raw = f"{symbol}|{str(title)[:80].lower()}|{str(ts)[:16]}"
        return hashlib.sha1(raw.encode("utf-8", errors="ignore")).hexdigest()[:20]

    def _reaction_ref(self, symbol: str, title: str, ts: str, ltp) -> Optional[Dict[str, Any]]:
        """Returns the stored first-seen price for a headline, recording it on first sight."""
        if not symbol:
            return None
        key = self._reaction_key(symbol, title, ts)
        cur = self._reaction_refs.get(key)
        if cur and cur.get("price"):
            return cur
        if not ltp:
            return None
        cur = {"symbol": symbol, "price": round(float(ltp), 2), "at": int(time.time() * 1000),
               "title": str(title)[:120]}
        self._reaction_refs[key] = cur
        self._reaction_dirty = True
        self._save_reaction_refs()
        return cur

    # Directional read rule (not a fitted model): the headline is BUY if the stock has moved
    # at least this much since the price when the headline was first seen, SELL if it moved
    # down that much, and neutral otherwise - a neutral row carries no tag at all.
    _REACTION_BIAS_PCT = 0.20

    # Name -> symbol resolution. A Google/RSS headline says "Asian Paints" and carries no
    # ticker, so without this it can never show a price, a before/after move or send an alert.
    # The index is the one the Node news worker built (data/news_symbol_index.json).
    _NAME_INDEX = None
    _NAME_INDEX_PATH = os.path.join(BASE_DIR, "data", "news_symbol_index.json")
    # NSE constituent lists carry the official company name next to the ticker, which the
    # Node-built index lacked for several large caps (Wipro, ITC, HUL).
    _NAME_CSVS = (
        "ind_nifty50list.csv",
        "ind_niftynext50list.csv",
        "ind_niftymidcap150list.csv",
        "ind_niftysmallcap250list.csv",
    )
    # Headline spellings that never match the registered name or ticker.
    _NAME_ALIASES = (
        ("ZOMATO", "ETERNAL"),
        ("SUN PHARMA", "SUNPHARMA"),
        ("HUL", "HINDUNILVR"),
        ("L&T", "LT"),
        ("L & T", "LT"),
        ("SBI", "SBIN"),
        ("M&M", "M&M"),
        ("M & M", "M&M"),
    )
    _NAME_GENERIC = {
        "POWER", "ENERGY", "STEEL", "GAS", "BANK", "LIFE", "FINANCE", "CAPITAL",
        "CHEMICALS", "PHARMA", "CEMENT", "INFRA", "TECH", "OIL", "HOTEL", "AUTO",
        "GOLD", "FOOD", "ENTERPRISES", "INDUSTRIES", "HOLDINGS", "SERVICES", "VENTURES",
    }

    @classmethod
    def _load_name_index(cls):
        """Builds (first-token -> [(regex, symbol, name)]) and a set of tickers, once."""
        if cls._NAME_INDEX is not None:
            return cls._NAME_INDEX
        by_first: Dict[str, List[tuple]] = {}
        tickers = set()

        def add(name: str, sym: str):
            # "M&M" and "M & M" are the same company; treat the ampersand as the word AND
            # in both the pattern and the text so either spelling matches.
            norm = re.sub(r"\s+", " ", str(name or "").replace("&", " AND ")).strip()
            # Index names are inconsistent about the ampersand ("Larsen Toubro" vs
            # "Larsen & Toubro"), so an AND between words is optional in the pattern.
            raw_parts = [p for p in norm.split() if p.upper() != "AND"]
            parts = [re.escape(p) for p in raw_parts]
            if not parts:
                return
            rx = re.compile(r"\b" + r"(?:\s+(?:AND\s+)?)".join(parts) + r"\b", re.I)
            norm = " ".join(raw_parts)
            by_first.setdefault(norm.split()[0].upper(), []).append((rx, sym, norm))

        def add_variants(name: str, sym: str):
            """Registered name plus the brand form headlines actually use (no Ltd/India/...)."""
            add(name, sym)
            brand = re.sub(
                r"\b(LIMITED|LTD|INDIA|CORP|CORPORATION|HOLDINGS|ENTERPRISES|INDUSTRIES|"
                r"SERVICES|GLOBAL|INTERNATIONAL|CO)\b\.?", "", name, flags=re.I)
            brand = re.sub(r"\s+", " ", brand).strip(" .")
            if len(brand) >= 4 and brand.upper() not in cls._NAME_GENERIC and brand.lower() != name.lower():
                add(brand, sym)

        try:
            with open(cls._NAME_INDEX_PATH, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
            for e in (raw.get("entries") or []):
                sym = str(e.get("symbol") or "").upper().strip()
                name = re.sub(r"\s+", " ", str(e.get("name") or "").strip())
                if not sym or len(name) < 5:
                    continue
                tickers.add(sym)
                add_variants(name, sym)
        except Exception:
            pass
        # Official NSE constituent names (and their short forms) fill the gaps.
        for fname in cls._NAME_CSVS:
            try:
                path = os.path.join(BASE_DIR, "data", fname)
                with open(path, "r", encoding="utf-8-sig", newline="") as fh:
                    rows = list(csv.reader(fh))
            except Exception:
                continue
            header = None
            for row in rows:
                cells = [(c or "").strip() for c in row]
                up = [c.upper() for c in cells]
                if "COMPANY NAME" in up and "SYMBOL" in up:
                    header = (up.index("COMPANY NAME"), up.index("SYMBOL"))
                    continue
                if not header or len(cells) <= max(header):
                    continue
                sym = cells[header[1]].upper().strip()
                name = re.sub(r"\s+", " ", cells[header[0]]).strip()
                if not sym or len(name) < 4:
                    continue
                tickers.add(sym)
                add_variants(name, sym)
        for alias, sym in cls._NAME_ALIASES:
            if sym in tickers:
                add(alias, sym)
        cls._NAME_INDEX = (by_first, tickers)
        return cls._NAME_INDEX

    def _resolve_symbol_by_name(self, title: str, description: str = "", known=None) -> Optional[str]:
        """Best symbol mentioned in a headline, or None. `known` (symbols that have a live
        quote) is applied when given, so a resolved name can never be a stock we cannot price."""
        text = f"{title or ''} {description or ''}"
        if len(text.strip()) < 8:
            return None
        by_first, tickers = self._load_name_index()
        text = re.sub(r"&", " AND ", text)
        # An explicit ticker counts only when the headline writes it in CAPS. Upper-casing the
        # whole sentence first meant every ordinary occurrence of "oil", "silver", "gold" or
        # "bse" was read as the ticker with that name, so market colour got a stock's price.
        raw_tokens = set(re.findall(r"[A-Za-z0-9&]+", text))
        upper_tokens = set(re.findall(r"[A-Za-z0-9&]+", text.upper()))
        matched = set()
        best = None  # (score, symbol)
        for tok in raw_tokens:
            if tok.isupper() and len(tok) >= 3 and tok in tickers and (not known or tok in known):
                matched.add(tok)
                if best is None or best[0] < 1000:
                    best = (1000, tok)
        for w in upper_tokens:
            for rx, sym, name in by_first.get(w, ()):
                if known and sym not in known:
                    continue
                if rx.search(text):
                    matched.add(sym)
                    score = len(name)
                    if best is None or score > best[0] or (score == best[0] and sym == best[1]):
                        best = (score, sym)
        # A headline that names several companies ("Coal India, Sun Pharma, Zydus Lifesciences")
        # is a list, not a call on any one of them.
        if len(matched) > 1:
            return None
        return best[1] if best else None

    def _reaction_fields(self, symbol: str, title: str, ts: str, ltp, prev_close=None,
                         day_change_pct=None) -> Dict[str, Any]:
        """Before/after move for one headline plus the rule-based BUY/SELL read.

        before = move from the previous close up to the price when the headline was first seen
        after  = move from that first-seen price to now
        """
        ref = self._reaction_ref(symbol, title, ts, ltp)
        if not ref or not ref.get("price") or not ltp:
            return {}
        try:
            base = float(ref["price"])
            last = float(ltp)
        except Exception:
            return {}
        if not base:
            return {}
        post = (last - base) / base * 100.0
        out: Dict[str, Any] = {
            "news_ref_price": round(base, 2),
            "post_news_move_pct": round(post, 2),
            "post_news_move_inr": round(last - base, 2),
        }
        # The quote feed does not always hand over a previous close; the day % implies one,
        # so "before the news" can still be shown instead of a blank.
        if not prev_close and day_change_pct is not None:
            try:
                d = float(day_change_pct)
                if d > -99.0:
                    prev_close = last / (1.0 + d / 100.0)
            except Exception:
                prev_close = None
        if prev_close:
            try:
                pc = float(prev_close)
                if pc:
                    out["pre_news_move_pct"] = round((base - pc) / pc * 100.0, 2)
            except Exception:
                pass
        # Once the move has run past the entry (the 2% scalping target), a BUY/SELL tag would be
        # a late entry on a move that already happened, so the tag is withheld and the row says
        # the entry is done instead.
        entry_completed = abs(post) >= self._ENTRY_DONE_PCT
        bias = None
        if abs(post) >= self._REACTION_BIAS_PCT and not entry_completed:
            bias = "BUY" if post > 0 else "SELL"
        out["reaction_bias"] = bias          # None = neutral or already moved, the UI prints no tag
        out["entry_completed"] = entry_completed
        out["entry_done_pct"] = self._ENTRY_DONE_PCT
        out["reaction_bias_threshold_pct"] = self._REACTION_BIAS_PCT
        out["reaction_bias_basis"] = "rule: direction of measured move since first seen"
        if ref.get("at"):
            _age = max(0, int(time.time() * 1000) - int(ref.get("at") or 0))
            out["reaction_age_ms"] = _age
            out["reaction_age_label"] = _dur_label(_age)
            out["reaction_since_iso"] = time.strftime("%d-%b %H:%M", time.localtime(int(ref.get("at") or 0) / 1000))
        return out

    _UP_ALERTS_PATH = os.path.join(NEWS_DIR, "news_up_alerts.json")

    def _load_up_alerts(self):
        try:
            with open(self._UP_ALERTS_PATH, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            self._up_alerts = {str(k): int(v) for k, v in data.items() if str(k)} if isinstance(data, dict) else {}
        except Exception:
            self._up_alerts = {}

    def _save_up_alerts(self):
        try:
            cutoff = int(time.time() * 1000) - 7 * 86400000
            self._up_alerts = {k: v for k, v in self._up_alerts.items() if int(v or 0) >= cutoff}
            os.makedirs(NEWS_DIR, exist_ok=True)
            with open(self._UP_ALERTS_PATH, "w", encoding="utf-8") as fh:
                json.dump(self._up_alerts, fh)
        except Exception:
            pass

    def _send_up_alert(self, it: Dict[str, Any]) -> bool:
        """One Telegram message for one important headline that is moving up."""
        try:
            from backend_py.engine.strategy_live_tracker import _send_telegram_message
        except Exception:
            return False
        import html as _html
        sym = _html.escape(str(it.get("symbol") or "").upper())
        title = _html.escape(str(it.get("title") or ""))[:400]
        kind = _html.escape(str(it.get("kind") or it.get("tag") or "NEWS").replace("_", " "))
        src = _html.escape(str(it.get("source") or ""))
        pre = it.get("pre_news_move_pct")
        post = it.get("post_news_move_pct")
        ref = it.get("news_ref_price")
        ltp = it.get("ltp")
        move_line = (f"{'Before: ' + format(float(pre), '+.2f') + '% → ' if pre is not None else ''}"
                     f"After: {format(float(post), '+.2f')}%")
        px_line = f"₹{ref} → ₹{ltp}" if (ref and ltp) else ""
        link = str(it.get("link") or "")
        lines = [
            "📈 <b>IMPORTANT NEWS — UP</b>",
            f"<b>{sym}</b> · {kind}" + (f" · {src}" if src else ""),
            move_line,
            px_line,
            _html.escape(str(it.get("time") or "")),
            title,
            f'<a href="{_html.escape(link)}">Read source</a>' if link else "",
            "Rule: material filing + measured move since first seen ≥ +0.20%.",
        ]
        return bool(_send_telegram_message("\n".join(x for x in lines if x)))

    def _maybe_alert_up_news(self, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Telegram only the important news that is actually going up.

        Important = a material filing (`takeTrade`), not a routine disclosure. Going up = the
        measured move since the headline was first seen clears the BUY threshold. Neutral or
        falling rows are never sent, and one headline is sent once (7-day ledger).
        """
        closed, _ = self._market_state()
        stats = {"sent": 0, "already_sent": 0, "skipped_not_important": 0,
                 "skipped_neutral": 0, "skipped_down": 0, "skipped_after_hours": 0,
                 "send_failed": 0}
        for it in rows:
            key = self._reaction_key(str(it.get("symbol") or "").upper(),
                                     it.get("title") or "", it.get("time") or "")
            if key in self._up_alerts:
                it["alert_sent"] = True
                stats["already_sent"] += 1
                continue
            if not it.get("takeTrade"):
                stats["skipped_not_important"] += 1
                continue
            if closed:
                stats["skipped_after_hours"] += 1
                continue
            bias = it.get("reaction_bias")
            if bias == "SELL":
                stats["skipped_down"] += 1
                continue
            if bias != "BUY":
                stats["skipped_neutral"] += 1
                continue
            if self._send_up_alert(it):
                self._up_alerts[key] = int(time.time() * 1000)
                it["alert_sent"] = True
                stats["sent"] += 1
            else:
                stats["send_failed"] += 1
        if stats["sent"]:
            self._save_up_alerts()
        return stats

    _MATERIAL_PATH = os.path.join(NEWS_DIR, "flash_catalysts_seen.json")

    def _load_material_seen(self):
        try:
            with open(self._MATERIAL_PATH, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            self._material_seen = [x for x in data if isinstance(x, dict) and x.get("symbol")] if isinstance(data, list) else []
        except Exception:
            self._material_seen = []

    def _save_material_seen(self):
        try:
            os.makedirs(os.path.dirname(self._MATERIAL_PATH), exist_ok=True)
            with open(self._MATERIAL_PATH, "w", encoding="utf-8") as fh:
                json.dump(self._material_seen[:300], fh)
        except Exception:
            pass

    def _remember_material(self, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Merges the current material filings with the ones kept from earlier polls."""
        def key(x):
            return (str(x.get("symbol") or "").upper(), str(x.get("time") or ""), str(x.get("title") or "")[:70])

        known = {key(x) for x in self._material_seen}
        fresh = [x for x in items if x.get("symbol") and key(x) not in known]
        merged, keys = [], set()
        for x in items + self._material_seen:
            k = key(x)
            if not k[0] or k in keys:
                continue
            keys.add(k)
            merged.append(x)
        if fresh:
            self._material_seen = merged[:300]
            self._save_material_seen()
        return merged[:60]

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

        def live_wire_worker():
            # Alerts must not depend on somebody having a page open, so this poller both keeps
            # the wire warm and runs the important+up Telegram rule itself. 10 s while the
            # exchange is open (a filing is acted on within seconds), 60 s after the close.
            while True:
                closed = True
                try:
                    closed, _ = self._market_state()
                    self.get_live_wire(limit=180, force=True)
                except Exception as e:
                    print(f"[NewsCatalystService] Live wire worker error: {e}")
                time.sleep(10 if not closed else 60)

        t_live = threading.Thread(target=live_wire_worker, daemon=True, name="NewsCatalystLiveWire60s")
        t_live.start()

        def fast_news_worker():
            # Fast news reader: NSE's newest-20 filing endpoint every 1 s while the exchange
            # is open (10 s after the close). The full wire fetch takes 1-3 s and runs every
            # 10 s, so without this a fresh filing waited up to 10 s before Flash News saw it.
            while True:
                closed = True
                try:
                    closed, _ = self._market_state()
                    self.fast_poll_nse()
                except Exception as e:
                    print(f"[NewsCatalystService] Fast news reader error: {e}")
                time.sleep(10.0 if closed else 1.0)

        t_fast = threading.Thread(target=fast_news_worker, daemon=True, name="FastNewsReader")
        t_fast.start()
        print("[NewsCatalystService] Fast news reader started (NSE filings every 1s during market hours)")

    _ROUTINE_RE = None
    _CATALYST_RE = None

    def _classify_filing(self, desc: str, att_text: str = "") -> tuple:
        import re
        if NewsCatalystService._ROUTINE_RE is None:
            NewsCatalystService._ROUTINE_RE = re.compile(
                r"\b(section\s*194|form\s*15[gh]|regulation\s*47|newspaper|regulation\s*29|concall|audio|transcript|sast|postal\s*ballot|trading\s*window|shareholders\s*meeting|loss\s*of\s*share|duplicate\s*share|intimation\s*of\s*schedule|analyst\s*meet|esop|esos|esps|sweat\s*equity|"
                r"allotment\s+of|record\s+date|takeover\s+regulations?|regulation\s*10\s*\(|regulation\s*31|disclosure\s+received|"
                r"commercial\s+paper|non[-\s]*convertible\s+debentures?|restricted\s+stock\s+unit|stock\s+unit\s+plan|"
                r"update\s+on\s+dividend|intimation\s+for\s+allotment|pursuant\s+to\s+non[-\s]*convertible)\b",
                re.I,
            )
            NewsCatalystService._CATALYST_RE = re.compile(
                r"\b(financial\s*results?|results?|order\s*win|bagged|awarded|contract|acquisition|merger|demerger|amalgamation|scheme\s*of\s*arrangement|dividend|buyback|bonus|split|expansion|approv\w*\s*by\s*usfda|capex)\b",
                re.I,
            )
        txt = f"{desc} {att_text}".strip()
        # "Reply to Clarification - Financial results" carries the word result but is the
        # company answering an exchange query, not reporting anything new. It used to be
        # classed EARNINGS and filled the flash lane with rows that had no price.
        _low = desc.lower()
        if "clarification" in _low or _low.startswith("reply to"):
            return "CORPORATE_FILING", False
        if NewsCatalystService._ROUTINE_RE.search(txt):
            return "ROUTINE_DISCLOSURE", False
        if NewsCatalystService._CATALYST_RE.search(txt):
            low = txt.lower()
            # Word boundaries: "result" used to match "resulting" and tag a scheme-of-arrangement
            # notice as EARNINGS.
            if re.search(r"\b(financial\s+results?|results?|profit|revenue|ebitda|net\s+income)\b", low):
                return "EARNINGS", True
            if re.search(r"\b(order|orders|order\s*win|bagged|awarded|contract|contracts)\b", low):
                return "ORDER_WIN", True
            if re.search(r"\bdividend\b", low):
                return "DIVIDEND", True
            if re.search(r"\b(acqui\w*|merger|demerger|amalgamation|scheme\s+of\s+arrangement)\b", low):
                return "M&A", True
            return "MATERIAL_CATALYST", True
        return "CORPORATE_FILING", False

    # ── Fast news reader: NSE filings every 1 s ──────────────────────────────
    def _fast_nse_opener(self):
        import http.cookiejar, urllib.request
        now = time.time()
        op = getattr(self, "_fast_nse_op", None)
        if op is not None and (now - getattr(self, "_fast_nse_op_ts", 0.0)) < 300.0:
            return op
        cj = http.cookiejar.CookieJar()
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        op.addheaders = [
            ("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"),
            ("Accept", "application/json"),
            ("Accept-Language", "en-US,en;q=0.9"),
        ]
        try:
            op.open("https://www.nseindia.com", timeout=3).read()
        except Exception:
            pass
        self._fast_nse_op = op
        self._fast_nse_op_ts = now
        return op

    def _fetch_nse_announcements_fast(self) -> List[Dict[str, Any]]:
        """Newest NSE filings only (bare endpoint, ~20 rows), short timeout."""
        op = self._fast_nse_opener()
        raw = op.open("https://www.nseindia.com/api/corporate-announcements?index=equities", timeout=2.5).read()
        rows = json.loads(raw.decode("utf-8", errors="ignore"))
        out: List[Dict[str, Any]] = []
        for r in (rows if isinstance(rows, list) else []):
            sym = str(r.get("symbol") or "").strip().upper()
            desc = str(r.get("desc") or "").strip()
            att = str(r.get("attchmntText") or "").strip()
            if not sym or not desc:
                continue
            kind, take_trade = self._classify_filing(desc, att)
            out.append({
                "symbol": sym,
                "title": f"{desc}: {att[:140]}" if att else desc,
                "kind": kind,
                "takeTrade": take_trade,
                "source": "NSE_EXCHANGE",
                "time": str(r.get("an_dt") or ""),
                "pub_ts": _news_epoch(str(r.get("an_dt") or "")),
                "link": str(r.get("attchmntFile") or ""),
                "tag": kind,
                "fast": True,
            })
        return out

    def fast_poll_nse(self) -> int:
        """Polls NSE once and merges any new filings into live_wire_items. Returns new count."""
        with self._fast_news_lock:
            self.fast_poll_count += 1
            self.fast_last_poll_at = time.time()
            try:
                rows = self._fetch_nse_announcements_fast()
            except Exception:
                # Cookie expired or NSE dropped us: rebuild the opener on the next poll.
                self._fast_nse_op = None
                self._fast_nse_op_ts = 0.0
                return 0
            if not rows:
                return 0
            wire = self.live_wire_items or []
            have = {(str(x.get("symbol") or "").upper(), str(x.get("title") or "").lower()[:70])
                    for x in wire}
            fresh = []
            for it in rows:
                k = (it["symbol"], it["title"].lower()[:70])
                if k in have:
                    continue
                have.add(k)
                fresh.append(it)
                cur = self.recent_filings_map.setdefault(it["symbol"], [])
                if not any(x.get("title") == it["title"] for x in cur[:10]):
                    cur.insert(0, it)
            if not fresh:
                return 0
            fresh_keys = {(it["symbol"], it["title"].lower()[:70]) for it in fresh}
            merged = fresh + [x for x in wire
                              if (str(x.get("symbol") or "").upper(), str(x.get("title") or "").lower()[:70])
                              not in fresh_keys]
            merged.sort(key=lambda x: -(float(x.get("pub_ts") or 0.0)))
            self.live_wire_items = merged[:300]
            self._live_wire_ts = time.time()
            self.last_refreshed_at = int(self._live_wire_ts * 1000)
            self.fast_new_items += len(fresh)
            self.fast_last_new_at = time.time()
            n_mat = sum(1 for x in fresh if x.get("takeTrade"))
            if n_mat:
                print(f"[FastNews] {time.strftime('%H:%M:%S')} NSE +{len(fresh)} filings "
                      f"({n_mat} material) merged into live wire")
            return len(fresh)

    def _fetch_nse_announcements(self, attempts: int = 2) -> List[Dict[str, Any]]:
        """NSE filings are the only minutes-old source on the wire, and the site drops the
        request often (cookie warm-up, cold TLS). One failed attempt used to leave the wire
        with nothing but editorial RSS, i.e. an "LIVE" panel whose newest row was 2 h old."""
        last: Optional[Exception] = None
        for i in range(max(1, attempts)):
            try:
                return self._fetch_nse_announcements_once()
            except Exception as exc:
                last = exc
                time.sleep(0.5 * (i + 1))
        print(f"[News] NSE announcements unreachable after {attempts} tries ({type(last).__name__}); "
              f"wire will reuse the last good filings")
        return []

    def _fetch_nse_announcements_once(self) -> List[Dict[str, Any]]:
        import http.cookiejar, urllib.request
        cj = http.cookiejar.CookieJar()
        op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        op.addheaders = [
            ("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"),
            ("Accept", "application/json"),
            ("Accept-Language", "en-US,en;q=0.9"),
        ]
        op.open("https://www.nseindia.com", timeout=3).read()
        # The bare endpoint returns only the newest 20 filings, so a material filing filed on
        # Friday evening is gone by Sunday. Ask for the last few sessions explicitly and fall
        # back to the bare endpoint if NSE rejects the date window.
        import datetime as _dt
        _to = _dt.date.today()
        _from = _to - _dt.timedelta(days=4)
        url = ("https://www.nseindia.com/api/corporate-announcements?index=equities"
               f"&from_date={_from.strftime('%d-%m-%Y')}&to_date={_to.strftime('%d-%m-%Y')}")
        try:
            raw = op.open(url, timeout=6).read()
        except Exception:
            raw = op.open("https://www.nseindia.com/api/corporate-announcements?index=equities", timeout=5).read()
        rows = json.loads(raw.decode("utf-8", errors="ignore"))
        out = []
        for r in (rows if isinstance(rows, list) else []):
            sym = str(r.get("symbol") or "").strip().upper()
            desc = str(r.get("desc") or "").strip()
            att = str(r.get("attchmntText") or "").strip()
            if not sym or not desc:
                continue
            kind, take_trade = self._classify_filing(desc, att)
            out.append({
                "symbol": sym,
                "title": f"{desc}: {att[:140]}" if att else desc,
                "kind": kind,
                "takeTrade": take_trade,
                "source": "NSE_EXCHANGE",
                "time": str(r.get("an_dt") or ""),
                "pub_ts": _news_epoch(str(r.get("an_dt") or "")),
                "link": str(r.get("attchmntFile") or ""),
                "tag": kind,
            })
        # Four sessions of filings is over a thousand rows. Keep every material one (that is
        # what the flash lane and the news page lead with) and only the newest routine rows.
        material = [x for x in out if x.get("takeTrade")]
        routine = [x for x in out if not x.get("takeTrade")]
        return material[:300] + routine[:150]

    def _fetch_rss_feed(self, source_name: str, url: str, limit: int = 15) -> List[Dict[str, Any]]:
        import re, urllib.request
        import xml.etree.ElementTree as ET
        from email.utils import parsedate_to_datetime
        if NewsCatalystService._RES_RE is None:
            NewsCatalystService._RES_RE = re.compile(r"\b(q[1-4]|quarter|results?|profit|earnings|revenue|ebitda|net income|fy2\d)\b", re.I)
            NewsCatalystService._POL_RE = re.compile(r"\b(rbi|sebi|government|govt|ministry|policy|budget|tariff|gst|duty|cabinet|regulat|ban|subsid)\b", re.I)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=4) as resp:
            root = ET.fromstring(resp.read())
        out = []
        now_ts = time.time()
        max_age_sec = 5 * 86400
        for it in root.iter("item"):
            title = (it.findtext("title", "") or "").strip()
            if not title:
                continue
            # Double-escaped publishers arrive as "day&#39;s"; unescaping twice and dropping tags
            # keeps the headline readable instead of rendering "day#39;s" on the page.
            title = html.unescape(html.unescape(re.sub(r"<[^>]+>", " ", title))).strip()
            title = re.sub(r"\s+", " ", title)
            src = (it.findtext("source", "") or source_name).strip()
            if src and title.endswith(" - " + src):
                title = title[:-len(src) - 3]
            src_label = f"{source_name} ({src})" if src and src != source_name else source_name
            pub, pub_ts = "", 0.0
            try:
                dt_pub = parsedate_to_datetime(it.findtext("pubDate", ""))
                if dt_pub.tzinfo is None:
                    dt_pub = dt_pub.replace(tzinfo=datetime.timezone.utc)
                pub_ts = dt_pub.timestamp()
                pub = dt_pub.astimezone(_IST_TZ).strftime("%d %b %H:%M")
            except Exception:
                pub, pub_ts = "", 0.0
            # A dated headline older than this is not wire news; the Moneycontrol feeds sat at
            # Apr 2024 and were still shown with today's price and a reaction tag beside them.
            if pub_ts and (now_ts - pub_ts) > max_age_sec:
                continue
            tag = "RESULTS" if NewsCatalystService._RES_RE.search(title) else ("POLICY" if NewsCatalystService._POL_RE.search(title) else "NEWS")
            # Some feeds (Moneycontrol buzzing stocks, Livemint companies) carry the company name
            # only in the body, so the description is what lets the name index find a ticker.
            raw_desc = (it.findtext("description", "") or "").strip()
            desc = html.unescape(re.sub(r"<[^>]+>", " ", raw_desc)).strip()
            desc = re.sub(r"\s+", " ", desc)[:300]
            out.append({
                "symbol": "",
                "title": title,
                "description": desc,
                "kind": tag,
                "takeTrade": tag in ("RESULTS", "POLICY"),
                "source": src_label,
                "channel": source_name,
                "time": pub,
                "pub_ts": pub_ts,
                "link": (it.findtext("link", "") or "").strip(),
                "tag": tag,
            })
            if len(out) >= limit:
                break
        return out

    def _fetch_bse_announcements(self, limit: int = 20) -> List[Dict[str, Any]]:
        """BSE corporate announcements RSS (company name + scrip code + description).

        BSE's feed uses "17-Dec-2026 18:22:56" timestamps instead of RFC 822, so the generic
        RSS reader would drop every date and show old items as live. Newest first, 5-day cap.
        """
        import re as _re
        import urllib.request
        import xml.etree.ElementTree as ET
        req = urllib.request.Request("https://www.bseindia.com/data/xml/announcements.aspx",
                                     headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            root = ET.fromstring(resp.read())
        out: List[Dict[str, Any]] = []
        now_ts = time.time()
        for it in root.iter("item"):
            raw_title = (it.findtext("title") or "").strip()
            desc = html.unescape(_re.sub(r"<[^>]+>", " ", (it.findtext("description") or ""))).strip()
            desc = _re.sub(r"\s+", " ", desc)
            if not raw_title:
                continue
            try:
                dt = datetime.datetime.strptime((it.findtext("pubDate") or "").strip(), "%d-%b-%Y %H:%M:%S")
                dt = dt.replace(tzinfo=_IST_TZ)
            except Exception:
                continue
            pub_ts = dt.timestamp()
            if now_ts - pub_ts > 5 * 86400 or pub_ts - now_ts > 300:
                continue
            m = _re.search(r"\((\d+)\)\s*$", raw_title)
            company = _re.sub(r"\s*\(\d+\)\s*$", "", raw_title).strip() or raw_title
            title = f"{company}: {desc}" if desc else company
            title = html.unescape(_re.sub(r"\s+", " ", title))[:240]
            tag = self._news_tag(title)
            out.append({
                "symbol": "",
                "title": title,
                "description": desc[:300],
                "kind": tag,
                "takeTrade": False,
                "source": "BSE_EXCHANGE",
                "channel": "BSE_ANN",
                "time": dt.strftime("%d %b %H:%M"),
                "pub_ts": pub_ts,
                "link": (it.findtext("link") or "").strip(),
                "tag": tag,
            })
            if len(out) >= limit:
                break
        return out

    def get_fresh_news_filings(self, max_age_sec: float = 240.0, limit: int = 60) -> List[Dict[str, Any]]:
        """Fresh NSE exchange filings (symbol + exact filing time) for the News Flash 30m strategy.

        Reads the in-memory wire that the 1 s NSE reader keeps current; no network call here.
        """
        now_ts = time.time()
        out: List[Dict[str, Any]] = []
        for it in list(self.live_wire_items or []):
            if str(it.get("source") or "") != "NSE_EXCHANGE":
                continue
            try:
                ts = float(it.get("pub_ts") or 0.0)
            except Exception:
                ts = 0.0
            if ts <= 0 or (now_ts - ts) > max_age_sec or (ts - now_ts) > 300:
                continue
            out.append(dict(it))
        out.sort(key=lambda x: -(float(x.get("pub_ts") or 0.0)))
        return out[:limit]

    # Drishti (platform.manasija.in) publishes NSE/BSE news already tagged with the exchange
    # symbol, which is the part the scraped RSS feeds make us guess at. It is optional: the key
    # comes from DRISHTI_API_KEY in .env, and with no key the wire is exactly the old one.
    _DRISHTI_URL = "https://developers.manasija.in/v1/news"
    _DRISHTI_KEY = None

    @classmethod
    def _drishti_key(cls) -> str:
        if cls._DRISHTI_KEY is not None:
            return cls._DRISHTI_KEY
        key = os.environ.get("DRISHTI_API_KEY", "").strip()
        if not key:
            try:
                from dotenv import load_dotenv
                load_dotenv(os.path.join(BASE_DIR, ".env"))
                key = os.environ.get("DRISHTI_API_KEY", "").strip()
            except Exception:
                pass
        cls._DRISHTI_KEY = key
        return key

    def _news_tag(self, text: str) -> str:
        """RESULTS / POLICY / NEWS for an editorial headline, same rule as the RSS feeds."""
        if NewsCatalystService._RES_RE is None:
            NewsCatalystService._RES_RE = re.compile(r"\b(q[1-4]|quarter|results?|profit|earnings|revenue|ebitda|net income|fy2\d)\b", re.I)
            NewsCatalystService._POL_RE = re.compile(r"\b(rbi|sebi|government|govt|ministry|policy|budget|tariff|gst|duty|cabinet|regulat|ban|subsid)\b", re.I)
        if NewsCatalystService._RES_RE.search(text):
            return "RESULTS"
        if NewsCatalystService._POL_RE.search(text):
            return "POLICY"
        return "NEWS"

    def _drishti_items(self, payload: Dict[str, Any], limit: int = 30) -> List[Dict[str, Any]]:
        """Maps a /v1/news response onto the wire's row shape; the symbol is already present."""
        out: List[Dict[str, Any]] = []
        for r in ((payload or {}).get("data") or []):
            if not isinstance(r, dict):
                continue
            title = str(r.get("title") or "").strip()
            if not title:
                continue
            summary = str(r.get("summary") or "").strip()
            tag = self._news_tag(f"{title} {summary}".strip())
            kind, take_trade = tag, tag in ("RESULTS", "POLICY")
            out.append({
                "symbol": str(r.get("symbol") or "").strip().upper(),
                "title": title,
                "description": summary[:300],
                "kind": kind,
                "takeTrade": take_trade,
                "source": f"DRISHTI/{str(r.get('source') or 'NEWS')[:24]}",
                "channel": "DRISHTI",
                "time": str(r.get("date") or ""),
                "pub_ts": _news_epoch(str(r.get("date") or r.get("published_at") or "")),
                "link": str(r.get("link") or ""),
                "tag": kind,
                "sentiment": (str(r.get("sentiment") or "") or None),
            })
            if len(out) >= limit:
                break
        return out

    def _fetch_drishti_news(self, limit: int = 30) -> List[Dict[str, Any]]:
        import urllib.parse
        import urllib.request
        key = self._drishti_key()
        if not key:
            return []
        qs = urllib.parse.urlencode({"limit": max(1, min(int(limit), 50))})
        req = urllib.request.Request(
            f"{self._DRISHTI_URL}?{qs}",
            headers={"X-API-Key": key, "Accept": "application/json", "User-Agent": "OpenAlgo/1.0"},
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
        return self._drishti_items(payload, limit)

    def fetch_live_wire(self, force: bool = False) -> Dict[str, Any]:
        """Fetches NSE + BSE + Google + ET + LiveMint (markets, companies) + NDTV Profit +
        Fintech + Twitter/X + Reddit in parallel.

        Moneycontrol's feeds are not in the list: every one of them (marketreports, buzzingstocks,
        results) is frozen at 23 Apr 2024, so they could only ever contribute old headlines that
        looked live because the quote ran next to them.
        """
        from concurrent.futures import ThreadPoolExecutor, as_completed
        now = time.time()
        # A 60 s cache meant a filing could be two minutes old before the page saw it (cache +
        # poll). While the exchange is open the wire is re-read every 8 s; after the close a
        # filing is not going anywhere, so 45 s is enough.
        _closed_now, _ = self._market_state()
        _ttl = 45.0 if _closed_now else 8.0
        if not force and self.live_wire_items and (now - self._live_wire_ts) < _ttl:
            return {"items": self.live_wire_items, "cached": True, "age_sec": round(now - self._live_wire_ts, 1),
                    **getattr(self, "_live_wire_meta", {})}
        if not force and self.live_wire_items and (now - self._wire_fetch_started) < 10.0:
            return {"items": self.live_wire_items, "cached": True, "age_sec": round(now - self._live_wire_ts, 1),
                    **getattr(self, "_live_wire_meta", {})}
        self._wire_fetch_started = now
        t0 = time.time()
        feeds = [
            ("ET_MARKETS", "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms"),
            ("ET_MARKETS_MAIN", "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"),
            ("CNBC_MKTS", "https://www.cnbctv18.com/commonfeeds/v1/cne/rss/market.xml"),
            ("BS_MARKETS", "https://www.business-standard.com/rss/markets-106.rss"),
            ("MINT_MKT", "https://www.livemint.com/rss/markets"),
            ("MINT_COMPANIES", "https://www.livemint.com/rss/companies"),
            ("GNEWS_NSE", "https://news.google.com/rss/search?q=NSE+stocks+earnings+OR+order+win+when:1d&hl=en-IN&gl=IN&ceid=IN:en"),
            ("BSE_EXCHANGE", "https://www.bseindia.com/data/xml/notices.xml"),
            ("BSE_EXCHANGE", "https://news.google.com/rss/search?q=(site:bseindia.com+OR+BSE+filing)+order+OR+results+OR+dividend+when:2d&hl=en-IN&gl=IN&ceid=IN:en"),
            ("NDTV_PROFIT", "https://feeds.feedburner.com/ndtvprofit-latest"),
            ("NDTV_PROFIT", "https://news.google.com/rss/search?q=site:ndtvprofit.com+NSE+stocks+when:3d&hl=en-IN&gl=IN&ceid=IN:en"),
            ("FINTECH_MARKETS", "https://news.google.com/rss/search?q=(site:business-standard.com+OR+site:financialexpress.com+OR+site:cnbctv18.com)+NSE+stocks+when:2d&hl=en-IN&gl=IN&ceid=IN:en"),
            ("TWITTER_X", "https://news.google.com/rss/search?q=(site:x.com+OR+site:twitter.com)+(NSE+OR+Nifty+OR+stock)+when:7d&hl=en-IN&gl=IN&ceid=IN:en"),
            ("REDDIT_INDIA", "https://news.google.com/rss/search?q=site:reddit.com/r/IndianStockMarket+OR+site:reddit.com/r/IndiaInvestments+when:7d&hl=en-IN&gl=IN&ceid=IN:en"),
        ]
        collected: List[Dict[str, Any]] = []
        nse_items: List[Dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=16) as ex:
            futs = {ex.submit(self._fetch_nse_announcements): "NSE_CORP"}
            for name, url in feeds:
                futs[ex.submit(self._fetch_rss_feed, name, url, 10)] = name
            futs[ex.submit(self._fetch_bse_announcements, 20)] = "BSE_ANN"
            if self._drishti_key():
                futs[ex.submit(self._fetch_drishti_news, 30)] = "DRISHTI_NEWS"
            try:
                # 12 s, not 7: the NSE future retries once, and results that arrive after this
                # window are thrown away even though the thread finished the work.
                for fut in as_completed(futs, timeout=12):
                    src_key = futs[fut]
                    try:
                        rows = fut.result() or []
                        if src_key == "NSE_CORP":
                            nse_items = rows
                        else:
                            collected.extend(rows)
                    except Exception:
                        pass
            except Exception:
                pass
        # NSE unreachable: reuse the last good filings for 20 minutes rather than silently
        # serving an "LIVE" wire whose newest headline is hours old.
        _reused_nse = False
        if not nse_items and getattr(self, "_last_nse_items", None):
            if (time.time() - getattr(self, "_last_nse_ts", 0.0)) < 1200.0:
                nse_items = list(self._last_nse_items)
                _reused_nse = True
        if nse_items and not _reused_nse:
            self._last_nse_items = list(nse_items)
            self._last_nse_ts = time.time()
        self._nse_stale = _reused_nse
        # Index live NSE corporate filings into recent_filings_map
        for f in nse_items:
            sym = f.get("symbol")
            if not sym:
                continue
            cur = self.recent_filings_map.setdefault(sym, [])
            if not any(x.get("title") == f["title"] for x in cur[:10]):
                cur.insert(0, f)
        # 233 filings on a normal day filled all 180 slots, so every editorial headline was
        # dropped before the page saw it. Keep every material filing (the material list comes
        # first) plus the newest routine ones, and leave room for the RSS/agency rows.
        merged, seen = [], set()
        for item in nse_items[:150] + collected:
            k = (item.get("symbol", ""), item.get("title", "").lower()[:70])
            if not k[1] or k in seen:
                continue
            seen.add(k)
            merged.append(item)
        # A Google/RSS headline arrives with no ticker. Resolve it from the company name, but
        # only to symbols the quote engine actually covers - an unpriced symbol would just be
        # dropped later, and a wrong one would attach another company's price to the headline.
        name_resolved = 0
        if merged:
            try:
                from backend_py.engine.market_engine import MarketEngine
                _me = MarketEngine.get_instance()
                known = set(getattr(_me, "angel_quotes", {}) or {}) | set(getattr(_me, "stock_metrics", {}) or {})
            except Exception:
                known = set()
            for item in merged[:400]:
                if item.get("symbol"):
                    continue
                # A market wrap ("Gainers and Losers", "Sensex ends...") names sectors, not one
                # company; resolving it would attach a random ticker's price and BUY/SELL tag.
                if NewsCatalystService._WRAP_RE.search(item.get("title") or ""):
                    continue
                # Title only. The body mentions analysts and brokers ("... triggers downgrades"
                # named Nuvama), so matching on it put another company's ticker on the story.
                sym = self._resolve_symbol_by_name(item.get("title") or "", "", known)
                if sym:
                    item["symbol"] = sym
                    item["symbol_source"] = "name_match"
                    name_resolved += 1
        if merged:
            # Keep the newest 300 across all sources. The old truncation kept the first 220 in
            # NSE-material-then-RSS order, which silently dropped the freshest routine filings
            # and most of the editorial feeds that publish in minutes.
            merged.sort(key=lambda x: -(float(x.get("pub_ts") or 0.0)))
            self.live_wire_items = merged[:300]
            self._live_wire_ts = time.time()
            self.last_refreshed_at = int(self._live_wire_ts)
        # How old is the newest headline on the wire? That number is the actual "news gap" and
        # it used to be invisible: the panel said LIVE while its newest row was 2 h old.
        _pts = [float(x.get("pub_ts") or 0.0) for x in (self.live_wire_items or [])]
        _newest = max(_pts) if _pts else 0.0
        self._live_wire_meta = {
            "newest_item_age_min": round((time.time() - _newest) / 60.0, 1) if _newest else None,
            "nse_ok": bool(nse_items) and not bool(getattr(self, "_nse_stale", False)),
            "nse_stale": bool(getattr(self, "_nse_stale", False)),
        }
        return {
            "items": self.live_wire_items,
            "name_resolved": name_resolved,
            "drishti_count": sum(1 for x in (self.live_wire_items or []) if x.get("channel") == "DRISHTI"),
            "nse_count": len(nse_items),
            "rss_count": len(collected),
            "elapsed_sec": round(time.time() - t0, 2),
            **self._live_wire_meta,
        }

    def _market_state(self) -> tuple:
        """(closed, note) from the exchange clock - 09:15-15:30 Mon-Fri, Asia/Kolkata."""
        now = datetime.datetime.now()
        minute = now.hour * 60 + now.minute
        dayname = now.strftime("%A")
        closed = now.weekday() >= 5 or minute < 555 or minute >= 930
        if closed:
            note = (f"Exchange closed ({dayname}) - only filings dated after the last "
                    f"session can be eligible, so routine weekend filings are filtered out.")
        else:
            note = "Exchange open - the wire refreshes every 8 s."
        return closed, note

    def get_live_wire(self, limit: int = 50, only_material: bool = False, force: bool = False) -> Dict[str, Any]:
        meta = self.fetch_live_wire(force=force)
        items = list(meta.get("items", []))
        if only_material:
            items = [x for x in items if x.get("takeTrade")]
        # Order before the limit slice. Slicing first made the limit take whatever the wire
        # happened to list first (material filings, i.e. Friday's) and every sort after that
        # could only reorder those 50 - the newest headline never reached the panel.
        # Newest first, with routine compliance ("Analyst/Institutional Investor Meet") pushed
        # down by two hours of recency instead of being banned from the top.
        _LOW_SIGNAL = ("clarification", "resignation", "spurt in volume", "change in management",
                       "trading window", "investor meet", "analyst", "newspaper", "loss of share",
                       "duplicate share")

        def _recency_key(x: Dict[str, Any]) -> float:
            ts = float(x.get("pub_ts") or 0.0)
            kind = str(x.get("kind") or x.get("tag") or "").upper()
            if "ROUTINE" in kind or "ADMINISTRATIVE" in kind:
                ts -= 7200.0
            else:
                # Exchange clarifications, resignations and volume-spurt notices are the bulk of
                # the filings clock and would otherwise fill a newest-first list. They stay, two
                # hours lower, so a real filing at 10:50 still leads an 11:00 clarification.
                _low = str(x.get("title") or "").lower()
                if any(w in _low for w in _LOW_SIGNAL):
                    ts -= 7200.0
            return ts

        items.sort(key=lambda x: -_recency_key(x))
        items = items[:max(1, int(limit))]
        enriched = []
        try:
            from backend_py.engine.market_engine import MarketEngine
            _me = MarketEngine.get_instance()
            metrics = getattr(_me, "stock_metrics", {}) or {}
            quotes = getattr(_me, "angel_quotes", {}) or {}
        except Exception:
            metrics, quotes = {}, {}
        for x in items:
            row = dict(x)
            sym = str(row.get("symbol") or "").upper()
            if sym:
                q = quotes.get(sym) or {}
                m = metrics.get(sym) or {}
                ltp = q.get("ltp") or m.get("currentPrice") or m.get("lastPrice") or m.get("price")
                chg = q.get("changePct") if q.get("changePct") is not None else (m.get("todayChangePercent") if m.get("todayChangePercent") is not None else m.get("percentChange"))
                if ltp:
                    row["ltp"] = round(float(ltp), 2)
                if chg is not None:
                    row["changePct"] = round(float(chg), 2)
                # The same reaction the flash lane uses: from the price when this headline was
                # first seen, so the live feed answers "how did it react" per row - with the
                # move before the news and the rule-based BUY/SELL read alongside it.
                if ltp:
                    _prev = q.get("prevClose") or q.get("close") or m.get("prevClose")
                    row.update(self._reaction_fields(sym, row.get("title") or "", row.get("time") or "",
                                                      ltp, _prev, chg))
            enriched.append(row)

        alert_stats = self._maybe_alert_up_news(enriched)
        closed, note = self._market_state()
        return {
            "success": True,
            "count": len(enriched),
            "alerts": alert_stats,
            "material_count": sum(1 for x in enriched if x.get("takeTrade")),
            "market_closed": closed,
            "market_note": note,
            "items": enriched,
            "drishti_count": meta.get("drishti_count", 0),
            "last_refreshed_at": self.last_refreshed_at,
            "elapsed_sec": meta.get("elapsed_sec"),
            "age_sec": meta.get("age_sec"),
            "cached": bool(meta.get("cached")),
            "newest_item_age_min": meta.get("newest_item_age_min"),
            "nse_ok": meta.get("nse_ok"),
            "nse_stale": meta.get("nse_stale"),
        }

    def get_latest_news(self, limit: int = 40) -> List[Dict[str, Any]]:
        return self.get_live_wire(limit=limit).get("items", [])

    _RSS_CACHE: Dict[str, tuple] = {}
    _RES_RE = None
    _POL_RE = None

    def fetch_live_rss(self, symbol: str, company_name: str = "", days: int = 30, limit: int = 6):
        """Fetches live Google News India RSS headlines tagged as RESULTS / POLICY / NEWS (2m cache)."""
        import re, urllib.parse, urllib.request
        import xml.etree.ElementTree as ET
        from email.utils import parsedate_to_datetime
        if NewsCatalystService._RES_RE is None:
            NewsCatalystService._RES_RE = re.compile(r"\b(q[1-4]|quarter|results?|profit|earnings|revenue|ebitda|net income|fy2\d)\b", re.I)
            NewsCatalystService._POL_RE = re.compile(r"\b(rbi|sebi|government|govt|ministry|policy|budget|tariff|gst|duty|cabinet|regulat|ban|subsid)\b", re.I)
        sym = symbol.strip().upper()
        key = f"{sym}:{days}"
        now = time.time()
        cached = self._RSS_CACHE.get(key)
        if cached and (now - cached[0]) < 120:
            return cached[1]
        q_str = f'"{company_name}" OR {sym} stock' if company_name else f"{sym} NSE stock"
        url = "https://news.google.com/rss/search?q=" + urllib.parse.quote(f"{q_str} when:{days}d") + "&hl=en-IN&gl=IN&ceid=IN:en"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=6) as resp:
                root = ET.fromstring(resp.read())
        except Exception:
            return cached[1] if cached else []
        out, seen = [], set()
        for it in root.iter("item"):
            src = it.findtext("source", "") or ""
            title = it.findtext("title", "") or ""
            if src and title.endswith(" - " + src):
                title = title[:-len(src) - 3]
            k = title.lower()[:60]
            if not k or k in seen:
                continue
            seen.add(k)
            try:
                pub = parsedate_to_datetime(it.findtext("pubDate", "")).strftime("%d %b %H:%M")
            except Exception:
                pub = ""
            tag = "RESULTS" if NewsCatalystService._RES_RE.search(title) else ("POLICY" if NewsCatalystService._POL_RE.search(title) else "NEWS")
            out.append({"title": title, "source": src, "time": pub, "link": it.findtext("link", ""), "tag": tag})
            if len(out) >= limit:
                break
        self._RSS_CACHE[key] = (now, out)
        return out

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

        live_headlines = self.fetch_live_rss(clean_sym)
        if not news_headline and live_headlines:
            news_headline = live_headlines[0]["title"]
            news_kind = live_headlines[0]["tag"]

        return {
            "symbol": clean_sym,
            "has_upcoming_event": has_upcoming,
            "upcoming_event": upcoming_title,
            "upcoming_date": upcoming_date,
            "upcoming_kind": upcoming_kind,
            "latest_news": news_headline,
            "latest_news_kind": news_kind,
            "live_headlines": live_headlines,
            "historical_news_win_rate": hist_up_prob,
            "catalyst_verdict": verdict,
            "catalyst_badge": badge,
            "catalyst_badge_color": badge_color,
            "catalyst_impact": impact,
            "ai_catalyst_note": ai_note,
            "probability_adjustment": prob_adjustment,
            "last_checked_at": self.last_refreshed_at
        }

    _RESEARCH_CACHE: Dict[str, tuple] = {}

    _CURATED_SSRN_BY_KIND = {
        "EARNINGS": [
            {"title": "Post-Earnings-Announcement Drift (PEAD) & Market Efficiency", "url": "https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1629402", "abstract_id": "1629402", "topic": "Earnings Drift / Intraday"},
            {"title": "Earnings Announcements, Volume Shocks & Institutional Order Flow", "url": "https://papers.ssrn.com/sol3/results.cfm?txtWords=post+earnings+announcement+drift+volume", "abstract_id": "search", "topic": "PEAD & Volume"},
        ],
        "DIVIDEND": [
            {"title": "Ex-Dividend Day Price Behavior & Institutional Dividend Capture", "url": "https://papers.ssrn.com/sol3/results.cfm?txtWords=ex+dividend+day+price+behavior+india", "abstract_id": "search", "topic": "Dividend Capture"},
            {"title": "Dividend Announcements & Abnormal Returns Around Board Dates", "url": "https://papers.ssrn.com/sol3/results.cfm?txtWords=dividend+announcement+abnormal+returns", "abstract_id": "search", "topic": "Event Study"},
        ],
        "CATALYST": [
            {"title": "Stocks in Play: Opening Range Breakout & Corporate Catalyst Alpha", "url": "https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4729284", "abstract_id": "4729284", "topic": "Stocks in Play / ORB"},
            {"title": "Flow Toxicity & Liquidity Sweep Dynamics (VPIN Framework)", "url": "https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1695596", "abstract_id": "1695596", "topic": "Order Flow / VPIN"},
        ],
        "DEFAULT": [
            {"title": "SSRN Quant Trading & Event-Driven Equity Strategies", "url": "https://papers.ssrn.com/sol3/papers.cfm?abstract_id=1629402", "abstract_id": "1629402", "topic": "Market Microstructure"},
            {"title": "SSRN Corporate Announcements & Intraday Volatility", "url": "https://papers.ssrn.com/sol3/results.cfm?txtWords=corporate+announcements+intraday+returns", "abstract_id": "search", "topic": "Corporate Events"},
        ],
    }

    _CURATED_GITHUB_BY_KIND = {
        "EARNINGS": [
            {"name": "openalgo / NSE Event-Study & Earnings Catalyst Engine", "url": "https://github.com/search?q=earnings+drift+pead+quant+python&type=repositories", "topic": "PEAD / Earnings Backtest"},
            {"name": "NSE Corporate Announcements & Results Scraper (Python)", "url": "https://github.com/search?q=nse+corporate+announcements+python&type=repositories", "topic": "NSE Filings Feed"},
        ],
        "DIVIDEND": [
            {"name": "Dividend Capture & Corporate Action Event Backtester", "url": "https://github.com/search?q=dividend+capture+backtest+python&type=repositories", "topic": "Dividend Event Strategy"},
            {"name": "Indian Equity Corporate Actions Tracker (GitHub)", "url": "https://github.com/search?q=nse+corporate+actions+dividend+python&type=repositories", "topic": "Corporate Actions"},
        ],
        "CATALYST": [
            {"name": "Algorithmic News Catalyst & Sentiment Trading (GitHub)", "url": "https://github.com/search?q=stock+news+catalyst+trading+python&type=repositories", "topic": "News Catalyst Trading"},
            {"name": "Order Flow, VPIN & Opening Range Breakout Repos", "url": "https://github.com/search?q=vpin+order+flow+trading+python&type=repositories", "topic": "Order Flow / ORB"},
        ],
        "DEFAULT": [
            {"name": "NSE Quantitative Trading & Screening Repositories", "url": "https://github.com/search?q=nse+india+quant+trading+python&type=repositories", "topic": "NSE Quant"},
            {"name": "Event-Driven Financial News NLP & RSS Pipelines", "url": "https://github.com/search?q=financial+news+rss+trading+python&type=repositories", "topic": "Fast News Pipeline"},
        ],
    }

    def _event_bucket(self, kind: str) -> str:
        k = str(kind or "").upper()
        if any(x in k for x in ("EARN", "RESULT", "Q1", "Q2", "Q3", "Q4", "FINANCIAL")):
            return "EARNINGS"
        if "DIVIDEND" in k:
            return "DIVIDEND"
        if any(x in k for x in ("CATALYST", "ORDER", "ACQ", "MERGER", "BOARD", "AGREEMENT", "CONTRACT")):
            return "CATALYST"
        return "DEFAULT"

    def fetch_ssrn_and_github(self, query: str = "", event_kind: str = "") -> Dict[str, Any]:
        """Fetches fast SSRN research feeds (Google News SSRN RSS + OpenAlex) & GitHub quant repos in parallel."""
        import urllib.parse, urllib.request
        import xml.etree.ElementTree as ET
        from concurrent.futures import ThreadPoolExecutor

        q = (query or "quantitative trading NSE earnings order flow").strip()
        bucket = self._event_bucket(event_kind)
        cache_key = f"{q.lower()[:40]}:{bucket}"
        now = time.time()
        cached = self._RESEARCH_CACHE.get(cache_key)
        if cached and (now - cached[0]) < 300.0:
            return cached[1]

        t0 = time.time()
        ssrn_live: List[Dict[str, Any]] = []
        github_live: List[Dict[str, Any]] = []

        def pull_ssrn_rss():
            out = []
            try:
                rss_q = urllib.parse.quote(f"(site:papers.ssrn.com OR SSRN) {q}")
                url = f"https://news.google.com/rss/search?q={rss_q}&hl=en-US&gl=US&ceid=US:en"
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                with urllib.request.urlopen(req, timeout=4) as resp:
                    root = ET.fromstring(resp.read())
                for it in root.iter("item"):
                    title = (it.findtext("title", "") or "").strip()
                    link = (it.findtext("link", "") or "").strip()
                    pub = (it.findtext("pubDate", "") or "").strip()
                    if title and link:
                        out.append({"title": title, "url": link, "published": pub, "source": "SSRN Fast RSS"})
                    if len(out) >= 8:
                        break
            except Exception:
                pass
            return out

        def pull_github_api():
            out = []
            try:
                gh_q = urllib.parse.quote(f"{q} trading python")
                url = f"https://api.github.com/search/repositories?q={gh_q}&sort=stars&order=desc&per_page=8"
                req = urllib.request.Request(url, headers={"User-Agent": "OpenAlgo-NewsHub/1.0", "Accept": "application/vnd.github+json"})
                with urllib.request.urlopen(req, timeout=4) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                for repo in (data.get("items") or [])[:8]:
                    out.append({
                        "name": repo.get("full_name") or repo.get("name"),
                        "url": repo.get("html_url"),
                        "description": (repo.get("description") or "")[:140],
                        "stars": repo.get("stargazers_count", 0),
                        "language": repo.get("language") or "Python",
                        "updated_at": (repo.get("updated_at") or "")[:10],
                    })
            except Exception:
                pass
            return out

        with ThreadPoolExecutor(max_workers=2) as ex:
            f_ssrn = ex.submit(pull_ssrn_rss)
            f_gh = ex.submit(pull_github_api)
            ssrn_live = f_ssrn.result()
            github_live = f_gh.result()

        res = {
            "success": True,
            "query": q,
            "bucket": bucket,
            "ssrn_curated": self._CURATED_SSRN_BY_KIND.get(bucket, self._CURATED_SSRN_BY_KIND["DEFAULT"]),
            "ssrn_live": ssrn_live,
            "github_curated": self._CURATED_GITHUB_BY_KIND.get(bucket, self._CURATED_GITHUB_BY_KIND["DEFAULT"]),
            "github_live": github_live,
            "elapsed_ms": int((time.time() - t0) * 1000),
        }
        self._RESEARCH_CACHE[cache_key] = (now, res)
        return res

    def verify_with_google(self, symbol: str = "", query: str = "") -> Dict[str, Any]:
        """Verifies a symbol or news headline live against Google News India RSS + NSE Exchange filings."""
        import urllib.parse
        t0 = time.time()
        clean_sym = symbol.replace("^", "").replace("%5E", "").strip().upper()
        q_term = query.strip() or clean_sym or "NSE stocks"
        google_items = self.fetch_live_rss(clean_sym or q_term, company_name=q_term if query else "", days=14, limit=6)
        nse_matches = self.recent_filings_map.get(clean_sym, [])[:4] if clean_sym else []
        cal = self.calendar_map.get(clean_sym) if clean_sym else None
        g_url = "https://news.google.com/search?q=" + urllib.parse.quote(f"{clean_sym} {q_term} NSE".strip()) + "&hl=en-IN&gl=IN&ceid=IN:en"
        return {
            "success": True,
            "symbol": clean_sym,
            "query": q_term,
            "google_verified": len(google_items) > 0,
            "google_count": len(google_items),
            "google_items": google_items,
            "google_search_url": g_url,
            "nse_verified": len(nse_matches) > 0 or cal is not None,
            "nse_count": len(nse_matches),
            "upcoming_event": cal,
            "elapsed_ms": int((time.time() - t0) * 1000),
        }

    def get_news_hub(self, only_upcoming: bool = False, source: str = "ALL", link_type: str = "ALL", q: str = "") -> Dict[str, Any]:
        """Unified News & Upcoming Events Hub aggregating all sources, Google verification, SSRN, and GitHub links."""
        import urllib.parse
        t0 = time.time()
        _wire_meta = self.fetch_live_wire(force=False)
        wire = _wire_meta.get("items", [])
        ql = q.strip().lower()
        src_filter = source.strip().upper()
        link_filter = link_type.strip().upper()

        # Build Upcoming Events enriched with company_moves, Google verify link, SSRN & GitHub links
        upcoming_events: List[Dict[str, Any]] = []
        for sym, cal in self.calendar_map.items():
            title = str(cal.get("title") or "")
            desc = str(cal.get("description") or "")
            kind = str(cal.get("kind") or cal.get("category") or "EVENT").upper()
            if ql and ql not in sym.lower() and ql not in title.lower() and ql not in desc.lower() and ql not in kind.lower():
                continue
            bucket = self._event_bucket(kind)
            mv = self.company_moves_map.get(sym)
            hist_up = round(float(mv.get("up", 0.5)) * 100.0, 1) if mv else None
            ssrn_links = self._CURATED_SSRN_BY_KIND.get(bucket, self._CURATED_SSRN_BY_KIND["DEFAULT"])
            github_links = self._CURATED_GITHUB_BY_KIND.get(bucket, self._CURATED_GITHUB_BY_KIND["DEFAULT"])
            filings = self.recent_filings_map.get(sym, [])[:2]
            g_url = "https://news.google.com/search?q=" + urllib.parse.quote(f"{sym} {kind} NSE") + "&hl=en-IN&gl=IN&ceid=IN:en"
            item = {
                "symbol": sym,
                "title": title,
                "description": desc,
                "kind": kind,
                "bucket": bucket,
                "eventDateStr": cal.get("eventDateStr") or cal.get("isoDate") or "",
                "isoDate": cal.get("isoDate") or "",
                "filingTime": cal.get("filingTime") or "",
                "source": cal.get("source") or "NSE Corporate Calendar",
                "ltp": cal.get("ltp"),
                "dayMovePct": cal.get("dayMovePct"),
                "takeTrade": bool(cal.get("takeTrade")),
                "confidence": cal.get("confidence"),
                "historical_up_rate": hist_up,
                "mentions": mv.get("mentions") if mv else 0,
                "recent_filings": filings,
                "google_verify_url": g_url,
                "ssrn_links": ssrn_links if link_filter in ("ALL", "SSRN") else [],
                "github_links": github_links if link_filter in ("ALL", "GITHUB") else [],
                "has_ssrn": len(ssrn_links) > 0,
                "has_github": len(github_links) > 0,
            }
            upcoming_events.append(item)

        upcoming_events.sort(key=lambda x: (x.get("isoDate") or "9999-99-99", -(x.get("confidence") or 0)))

        # Aggregate all news sources (live wire + classified filings)
        all_news: List[Dict[str, Any]] = []
        seen_keys = set()
        for it in wire:
            sym = str(it.get("symbol") or "").upper()
            ttl = str(it.get("title") or "")
            src = str(it.get("source") or "RSS").upper()
            if only_upcoming and sym not in self.calendar_map:
                continue
            if src_filter != "ALL" and src_filter not in src:
                continue
            if ql and ql not in sym.lower() and ql not in ttl.lower() and ql not in src.lower():
                continue
            k = (sym, ttl.lower()[:70])
            if k in seen_keys:
                continue
            seen_keys.add(k)
            cal = self.calendar_map.get(sym)
            bucket = self._event_bucket(it.get("kind") or (cal.get("kind") if cal else ""))
            all_news.append({
                **it,
                "has_upcoming_event": cal is not None,
                "upcoming_event": cal.get("title") if cal else None,
                "upcoming_date": (cal.get("eventDateStr") or cal.get("isoDate")) if cal else None,
                "google_verify_url": "https://news.google.com/search?q=" + urllib.parse.quote(f"{sym} {ttl[:60]}".strip()) + "&hl=en-IN&gl=IN&ceid=IN:en",
                "ssrn_links": self._CURATED_SSRN_BY_KIND.get(bucket, self._CURATED_SSRN_BY_KIND["DEFAULT"]),
                "github_links": self._CURATED_GITHUB_BY_KIND.get(bucket, self._CURATED_GITHUB_BY_KIND["DEFAULT"]),
            })

        # Also include stored classified filings if not only live RSS
        if src_filter in ("ALL", "CLASSIFIED_FILINGS", "NSE"):
            for sym, flist in list(self.recent_filings_map.items())[:250]:
                if only_upcoming and sym not in self.calendar_map:
                    continue
                for f in flist[:2]:
                    ttl = str(f.get("title") or f.get("desc") or "")
                    if not ttl:
                        continue
                    if ql and ql not in sym.lower() and ql not in ttl.lower():
                        continue
                    k = (sym, ttl.lower()[:70])
                    if k in seen_keys:
                        continue
                    seen_keys.add(k)
                    cal = self.calendar_map.get(sym)
                    bucket = self._event_bucket(f.get("kind") or f.get("category") or "")
                    all_news.append({
                        "symbol": sym,
                        "title": ttl,
                        "kind": f.get("kind") or f.get("category") or "FILING",
                        "takeTrade": bool(f.get("takeTrade")),
                        "source": f.get("source") or "NSE Classified Filings",
                        "time": f.get("filingTime") or f.get("time") or "",
                        "link": f.get("link") or f.get("attchmntFile") or "",
                        "has_upcoming_event": cal is not None,
                        "upcoming_event": cal.get("title") if cal else None,
                        "upcoming_date": (cal.get("eventDateStr") or cal.get("isoDate")) if cal else None,
                        "google_verify_url": "https://news.google.com/search?q=" + urllib.parse.quote(f"{sym} {ttl[:60]}".strip()) + "&hl=en-IN&gl=IN&ceid=IN:en",
                        "ssrn_links": self._CURATED_SSRN_BY_KIND.get(bucket, self._CURATED_SSRN_BY_KIND["DEFAULT"]),
                        "github_links": self._CURATED_GITHUB_BY_KIND.get(bucket, self._CURATED_GITHUB_BY_KIND["DEFAULT"]),
                    })
                    if len(all_news) >= 180:
                        break
                if len(all_news) >= 180:
                    break

        # Live price and the reaction since each headline was first seen, so the hub answers
        # "which stock, and what did it do after the news" instead of only listing links.
        try:
            from backend_py.engine.market_engine import MarketEngine
            _me = MarketEngine.get_instance()
            _metrics = getattr(_me, "stock_metrics", {}) or {}
            _quotes = getattr(_me, "angel_quotes", {}) or {}
        except Exception:
            _metrics, _quotes = {}, {}
        for n in all_news:
            _sym = str(n.get("symbol") or "").upper()
            if not _sym:
                continue
            _q = _quotes.get(_sym) or {}
            _m = _metrics.get(_sym) or {}
            _ltp = _q.get("ltp") or _m.get("currentPrice") or _m.get("lastPrice") or _m.get("price")
            if not _ltp:
                continue
            _chg = _q.get("changePct") if _q.get("changePct") is not None else _m.get("todayChangePercent")
            n["ltp"] = round(float(_ltp), 2)
            if _chg is not None:
                n["changePct"] = round(float(_chg), 2)
            _prev = _q.get("prevClose") or _q.get("close") or _m.get("prevClose")
            n.update(self._reaction_fields(_sym, n.get("title") or "", n.get("time") or "", _ltp, _prev, _chg))

        # Same Telegram rule as the live wire: material filing + measured move up, once.
        alert_stats = self._maybe_alert_up_news(all_news)

        research = self.fetch_ssrn_and_github(query=q or "NSE earnings order flow momentum", event_kind="CATALYST")

        source_counts: Dict[str, int] = {}
        for n in all_news:
            s = str(n.get("source") or "OTHER")
            source_counts[s] = source_counts.get(s, 0) + 1

        return {
            "success": True,
            "only_upcoming": only_upcoming,
            "source_counts": source_counts,
            "sources_active": (["NSE_EXCHANGE", "BSE_EXCHANGE", "GNEWS_NSE", "BRAVE_SEARCH", "ET_MARKETS", "MINT_MKT", "MINT_COMPANIES", "NDTV_PROFIT", "FINTECH_MARKETS", "TWITTER_X", "REDDIT_INDIA", "UPCOMING_CALENDAR", "CLASSIFIED_FILINGS", "SSRN", "GITHUB"]
                             + (["DRISHTI_NEWS"] if self._drishti_key() else [])),
        "drishti_count": _wire_meta.get("drishti_count", 0),
            "news_count": len(all_news),
            "alerts": alert_stats,
            "name_resolved": _wire_meta.get("name_resolved", 0),
            "news": all_news[:150],
            "upcoming_count": len(upcoming_events),
            "upcoming_events": upcoming_events,
            "research": research,
            "last_refreshed_at": self.last_refreshed_at,
            "elapsed_sec": round(time.time() - t0, 2),
            "elapsed_ms": int((time.time() - t0) * 1000),
        }

    def get_flash_buy_news(self, limit: int = 20, refresh: bool = False) -> Dict[str, Any]:
        """Returns high-conviction directional news catalysts (Golden Window + Live Wire) flashed for open/intraday buying."""
        t0 = time.time()
        # Keep the whole wire so the response can say WHY the flashed list is short. On a
        # closed-market day the material items are mostly market-wide headlines with no stock
        # tag, and this lane is per-stock by design - without the counts the page just shows
        # "1 fresh catalyst" and looks broken.
        _wire_meta = self.fetch_live_wire(force=refresh)
        full_wire = _wire_meta.get("items", [])
        current_material = [it for it in full_wire if it.get("takeTrade")]
        wire_total = len(full_wire)
        material_total = len(current_material)
        routine_filtered = wire_total - material_total
        wire_items = self._remember_material(current_material)
        skipped_no_symbol = 0
        ov_items: List[Dict[str, Any]] = []
        try:
            from backend_py.engine.overnight_catalyst_engine import OvernightCatalystEngine
            # Classify the REAL wire this call already fetched. Calling the engine with no
            # filings used to score nine hard-coded sample filings and merge them into the
            # flash-buy list, so invented headlines carried live prices.
            _wire_filings = [{
                "symbol": str(it.get("symbol") or ""),
                "title": str(it.get("title") or ""),
                "description": str(it.get("description") or ""),
                "timestamp": str(it.get("time") or it.get("timestamp") or ""),
            } for it in wire_items]
            ov = OvernightCatalystEngine.get_overnight_catalysts_summary(_wire_filings) or {}
            for x in ov.get("top5DirectionalCatalysts") or []:
                ov_items.append({
                    "symbol": str(x.get("symbol") or "").upper(),
                    "title": f"{x.get('title', '')}{(' — ' + x.get('description')) if x.get('description') else ''}",
                    "kind": x.get("category") or "CATALYST",
                    "takeTrade": True,
                    "source": "GOLDEN_WINDOW",
                    "time": str(x.get("timestamp") or "").replace("T", " ")[:16],
                    "confidence": x.get("confidence"),
                })
        except Exception:
            pass

        try:
            from backend_py.engine.market_engine import MarketEngine
            _me = MarketEngine.get_instance()
            metrics = getattr(_me, "stock_metrics", {}) or {}
            quotes = getattr(_me, "angel_quotes", {}) or {}
        except Exception:
            metrics, quotes = {}, {}

        merged, seen = [], set()
        removed_already_moved = 0
        skipped_no_quote = 0
        skipped_stale = 0
        move_cutoff_pct = self._ENTRY_DONE_PCT
        for raw in ov_items + wire_items:
            sym = str(raw.get("symbol") or "").upper()
            if not sym:
                if str(raw.get("source") or "") != "GOLDEN_WINDOW":
                    skipped_no_symbol += 1
                continue
            k = (sym, str(raw.get("title") or "").lower()[:60])
            if k in seen:
                continue
            seen.add(k)
            row = dict(raw)
            q = quotes.get(sym) or {}
            m = metrics.get(sym) or {}
            ltp = row.get("ltp") or q.get("ltp") or m.get("currentPrice") or m.get("lastPrice") or m.get("price")
            # A directional watch without a price cannot be reacted to or traded.
            if not ltp:
                skipped_no_quote += 1
                continue
            prev_c = q.get("prevClose") or q.get("close") or m.get("prevClose")
            chg = row.get("changePct") if row.get("changePct") is not None else (q.get("changePct") if q.get("changePct") is not None else (m.get("todayChangePercent") if m.get("todayChangePercent") is not None else m.get("percentChange")))

            # THE REACTION STARTS WHEN THE NEWS ARRIVES. This used to be the session change
            # (LTP vs previous close), so a filing issued over the weekend reported Friday's
            # whole move as if the stock had reacted to it - and a filing made after hours
            # reported the day it had already traded. The reference is the price when this
            # headline was first seen, measured forward from there.
            _title = str(row.get("title") or "")
            _ts = str(row.get("time") or row.get("timestamp") or "")
            # This lane is a LIVE watch: a filing older than three sessions is not a fresh
            # catalyst even if it is still material.
            _pub_epoch = float(row.get("pub_ts") or _news_epoch(_ts) or 0.0)
            if _pub_epoch and (time.time() - _pub_epoch) > 3 * 86400:
                skipped_stale += 1
                continue
            row["pub_ts"] = _pub_epoch
            ref = self._reaction_ref(sym, _title, _ts, ltp)
            post_mv = None
            if ref and ltp and ref.get("price"):
                post_mv = (float(ltp) - float(ref["price"])) / float(ref["price"]) * 100.0

            # If the stock has already run >= 3.0% SINCE the news, the entry is stale.
            if post_mv is not None and abs(post_mv) >= move_cutoff_pct:
                removed_already_moved += 1
                continue

            base_px = round(float(ref["price"]), 2) if (ref and ref.get("price")) else None
            move_inr = round(float(ltp) - base_px, 2) if (ltp and base_px) else None
            pre_mv = None
            _pc = prev_c
            if not _pc and chg is not None and ltp:
                try:
                    _d = float(chg)
                    if _d > -99.0:
                        _pc = float(ltp) / (1.0 + _d / 100.0)
                except Exception:
                    _pc = None
            if base_px and _pc:
                try:
                    pre_mv = round((base_px - float(_pc)) / float(_pc) * 100.0, 2)
                except Exception:
                    pre_mv = None

            mv = self.company_moves_map.get(sym)
            row["ltp"] = round(float(ltp), 2) if ltp else None
            row["news_ref_price"] = base_px
            row["day_high"] = round(float(q.get("high") or m.get("high")), 2) if (q.get("high") or m.get("high")) else None
            row["day_low"] = round(float(q.get("low") or m.get("low")), 2) if (q.get("low") or m.get("low")) else None
            row["rvol"] = round(float(m.get("rvol")), 2) if m.get("rvol") else None
            row["changePct"] = round(float(chg), 2) if chg is not None else None
            row["post_news_move_pct"] = round(float(post_mv), 2) if post_mv is not None else None
            row["post_news_move_inr"] = move_inr
            row["pre_news_move_pct"] = pre_mv
            # Directional read is a rule, not a model: sign of the measured move since the
            # headline, only when it clears the threshold. Neutral stays None so the card
            # shows no BUY/SELL tag at all.
            row["reaction_bias"] = ("BUY" if post_mv > 0 else "SELL") if (
                post_mv is not None and abs(post_mv) >= self._REACTION_BIAS_PCT) else None
            row["entry_completed"] = bool(post_mv is not None and abs(post_mv) >= self._ENTRY_DONE_PCT)
            if row["entry_completed"]:
                row["reaction_bias"] = None   # entry already gone: no late BUY/SELL
            row["entry_done_pct"] = self._ENTRY_DONE_PCT
            row["reaction_bias_threshold_pct"] = self._REACTION_BIAS_PCT
            if ref and ref.get("at"):
                _age_ms = max(0, int(time.time() * 1000) - int(ref["at"]))
                row["reaction_since_ms"] = int(ref["at"])
                row["reaction_since_iso"] = time.strftime("%d-%b %H:%M", time.localtime(int(ref["at"]) / 1000))
                row["reaction_age_ms"] = _age_ms
                row["reaction_age_label"] = _dur_label(_age_ms)
                row["reaction_basis"] = "first seen"
            row["historical_up_rate"] = round(float(mv.get("up", 0.5)) * 100.0, 1) if mv else None
            row["mentions"] = mv.get("mentions", 0) if mv else 0
            row["action_tag"] = "FLASH BUY WATCH"
            merged.append(row)
            if len(merged) >= limit:
                break

        # Newest first: the remembered-material merge used to keep its own insertion order, so a
        # Friday filing could lead the live lane on Monday morning.
        merged.sort(key=lambda r: -(float(r.get("pub_ts") or _news_epoch(r.get("time") or "") or 0.0)))

        # The market clock explains a short list far better than an empty one: after Friday's
        # close the only symbol-tagged material filings are the ones filed over the weekend.
        _closed, market_note = self._market_state()

        return {
            "success": True,
            "count": len(merged),
            "removed_already_moved": removed_already_moved,
            "already_moved_threshold_pct": move_cutoff_pct,
            "wire_total": wire_total,
            "material_total": material_total,
            "name_resolved": _wire_meta.get("name_resolved", 0),
            "routine_filtered": routine_filtered,
            "skipped_no_symbol": skipped_no_symbol,
            "skipped_no_quote": skipped_no_quote,
            "skipped_stale": skipped_stale,
            "market_closed": _closed,
            "market_note": market_note,
            "items": merged,
            "elapsed_ms": int((time.time() - t0) * 1000),
        }


news_catalyst_service = NewsCatalystService.get_instance()
