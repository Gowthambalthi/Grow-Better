"""News text rules shared by the dataset builder, the ML reader and live news.

The rule layer answers two questions about a filing before any model runs:
  1. What kind of news is this? (EARNINGS, ORDER_WIN, DIVIDEND, ...)
  2. Does the wording carry a positive or a negative hint?
Both are cheap string checks (microseconds) and work when no model is loaded.
"""

import re
from typing import Tuple

# Ordered from most specific / most market-relevant to the catch-all.
_EVENT_RULES = (
    ("EARNINGS", re.compile(
        r"\b(financial\s+results?|quarterly\s+results?|audited\s+results?|unaudited\s+results?|"
        r"q[1-4]\s*(?:fy|results|net|profit)|fy\s?2\d|profit|net\s+loss|net\s+income|"
        r"revenue|turnover|ebitda|eps|earnings)\b", re.I)),
    ("REGULATORY", re.compile(
        r"\b(sebi|rbi|penalty|fine[sd]?|imposes?|ban(ned|ning)?|show\s+cause|notice|"
        r"action(?:\(s\))?\s+(?:taken|initiated|passed)|orders?\s+passed|gst|tax\s+demand|"
        r"attachment|search|raid|inspection|revocation|suspension\s+of\s+trading|"
        r"insider\s+trading|non[- ]compliance)\b", re.I)),
    ("ORDER_WIN", re.compile(
        r"\b(order|orders|order\s*win|bagged|bagging|awarded|award\s+of|contract|contracts|"
        r"letter\s+of\s+award|loi|tender|work\s+order|purchase\s+order)\b", re.I)),
    ("RATING", re.compile(r"\b(credit\s+rating|rating\s+(?:action|revision|upgrade|downgrade)|"
                          r"rating\s+agency|crisil|icra|care\s+ratings|india\s+ratings|brickwork)\b", re.I)),
    ("LITIGATION", re.compile(
        r"\b(litigation|dispute|court|tribunal|insolvency|ibc|nclt|arbitration|"
        r"legal\s+proceedings?|case\s+filed|decree|default)\b", re.I)),
    ("DIVIDEND", re.compile(r"\b(dividend|interim\s+dividend|final\s+dividend)\b", re.I)),
    ("BUYBACK", re.compile(r"\bbuy[\s-]?back\b", re.I)),
    ("BONUS_SPLIT", re.compile(
        r"\b(bonus\s+(?:issue|shares?)|stock\s+split|sub[\s-]?division|share\s+split|face\s+value\s+split)\b", re.I)),
    ("FUND_RAISE", re.compile(
        r"\b(qip|qualified\s+institutional|preferential\s+(?:allotment|issue)|rights\s+issue|"
        r"fund\s+rais|capital\s+rais|private\s+placement|warrant|ncd|non[-\s]?convertible|"
        r"allotment\s+of\s+(?:equity|securities|shares)|issue\s+of\s+(?:equity|securities|shares))\b", re.I)),
    ("MNA", re.compile(
        r"\b(acquisition|acquire|acquired|merger|demerger|amalgamation|scheme\s+of\s+arrangement|"
        r"stake\s+(?:buy|sale|purchase|acquisition)|joint\s+venture|slump\s+sale|"
        r"business\s+transfer|takeover)\b", re.I)),
    ("MGMT", re.compile(
        r"\b(appointment|appointed|resignation|resigned|cessation|change\s+in\s+management|"
        r"change\s+in\s+director|managing\s+director|chief\s+executive|ceo|cfo|company\s+secretary|"
        r"key\s+managerial)\b", re.I)),
    ("APPROVAL", re.compile(
        r"\b(usfda|us\s+fda|fda|anda|dcgi|approval|approved|patent|license|licence|"
        r"marketing\s+authori[sz]ation|drug\s+master)\b", re.I)),
    ("PRODUCT", re.compile(
        r"\b(product\s+launch|launch(?:ed|es)?\s+of|commercial\s+production|commissioning|"
        r"expansion|capex|new\s+plant|manufacturing\s+facility|capacity\s+addition)\b", re.I)),
    ("ANALYST", re.compile(
        r"\b(analyst\s+meet|conference\s+call|con[\s.-]?call|investor\s+meet|earnings\s+call|"
        r"institutional\s+investor)\b", re.I)),
    ("GOVERNANCE", re.compile(
        r"\b(board\s+meeting|outcome\s+of\s+board|agm|egm|shareholders?\s+meeting|"
        r"record\s+date|esop|esos|esps|postal\s+ballot|voting\s+results?|"
        r"takeover\s+regulations?|regulation\s+31|reconstitution)\b", re.I)),
    ("PRESS", re.compile(r"\b(press\s+release|media\s+release|general\s+updates?)\b", re.I)),
)

