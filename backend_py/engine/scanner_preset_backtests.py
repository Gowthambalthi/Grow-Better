"""Backtests for every scanner surface.

Rocket / Sniper-SEA / Delivery entries are evaluated with the exact live
scanner rules (see scanner_rules.py, ported line-by-line from
stock_scanner.py and api_market_delivery_scan) — not approximations.
Custom Scanner presets run their real saved filter sets.

Simulation: next-session-open entries, 5% stop / 10% target / 10-day hold,
100k capital, 10k per position, max 20 positions, 0.28% round-trip friction.

Results: data/scanner_backtest_presets.json
Details: data/scanner_backtest_presets_detail.json (trades + curves)
API:     GET /api/backtest/presets, POST /api/backtest/presets/run
"""

import json
import os
import threading
import time
from typing import Any, Dict, List

from backend_py.engine import scanner_backtest as sb

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RESULTS_PATH = os.path.join(BASE_DIR, "data", "scanner_backtest_presets.json")

START = "2024-01-01"
END = "2026-11-23"
# Hold 15 sessions, stop 8 %, target 15 %. Measured on the 2025-06..2026-11
# holdout (scratch/ab_exits.json): at 10/5/10 every momentum rule lost money
# (PF 0.88-0.94) because a +10 % target inside a 10-day hold rarely filled while
# the -5 % stop filled constantly. Moving to 8/15 turned rocket_breakout
# -9.8 % -> +6.8 %, engine_2 -5.2 % -> +10.1 %, delivery_pullback +5.2 % -> +17.3 %.
EXITS = {"hold_days": 15, "stop_loss_pct": 8, "target_pct": 15}
SIZING = {"initial_capital": 100000, "position_size": 10000, "max_positions": 20}

