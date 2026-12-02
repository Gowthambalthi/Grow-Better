"""
python_app/strategy_core/engines.py — THE ENGINE REGISTRY (Python port).

A line-for-line port of strategy-core/engines.js — same list, same order, same
facts — so the Python server names the same engines, the same files and the same
setups the harness and the board name. If this list and engines.js ever disagree,
the ledger would classify a different set of setups than the one that was
measured; keep them identical.

`mod.name` / `mod.BASIS` in the JS registry come from requiring the strategy
modules themselves. The Python port carries the same strings as constants — the
modules stay JavaScript (frozen), only the registry metadata is mirrored here.
"""

from typing import Any, Dict, List, Optional

# How a candle size is spoken about, in one place.
FRAME_LABELS = {
    1: "1-minute",
    3: "3-minute",
    5: "5-minute",
    15: "15-minute",
    60: "1-hour",
}


def frame_label(minutes: int) -> str:
    return FRAME_LABELS.get(minutes, f"{minutes}-minute")


ENGINES: List[Dict[str, Any]] = [
    {
        "key": "LIQUIDITY",
        "name": "Liquidity Sweep",
        "basis": None,
        "file": "strategies/liquiditySweep.js",
        # A session runs ~370 minutes; this only caps how long a hold may run INSIDE
        # its own day (rule 5 of backtest/follow.js ends it at the session close).
        "maxHoldBars": 120,
        "setups": [
            {
                "setup": "LS01",
                "label": "Prev-day / opening-range liquidity sweep",
                # Decides on a single 1-minute closed bar.
                "frameMinutes": 1,
                "frames": [1, 15],
                "needs": "1-minute candles. The opening range it sweeps is the first 15 MINUTES of those bars, not a 15-minute candle.",
            },
        ],
    },
    {
        "key": "FVG",
        "name": "FVG / Gap Retest",
        "basis": None,
        "file": "strategies/fvg/index.js",
        "maxHoldBars": 180,
        "setups": [
            {
                "setup": "FG01",
                "label": "Fresh 5m fair-value-gap retest",
                "frameMinutes": 5,
                "frames": [5],
                "needs": "5-minute candles, bucketed on the clock from the 1-minute feed. A gap is a three-candle imbalance, so it does not exist on a 1-minute chart.",
            },
            {
                "setup": "FG02",
                "label": "Fresh 15m fair-value-gap retest",
                "frameMinutes": 15,
                "frames": [15],
                "needs": "15-minute candles, bucketed on the clock from the 1-minute feed.",
            },
        ],
    },
    {
        "key": "ORDERFLOW",
        "name": "Order Flow (OHLCV proxy)",
        "basis": "OHLCV proxy — best-five depth carries no executed aggressor side",
        "file": "strategies/orderFlow.js",
        "maxHoldBars": 90,
        "setups": [
            {
                "setup": "OF01",
                "label": "Absorption Reversal",
                "frameMinutes": 1,
                "frames": [1],
                "needs": "1-minute candles — an absorption EVENT at a location, confirmed by a trigger within a few bars.",
            },
            {
                "setup": "OF02",
                "label": "Aggressive Breakout Continuation",
                "frameMinutes": 1,
                "frames": [1],
                "needs": "1-minute candles — expansion against the prior 20-bar extreme.",
                # DISABLED, and kept rather than deleted. Every variant of this setup
                # measured a losing netPF across 1,028 symbols (0.842 loose -> 0.677 with
                # every gate), and enabling it dragged the whole engine from 1.292
                # (absorption alone) to 0.950. See strategies/orderFlow.js
                # DEFAULTS.enableOF02.
                "disabled": True,
            },
            {
                "setup": "OF03",
                "label": "Exhaustion / Failed Aggression",
                "frameMinutes": 1,
                "frames": [1],
                "needs": "1-minute candles — aggression into a marginal new extreme that fails to hold, confirmed by a trigger.",
            },
        ],
    },
]

# key -> engine, built once.
BY_KEY: Dict[str, Dict[str, Any]] = {e["key"]: e for e in ENGINES}

# The hold cap the harness and the board's live record both obey.
MAX_HOLD: Dict[str, int] = {e["key"]: e["maxHoldBars"] for e in ENGINES}


def catalogue() -> List[Dict[str, Any]]:
    """The catalogue `/api/terminal/strategies` serves."""
    return [
        {
            "key": e["key"],
            "name": e["name"],
            "file": e["file"],
            "maxHoldBars": e["maxHoldBars"],
            "basis": e["basis"],
            "families": [
                {
                    "setup": s["setup"],
                    "label": s["label"],
                    "frameMinutes": s["frameMinutes"],
                    "frameLabel": frame_label(s["frameMinutes"]),
                    "frames": s["frames"],
                    "needs": s["needs"],
                    # A setup that has been MEASURED OUT — kept in the catalogue so the
                    # page can say so, rather than disappearing.
                    "disabled": bool(s.get("disabled", False)),
                }
                for s in e["setups"]
            ],
        }
        for e in ENGINES
    ]


def engine_by_key(key: Optional[str]) -> Optional[Dict[str, Any]]:
    if key is None:
        return None
    return BY_KEY.get(key)
