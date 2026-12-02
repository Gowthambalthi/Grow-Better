# test_updated_endpoints.py

FILTERS_DICT = {
    "price_volume": [
        {
            "id": "price",
            "name": "Current Price",
            "description": "Stock price in rupees",
            "type": "numeric",
            "unit": "₹",
            "operators": [">", ">=", "<", "<=", "greater_than", "greater_than_equal", "less_than", "less_than_equal", "between"],
            "default_operator": ">",
            "default_value": 100
        },
        {
            "id": "price_change_pct",
            "name": "Price Change %",
            "description": "Daily price change percent",
            "type": "numeric",
            "unit": "%",
            "operators": [">", ">=", "<", "<=", "greater_than", "greater_than_equal", "less_than", "less_than_equal"],
            "default_operator": "greater_than",
            "default_value": 1.0
        },
        {
            "id": "change_pct",
            "name": "Today Change (%)",
            "description": "Daily price change percent",
            "type": "numeric",
            "unit": "%",
            "operators": [">", ">=", "<", "<=", "greater_than", "greater_than_equal", "less_than", "less_than_equal"],
            "default_operator": ">",
            "default_value": 2.0
        },
        {
            "id": "volume",
            "name": "Volume (Shares)",
            "description": "Total traded volume today",
            "type": "numeric",
            "operators": [">", ">=", "greater_than", "greater_than_equal"],
            "default_operator": ">",
            "default_value": 500000
        },
        {
            "id": "volume_ratio",
            "name": "Volume Ratio",
            "description": "Relative volume compared to 20-day average",
            "type": "numeric",
            "unit": "x",
            "operators": [">", ">=", "<", "<=", "greater_than", "greater_than_equal", "less_than", "less_than_equal"],
            "default_operator": "greater_than",
            "default_value": 2.0
        },
        {
            "id": "volume_surge",
            "name": "Volume Surge (>= 1.5x)",
            "description": "Today volume is 1.5x 20-day average volume",
            "type": "boolean",
            "operators": ["is_true", ">=", "greater_than_equal"],
            "default_operator": "is_true",
            "default_value": True
        },
        {
            "id": "gap_up_down",
            "name": "Gap Up / Down",
            "description": "Session opening gap percent",
            "type": "numeric",
            "unit": "%",
            "operators": [">", ">=", "<", "<=", "greater_than", "greater_than_equal"],
            "default_operator": "greater_than",
            "default_value": 2.0
        }
    ],
    "breakout_reversal": [
        {
            "id": "breakout_detected",
            "name": "Breakout Detected",
            "description": "Volume-backed price breakout near highs",
            "type": "select",
            "options": ["strong", "mild", "none"],
            "operators": ["equals"],
            "default_operator": "equals",
            "default_value": "strong"
        },
        {
            "id": "price_near_52w_high",
            "name": "Near 52-Week High (%)",
            "description": "Within percentage distance of 52-week high",
            "type": "numeric",
            "unit": "%",
            "operators": ["within", "<=", "<", "less_than", "less_than_equal"],
            "default_operator": "within",
            "default_value": 1
        },
        {
            "id": "near_52w_high",
            "name": "Near 52-Week High (<= 5%)",
            "description": "Trading within 5% of 52-week high",
            "type": "boolean",
            "operators": ["is_true"],
            "default_operator": "is_true",
            "default_value": True
        },
        {
            "id": "near_ath",
            "name": "Near All-Time High",
            "description": "Blue sky breakout territory",
            "type": "boolean",
            "operators": ["is_true", "within"],
            "default_operator": "is_true",
            "default_value": True
        },
        {
            "id": "ipo_months_listed",
            "name": "Months Listed (IPO)",
            "description": "Number of months since NSE exchange listing",
            "type": "numeric",
            "operators": ["<=", "<", "less_than_equal", "less_than"],
            "default_operator": "less_than_equal",
            "default_value": 12
        },
        {
            "id": "ipo_listing_high",
            "name": "IPO Listing High",
            "description": "Price challenging or crossing listing-day peak",
            "type": "select",
            "options": ["crossed_in_last_5_sessions", "approaching", "none"],
            "operators": ["equals"],
            "default_operator": "equals",
            "default_value": "crossed_in_last_5_sessions"
        },
        {
            "id": "ipo_base_breakout",
            "name": "IPO Base Breakout",
            "description": "Consolidation base breakout post-listing",
            "type": "select",
            "options": ["crossed_in_last_5_sessions", "consolidating", "none"],
            "operators": ["equals"],
            "default_operator": "equals",
            "default_value": "crossed_in_last_5_sessions"
        }
    ],
    "technical": [
        {
            "id": "rsi",
            "name": "RSI",
            "description": "Relative Strength Index (14)",
            "type": "numeric",
            "operators": ["<", "<=", ">", ">=", "less_than", "less_than_equal", "greater_than", "greater_than_equal", "between"],
            "default_operator": "less_than",
            "default_value": 35
        },
        {
            "id": "rsi_14",
            "name": "RSI (14)",
            "description": "Relative Strength Index (14-period)",
            "type": "numeric",
            "operators": [">", "<", ">=", "<=", "between"],
            "default_operator": ">",
            "default_value": 60
        },
        {
            "id": "rsi_crossed_above",
            "name": "RSI Crossed Above",
            "description": "RSI recovering from oversold floor",
            "type": "numeric",
            "operators": ["equals", ">=", ">", "greater_than"],
            "default_operator": "equals",
            "default_value": 30
        },
        {
            "id": "rsi_divergence",
            "name": "RSI Divergence",
            "description": "Multi-period RSI price divergence signature",
            "type": "select",
            "options": ["bullish", "bearish", "neutral"],
            "operators": ["equals"],
            "default_operator": "equals",
            "default_value": "bullish"
        },
        {
            "id": "adx",
            "name": "ADX Trend Strength",
            "description": "Average Directional Index above threshold",
            "type": "numeric",
            "operators": [">", ">=", "greater_than", "greater_than_equal"],
            "default_operator": "greater_than",
            "default_value": 25
        },
        {
            "id": "bb_squeeze",
            "name": "Bollinger Squeeze",
            "description": "Volatility compression in Bollinger Bands",
            "type": "select",
            "options": ["yes", "tight", "moderate", "no"],
            "operators": ["equals"],
            "default_operator": "equals",
            "default_value": "yes"
        },
        {
            "id": "bollinger_position",
            "name": "Bollinger Band Position",
            "description": "Price location relative to 20,2 Bollinger bands",
            "type": "select",
            "options": ["below_lower", "above_upper", "in_bands"],
            "operators": ["equals"],
            "default_operator": "equals",
            "default_value": "below_lower"
        }
    ],
    "sepa": [
        {
            "id": "is_stage2",
            "name": "Minervini Stage 2",
            "description": "Confirmed Stage 2 structural uptrend above rising 50 and 200 EMA",
            "type": "select",
            "options": ["yes", "no"],
            "operators": ["equals", "is_true"],
            "default_operator": "equals",
            "default_value": "yes"
        },
        {
            "id": "supertrend_direction",
            "name": "SuperTrend Direction",
            "description": "Institutional SuperTrend direction indicator",
            "type": "select",
            "options": ["UP", "DOWN"],
            "operators": ["equals"],
            "default_operator": "equals",
            "default_value": "UP"
        },
        {
            "id": "price_above_ema",
            "name": "Price Above EMA",
            "description": "Price holding above key institutional EMA period",
            "type": "select",
            "options": ["20", "21", "50", "200"],
            "operators": ["equals"],
            "default_operator": "equals",
            "default_value": "21"
        },
        {
            "id": "above_ema20",
            "name": "Above 20 EMA",
            "description": "Price trading above 20 Exponential Moving Average",
            "type": "boolean",
            "operators": ["is_true", "is_false"],
            "default_operator": "is_true",
            "default_value": True
        },
        {
            "id": "above_ema50",
            "name": "Above 50 EMA",
            "description": "Price trading above 50 Exponential Moving Average",
            "type": "boolean",
            "operators": ["is_true", "is_false"],
            "default_operator": "is_true",
            "default_value": True
        },
        {
            "id": "above_ema200",
            "name": "Above 200 EMA",
            "description": "Price trading above 200 Exponential Moving Average",
            "type": "boolean",
            "operators": ["is_true", "is_false"],
            "default_operator": "is_true",
            "default_value": True
        },
        {
            "id": "ema_crossed_above",
            "name": "EMA Crossed Above",
            "description": "Fast EMA crossed above slow institutional EMA",
            "type": "select",
            "options": ["50_above_200", "20_above_50"],
            "operators": ["equals"],
            "default_operator": "equals",
            "default_value": "50_above_200"
        }
    ],
    "momentum": [
        {
            "id": "momentum_score",
            "name": "Momentum Score",
            "description": "Aggregated 1M/1W price velocity score (0-100)",
            "type": "numeric",
            "operators": [">", ">=", "greater_than", "greater_than_equal"],
            "default_operator": "greater_than",
            "default_value": 65
        },
        {
            "id": "rs_rating",
            "name": "RS Rating",
            "description": "Relative strength percentile ranking vs Nifty 500 (0-99)",
            "type": "numeric",
            "operators": [">", ">=", "greater_than", "greater_than_equal"],
            "default_operator": "greater_than",
            "default_value": 70
        }
    ],
    "patterns": [
        {
            "id": "pattern_vcp",
            "name": "VCP Setup",
            "description": "Mark Minervini Volatility Contraction Pattern",
            "type": "select",
            "options": ["yes", "detected", "no"],
            "operators": ["equals"],
            "default_operator": "equals",
            "default_value": "yes"
        },
        {
            "id": "reversal_detected",
            "name": "Reversal Detected",
            "description": "Intraday/daily reversal candle pattern confirmed",
            "type": "select",
            "options": ["yes", "bullish", "bearish", "no"],
            "operators": ["equals"],
            "default_operator": "equals",
            "default_value": "yes"
        },
        {
            "id": "candle_bullish_reversal",
            "name": "Candlestick Reversal",
            "description": "Bullish hammer, engulfing, or piercing pattern",
            "type": "select",
            "options": ["yes", "confirmed", "no"],
            "operators": ["equals"],
            "default_operator": "equals",
            "default_value": "yes"
        }
    ],
    "delivery": [
        {
            "id": "delivery_percent",
            "name": "Delivery %",
            "description": "Institutional delivery quantity percentage",
            "type": "numeric",
            "unit": "%",
            "operators": [">", ">=", "greater_than", "greater_than_equal"],
            "default_operator": "greater_than",
            "default_value": 50
        },
        {
            "id": "delivery_pct",
            "name": "Delivery %",
            "description": "Institutional delivery quantity percentage",
            "type": "numeric",
            "unit": "%",
            "operators": [">", ">=", "greater_than", "greater_than_equal"],
            "default_operator": ">",
            "default_value": 50
        },
        {
            "id": "delivery_ratio",
            "name": "Delivery Ratio",
            "description": "Today delivery volume divided by 20-day average delivery",
            "type": "numeric",
            "unit": "x",
            "operators": [">", ">=", "greater_than", "greater_than_equal"],
            "default_operator": "greater_than",
            "default_value": 1.2
        }
    ],
    "institutional": [
        {
            "id": "cvd_divergence",
            "name": "CVD Divergence",
            "description": "Cumulative Volume Delta institutional order flow divergence",
            "type": "select",
            "options": ["bullish", "bearish", "neutral"],
            "operators": ["equals"],
            "default_operator": "equals",
            "default_value": "bullish"
        },
        {
            "id": "market_cap",
            "name": "Market Cap (₹ Cr)",
            "description": "Market capitalization in Crores",
            "type": "numeric",
            "unit": "Cr",
            "operators": [">", ">=", "<", "<=", "greater_than", "greater_than_equal"],
            "default_operator": "greater_than",
            "default_value": 500
        },
        {
            "id": "min_liquidity",
            "name": "Min Liquidity (₹ Cr)",
            "description": "Minimum daily traded turnover in Crores",
            "type": "select",
            "options": ["10", "25", "50", "100"],
            "operators": ["equals", ">=", "greater_than_equal"],
            "default_operator": "equals",
            "default_value": "10"
        }
    ]
}

flat_ids = set()
for cat, items in FILTERS_DICT.items():
    for it in items:
        flat_ids.add(it["id"])

print("Total filter IDs defined:", len(flat_ids))