# Wording that points to a negative or positive reaction. Kept small and literal.
NEG_RE = re.compile(
    r"\b(downgrade[d]?|cut|slash|miss(?:ed|es)?|loss|decline|fall|drop|plunge|slump|"
    r"penalty|fine|ban|default|fraud|probe|raid|raid(?:ed)?|insolvency|nclt|sebi\s+order|"
    r"resignation|resigned|cessation|delay|withdraw|recall|shutdown|strike|layoff|"
    r"below\s+estimate|weak|disappoint|lawsuit|show\s+cause|adverse|negative|warning|"
    r"downgrades?|tax\s+demand|gst\s+demand|npa|provision|impairment|defaults?)\b", re.I)
POS_RE = re.compile(
    r"\b(upgrade[d]?|bagged|won|awarded|order\s+win|record\s+(?:profit|revenue|high|date)|"
    r"beat|above\s+estimate|surge|jump|rally|approval|approved|usfda\s+approval|"
    r"buyback|bonus\s+issue|stock\s+split|dividend|interim\s+dividend|"
    r"acquisition|expand|expansion|launch|commencement|commercial\s+production|"
    r"positive|strong|growth|profit|net\s+profit|new\s+order|contract|debt[-\s]?free|"
    r"fund\s+rais|qip|preferential|stake\s+buy|joint\s+venture)\b", re.I)


def read_event_type(kind: str, text: str = "") -> str:
    """Best single event type for a filing. `kind` is the exchange label."""
    k = str(kind or "").strip()
    t = f"{k} {text or ''}"
    for name, rx in _EVENT_RULES:
        if rx.search(t):
            return name
    return "OTHER"


def read_polarity(text: str) -> Tuple[int, int]:
    """(positive keyword hits, negative keyword hits) in the text."""
    s = str(text or "")
    return len(POS_RE.findall(s)), len(NEG_RE.findall(s))


# Coarse sector groups: the sector-holdout test trains on some groups and tests on others.
_SECTOR_GROUPS = (
    ("FINANCIALS", ("bank", "finance", "nbfc", "insurance", "capital markets", "housing finance", "broking")),
    ("IT", ("software", "computers", "it services", "information technology", "electronics")),
    ("HEALTHCARE", ("pharma", "health", "hospital", "diagnostic", "biotech", "medical")),
    ("AUTO", ("auto", "tyre", "vehicle", "two wheeler", "four wheeler", "ancillar")),
    ("METALS", ("steel", "metal", "mining", "aluminium", "copper", "iron", "zinc")),
    ("ENERGY", ("oil", "gas", "refiner", "power", "coal", "petro", "solar", "renewable")),
    ("CONSUMER", ("fmcg", "food", "beverage", "brew", "sugar", "textile", "personal care", "retail", "hotel", "consumer")),
    ("INDUSTRIAL", ("capital goods", "engineering", "construction", "cement", "infra", "electrical", "machinery", "defence", "shipping", "logistic", "chemical", "fertiliser", "plastic", "paper", "packaging")),
    ("REALTY_MEDIA", ("realty", "real estate", "media", "telecom", "entertainment", "printing")),
)


def sector_group(industry: str) -> str:
    """Maps a fine industry name onto one of nine macro groups."""
    low = str(industry or "").lower()
    if not low or low in ("unknown", "miscellaneous", "others", "other"):
        return "UNKNOWN"
    for name, keys in _SECTOR_GROUPS:
        if any(k in low for k in keys):
            return name
    return "OTHER"
