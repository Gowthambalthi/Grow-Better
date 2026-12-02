"use strict";

/**
 * strategies/fno/config.js
 * F&O Strategy Configuration - Indian Market (NSE/BSE)
 * Optimized for Maximum Profit & Win Rate
 */

const FNO_CONFIG = {
    // ========== UNIVERSE & DATA ==========
    UNIVERSE: {
        INDEX_SYMBOLS: ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"],
        STOCK_SYMBOLS_PATH: "data/universe_filtered.json",
        OHLCV_DIR: "data/ohlcv_3y",
        OPTION_CHAIN_DIR: "data/options",
        MIN_DAYS_HISTORY: 252,
        MIN_AVG_TURNOVER_CR: 50,
        MIN_ATR_PCT: 1.5,
        MAX_ATR_PCT: 8.0,
        MIN_AVG_VOL_20: 100000,
    },

    // ========== ZERODHA/NSE FRICTION (REALISTIC) ==========
    FRICTION: {
        ROUND_TRIP_PCT: 0.0028,
        INTRADAY_ROUND_TRIP_PCT: 0.0008,
        OPTION_STT_PCT: 0.001,
        BROKERAGE_PER_ORDER: 20,
        SLIPPAGE_TICKS: 1,
        LOT_SIZE_BUFFER_PCT: 0.02,
    },

    // ========== RISK MANAGEMENT (INSTITUTIONAL GRADE) ==========
    RISK: {
        MAX_PORTFOLIO_RISK_PCT: 3.0,
        MAX_SINGLE_TRADE_RISK_PCT: 1.5,
        MAX_CONCURRENT_TRADES: 8,
        MAX_CORRELATED_EXPOSURE: 2,
        DAILY_LOSS_LIMIT_PCT: 2.0,
        WEEKLY_LOSS_LIMIT_PCT: 5.0,
        MAX_DRAWDOWN_PCT: 10.0,
        POSITION_SIZING: "kelly_fraction",
        KELLY_FRACTION: 0.25,
        MIN_RISK_REWARD: 1.5,
        TARGET_RISK_REWARD: 2.5,
    },

    // ========== STRANGLE STRATEGY (WEEKLY INDEX) ==========
    STRANGLE: {
        ENABLED: true,
        INDICES: ["NIFTY", "BANKNIFTY"],
        EXPIRY_TYPE: "weekly",
        ENTRY_DAYS_BEFORE_EXPIRY: 4,
        ENTRY_DTE_RANGE: 3,
        STRIKE_SELECTION: "delta_neutral",
        CALL_DELTA_TARGET: 0.30,
        PUT_DELTA_TARGET: -0.30,
        MIN_CREDIT_RECEIVED: 80,
        MIN_CREDIT_BANKNIFTY: 150,
        HEDGE_ENABLED: true,
        HEDGE_CALL_DELTA: 0.10,
        HEDGE_PUT_DELTA: -0.10,
        MAX_HEDGE_COST_PCT: 0.30,
        PROFIT_TARGET_PCT: 50,
        STOP_LOSS_MULTIPLIER: 2.0,
        MANAGE_AT_DTE: 1,
        FORCE_EXIT_DTE: 0,
        ADJUSTMENT_TRIGGER_DELTA: 0.30,
        MAX_PORTFOLIO_DELTA: 100,
        MAX_PORTFOLIO_GAMMA: 500,
        MAX_PORTFOLIO_VEGA: -2000,
        DELTA_HEDGE_THRESHOLD: 50,
        MIN_PROB_PROFIT: 0.35,
        MIN_POP_CREDIT_RATIO: 0.15,
    },

    // ========== IV MODEL & REGIME ==========
    IV_MODEL: {
        REALIZED_VOL_WINDOW: 20,
        IV_PREMIUM_PCT: 0.15,
        MIN_IV: 0.08,
        MAX_IV: 0.45,
        SMILE: {
            ATM_VOL_MULT: 1.0,
            DELTA_30_MULT: 1.05,
            DELTA_10_MULT: 1.15,
            DELTA_05_MULT: 1.25,
        },
        TERM_STRUCTURE: {
            WEEKLY_IV_MULT: 1.0,
            MONTHLY_IV_MULT: 0.95,
        },
        SKEW: {
            PUT_SKEW_MULT: 1.03,
            CALL_SKEW_MULT: 0.98,
        },
    },

    // ========== VOLATILITY REGIME FILTER ==========
    VOL_REGIME: {
        ENABLED: true,
        IV_RANK_SKIP_THRESHOLD: 70,
        REALIZED_VOL_SKIP_THRESHOLD: 25,
        IV_RV_DIVERGENCE_MAX: 0.40,
        VIX_LOW: 12,
        VIX_HIGH: 22,
        VIX_TREND_LOOKBACK: 10,
    },

    // ========== IRON CONDOR STRATEGY ==========
    IRON_CONDOR: {
        ENABLED: true,
        INDICES: ["NIFTY", "BANKNIFTY"],
        WING_WIDTH: 100,
        BODY_WIDTH: 200,
        MIN_CREDIT_NIFTY: 80,
        MIN_CREDIT_BANKNIFTY: 150,
        PROFIT_TARGET_PCT: 40,
        STOP_LOSS_MULTIPLIER: 1.5,
        MAX_DTE_ENTRY: 14,
        MIN_DTE_ENTRY: 7,
    },

    // ========== DIRECTIONAL OPTION BUYING ==========
    DIRECTIONAL_BUY: {
        ENABLED: true,
        TIMEFRAMES: ["5m", "15m", "1h", "1d"],
        SETUPS: {
            BREAKOUT: { ENABLED: true, LOOKBACK_BARS: 20, VOLUME_SURGE_MIN: 1.5, RSI_MIN: 50, RSI_MAX: 75, MIN_R_MULTIPLE: 2.0 },
            PULLBACK: { ENABLED: true, EMA_FAST: 9, EMA_SLOW: 21, PULLBACK_DEPTH_PCT: 5, MIN_R_MULTIPLE: 2.5 },
            MOMENTUM: { ENABLED: true, ROC_PERIOD: 10, ROC_THRESHOLD: 3, VOLUME_CONFIRM: true, MIN_R_MULTIPLE: 3.0 },
            GAP_AND_GO: { ENABLED: true, GAP_MIN_PCT: 1.5, GAP_MAX_PCT: 5.0, VOLUME_SURGE: 2.0, MIN_R_MULTIPLE: 2.0 },
            VCP: { ENABLED: true, LOOKBACK_BARS: 50, CONTRACTION_PCT: 15, VOLUME_DRY_UP: 0.5, MIN_R_MULTIPLE: 2.5 },
            EARNINGS_MOMENTUM: { ENABLED: true, PRE_EARNINGS_DAYS: 5, MIN_R_MULTIPLE: 2.0 },
        },
        OPTION_SELECTION: {
            DTE_MIN: 3, DTE_MAX: 14, DELTA_MIN: 0.40, DELTA_MAX: 0.65, IV_RANK_MAX: 60,
            MIN_OPEN_INTEREST: 5000, MAX_SPREAD_PCT: 3.0,
        },
        EXIT: {
            TRAILING_STOP_ATR_MULT: 1.5, TIME_STOP_DAYS: 5,
            PROFIT_TARGET_R: 2.0,
            PARTIAL_BOOK_AT_1R: true,
            MOVE_SL_TO_BE_AT_1R: true,
        },
    },

    // ========== CALENDAR SPREAD ==========
    CALENDAR_SPREAD: {
        ENABLED: true,
        INDICES: ["NIFTY", "BANKNIFTY"],
        FRONT_MONTH_DTE: 7,
        BACK_MONTH_DTE: 30,
        STRIKE_SELECTION: "atm",
        IV_RANK_FRONT_MIN: 30,
        IV_RANK_BACK_MAX: 50,
        MIN_CREDIT_NIFTY: 30,
        MIN_CREDIT_BANKNIFTY: 60,
        PROFIT_TARGET_PCT: 30,
        STOP_LOSS_PCT: 50,
        MAX_DAYS_HOLD: 5,
    },

    // ========== GAMMA SCALPING (0DTE/1DTE) ==========
    GAMMA_SCALP: {
        ENABLED: true,
        INDICES: ["NIFTY", "BANKNIFTY"],
        ENTRY_TIME: "09:20",
        EXIT_TIME: "15:00",
        STRADDLE_STRIKE: "atm",
        DELTA_NEUTRAL_REBALANCE: true,
        REBALANCE_INTERVAL_MIN: 15,
        MAX_DELTA_EXPOSURE: 25,
        PROFIT_TARGET_PCT: 15,
        STOP_LOSS_PCT: 25,
        MIN_IV_RANK: 30,
        MAX_IV_RANK: 70,
        MIN_REALIZED_VOL_RATIO: 1.2,
    },

    // ========== STOCK STRANGLE (F&O STOCKS) ==========
    STOCK_STRANGLE: {
        ENABLED: true,
        MIN_MARKET_CAP_CR: 5000,
        MIN_AVG_TURNOVER_CR: 20,
        IV_RANK_MIN: 50,
        IV_RANK_MAX: 85,
        EARNINGS_BUFFER_DAYS: 5,
        EXPIRY_PREFERENCE: "monthly",
        STRIKE_DELTA: 0.15,
        HEDGE_ENABLED: true,
        PROFIT_TARGET_PCT: 40,
        STOP_LOSS_MULTIPLIER: 2.0,
        MAX_POSITIONS: 4,
    },

    // ========== MARKET REGIME FILTERS ==========
    REGIME: {
        NIFTY_TREND_FILTER: true,
        NIFTY_EMA_FAST: 20,
        NIFTY_EMA_SLOW: 50,
        ONLY_BULL_FOR_LONG_VOL: true,
        ONLY_BEAR_FOR_SHORT_VOL: false,
        VIX_THRESHOLD_LOW: 12,
        VIX_THRESHOLD_HIGH: 22,
        VIX_TREND_LOOKBACK: 10,
        CORRELATION_THRESHOLD: 0.7,
    },

    // ========== BACKTESTING PARAMETERS ==========
    BACKTEST: {
        START_DATE: "2023-01-01",
        END_DATE: "2026-11-19",
        INITIAL_CAPITAL: 5000000,
        COMMISSION_MODEL: "zerodha",
        SLIPPAGE_MODEL: "realistic",
        FILL_PROBABILITY: 0.95,
        MONTE_CARLO_RUNS: 1000,
        WALK_FORWARD_WINDOW: 252,
        WALK_FORWARD_STEP: 63,
    },

    // ========== TELEGRAM/ALERTS ==========
    ALERTS: {
        ENABLED: true,
        PRE_MARKET_SCAN: "08:45",
        INTRADAY_SCAN_INTERVAL: 15,
        POST_MARKET_REVIEW: "16:00",
        MIN_CONVICTION_SCORE: 70,
    },
};

module.exports = { FNO_CONFIG };
