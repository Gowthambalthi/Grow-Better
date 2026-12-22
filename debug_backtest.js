"use strict";

const fs = require("fs");
const path = require("path");

// Load universe
const data = JSON.parse(fs.readFileSync("data/universe_filtered.json", "utf8"));
const universe = data.stocks || [];

// Load OHLCV for NIFTY
const niftyCandles = JSON.parse(fs.readFileSync("data/ohlcv_3y/NIFTYBEES.json", "utf8")).candles;

// Test strangle scan on a specific date
const date = "2024-03-14";
const idx = niftyCandles.findIndex(c => c[0].startsWith(date));
console.log("NIFTY index:", idx);
if (idx >= 0) {
    console.log("NIFTY candle:", niftyCandles[idx]);
    const spot = niftyCandles[idx][4];
    console.log("Spot:", spot);
    
    // Generate option chain for 4 DTE
    const step = 50;
    const atm = Math.round(spot / step) * step;
    const baseVol = 0.15;
    const range = 30;
    const dte = 4;
    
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
    
    const optionChain = [];
    for (let i = -range; i <= range; i++) {
        const strike = atm + i * step;
        const vol = baseVol + Math.abs(i) * 0.008;
        
        const ceDelta = bsDelta(spot, strike, dte, vol, "CE");
        const peDelta = bsDelta(spot, strike, dte, vol, "PE");
        const cePrice = bsPrice(spot, strike, dte, vol, "CE");
        const pePrice = bsPrice(spot, strike, dte, vol, "PE");
        
        optionChain.push({
            symbol: "NIFTY",
            strike,
            type: "CE",
            lastPrice: Math.max(0.5, cePrice),
            bid: Math.max(0.5, cePrice - 1),
            ask: Math.max(0.5, cePrice + 1),
            delta: ceDelta,
            ivRank: 50,
            openInterest: 10000,
            dte,
        });
        
        optionChain.push({
            symbol: "NIFTY",
            strike,
            type: "PE",
            lastPrice: Math.max(0.5, pePrice),
            bid: Math.max(0.5, pePrice - 1),
            ask: Math.max(0.5, pePrice + 1),
            delta: peDelta,
            ivRank: 50,
            openInterest: 10000,
            dte,
        });
    }
    
    // Test getStrikeByDelta
    const callDeltaTarget = 0.30;
    const putDeltaTarget = -0.30;
    const hedgeCallDelta = 0.10;
    const hedgePutDelta = -0.10;
    
    const ceStrikes = optionChain.filter(o => o.type === "CE").map(o => ({ strike: o.strike, delta: o.delta })).sort((a,b) => a.strike - b.strike);
    const peStrikes = optionChain.filter(o => o.type === "PE").map(o => ({ strike: o.strike, delta: o.delta })).sort((a,b) => a.strike - b.strike);
    
    console.log("\n--- CE Strikes (OTM) ---");
    const ceOtm = ceStrikes.filter(s => s.strike > spot);
    for (const s of ceOtm.slice(0, 10)) {
        console.log("Strike " + s.strike + ": delta=" + s.delta.toFixed(4));
    }
    
    console.log("\n--- PE Strikes (OTM) ---");
    const peOtm = peStrikes.filter(s => s.strike < spot).reverse();
    for (const s of peOtm.slice(0, 10)) {
        console.log("Strike " + s.strike + ": delta=" + s.delta.toFixed(4));
    }
    
    // Find short strikes
    let callStrike = null, putStrike = null;
    for (const s of ceOtm) {
        if (s.delta <= callDeltaTarget && s.delta > 0) { callStrike = s.strike; break; }
    }
    for (const s of peOtm) {
        if (s.delta >= putDeltaTarget && s.delta < 0) { putStrike = s.strike; break; }
    }
    
    console.log("\nShort Call Strike:", callStrike);
    console.log("Short Put Strike:", putStrike);
    
    if (callStrike && putStrike) {
        const callPremium = optionChain.find(o => o.strike === callStrike && o.type === "CE").lastPrice;
        const putPremium = optionChain.find(o => o.strike === putStrike && o.type === "PE").lastPrice;
        const totalCredit = callPremium + putPremium;
        
        console.log("Call Premium:", callPremium.toFixed(2));
        console.log("Put Premium:", putPremium.toFixed(2));
        console.log("Total Credit:", totalCredit.toFixed(2));
        
        // Find hedge strikes
        let hedgeCallStrike = null, hedgePutStrike = null;
        for (const s of ceOtm) {
            if (s.strike > callStrike && s.delta <= hedgeCallDelta && s.delta > 0) { hedgeCallStrike = s.strike; break; }
        }
        for (const s of peOtm) {
            if (s.strike < putStrike && s.delta >= hedgePutDelta && s.delta < 0) { hedgePutStrike = s.strike; break; }
        }
        
        console.log("Hedge Call Strike:", hedgeCallStrike);
        console.log("Hedge Put Strike:", hedgePutStrike);
        
        if (hedgeCallStrike && hedgePutStrike) {
            const hedgeCallPremium = optionChain.find(o => o.strike === hedgeCallStrike && o.type === "CE").lastPrice;
            const hedgePutPremium = optionChain.find(o => o.strike === hedgePutStrike && o.type === "PE").lastPrice;
            const hedgeCost = hedgeCallPremium + hedgePutPremium;
            const netCredit = totalCredit - hedgeCost;
            const width = callStrike - putStrike;
            const maxRisk = width - netCredit;
            const rr = maxRisk > 0 ? netCredit / maxRisk : 0;
            
            console.log("Hedge Call Premium:", hedgeCallPremium.toFixed(2));
            console.log("Hedge Put Premium:", hedgePutPremium.toFixed(2));
            console.log("Hedge Cost:", hedgeCost.toFixed(2));
            console.log("Net Credit:", netCredit.toFixed(2));
            console.log("Width:", width);
            console.log("Max Risk:", maxRisk.toFixed(2));
            console.log("R/R:", rr.toFixed(3));
            
            // Calculate POP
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
            
            const pop = calculatePOP(spot, callStrike, putStrike, dte, baseVol);
            const creditWidthRatio = netCredit / width;
            
            console.log("POP:", pop.toFixed(4));
            console.log("Credit/Width:", creditWidthRatio.toFixed(4));
            console.log("Min POP required: 0.65");
            console.log("Min Credit/Width required: 0.30");
            console.log("PASS POP:", pop >= 0.65);
            console.log("PASS Credit/Width:", creditWidthRatio >= 0.30);
        }
    }
}
