"use strict";

/**
 * strategies/fno/backtest.js
 * F&O Strategy Backtest Runner
 * Runs comprehensive backtest on historical data
 */

const { FNOEngine } = require("./engine");
const { FNO_CONFIG } = require("./config");
const fs = require("fs");
const path = require("path");

// Load universe
function loadUniverse() {
    const data = JSON.parse(fs.readFileSync(FNO_CONFIG.UNIVERSE.STOCK_SYMBOLS_PATH, "utf8"));
    return data.stocks || [];
}

// Load OHLCV data for a symbol
function loadOHLCV(symbol, dir = FNO_CONFIG.UNIVERSE.OHLCV_DIR) {
    const filePath = path.join(dir, symbol + ".json");
    if (!fs.existsSync(filePath)) return null;
    const data = JSON.parse(fs.readFileSync(filePath, "utf8"));
    return data.candles || [];
}

// Load NIFTY data for regime filter
function loadNiftyData() {
    return loadOHLCV("NIFTY1", FNO_CONFIG.UNIVERSE.OHLCV_DIR);
}

// Load Bank Nifty proxy
function loadBankNiftyData() {
    const bankBees = loadOHLCV("BANKBEES", FNO_CONFIG.UNIVERSE.OHLCV_DIR);
    if (bankBees) return bankBees;
    return loadOHLCV("ICICIBANK", FNO_CONFIG.UNIVERSE.OHLCV_DIR);
}

// Black-Scholes delta calculation
function bsDelta(spot, strike, dte, vol, type) {
    if (dte <= 0) return type === "CE" ? (spot > strike ? 1 : 0) : (spot < strike ? -1 : 0);
    const T = dte / 365;
    const moneyness = Math.log(spot / strike);
    const sigma = vol;
    const d1 = (moneyness + 0.5 * sigma * sigma * T) / (sigma * Math.sqrt(T));
    const normCDF = (x) => 0.5 * (1 + Math.sign(x) * Math.sqrt(1 - Math.exp(-2 * x * x / Math.PI)));
    if (type === "CE") return normCDF(d1);
    return normCDF(d1) - 1;
}

// Black-Scholes price
function bsPrice(spot, strike, dte, vol, type) {
    if (dte <= 0) {
        if (type === "CE") return Math.max(0, spot - strike);
        return Math.max(0, strike - spot);
    }
    const T = dte / 365;
    const moneyness = Math.log(spot / strike);
    const sigma = vol;
    const d1 = (moneyness + 0.5 * sigma * sigma * T) / (sigma * Math.sqrt(T));
    const d2 = d1 - sigma * Math.sqrt(T);
    const normCDF = (x) => 0.5 * (1 + Math.sign(x) * Math.sqrt(1 - Math.exp(-2 * x * x / Math.PI)));
    if (type === "CE") {
        return spot * normCDF(d1) - strike * normCDF(d2);
    } else {
        return strike * normCDF(-d2) - spot * normCDF(-d1);
    }
}

// Generate synthetic option chain for backtesting with proper BS delta
function generateOptionChain(symbol, spot, date, dte) {
    const strikes = [];
    const step = symbol === "BANKNIFTY" ? 100 : 50;
    const atm = Math.round(spot / step) * step;
    const baseVol = 0.15;
    const range = 40;
    
    for (let i = -range; i <= range; i++) {
        const strike = atm + i * step;
        const vol = baseVol + Math.abs(i) * 0.008;
        
        const ceDelta = bsDelta(spot, strike, dte, vol, "CE");
        const peDelta = bsDelta(spot, strike, dte, vol, "PE");
        const cePrice = bsPrice(spot, strike, dte, vol, "CE");
        const pePrice = bsPrice(spot, strike, dte, vol, "PE");
        
        strikes.push({
            symbol,
            strike,
            type: "CE",
            lastPrice: Math.max(0.5, cePrice),
            bid: Math.max(0.5, cePrice - 1),
            ask: Math.max(0.5, cePrice + 1),
            delta: ceDelta,
            ivRank: 50,
            openInterest: 10000 + Math.random() * 50000,
            dte,
            expiry: new Date(Date.now() + dte * 86400000).toISOString().split("T")[0],
        });
        
        strikes.push({
            symbol,
            strike,
            type: "PE",
            lastPrice: Math.max(0.5, pePrice),
            bid: Math.max(0.5, pePrice - 1),
            ask: Math.max(0.5, pePrice + 1),
            delta: peDelta,
            ivRank: 50,
            openInterest: 10000 + Math.random() * 50000,
            dte,
            expiry: new Date(Date.now() + dte * 86400000).toISOString().split("T")[0],
        });
    }
    
    return strikes;
}