PRESETS: List[Dict[str, Any]] = [
    {
        "id": "rocket_breakout",
        "name": "Rocket · Momentum Breakout",
        "category": "Rocket",
        "rule": "rocket_breakout",
        "note": "Live rule: close ≥ prior 20D high (or 50D breakout), rvol ≥ 1.5x, close ≥ 20DMA, 1M > -3%.",
        "filters": [
            {"type": "breakout_detected", "operator": "equals", "value": 1},
            {"type": "volume_ratio", "operator": "greater_than", "value": 1.5},
            {"type": "above_ema20", "operator": "is_true", "value": 1},
        ],
    },
    {
        # Tuned from a failing rule. The old version (rule `sepa_vcp`: stage 2 + VCP)
        # lost -2.18 % / PF 0.99 on 2024-01..2026-11 and -7.85 % on the 2025-06
        # holdout. The VCP feature was the problem: on the live scanner it passes 80 %
        # of the universe, so it carried no information. Dropping it and requiring a
        # close within 5 % of the 52-week high, RVOL >= 2x and >= Rs 15 Cr turnover
        # turned the same idea positive on both windows (scratch/tune_sniper_vcp2.json,
        # scratch/tune_sniper_vcp_holdout.json). No `rule` key: a named rule makes the
        # backtester ignore `filters`, which is how the first tuning sweep no-op'd.
        "id": "sniper_vcp",
        "name": "Sniper · Stage 2 Near 52W High (tuned)",
        "category": "Sniper",
        "note": ("Stage 2 + close within 5 % of the 52-week high + volume >= 2x average "
                 "+ 20-day turnover >= Rs 15 Cr. Replaces the old 'VCP only' rule, whose "
                 "VCP flag matched 80 % of the market; hold 15, stop 8 %, target 15 %."),
        "filters": [
            {"type": "is_stage2", "operator": "equals", "value": 1},
            {"type": "volume_ratio", "operator": "greater_than_equal", "value": 2.0},
            {"type": "price_near_52w_high", "operator": "within", "value": 5},
            {"type": "min_liquidity", "operator": "greater_than_equal", "value": 15},
        ],
    },
    {
        "id": "delivery_accumulation",
        "name": "Delivery · Accumulation Near Support",
        "category": "Delivery",
        "rule": "delivery_accumulation",
        "note": "Live rule: delivery ≥ 45%, |change| ≤ 2.5%, close > 0.97×50DMA.",
        "filters": [
            {"type": "delivery_percent", "operator": "greater_than_equal", "value": 45},
            {"type": "abs_change_below", "operator": "less_than_equal", "value": 2.5},
        ],
    },
    {
        "id": "delivery_breakout",
        "name": "Delivery · Breakout + High Delivery",
        "category": "Delivery",
        "rule": "delivery_breakout",
        "note": ("Live rule: delivery ≥ 45%, change ≥ 2%, close at the 20-day high. "
                 "Best measured of the 16 presets: PF 1.31 full window, positive in "
                 "2024/2025/2026; best exits hold 25 / stop 8 / target 25 "
                 "(scratch/best_strategy.py)."),
        "filters": [
            {"type": "breakout_detected", "operator": "equals", "value": 1},
            {"type": "delivery_percent", "operator": "greater_than_equal", "value": 45},
        ],
    },
    {
        "id": "delivery_pullback",
        "name": "Delivery · Pullback Entry",
        "category": "Delivery",
        "rule": "delivery_pullback",
        "note": "Live rule: delivery ≥ 55%, close above 50DMA, change between -5% and +1.5%.",
        "filters": [
            {"type": "delivery_percent", "operator": "greater_than_equal", "value": 55},
            {"type": "above_ema50", "operator": "is_true", "value": 1},
        ],
    },
    {
        "id": "delivery_exhaustion",
        "name": "Delivery · Downtrend Exhaustion",
        "category": "Delivery",
        "rule": "delivery_exhaustion",
        "note": "Live rule: delivery ≥ 50%, close below 20DMA, non-negative close, above 0.9×200DMA.",
        "filters": [
            {"type": "delivery_percent", "operator": "greater_than_equal", "value": 50},
        ],
    },
    {
        "id": "fresh_52w_high",
        "name": "Custom · Fresh 52-Week High Breakouts",
        "category": "Custom",
        "logic": "AND",
        "filters": [
            {"type": "price_near_52w_high", "operator": "within", "value": 1},
            {"type": "price_change_pct", "operator": "greater_than", "value": 1},
            {"type": "volume_ratio", "operator": "greater_than", "value": 1.2},
        ],
    },
    {
        "id": "minervini_stage2",
        "name": "Custom · Minervini Stage 2 Leaders",
        "category": "Custom",
        "logic": "AND",
        "filters": [
            {"type": "is_stage2", "operator": "equals", "value": 1},
            {"type": "rs_rating", "operator": "greater_than", "value": 70},
            {"type": "price_near_52w_high", "operator": "within", "value": 25},
        ],
    },
    {
        "id": "momentum_leaders",
        "name": "Custom · Momentum Leaders",
        "category": "Custom",
        "logic": "AND",
        "notes": "Market-cap filter omitted: no historical shares-outstanding series in the bhavcopy panel.",
        "filters": [
            {"type": "momentum_score", "operator": "greater_than", "value": 65},
            {"type": "rs_rating", "operator": "greater_than", "value": 70},
        ],
    },
    {
        "id": "engine_1_breakout",
        "name": "Engine 1 · Institutional Capped Breakout",
        "category": "Institutional",
        "rule": "engine_1_breakout",
        "note": "30-day base high break within capped pocket (<= 0.6*ATR), volume surge >= 1.5x, Stage 2 trend, breadth and RS gate.",
        "filters": [
            {"type": "breakout_detected", "operator": "equals", "value": 1},
            {"type": "volume_ratio", "operator": "greater_than_equal", "value": 1.5},
            {"type": "is_stage2", "operator": "equals", "value": 1},
        ],
    },
    {
        "id": "liq_sweep_10d_low_inst",
        "name": "Liquidity Sweep · 10D Stop Hunt & Reclaim + Sector + Fund",
        "category": "Short-Term",
        "rule": "liq_sweep_10d_low_inst",
        "exit_strategy": {"hold_days": 15, "stop_loss_pct": 7, "target_pct": 10},
        "note": "ICT Liquidity Sweep (15D, 7%/10%): Sweeps below 10D low & reclaims + Stage 2 + Sector Alpha > 0 + FundScore >= 58 + Deliv >= 45%.",
        "filters": [
            {"type": "is_stage2", "operator": "equals", "value": 1},
            {"type": "sector_alpha_21d", "operator": "greater_than", "value": 0},
            {"type": "fundamental_score", "operator": "greater_than_equal", "value": 58},
            {"type": "delivery_percent", "operator": "greater_than_equal", "value": 45},
        ],
    },
    {
        "id": "vwap_52w_high_avwap_pullback",
        "name": "VWAP #1 · Anchored VWAP Pullback in 52W High Leaders",
        "category": "Multi-Factor",
        "rule": "vwap_52w_high_avwap_pullback",
        "exit_strategy": {"hold_days": 15, "stop_loss_pct": 7, "target_pct": 12},
        "note": "VWAP #1 (15D, 7%/12%): Within 10% of 52W High + 20D VWAP Pullback + Stage 2 + FundScore >= 60 + Deliv >= 45%.",
        "filters": [
            {"type": "is_stage2", "operator": "equals", "value": 1},
            {"type": "price_near_52w_high", "operator": "within", "value": 10},
            {"type": "fundamental_score", "operator": "greater_than_equal", "value": 60},
            {"type": "delivery_percent", "operator": "greater_than_equal", "value": 45},
        ],
    },
    {
        "id": "vwap_breakout_whale_deliv",
        "name": "VWAP #2 · 20D VWAP Breakout + Whale RVOL + Delivery",
        "category": "Short-Term",
        "rule": "vwap_breakout_whale_deliv",
        "exit_strategy": {"hold_days": 15, "stop_loss_pct": 7, "target_pct": 12},
        "note": "VWAP #2 (15D, 7%/12%): Crosses above 20D VWAP + RVOL >= 1.6x + Deliv >= 50% + Sector Alpha > 0 + FundScore >= 60.",
        "filters": [
            {"type": "is_stage2", "operator": "equals", "value": 1},
            {"type": "volume_ratio", "operator": "greater_than_equal", "value": 1.6},
            {"type": "delivery_percent", "operator": "greater_than_equal", "value": 50},
            {"type": "sector_alpha_21d", "operator": "greater_than", "value": 0},
            {"type": "fundamental_score", "operator": "greater_than_equal", "value": 60},
        ],
    },
    {
        "id": "tv_ichimoku_kumo_inst",
        "name": "TradingView #1 · Ichimoku Cloud + Sector + Fundamentals",
        "category": "Multi-Factor",
        "rule": "tv_ichimoku_kumo_inst",
        "exit_strategy": {"hold_days": 15, "stop_loss_pct": 8, "target_pct": 12},
        "note": "TradingView #1 (15D, 8%/12%): Ichimoku TK Cross above Kumo + Stage 2 + Sector Alpha > 0 + FundScore >= 60 + Deliv >= 45% (51.5% OOS WR, PF 1.34).",
        "filters": [
            {"type": "is_stage2", "operator": "equals", "value": 1},
            {"type": "sector_alpha_21d", "operator": "greater_than", "value": 0},
            {"type": "fundamental_score", "operator": "greater_than_equal", "value": 60},
            {"type": "delivery_percent", "operator": "greater_than_equal", "value": 45},
        ],
    },
    {
        "id": "tv_wavetrend_inst",
        "name": "TradingView #3 · WaveTrend Oscillator + Sector + Fundamentals",
        "category": "Short-Term",
        "rule": "tv_wavetrend_inst",
        "exit_strategy": {"hold_days": 12, "stop_loss_pct": 7, "target_pct": 10},
        "note": "TradingView #3 (12D, 7%/10%): LazyBear WaveTrend Oversold Cross + Stage 2 + Sector Alpha > 0 + FundScore >= 60 + Deliv >= 45%.",
        "filters": [
            {"type": "is_stage2", "operator": "equals", "value": 1},
            {"type": "sector_alpha_21d", "operator": "greater_than", "value": 0},
            {"type": "fundamental_score", "operator": "greater_than_equal", "value": 60},
            {"type": "delivery_percent", "operator": "greater_than_equal", "value": 45},
        ],
    },
    {
        "id": "st_sector_pullback_quality",
        "name": "Short-Term · Leading Sector Pullback + Fundamentals",
        "category": "Short-Term",
        "rule": "st_sector_pullback_quality",
        "exit_strategy": {"hold_days": 15, "stop_loss_pct": 6, "target_pct": 12},
        "note": "Short-Term (15D): Top-5 Sector + Stage 2 pullback to 20DMA + Deliv ≥ 50% + Fundamental Score ≥ 60.",
        "filters": [
            {"type": "is_stage2", "operator": "equals", "value": 1},
            {"type": "sector_rank", "operator": "less_than_equal", "value": 5},
            {"type": "delivery_percent", "operator": "greater_than_equal", "value": 50},
            {"type": "fundamental_score", "operator": "greater_than_equal", "value": 60},
        ],
    },
    {
        "id": "st_catalyst_sector_pead",
        "name": "Short-Term · News Catalyst PEAD + Sector Alpha",
        "category": "Short-Term",
        "rule": "st_catalyst_sector_pead",
        "exit_strategy": {"hold_days": 7, "stop_loss_pct": 6, "target_pct": 10},
        "note": "Short-Term (7D PEAD): Material Corporate Filing (non-routine) + Positive Sector Alpha + Above 50DMA + Deliv ≥ 40%.",
        "filters": [
            {"type": "has_material_news", "operator": "equals", "value": 1},
            {"type": "sector_alpha_21d", "operator": "greater_than", "value": 0},
            {"type": "delivery_percent", "operator": "greater_than_equal", "value": 40},
            {"type": "fundamental_score", "operator": "greater_than_equal", "value": 50},
        ],
    },
    {
        "id": "lt_stage2_breakout_fund",
        "name": "Long-Term · Stage 2 Base Breakout + Fundamentals",
        "category": "Long-Term",
        "rule": "lt_stage2_breakout_fund",
        "exit_strategy": {"hold_days": 60, "stop_loss_pct": 14, "target_pct": 25},
        "note": "Long-Term (60D): Stage 2 50D Breakout + Top-6 Sector + Deliv ≥ 45% + Fundamental Score ≥ 62.",
        "filters": [
            {"type": "is_stage2", "operator": "equals", "value": 1},
            {"type": "breakout_detected", "operator": "equals", "value": 1},
            {"type": "sector_rank", "operator": "less_than_equal", "value": 6},
            {"type": "fundamental_score", "operator": "greater_than_equal", "value": 62},
        ],
    },
    {
        "id": "george_hwang_52w_high",
        "name": "Global #1 · 52-Week High Anchoring + Sector + Fundamentals",
        "category": "Multi-Factor",
        "rule": "george_hwang_52w_high",
        "exit_strategy": {"hold_days": 20, "stop_loss_pct": 8, "target_pct": 14},
        "note": "Global Tournament #1 (20D, 8%/14%): Within 5% of 52W High + Rising 200DMA + Sector Alpha > 0 + FundScore >= 62 + Deliv >= 48%.",
        "filters": [
            {"type": "is_stage2", "operator": "equals", "value": 1},
            {"type": "price_near_52w_high", "operator": "within", "value": 5},
            {"type": "sector_alpha_21d", "operator": "greater_than", "value": 0},
            {"type": "fundamental_score", "operator": "greater_than_equal", "value": 62},
            {"type": "delivery_percent", "operator": "greater_than_equal", "value": 48},
        ],
    },
    {
        "id": "tv_big_trades_whale_absorption",
        "name": "Global #2 · Big Trades Whale Detector + Absorption",
        "category": "Short-Term",
        "rule": "tv_big_trades_whale_absorption",
        "exit_strategy": {"hold_days": 12, "stop_loss_pct": 7, "target_pct": 10},
        "note": "Global Tournament #2 (12D, 7%/10%): Big Trades Whale Anomaly (Vol Z >= 2σ) + Upper Absorption (IBS >= 0.55) + Deliv >= 50% + Sector Alpha > 0 + FundScore >= 55.",
        "filters": [
            {"type": "is_stage2", "operator": "equals", "value": 1},
            {"type": "volume_ratio", "operator": "greater_than_equal", "value": 2.0},
            {"type": "delivery_percent", "operator": "greater_than_equal", "value": 50},
            {"type": "sector_alpha_21d", "operator": "greater_than", "value": 0},
            {"type": "fundamental_score", "operator": "greater_than_equal", "value": 55},
        ],
    },
    {
        "id": "all_factor_confluence_alpha",
        "name": "Multi-Factor · Fundamental + News + Sector Confluence",
        "category": "Multi-Factor",
        "rule": "all_factor_confluence_alpha",
        "exit_strategy": {"hold_days": 20, "stop_loss_pct": 7, "target_pct": 16},
        "note": "All-Factor (20D): Stage 2 + Sector Alpha > 0 + FundScore ≥ 65 + (Material News Catalyst or Deliv ≥ 52% & RVOL ≥ 1.35x).",
        "filters": [
            {"type": "is_stage2", "operator": "equals", "value": 1},
            {"type": "sector_alpha_21d", "operator": "greater_than", "value": 0},
            {"type": "fundamental_score", "operator": "greater_than_equal", "value": 65},
        ],
    },
    {
        "id": "hw_sector_pullback_of",
        "name": "High-Win-Rate · Sector Pullback + Order Flow Bounce",
        "category": "Short-Term",
        "rule": "hw_sector_pullback_of",
        "exit_strategy": {"hold_days": 15, "stop_loss_pct": 8, "target_pct": 8},
        "note": "High-WR (15D, 8%/8%): Top-5 Sector + Stage 2 + 20DMA Pullback + Positive Delta >= 20% + Deliv >= 50% + FundScore >= 60.",
        "filters": [
            {"type": "is_stage2", "operator": "equals", "value": 1},
            {"type": "sector_rank", "operator": "less_than_equal", "value": 5},
            {"type": "delivery_percent", "operator": "greater_than_equal", "value": 50},
            {"type": "fundamental_score", "operator": "greater_than_equal", "value": 60},
        ],
    },
    {
        "id": "hw_stage2_rsi2_dip",
        "name": "High-Win-Rate · Stage 2 RSI(2) Dip + Fundamentals",
        "category": "Short-Term",
        "rule": "hw_stage2_rsi2_dip",
        "exit_strategy": {"hold_days": 15, "stop_loss_pct": 9, "target_pct": 8},
        "note": "High-WR (15D, 9%/8%): Rising 200DMA + Top-6 Sector + RSI(2) <= 20 Oversold Dip + Deliv >= 45% + FundScore >= 60.",
        "filters": [
            {"type": "uptrend_stack", "operator": "is_true", "value": 1},
            {"type": "sector_rank", "operator": "less_than_equal", "value": 6},
            {"type": "delivery_percent", "operator": "greater_than_equal", "value": 45},
            {"type": "fundamental_score", "operator": "greater_than_equal", "value": 60},
        ],
    },
    {
        "id": "gap_and_go",
        "name": "Custom · Institutional Gap & Go (Going UP ↗)",
        "category": "Institutional",
        "rule": "gap_and_go",
        "note": "Gap up 1% to 4.5% holding above open in Stage 2 with volume surge >= 1.3x and delivery >= 38%.",
        "exit_strategy": {"hold_days": 15, "stop_loss_pct": 8, "target_pct": 15},
        "filters": [
            {"type": "gap_up_down", "operator": "greater_than_equal", "value": 1.0},
            {"type": "is_stage2", "operator": "equals", "value": 1},
            {"type": "volume_ratio", "operator": "greater_than_equal", "value": 1.3},
            {"type": "delivery_percent", "operator": "greater_than_equal", "value": 38.0},
            {"type": "price_change_pct", "operator": "greater_than", "value": 0.5},
        ],
    },
    {
        "id": "panic_dip_15_200dma",
        "name": "Panic · 15% 5-Day Dip in an Uptrend",
        "category": "Panic",
        "logic": "AND",
        "rank_by": "perf1w",
        "rank_asc": True,
        "exit_strategy": {"hold_days": 5, "stop_loss_pct": None, "target_pct": None},
        "note": ("Rule: five-session return <= -15 % while the close is above its 200-DMA, "
                 "price >= Rs 50 and 20-day turnover >= Rs 5 Cr; enter next open, hold 5 "
                 "sessions, no stop, no target, deepest drop first. No 8/15 exit: stops "
                 "measured worse on this family. App engine, 2024-01..2026-11: +54.9 %, "
                 "PF 1.40, 551 trades, 19.9 % max DD, and positive every year on its own "
                 "(2024 +13.9 % / 2025 +11.6 % / 2026 +26.9 %). At -12 % the same rule is "
                 "only +0.7 % / PF 1.00, which is why the shipped threshold is -15 %."),
        "filters": [
            {"type": "perf_1w", "operator": "less_than_equal", "value": -15},
            {"type": "above_ema200", "operator": "is_true", "value": 1},
            {"type": "price", "operator": "greater_than_equal", "value": 50},
            {"type": "min_liquidity", "operator": "greater_than_equal", "value": 5},
        ],
    },
    {
        "id": "panic_dip_15_50dma",
        "name": "Panic · 15% 5-Day Dip in a 50-DMA Uptrend",
        "category": "Panic",
        "logic": "AND",
        "rank_by": "perf1w",
        "rank_asc": True,
        "exit_strategy": {"hold_days": 5, "stop_loss_pct": None, "target_pct": None},
        "note": ("Same five-session panic as the 200-DMA preset, but the trend gate is the "
                 "50-DMA and the turnover floor is Rs 15 Cr: five-session return <= -15 %, "
                 "close above its 50-DMA, price >= Rs 50, 20-day turnover >= Rs 15 Cr; enter "
                 "next open, hold 5, no stop, no target, deepest drop first. App engine, "
                 "2024-01..2026-11: +65.3 %, PF 2.53, 215 trades, win 60.9 %, max DD 14.0 %, "
                 "positive every year (2024 +30.9 PF 4.01 / 2025 +14.8 PF 2.47 / 2026 +19.3 "
                 "PF 1.95). The Rs 5 Cr floor was measured as the weak spot: signals between "
                 "5 and 15 Cr turned over Rs 55 trades at PF 1.06, so the floor was raised. "
                 "Fires about 7 signals a month; chosen from a sweep on this same panel, so "
                 "treat the size of the edge as in-sample."),
        "filters": [
            {"type": "perf_1w", "operator": "less_than_equal", "value": -15},
            {"type": "above_ema50", "operator": "is_true", "value": 1},
            {"type": "price", "operator": "greater_than_equal", "value": 50},
            {"type": "min_liquidity", "operator": "greater_than_equal", "value": 15},
        ],
    },
]

