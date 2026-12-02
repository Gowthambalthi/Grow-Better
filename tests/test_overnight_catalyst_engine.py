"""
Test Suite: Institutional Overnight & Pre-Market Corporate Catalyst Engine
Verifies Directive 5 (Market Close to Next Open):
  - Golden Window: 15:10 IST to 09:15 IST
  - Holiday & Weekend Immunity (multi-day holidays never purge filings)
  - Zero Pruning / No premature dropping of post-close filings
  - Routine Administrative Compliance filtering (TDS sec 194, Form 15G/H, concalls, Reg 47, Reg 29)
  - Top 5 directional catalysts integrity (takeTrade: True)
Strictly 100% Python.
"""

import pytest
import datetime
from backend_py.engine.overnight_catalyst_engine import OvernightCatalystEngine


def test_golden_window_boundaries():
    """Golden window must start at 15:10 IST (last_close - 20m) and end at 09:15 IST."""
    last_close = datetime.datetime(2026, 11, 20, 15, 30)
    next_open = datetime.datetime(2026, 11, 23, 9, 15)  # Over the weekend

    # 15:09 IST is before window start (15:10 IST)
    before_start = datetime.datetime(2026, 11, 20, 15, 9)
    assert not OvernightCatalystEngine.is_in_golden_window(before_start, last_close, next_open)

    # 15:15 IST on Friday is inside window
    post_close = datetime.datetime(2026, 11, 20, 15, 15)
    assert OvernightCatalystEngine.is_in_golden_window(post_close, last_close, next_open)

    # Saturday afternoon (Weekend Immunity) is inside window
    saturday_noon = datetime.datetime(2026, 11, 21, 14, 0)
    assert OvernightCatalystEngine.is_in_golden_window(saturday_noon, last_close, next_open)

    # Monday 08:30 IST is inside window
    pre_open = datetime.datetime(2026, 11, 23, 8, 30)
    assert OvernightCatalystEngine.is_in_golden_window(pre_open, last_close, next_open)

    # Monday 09:16 IST is after market open
    post_open = datetime.datetime(2026, 11, 23, 9, 16)
    assert not OvernightCatalystEngine.is_in_golden_window(post_open, last_close, next_open)


def test_routine_administrative_compliance_barred():
    """Routine paperwork must be strictly classified as ROUTINE_DISCLOSURE with takeTrade: False."""
    routine_cases = [
        ("Communication on Tax Deduction at Source (TDS) under Section 194", "Form 15G and 15H submission guidelines"),
        ("Regulation 47 - Newspaper Publication of Financial Results", "Extract of results published in Free Press Journal"),
        ("Audio Recording of Concall held on November 20", "Concall audio recording link available on website"),
        ("Transcript of Concall for Q2 Earnings", "Full transcript of investor earnings call"),
        ("Regulation 29 - Prior Intimation of Board Meeting", "Board to meet on Nov 28 to consider quarterly results"),
        ("Disclosures under SAST Regulation 29(2)", "Promoter group share pledge update")
    ]

    for title, desc in routine_cases:
        res = OvernightCatalystEngine.classify_filing(title, desc)
        assert res["classification"] == "ROUTINE_DISCLOSURE", f"Failed for {title}: got {res['classification']}"
        assert res["takeTrade"] is False, f"takeTrade must be False for routine filing: {title}"
        assert res["confidence"] == 0


def test_genuine_directional_catalysts_approved():
    """Genuine corporate catalysts must have takeTrade: True and high confidence."""
    genuine_cases = [
        ("Financial Results - Q2 Net Profit up 38% YoY", "Consolidated audited results with EBITDA margin expansion"),
        ("Dividend Declaration - Special Interim Dividend of Rs 25/share", "Record date fixed for payout"),
        ("Order Win - Awarded Order Worth Rs 350 Cr from Defence Ministry", "Turnkey execution within 12 months"),
        ("Strategic Acquisition of Speciality Chemicals Unit", "Binding agreement signed for 100% equity acquisition"),
        ("USFDA EIR Received with Zero 483 Observations", "Successful inspection closure of formulations facility")
    ]

    for title, desc in genuine_cases:
        res = OvernightCatalystEngine.classify_filing(title, desc)
        assert res["classification"] == "GENUINE_DIRECTIONAL_CATALYST", f"Failed for {title}: got {res['classification']}"
        assert res["takeTrade"] is True, f"takeTrade must be True for genuine catalyst: {title}"
        assert res["confidence"] >= 80


def test_top_5_catalysts_integrity():
    """select_top_5_catalysts must NEVER allow routine compliance to steal a Top 5 slot."""
    mixed_filings = [
        {"title": "Section 194 TDS form 15g communication", "description": "TDS info"},
        {"title": "Regulation 47 newspaper advertisement", "description": "Ad"},
        {"title": "Audio recording of concall", "description": "Audio"},
        {"title": "Transcript of concall", "description": "Transcript"},
        {"title": "Order Win - Letter of Award worth 500 Cr", "description": "Big win"},
        {"title": "Quarterly Financial Results - PAT up 45%", "description": "Earnings beat"},
        {"title": "Special Dividend Declaration of Rs 10", "description": "Dividend"},
        {"title": "Strategic Acquisition of Tech Rival", "description": "M&A"},
        {"title": "USFDA Establishment Inspection Report EIR Clearance", "description": "Clean EIR"}
    ]

    top_5 = OvernightCatalystEngine.select_top_5_catalysts(mixed_filings)
    assert len(top_5) <= 5
    assert len(top_5) == 5

    # Verify every single one in Top 5 is genuine
    for item in top_5:
        assert item["takeTrade"] is True, f"Routine filing stole a slot: {item['title']}"
        assert item["classification"] == "GENUINE_DIRECTIONAL_CATALYST"


def test_overnight_catalysts_summary_directive_5():
    """Summary report must enforce golden window, zero pruning, and holiday immunity."""
    summary = OvernightCatalystEngine.get_overnight_catalysts_summary()
    assert summary["success"] is True
    gw = summary["goldenWindow"]
    assert gw["start"] == "15:10 IST"
    assert gw["end"] == "09:15 IST"
    assert gw["holidayImmunity"] is True
    assert gw["zeroPruningEnforced"] is True
    
    assert summary["routineDisclosuresBarred"] >= 4
    assert len(summary["top5DirectionalCatalysts"]) == 5
    for cat in summary["top5DirectionalCatalysts"]:
        assert cat["takeTrade"] is True