// Generate NIFTY option chain with realistic spot ~19500
function generateNiftyOptionChain(spot, date, dte) {
    return generateOptionChain("NIFTY", spot * 80, date, dte);
}

// Generate Bank NIFTY option chain with realistic spot ~45000
function generateBankNiftyOptionChain(spot, date, dte) {
    return generateOptionChain("BANKNIFTY", spot * 100, date, dte);
}

// Convert candles to arrays
function processCandles(candles) {
    return {
        dates: candles.map(c => c[0].split("T")[0]),
        opens: candles.map(c => parseFloat(c[1])),
        highs: candles.map(c => parseFloat(c[2])),
        lows: candles.map(c => parseFloat(c[3])),
        closes: candles.map(c => parseFloat(c[4])),
        volumes: candles.map(c => parseFloat(c[5])),
    };
}

// Calculate ATR% for IV rank proxy
function calculateATRPct(highs, lows, closes, period = 14) {
    if (closes.length < 2) return 0;
    const tr = [];
    tr[0] = highs[0] - lows[0];
    for (let i = 1; i < closes.length; i++) {
        const hl = highs[i] - lows[i];
        const hc = Math.abs(highs[i] - closes[i - 1]);
        const lc = Math.abs(lows[i] - closes[i - 1]);
        tr.push(Math.max(hl, hc, lc));
    }
    let atr = tr.slice(0, period).reduce((a, b) => a + b, 0) / period;
    for (let i = period; i < tr.length; i++) {
        atr = (atr * (period - 1) + tr[i]) / period;
    }
    return (atr / closes[closes.length - 1]) * 100;
}