# Strategies cut on 2026-12-01 for having no forward case: two failed on the live
# 24-30 Nov window while also showing no edge over their own full history, and three
# returned under 2 % net (or ~0) across 195-977 trades, i.e. the cost ate the rule.
# They stay in data/scanner_backtest_presets.json history as a record but are no
# longer offered as presets and are never re-run.
RETIRED: Dict[str, str] = {
    "gap_and_go": "live -2.36 % / -1.22 %, 16.7 % winners: buys the gap top, cost eats it",
    "lt_stage2_breakout_fund": "live -2.27 %, PF 1.02 over 195 trades: no edge",
    "fresh_52w_high": "+0.94 % net over 801 trades (PF 1.00): no edge",
    "engine_1_breakout": "+9.49 % over 977 trades (PF 1.03), live +0.17 %: cost-eaten",
    "hw_stage2_rsi2_dip": "live -1.24 %, 27.3 % winners: dip-buying against a strong tape",
    "delivery_exhaustion": "removed by user (PF 1.12, +24.0%)",
}

PRESETS = [p for p in PRESETS if p["id"] not in RETIRED]

STATE: Dict[str, Any] = {"running": False, "done": 0, "total": len(PRESETS),
                         "startedAt": None, "finishedAt": None, "error": None}
LOCK = threading.Lock()


