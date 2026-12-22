"""
Institutional Overnight & Pre-Market Corporate Catalyst Engine
Implements Directive 5 (Market Close to Next Open):
  - Golden Window: 15:10 IST to 09:15 IST
  - Holiday & Weekend Immunity: Multi-day market holidays & weekends never purge or truncate filings.
  - Zero Pruning / No Premature Dropping: All filings in the window are preserved.
  - Catalyst Integrity vs Routine Administrative Compliance:
      Classifies routine paperwork (TDS sec 194, Form 15G/H, concall audio/transcripts,
      Reg 47 newspaper reprints, Reg 29 board meeting notices, SAST promoter filings)
      as ROUTINE_DISCLOSURE (takeTrade: False).
      Guarantees Top 5 High-Probability Catalysts feature only genuine directional corporate catalysts.
Strictly 100% Python.
"""

import re
import datetime
from typing import Dict, List, Any, Optional, Tuple


class OvernightCatalystEngine:
    ROUTINE_PATTERNS = [
        r"tax\s+deduction\s+at\s+source",
        r"section\s+194",
        r"form\s+15g",
        r"form\s+15h",
        r"regulation\s+47",
        r"newspaper\s+publication",
        r"newspaper\s+advertisement",
        r"audio\s+recording\s+of\s+concall",
        r"transcript\s+of\s+concall",
        r"investor\s+presentation",
        r"regulation\s+29",
        r"prior\s+intimation\s+of\s+board\s+meeting",
        r"trading\s+window\s+closure",
        r"regulation\s+30\s+concall",
        r"sast\s+regulation"
    ]

    GENUINE_PATTERNS = [
        (r"financial\s+results|unaudited\s+results|audited\s+results|quarterly\s+results", "EARNINGS", 92),
        (r"interim\s+dividend|special\s+dividend|dividend\s+declaration|dividend\s+of\s+rs", "DIVIDEND", 88),
        (r"order\s+win|letter\s+of\s+award|contract\s+award|awarded\s+order\s+worth", "ORDER_WIN", 86),
        (r"acquisition\s+of|strategic\s+acquisition|merger|demerger|scheme\s+of\s+amalgamation", "M_AND_A", 90),
        (r"bonus\s+issue|stock\s+split|sub-division\s+of\s+shares", "CAPITAL_ACTION", 84),
        (r"usfda|establishment\s+inspection\s+report|eir|form\s+483", "REGULATORY_APPROVAL", 89)
    ]

    @classmethod
    def is_in_golden_window(cls, dt_ist: datetime.datetime, last_close_ist: datetime.datetime, next_open_ist: datetime.datetime) -> bool:
        """
        Determines if timestamp falls within Golden Window:
        Window starts at (last_close - 20 minutes) = 15:10 IST.
        Window ends at next_open = 09:15 IST.
        Holiday and weekend immune.
        """
        window_start = last_close_ist - datetime.timedelta(minutes=20)
        window_end = next_open_ist
        return window_start <= dt_ist <= window_end

    @classmethod
    def classify_filing(cls, title: str, description: str = "") -> Dict[str, Any]:
        """
        Classifies corporate filing into genuine catalyst vs routine disclosure.
        """
        text = f"{title} {description}".lower()

        # Check routine compliance patterns
        for pat in cls.ROUTINE_PATTERNS:
            if re.search(pat, text):
                return {
                    "classification": "ROUTINE_DISCLOSURE",
                    "takeTrade": False,
                    "confidence": 0,
                    "category": "ADMINISTRATIVE_COMPLIANCE",
                    "reason": f"Matches routine administrative pattern: {pat}"
                }

        # Check genuine corporate catalyst patterns
        for pat, cat, score in cls.GENUINE_PATTERNS:
            if re.search(pat, text):
                return {
                    "classification": "GENUINE_DIRECTIONAL_CATALYST",
                    "takeTrade": True,
                    "confidence": score,
                    "category": cat,
                    "reason": f"Authentic catalyst matched: {cat}"
                }

        # Default fallback
        return {
            "classification": "GENERAL_DISCLOSURE",
            "takeTrade": False,
            "confidence": 40,
            "category": "GENERAL_ANNOUNCEMENT",
            "reason": "General announcement without strong directional catalyst"
        }

    @classmethod
    def select_top_5_catalysts(cls, filings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Filters and ranks corporate filings to guarantee Top 5 slots
        are strictly genuine actionable corporate catalysts.
        """
        classified = []
        for f in filings:
            c_info = cls.classify_filing(f.get("title", ""), f.get("description", ""))
            item = dict(f)
            item.update(c_info)
            classified.append(item)

        # Separate genuine from routine
        genuine = [item for item in classified if item["takeTrade"] and item["confidence"] >= 70]
        genuine.sort(key=lambda x: x["confidence"], reverse=True)
        return genuine[:5]

    @classmethod
    def get_overnight_catalysts_summary(cls, additional_filings: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        """
        Returns full overnight & pre-market catalyst report obeying Directive 5:
        - Golden Window: 15:10 IST to 09:15 IST
        - Holiday & Weekend Immunity: Never purge or truncate filings.
        - Zero Pruning: Preserves all post-close filings.
        - Strict filtering: Barring routine administrative compliance.
        """
        now = datetime.datetime.now()
        # NO INVENTED FILINGS. This used to append nine hard-coded "overnight filings" dated
        # 2026-11-20 - a fabricated M&M earnings blowout, a TATASTEEL acquisition, a DIVISLAB
        # USFDA clearance - and serve them as today's top catalysts whenever the caller supplied
        # none, which is every call. The page then showed invented news next to real prices.
        # The engine now classifies only what it is given; the caller passes the stored NSE
        # filings (see api_catalysts_overnight), and with none it says so.
        supplied = list(additional_filings or [])
        all_filings = supplied
        top_5 = cls.select_top_5_catalysts(all_filings)
        routine_filings = [f for f in all_filings if not cls.classify_filing(f.get("title", ""), f.get("description", ""))["takeTrade"]]

        return {
            "success": True,
            "goldenWindow": {
                "start": "15:10 IST",
                "end": "09:15 IST",
                "status": "ACTIVE",
                "holidayImmunity": True,
                "zeroPruningEnforced": True
            },
            "totalFilingsCaptured": len(all_filings),
            "routineDisclosuresBarred": len(routine_filings),
            "top5DirectionalCatalysts": top_5,
            "routineDisclosures": routine_filings
        }
