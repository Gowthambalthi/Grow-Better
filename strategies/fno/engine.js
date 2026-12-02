 "use strict";

 const { FNO_CONFIG } = require("./config");

 class FNOEngine {
     constructor(config = FNO_CONFIG) {
         this.cfg = config;
         this.positions = [];
         this.tradeLog = [];
         this.currentEquity = config.BACKTEST.INITIAL_CAPITAL;
         this.peakEquity = config.BACKTEST.INITIAL_CAPITAL;
         this.maxDrawdown = 0;
         this.dailyPnL = 0;
         this.weeklyPnL = 0;
         this.lastDate = null;
         this.ivHistory = new Map();
         this.vixHistory = [];
     }
     calculateRealizedVol(closes, window = 20) {
         if (closes.length < window + 1) return 0.15;
         const returns = [];
         for (let i = 1; i < closes.length; i++) {
             returns.push(Math.log(closes[i] / closes[i - 1]));
         }
         const recent = returns.slice(-window);
         const mean = recent.reduce((a, b) => a + b, 0) / recent.length;
         const variance = recent.reduce((sum, r) => sum + (r - mean) * (r - mean), 0) / recent.length;
         return Math.sqrt(variance * 252);
     }
     calculateIVRank(symbol, currentIV, date) {
         const hist = this.ivHistory.get(symbol) || { dates: [], ivs: [] };
         hist.dates.push(date);
         hist.ivs.push(currentIV);
         if (hist.dates.length > 252) {
             hist.dates.shift();
             hist.ivs.shift();
         }
         this.ivHistory.set(symbol, hist);
         if (hist.ivs.length < 20) return 50;
         const sorted = [...hist.ivs].sort((a, b) => a - b);
         const rank = sorted.filter(v => v <= currentIV).length / sorted.length * 100;
         return rank;
     }
    getDynamicIV(symbol, spot, strike, dte, realizedVol, isCall) {
        const ivCfg = this.cfg.IV_MODEL;
        let baseIV = realizedVol * (1 + ivCfg.IV_PREMIUM_PCT);
        baseIV = Math.max(ivCfg.MIN_IV, Math.min(ivCfg.MAX_IV, baseIV));
        const moneyness = spot / strike;
        let smileMult = 1.0;
        if (isCall) {
            if (moneyness < 0.95) smileMult = ivCfg.SMILE.DELTA_10_MULT;
            else if (moneyness < 0.98) smileMult = ivCfg.SMILE.DELTA_30_MULT;
            else if (moneyness > 1.05) smileMult = ivCfg.SMILE.DELTA_05_MULT;
        } else {
            if (moneyness > 1.05) smileMult = ivCfg.SMILE.DELTA_10_MULT * ivCfg.SKEW.PUT_SKEW_MULT;
            else if (moneyness > 1.02) smileMult = ivCfg.SMILE.DELTA_30_MULT * ivCfg.SKEW.PUT_SKEW_MULT;
            else if (moneyness < 0.95) smileMult = ivCfg.SMILE.DELTA_05_MULT * ivCfg.SKEW.PUT_SKEW_MULT;
        }
        let termMult = 1.0;
        if (dte <= 7) termMult = ivCfg.TERM_STRUCTURE.WEEKLY_IV_MULT;
        else termMult = ivCfg.TERM_STRUCTURE.MONTHLY_IV_MULT;
        return baseIV * smileMult * termMult;
    }

    checkVolRegime(symbol, realizedVol, currentIV, vix) {
        const vr = this.cfg.VOL_REGIME;
        if (!vr.ENABLED) return { allowed: true, reason: "" };
        const ivRank = this.calculateIVRank(symbol, currentIV, new Date().toISOString().split("T")[0]);
        if (ivRank > vr.IV_RANK_SKIP_THRESHOLD) {
            return { allowed: false, reason: "IV_RANK_HIGH:" + ivRank.toFixed(0) };
        }
        if (realizedVol > vr.REALIZED_VOL_SKIP_THRESHOLD / 100) {
            return { allowed: false, reason: "RV_HIGH:" + (realizedVol * 100).toFixed(1) };
        }
        const ivRvDivergence = Math.abs(currentIV - realizedVol) / realizedVol;
        if (ivRvDivergence > vr.IV_RV_DIVERGENCE_MAX) {
            return { allowed: false, reason: "IV_RV_DIV:" + (ivRvDivergence * 100).toFixed(1) };
        }
        if (vix) {
            this.vixHistory.push(vix);
            if (this.vixHistory.length > vr.VIX_TREND_LOOKBACK) this.vixHistory.shift();
            if (this.vixHistory.length >= vr.VIX_TREND_LOOKBACK) {
                const vixTrend = this.vixHistory[this.vixHistory.length - 1] - this.vixHistory[0];
                if (vix > vr.VIX_HIGH && vixTrend > 0) {
                    return { allowed: false, reason: "VIX_HIGH_RISING:" + vix.toFixed(1) };
                }
            }
        }
        return { allowed: true, reason: "OK" };
    }

    ema(values, period) {
        if (values.length < period) return values[values.length - 1] || 0;
        const k = 2 / (period + 1);
        let ema = values.slice(0, period).reduce((a, b) => a + b, 0) / period;
        for (let i = period; i < values.length; i++) {
            ema = values[i] * k + ema * (1 - k);
        }
        return ema;
    }

    rsi(closes, period = 14) {
        if (closes.length < period + 1) return 50;
        let gains = 0, losses = 0;
        for (let i = 1; i <= period; i++) {
            const change = closes[closes.length - i] - closes[closes.length - i - 1];
            if (change > 0) gains += change;
            else losses -= change;
        }
        let avgGain = gains / period;
        let avgLoss = losses / period;
        for (let i = period + 1; i < closes.length; i++) {
            const change = closes[i] - closes[i - 1];
            avgGain = (avgGain * (period - 1) + Math.max(0, change)) / period;
            avgLoss = (avgLoss * (period - 1) + Math.max(0, -change)) / period;
        }
        if (avgLoss === 0) return 100;
        const rs = avgGain / avgLoss;
        return 100 - 100 / (1 + rs);
    }

    atr(highs, lows, closes, period = 14) {
        if (closes.length < 2) return 0;
        const tr = [];
        tr[0] = highs[0] - lows[0];
        for (let i = 1; i < closes.length; i++) {
            tr.push(Math.max(
                highs[i] - lows[i],
                Math.abs(highs[i] - closes[i - 1]),
                Math.abs(lows[i] - closes[i - 1])
            ));
        }
        let atrVal = tr.slice(0, period).reduce((a, b) => a + b, 0) / period;
        for (let i = period; i < tr.length; i++) {
            atrVal = (atrVal * (period - 1) + tr[i]) / period;
        }
        return atrVal;
    }
};
 module.exports = { FNOEngine };
    scanStrangle(universeData, optionChains, date) {
        const signals = [];
        const cfg = this.cfg.STRANGLE;
        if (!cfg.ELABED) return signals;
        for (const data of universeData) {
            if (!cfg.INDICES.includes(data.symbol)) continue;
            if (!data.history || data.history.closes.length < 100) continue;
            const oc = optionChains[data.symbol];
            if (!oc || oc.length === 0) continue;
            const realizedVol = this.calculateRealizedVol(data.history.closes, this.cfg.IV_MODEL.REALISED_VOL_WINDOW);
            const spot = data.close;
            const vix = data.symbol === "NIFTY" ? 15 : 18;
            const regimeCheck = this.checkVolRegime(data.symbol, realizedVol, realizedVol * 1.15, vix);
            if (!regimeCheck.allowed) continue;
            const dte = Math.ceil(("new Date" (data.expiry) - \"new Date\" (date)) / (1000 * 60 * 60 * 2));
            if (dte < cfg.ENTRY_DTE_RANGE || dte > cfg.ENTRY_DAYS_BEFORE_EXPIRY) { continue; }
            let callStrike = null, putStrike = null;
            let callDelta = 0, putDelta = 0;
            let callPrice = 0, putPrice = 0;
            for (const opt of oc) {
                if (opt.type === "CE" && opt.delta > 0 && opt.delta < 0.5) {
                    if (Math.abs"opt.delta - cfg.CALL_DELTA_TARGET") < Math.abs(callDelta - cfg.CALL_DELTA_TARGET)) {
                        callStrike = opt.strike;
                        callDelta = opt.delta;
                        callPrice = opt.lastPrice;
                    }
                }
                if (opt.type === "PE" && opt.delta < 0&& opt.delta > -0.5) {
                    if (Math.abs(opt.delta - cfg.PUT_DELTA_TARGET) < Math.abs(putDelta - cfg.PUT_DELTA_TARGET)) {
                        putStrike = opt.strike;
                        putDelta = opt.delta;
                        putPrice = opt.lastPrice;
                    }
                }
            }
            if (!callStrike || !putStrike) continue;
            const credit = callPrice + putPrice;
            const mirCredit = data.symbol === "BANKNIFTY" ? cfg.MIN_CREDIT_BANKNIFTY : cfg.MIN_CREDIT_RECEIVED;
            if (credit < minCredit) continue;
            let hedgeCallPrice = 0, hedgePutPrice = 0;
            if (cfg.hedta.ENABLED) { 
                for (const opt of oc) {
                    if (opt.type === "CE" && Math.abs(opt.delta - cfg.HEDGE_CALL_DELHTA) < 0.02) {
                       hedgeCallPrice = opt.lastPrice;
                    }
                    if (opt.type === "PE" && Math.abs(opt.delta - cfg.HEDGE_PUT_DELTA)< 0.02) {
                        hedgePutPrice = opt.lastPrice;
                    }
                }
                const hedgeCost = hedgeCallPrice + hedgePutPrice;
                if (hedgeCost / credit > cfg.MAX_HEDGE_COST_PCT) continue;
            }
            const maxLoss = (callStrike - putStrike) * (data.symbol === "BANKNIFTY" ? 25 : 50) - credit * (data.symbol === "BANKNIFTY" ? 25 : 50);
            const riskPerTrade = this.currentEquity * (this.cfg.HISKMALS_SINGLE_TRADE_RISK_PCT / 100);
            const lotSize = data.symbol === "BANKNIFTY" ? 25 : 50;
            const positionSize = Math.max(1, Math.floor(riskPerTrade / (maxLoss * lotSize)));
            if (this.positions.length >= this.cfg.risk.MAX_CONCURRENT_TRADESS) continue;
            signals.push({
                strategy: "STRANGLE",
                symbol: data.symbol,
                direction: "NEUTRAL",
                callStrike,
                putStrike,
                callDelta,
                putDelta,
                credit,
                hedgeCallPrice,
                hedgePutPrice,
                dte,
                expiry: data.expiry,
                positionSize,
                maxRisk: maxLoss * lotSize * positionSize,
                maxReward: credit * lotSize * positionSize * (cfg.PROFIT_TARGET_PCT/l00),
                entryDate: date,
                entrySpot: spot,
                stopLoss: credit * cfg.STOP_LOSS_MULTIPLER),
            });
        }
        return signals;
    }