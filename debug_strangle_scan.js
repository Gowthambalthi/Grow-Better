"use strict";

const fs = require("fs");
const path = require("path");

// Load data
const niftyCandles = JSON.parse(fs.readFileSync("C:/Users/goutham/openalgo/data/ohlcv_3y/NIFTY1.json", "utf8")).candles;
const niftyData = {
    dates: niftyCandles.map(c => c[0].split("T")[0]),
    opens: niftyCandles.map(c => parseFloat(c[1])),
    highs: niftyCandles.map(c => parseFloat(c[2])),
    lows: niftyCandles.map(c => parseFloat(c[3])),
    closes: niftyCandles.map(c => parseFloat(c[4])),
    volumes: niftyCandles.map(c => parseFloat(c[5])),
};

function normCDF(x) {
    return 0.5 * (1 + Math.sign(x) * Math.sqrt(1 - Math.exp(-2 * x * x / Math.PI)));
}

function bsDelta(spot, strike, dte, vol, type) {
    if (dte <= 0) return type === "CE" ? (spot > strike ? 1 : 0) : (spot < strike ? -1 : 0);
    const T = dte / 365;
    const moneyness = Math.log(spot / strike);
    const sigma = vol;
    const d1 = (moneyness + 0.5 * sigma * sigma * T) / (sigma * Math.sqrt(T));
    if (type === "CE") return normCDF(d1);
    return normCDF(d1) - 1;
}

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
    if (type === "CE") {
        return spot * normCDF(d1) - strike * normCDF(d2);
    } else {
        return strike * normCDF(-d2) - spot * normCDF(-d1);
    }
}

function calculatePOP(spot, callStrike, putStrike, dte, vol) {
    if (dte <= 0) return 0;
    const T = dte / 365;
    const sigma = vol * Math.sqrt(T);
    const callDist = Math.log(callStrike / spot) / sigma;
    const putDist = Math.log(spot / putStrike) / sigma;
    const probAbovePut = normCDF(putDist);
    const probBelowCall = normCDF(callDist);
    return probAbovePut + probBelowCall - 1;
}

// Test a few dates
const testDates = ["2024-01-15", "2024-03-14", "2024-06-15", "2025-01-15", "2025-06-15"];

for (const date of testDates) {
    const i = niftyData.dates.indexOf(date);
    if (i < 0) {
        console.log(date + ": NOT FOUND");
        continue;
    }
    
    const spot = niftyData.closes[i] * 80; // Scale to index
    const dte = 4;
    const baseVol = 0.15;
    
    const step = 50;
    const atm = Math.round(spot / step) * step;
    const range = 40;
    
    const optionChain = [];
    for (let j = -range; j <= range; j++) {
        const strike = atm + j * step;
        const vol = baseVol + Math.abs(j) * 0.008;
        
        const ceDelta = bsDelta(spot, strike, dte, vol, "CE");
        const peDelta = bsDelta(spot, strike, dte, vol, "PE");
        const cePrice = bsPrice(spot, strike, dte, vol, "CE");
        const pePrice = bsPrice(spot, strike, dte, vol, "PE");
        
        optionChain.push({ strike, type: "CE", delta: ceDelta, lastPrice: Math.max(0.5, cePrice), ivRank: 50 });
        optionChain.push({ strike, type: "PE", delta: peDelta, lastPrice: Math.max(0.5, pePrice), ivRank: 50 });
    }
    
    // Find short strikes (0.30 delta)
    const ceOtm = optionChain.filter(o => o.type === "CE" && o.strike > spot).sort((a,b) => a.strike - b.strike);
    const peOtm = optionChain.filter(o => o.type === "PE" && o.strike < spot).sort((a,b) => b.strike - a.strike);
    
    let callStrike = null, putStrike = null;
    for (const s of ceOtm) { if (s.delta <= 0.30 && s.delta > 0) { callStrike = s.strike; break; } }
    for (const s of peOtm) { if (s.delta >= -0.30 && s.delta < 0) { putStrike = s.strike; break; } }
    
    if (!callStrike || !putStrike) {
        console.log(date + " (Spot: " + spot.toFixed(0) + "): NO SHORT STRIKES");
        continue;
    }
    
    const callPremium = optionChain.find(o => o.strike === callStrike && o.type === "CE").lastPrice;
    const putPremium = optionChain.find(o => o.strike === putStrike && o.type === "PE").lastPrice;
    const totalCredit = callPremium + putPremium;
    
    // Find hedge strikes (0.10 delta)
    let hedgeCallStrike = null, hedgePutStrike = null;
    for (const s of ceOtm) { if (s.strike > callStrike && s.delta <= 0.10 && s.delta > 0) { hedgeCallStrike = s.strike; break; } }
    for (const s of peOtm) { if (s.strike < putStrike && s.delta >= -0.10 && s.delta < 0) { hedgePutStrike = s.strike; break; } }
    
    if (!hedgeCallStrike || !hedgePutStrike) {
        console.log(date + " (Spot: " + spot.toFixed(0) + "): NO HEDGE STRIKES");
        continue;
    }
    
    const hedgeCallPremium = optionChain.find(o => o.strike === hedgeCallStrike && o.type === "CE").lastPrice;
    const hedgePutPremium = optionChain.find(o => o.strike === hedgePutStrike && o.type === "PE").lastPrice;
    const hedgeCost = hedgeCallPremium + hedgePutPremium;
    const netCredit = totalCredit - hedgeCost;
    const width = callStrike - putStrike;
    const maxRisk = width - netCredit;
    const rr = maxRisk > 0 ? netCredit / maxRisk : 0;
    
    const pop = calculatePOP(spot, callStrike, putStrike, dte, baseVol);
    const creditWidthRatio = netCredit / width;
    
    console.log(date + " (Spot: " + spot.toFixed(0) + "):");
    console.log("  Short: C" + callStrike + " (?" + optionChain.find(o=>o.strike===callStrike&&o.type==="CE").delta.toFixed(3) + ") P" + putStrike + " (?" + optionChain.find(o=>o.strike===putStrike&&o.type==="PE").delta.toFixed(3) + ") Credit: " + totalCredit.toFixed(2));
    console.log("  Hedge: C" + hedgeCallStrike + " P" + hedgePutStrike + " Cost: " + hedgeCost.toFixed(2));
    console.log("  Net Credit: " + netCredit.toFixed(2) + " Width: " + width + " Risk: " + maxRisk.toFixed(2) + " R/R: " + rr.toFixed(3));
    console.log("  POP: " + pop.toFixed(4) + " (min 0.65) -> " + (pop >= 0.65 ? "PASS" : "FAIL"));
    console.log("  Credit/Width: " + creditWidthRatio.toFixed(4) + " (min 0.30) -> " + (creditWidthRatio >= 0.30 ? "PASS" : "FAIL"));
    console.log("");
}