// Main backtest function
async function runBacktest() {
    console.log("=".repeat(80));
    console.log("  F&O STRATEGY BACKTEST - INDIAN MARKET (NSE/BSE)");
    console.log("  Period:", FNO_CONFIG.BACKTEST.START_DATE, "to", FNO_CONFIG.BACKTEST.END_DATE);
    console.log("  Initial Capital: Rs.", FNO_CONFIG.BACKTEST.INITIAL_CAPITAL.toLocaleString());
    console.log("=".repeat(80));
    
    const engine = new FNOEngine();
    const universe = loadUniverse();
    const niftyCandles = loadNiftyData();
    const bankNiftyCandles = loadBankNiftyData();
    
    if (!niftyCandles || niftyCandles.length === 0) {
        console.error("ERROR: NIFTY data not found!");
        return;
    }
    
    const niftyData = processCandles(niftyCandles);
    const bankNiftyData = bankNiftyCandles ? processCandles(bankNiftyCandles) : null;
    
    console.log("Loaded " + universe.length + " stocks from universe");
    console.log("Loaded " + niftyData.closes.length + " NIFTY bars");
    if (bankNiftyData) console.log("Loaded " + bankNiftyData.closes.length + " BANKNIFTY bars");
    
    const filteredUniverse = universe.filter(s => 
        s.avgTurnoverCr >= FNO_CONFIG.UNIVERSE.MIN_AVG_TURNOVER_CR &&
        s.atrPct >= FNO_CONFIG.UNIVERSE.MIN_ATR_PCT &&
        s.atrPct <= FNO_CONFIG.UNIVERSE.MAX_ATR_PCT &&
        s.avgVol20 >= FNO_CONFIG.UNIVERSE.MIN_AVG_VOL_20
    );
    console.log("Filtered universe: " + filteredUniverse.length + " stocks");
    
    const allData = {};
    const symbolsToLoad = [...new Set([
        ...filteredUniverse.slice(0, 30).map(s => s.symbol)
    ])];
    
    console.log("Loading OHLCV data...");
    for (const symbol of symbolsToLoad) {
        const candles = loadOHLCV(symbol);
        if (candles && candles.length >= FNO_CONFIG.UNIVERSE.MIN_DAYS_HISTORY) {
            allData[symbol] = processCandles(candles);
        }
    }
    console.log("Loaded data for " + Object.keys(allData).length + " symbols");
    
    const startIdx = niftyData.dates.findIndex(d => d >= FNO_CONFIG.BACKTEST.START_DATE);
    const endIdx = niftyData.dates.findIndex(d => d > FNO_CONFIG.BACKTEST.END_DATE);
    const actualEndIdx = endIdx > 0 ? endIdx : niftyData.dates.length - 1;
    
    console.log("Backtest range: " + niftyData.dates[startIdx] + " to " + niftyData.dates[actualEndIdx] + " (" + (actualEndIdx - startIdx) + " bars)");
    
    let scanCount = 0;
    let signalCount = 0;
    let strangleCount = 0;
    let directionalCount = 0;
    
    for (let i = startIdx + 100; i < actualEndIdx - 10; i++) {
        const date = niftyData.dates[i];
        
        // Prepare current day data with HISTORICAL SLICES
        const universeData = [];
        const optionChains = {};
        const currentOptionChains = {};
        
        // NIFTY history for regime
        const niftyHistory = {
            dates: niftyData.dates.slice(0, i + 1),
            opens: niftyData.opens.slice(0, i + 1),
            highs: niftyData.highs.slice(0, i + 1),
            lows: niftyData.lows.slice(0, i + 1),
            closes: niftyData.closes.slice(0, i + 1),
            volumes: niftyData.volumes.slice(0, i + 1),
        };
        
        // NIFTY Index data (scale from ETF ~240 to Index ~19500)
        const niftyScale = 80;
        const niftySpot = niftyData.closes[i] * niftyScale;
        const niftyHist = {
            dates: niftyData.dates.slice(0, i + 1),
            opens: niftyData.opens.slice(0, i + 1).map(v => v * niftyScale),
            highs: niftyData.highs.slice(0, i + 1).map(v => v * niftyScale),
            lows: niftyData.lows.slice(0, i + 1).map(v => v * niftyScale),
            closes: niftyData.closes.slice(0, i + 1).map(v => v * niftyScale),
            volumes: niftyData.volumes.slice(0, i + 1),
        };
        
        // Calculate actual DTE for the weekly expiry
        const niftyExpiry = getNextThursday(date);
        const niftyDte = Math.ceil((new Date(niftyExpiry) - new Date(date)) / (1000 * 60 * 60 * 24));
        
        universeData.push({
            symbol: "NIFTY",
            close: niftySpot,
            high: niftyData.highs[i] * niftyScale,
            low: niftyData.lows[i] * niftyScale,
            open: niftyData.opens[i] * niftyScale,
            volume: niftyData.volumes[i],
            date,
            expiry: niftyExpiry,
            avgTurnoverCr: 5000,
            atrPct: calculateATRPct(niftyHist.highs, niftyHist.lows, niftyHist.closes),
            avgVol20: niftyHist.volumes.slice(-20).reduce((a,b)=>a+b,0)/20,
            history: niftyHist,
        });
        
        // Use ACTUAL DTE for option chain
        const niftyOC = generateNiftyOptionChain(niftyData.closes[i], date, niftyDte);
        optionChains["NIFTY"] = niftyOC;
        currentOptionChains["NIFTY"] = niftyOC;
        
        // Bank NIFTY Index data
        if (bankNiftyData && i < bankNiftyData.dates.length) {
            const bnScale = 100;
            const bnSpot = bankNiftyData.closes[i] * bnScale;
            const bnHist = {
                dates: bankNiftyData.dates.slice(0, i + 1),
                opens: bankNiftyData.opens.slice(0, i + 1).map(v => v * bnScale),
                highs: bankNiftyData.highs.slice(0, i + 1).map(v => v * bnScale),
                lows: bankNiftyData.lows.slice(0, i + 1).map(v => v * bnScale),
                closes: bankNiftyData.closes.slice(0, i + 1).map(v => v * bnScale),
                volumes: bankNiftyData.volumes.slice(0, i + 1),
            };
            
            const bnExpiry = getNextThursday(date);
            const bnDte = Math.ceil((new Date(bnExpiry) - new Date(date)) / (1000 * 60 * 60 * 24));
            
            universeData.push({
                symbol: "BANKNIFTY",
                close: bnSpot,
                high: bankNiftyData.highs[i] * bnScale,
                low: bankNiftyData.lows[i] * bnScale,
                open: bankNiftyData.opens[i] * bnScale,
                volume: bankNiftyData.volumes[i],
                date,
                expiry: bnExpiry,
                avgTurnoverCr: 5000,
                atrPct: calculateATRPct(bnHist.highs, bnHist.lows, bnHist.closes),
                avgVol20: bnHist.volumes.slice(-20).reduce((a,b)=>a+b,0)/20,
                history: bnHist,
            });
            
            const bnOC = generateBankNiftyOptionChain(bankNiftyData.closes[i], date, bnDte);
            optionChains["BANKNIFTY"] = bnOC;
            currentOptionChains["BANKNIFTY"] = bnOC;
        }
        
        // Stock data with historical slices
        for (const stock of filteredUniverse.slice(0, 30)) {
            if (allData[stock.symbol]) {
                const data = allData[stock.symbol];
                const idx = data.dates.indexOf(date);
                if (idx >= 100) {
                    const hist = {
                        dates: data.dates.slice(0, idx + 1),
                        opens: data.opens.slice(0, idx + 1),
                        highs: data.highs.slice(0, idx + 1),
                        lows: data.lows.slice(0, idx + 1),
                        closes: data.closes.slice(0, idx + 1),
                        volumes: data.volumes.slice(0, idx + 1),
                    };
                    
                    const stockExpiry = getMonthlyExpiry(date);
                    const stockDte = Math.ceil((new Date(stockExpiry) - new Date(date)) / (1000 * 60 * 60 * 24));
                    
                    universeData.push({
                        symbol: stock.symbol,
                        close: data.closes[idx],
                        high: data.highs[idx],
                        low: data.lows[idx],
                        open: data.opens[idx],
                        volume: data.volumes[idx],
                        date,
                        expiry: stockExpiry,
                        avgTurnoverCr: stock.avgTurnoverCr,
                        atrPct: stock.atrPct,
                        avgVol20: stock.avgVol20,
                        history: hist,
                    });
                    
                    const oc = generateOptionChain(stock.symbol, data.closes[idx], date, stockDte);
                    optionChains[stock.symbol] = oc;
                    currentOptionChains[stock.symbol] = oc;
                }
            }
        }
        
        // Scan for signals
        const result = engine.scan(universeData, 
            [niftyHistory],
            optionChains, date);
        
        if (result.signals.length > 0) {
            signalCount += result.signals.length;
            for (const signal of result.signals.slice(0, 2)) {
                if (engine.positions.length < engine.cfg.RISK.MAX_CONCURRENT_TRADES) {
                    engine.positions.push({
                        ...signal,
                        entryDate: date,
                        status: "OPEN",
                    });
                    if (signal.strategy === "STRANGLE") strangleCount++;
                    else directionalCount++;
                }
            }
        }
        
        // Manage existing positions
        const marketData = universeData.map(d => ({
            symbol: d.symbol,
            close: d.close,
            high: d.high,
            low: d.low,
            open: d.open,
            volume: d.volume,
            expiry: d.expiry,
        }));
        
        engine.managePositions(marketData, currentOptionChains, date);
        
        scanCount++;
        if (scanCount % 50 === 0) {
            console.log("  Scanned " + scanCount + " days | Signals: " + signalCount + " (S:" + strangleCount + " D:" + directionalCount + ") | Open: " + engine.positions.length + " | Equity: Rs." + engine.currentEquity.toLocaleString());
        }
    }
    
    // Close all remaining positions at end
    const finalDate = niftyData.dates[actualEndIdx];
    const finalMarketData = Object.values(allData).map(d => ({
        symbol: d.symbol,
        close: d.closes[d.closes.length - 1],
        high: d.highs[d.highs.length - 1],
        low: d.lows[d.lows.length - 1],
        open: d.opens[d.opens.length - 1],
        volume: d.volumes[d.volumes.length - 1],
        expiry: getNextThursday(finalDate),
    }));
    
    finalMarketData.push({
        symbol: "NIFTY",
        close: niftyData.closes[niftyData.closes.length - 1] * 80,
        high: niftyData.highs[niftyData.highs.length - 1] * 80,
        low: niftyData.lows[niftyData.lows.length - 1] * 80,
        open: niftyData.opens[niftyData.opens.length - 1] * 80,
        volume: niftyData.volumes[niftyData.volumes.length - 1],
        expiry: getNextThursday(finalDate),
    });
    
    if (bankNiftyData) {
        finalMarketData.push({
            symbol: "BANKNIFTY",
            close: bankNiftyData.closes[bankNiftyData.closes.length - 1] * 100,
            high: bankNiftyData.highs[bankNiftyData.highs.length - 1] * 100,
            low: bankNiftyData.lows[bankNiftyData.lows.length - 1] * 100,
            open: bankNiftyData.opens[bankNiftyData.opens.length - 1] * 100,
            volume: bankNiftyData.volumes[bankNiftyData.volumes.length - 1],
            expiry: getNextThursday(finalDate),
        });
    }
    
    const finalOptionChains = {};
    for (const [sym, data] of Object.entries(allData)) {
        finalOptionChains[sym] = generateOptionChain(sym, data.closes[data.closes.length - 1], finalDate, 0);
    }
    finalOptionChains["NIFTY"] = generateNiftyOptionChain(niftyData.closes[niftyData.closes.length - 1], finalDate, 0);
    if (bankNiftyData) {
        finalOptionChains["BANKNIFTY"] = generateBankNiftyOptionChain(bankNiftyData.closes[bankNiftyData.closes.length - 1], finalDate, 0);
    }
    
    engine.managePositions(finalMarketData, finalOptionChains, finalDate);
    
    for (const pos of [...engine.positions]) {
        const pnl = pos.maxReward ? pos.maxReward * pos.positionSize : 0;
        engine.updateEquity(pnl);
        engine.tradeLog.push({ ...pos, closed: true, exitDate: finalDate, exitReason: "BACKTEST_END", pnl });
    }
    engine.positions = [];
    
    const report = engine.generateReport();
    
    console.log("\n" + "=".repeat(80));
    console.log("  BACKTEST RESULTS");
    console.log("=".repeat(80));
    console.log("Total Trades     : " + report.totalTrades);
    console.log("Winners          : " + report.winners);
    console.log("Losers           : " + report.losers);
    console.log("Win Rate         : " + report.winRate + "%");
    console.log("Total P&L        : Rs." + parseFloat(report.totalPnL).toLocaleString());
    console.log("Gross Profit     : Rs." + parseFloat(report.grossProfit).toLocaleString());
    console.log("Gross Loss       : Rs." + parseFloat(report.grossLoss).toLocaleString());
    console.log("Profit Factor    : " + report.profitFactor);
    console.log("Avg Winner       : Rs." + parseFloat(report.avgWinner).toLocaleString());
    console.log("Avg Loser        : Rs." + parseFloat(report.avgLoser).toLocaleString());
    console.log("Max Drawdown     : " + report.maxDrawdown + "%");
    console.log("Final Equity     : Rs." + parseFloat(report.finalEquity).toLocaleString());
    console.log("Total Return     : " + report.returnPct + "%");
    console.log("=".repeat(80));
    
    fs.writeFileSync(
        "data/fno_backtest_trades.json",
        JSON.stringify(engine.tradeLog, null, 2)
    );
    console.log("\nDetailed trades saved to data/fno_backtest_trades.json");
    
    return report;
}

function getNextThursday(dateStr) {
    const date = new Date(dateStr);
    const day = date.getDay();
    const daysUntilThursday = (4 - day + 7) % 7 || 7;
    date.setDate(date.getDate() + daysUntilThursday);
    return date.toISOString().split("T")[0];
}

function getMonthlyExpiry(dateStr) {
    const date = new Date(dateStr);
    const lastDay = new Date(date.getFullYear(), date.getMonth() + 1, 0);
    const day = lastDay.getDay();
    const daysUntilThursday = (4 - day + 7) % 7;
    lastDay.setDate(lastDay.getDate() - daysUntilThursday);
    return lastDay.toISOString().split("T")[0];
}

if (require.main === module) {
    runBacktest().catch(console.error);
}

module.exports = { runBacktest };