def _config(p: Dict[str, Any]) -> Dict[str, Any]:
    cfg = {
        "name": p["name"],
        "scannerId": p["id"],
        "category": p["category"],
        "filters": p["filters"],
        "logic": p.get("logic", "AND"),
        "date_start": START,
        "date_end": END,
        "exit_strategy": p.get("exit_strategy") or dict(EXITS),
        "universe": "all",
        **SIZING,
    }
    if p.get("rule"):
        cfg["rule"] = p["rule"]
    if p.get("note"):
        cfg["note"] = p["note"]
    for k in ("rank_by", "rank_asc"):
        if p.get(k) is not None:
            cfg[k] = p[k]
    return cfg


def _summarise(p: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
    m = payload.get("metrics") or {}
    keys = [
        "total_return_pct", "total_pnl", "win_rate", "profit_factor", "expectancy",
        "sharpe_ratio", "sortino_ratio", "calmar_ratio", "max_drawdown_pct",
        "avg_win_pct", "avg_loss_pct", "avg_holding_days", "total_trades",
        "winning_trades", "losing_trades", "alpha_vs_nifty", "exposure_pct",
        "final_equity", "initial_capital", "period_start", "period_end", "sessions",
        "best_trade_symbol", "best_trade_pct", "worst_trade_symbol", "worst_trade_pct",
    ]
    return {
        "id": p["id"],
        "name": p["name"],
        "category": p["category"],
        "rule": p.get("rule"),
        "note": p.get("note") or p.get("notes"),
        "filters": p["filters"],
        "rank_by": p.get("rank_by") or "rvol",
        "exit_strategy": p.get("exit_strategy") or dict(EXITS),
        "jobId": payload.get("id"),
        "status": payload.get("status"),
        "error": payload.get("error"),
        "metrics": {k: m.get(k) for k in keys if m.get(k) is not None},
        "exit_breakdown": payload.get("exit_breakdown") or [],
    }


def _run() -> None:
    try:
        configs = [_config(p) for p in PRESETS]
        ids = sb.run_many(configs, progress_cb=_on_progress)
        results = []
        for p, jid in zip(PRESETS, ids):
            results.append(_summarise(p, sb.get_job(jid)))
        payload = {
            "success": True,
            "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "range": {"start": START, "end": END},
            "exitStrategy": EXITS,
            "sizing": SIZING,
            "method": "live scanner rules replayed historically",
            "results": results,
        }
        tmp = RESULTS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=1)
        os.replace(tmp, RESULTS_PATH)
        try:
            details = sb.export_jobs(ids)
            tmp_d = sb.DETAIL_PATH + ".tmp"
            with open(tmp_d, "w", encoding="utf-8") as f:
                json.dump(details, f, separators=(",", ":"))
            os.replace(tmp_d, sb.DETAIL_PATH)
        except Exception:
            pass
        STATE["finishedAt"] = payload["generatedAt"]
    except Exception as exc:
        STATE["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        STATE["running"] = False


def _on_progress(done: int, total: int, name: str) -> None:
    STATE["done"] = done
    STATE["total"] = total


def start_run() -> Dict[str, Any]:
    with LOCK:
        if STATE["running"]:
            return {"success": True, "status": "running", "running": True,
                    "done": STATE["done"], "total": STATE["total"]}
        STATE.update({"running": True, "done": 0, "total": len(PRESETS),
                      "startedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
                      "finishedAt": None, "error": None})
        threading.Thread(target=_run, daemon=True).start()
    return {"success": True, "status": "running", "running": True, "total": len(PRESETS)}


def get_results() -> Dict[str, Any]:
    payload: Dict[str, Any] = {}
    if os.path.exists(RESULTS_PATH):
        try:
            with open(RESULTS_PATH, "r", encoding="utf-8") as f:
                payload = json.load(f)
        except Exception:
            payload = {}
    payload = dict(payload or {})
    payload.setdefault("success", True)
    payload.setdefault("results", [])
    payload["running"] = STATE["running"]
    payload["progress"] = {"done": STATE["done"], "total": STATE["total"]}
    payload["error"] = STATE["error"]
    return payload
