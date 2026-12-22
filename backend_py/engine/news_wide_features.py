"""Text feature helpers shared by the WIDE news model training script and the live reader.

Only standard library code here so the reader stays fast and dependency-light.
`text_extra(kind, title)` returns a fixed-order list of numbers (see TEXT_EXTRA_COLS).
"""
import math
import re

_MONEY_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(crore|cr|lakhs?|million|mn|billion|bn|thousand)", re.I)
_PCT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
_DIGIT_RE = re.compile(r"\d")
_MULT = {"crore": 1.0, "cr": 1.0, "lakh": 0.01, "lakhs": 0.01, "million": 0.1, "mn": 0.1,
         "billion": 100.0, "bn": 100.0, "thousand": 0.0001}

KEYWORDS = {
    "kw_dividend": r"\bdividend\b",
    "kw_bonus": r"\bbonus\b",
    "kw_split": r"\bsplit\b|\bsub-?division\b",
    "kw_buyback": r"\bbuyback\b|\bbuy-back\b",
    "kw_order": r"\borders?\b|\border\b",
    "kw_contract": r"\bcontracts?\b|\baward",
    "kw_tender": r"\btenders?\b",
    "kw_approval": r"\bapprov",
    "kw_results": r"\bresults?\b|\bq[1-4]\b|\bfinancial\b",
    "kw_profit": r"\bprofit\b|\bnet income\b|\bpat\b",
    "kw_loss": r"\bloss\b|\bdecline in\b",
    "kw_revenue": r"\brevenue\b|\bturnover\b|\bincome\b",
    "kw_acquisition": r"\bacquir|\bacquisition\b",
    "kw_merger": r"\bmerger\b|\bmerge\b|\bamalgamat",
    "kw_demerger": r"\bdemerger\b|\bscheme of arrangement\b",
    "kw_fund_raise": r"\bfund ?rais|\bqip\b|\brights issue\b|\bpreferential\b|\ballotment\b|\bwarrants?\b",
    "kw_ipo": r"\bipo\b|\blisting\b",
    "kw_delisting": r"\bdelist",
    "kw_stake": r"\bstake\b|\bshareholding\b|\bshares?\b",
    "kw_promoter": r"\bpromoter",
    "kw_block_deal": r"\bblock deal\b|\bbulk deal\b",
    "kw_rating": r"\brating\b|\bratings\b",
    "kw_upgrade": r"\bupgrad",
    "kw_downgrade": r"\bdowngrad",
    "kw_target_price": r"\btarget price\b",
    "kw_auditor": r"\bauditor",
    "kw_resignation": r"\bresign",
    "kw_appointment": r"\bappoint",
    "kw_board_meeting": r"\bboard meeting\b",
    "kw_agm": r"\bagm\b|\begm\b|\bannual general\b",
    "kw_record_date": r"\brecord date\b|\bex-?date\b",
    "kw_clarification": r"\bclarification\b|\bclarify\b|\bresponse\b|\breply\b",
    "kw_penalty": r"\bpenalt|\bfine\b|\bpenalty\b",
    "kw_tax": r"\btax\b|\bgst\b|\bcustoms\b|\bexcise\b",
    "kw_sebi": r"\bsebi\b|\bregulator",
    "kw_nclt": r"\bnclt\b|\binsolven|\bbankrupt",
    "kw_default": r"\bdefault\b",
    "kw_pledge": r"\bpledg",
    "kw_lawsuit": r"\blawsuit\b|\blitigation\b|\bcase\b|\bcourt\b|\bcomplaint\b",
    "kw_investigation": r"\binvestigat|\bprobe\b|\benquiry\b|\bquiz\b",
    "kw_expansion": r"\bexpansion\b|\bexpand\b|\bnew plant\b|\bcapex\b",
    "kw_launch": r"\blaunch",
    "kw_partnership": r"\bpartner|\bmoU\b|\bjoint venture\b|\bjv\b|\bagreement\b",
    "kw_sale": r"\bsale\b|\bsell\b|\bdivest|\bdisinvest",
    "kw_purchase": r"\bpurchase\b|\bacquire\b",
    "kw_dilution": r"\bdilut",
    "kw_esop": r"\besop\b|\bemployee stock\b",
    "kw_suspension": r"\bsuspend|\bhalt\b",
    "kw_recovery": r"\brecover|\bturnaround\b",
}
KEYWORD_NAMES = list(KEYWORDS.keys())
_RE = {k: re.compile(v, re.I) for k, v in KEYWORDS.items()}

TEXT_EXTRA_COLS = ["t_len_log", "t_n_digits", "t_n_pct", "t_has_rupee", "t_max_money_log",
                   "t_n_money", "t_money_pos_neg"] + KEYWORD_NAMES


def _money_value(m):
    try:
        v = float(m.group(1).replace(",", ""))
    except Exception:
        return 0.0
    return v * _MULT.get(m.group(2).lower(), 1.0)


def text_extra(kind, title):
    """Return a list of numeric text features in TEXT_EXTRA_COLS order."""
    kind = str(kind or "")
    title = str(title or "")
    text = f"{kind} | {title}".strip()
    low = text.lower()
    n = len(title)
    digits = len(_DIGIT_RE.findall(title))
    pct = float(len(_PCT_RE.findall(title)))
    has_rupee = 1.0 if ("₹" in text or "rs." in low or "inr" in low) else 0.0
    money = [_money_value(m) for m in _MONEY_RE.finditer(text)]
    max_money = math.log1p(max(money)) if money else 0.0
    n_money = math.log1p(len(money))
    # up to 3 crore-scale amounts, signed by nearby loss/decline words
    money_sign = 0.0
    if money:
        neg = 1.0 if re.search(r"\bloss\b|\bdecline\b|\bdown\b|\bfall\b|\bpenalt|\bfine\b|\bdefault\b", low) else 0.0
        money_sign = float(sum(1 for _ in money)) * (1.0 - 2.0 * neg)
    out = [round(math.log1p(n), 4), float(digits), pct, has_rupee, round(max_money, 4),
           round(n_money, 4), money_sign]
    out.extend(1.0 if rx.search(text) else 0.0 for rx in _RE.values())
    return out
