"use strict";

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

const spot = 19500;
const dte = 4;
const vol = 0.15;

console.log("=== STRANGLE MATH ANALYSIS ===");
console.log("Spot:", spot, "DTE:", dte, "Vol:", vol);

console.log("\n--- Strangle combinations ---");
for (const shortDelta of [0.30, 0.25, 0.20, 0.15, 0.10]) {
    // Find call strike (OTM, delta closest to target)
    let callStrike = null;
    for (let s = Math.ceil(spot / 50) * 50; s <= 21000; s += 50) {
        const d = bsDelta(spot, s, dte, vol, "CE");
        if (d <= shortDelta && d > 0) { callStrike = s; break; }
    }
    
    // Find put strike (OTM, delta closest to target) - go DOWN from spot
    let putStrike = null;
    for (let s = Math.floor(spot / 50) * 50; s >= 18000; s -= 50) {
        const pd = bsDelta(spot, s, dte, vol, "PE");
        if (pd >= -shortDelta && pd < 0) { putStrike = s; break; }
    }
    
    if (!callStrike || !putStrike) {
        console.log("Short ?" + shortDelta + ": NO STRIKES FOUND");
        continue;
    }
    
    const callPremium = bsPrice(spot, callStrike, dte, vol, "CE");
    const putPremium = bsPrice(spot, putStrike, dte, vol, "PE");
    const totalCredit = callPremium + putPremium;
    
    console.log("Short ?" + shortDelta + ": Call " + callStrike + " (?" + bsDelta(spot, callStrike, dte, vol, "CE").toFixed(3) + " ?" + callPremium.toFixed(2) + ") Put " + putStrike + " (?" + bsDelta(spot, putStrike, dte, vol, "PE").toFixed(3) + " ?" + putPremium.toFixed(2) + ") | Total Credit: " + totalCredit.toFixed(2));
    
    for (const hedgeDelta of [0.10, 0.08, 0.05, 0.03]) {
        // Hedge call - further OTM
        let hedgeCallStrike = null;
        for (let s = callStrike + 50; s <= 21000; s += 50) {
            const d = bsDelta(spot, s, dte, vol, "CE");
            if (d <= hedgeDelta && d > 0) { hedgeCallStrike = s; break; }
        }
        
        // Hedge put - further OTM
        let hedgePutStrike = null;
        for (let s = putStrike - 50; s >= 18000; s -= 50) {
            const pd = bsDelta(spot, s, dte, vol, "PE");
            if (pd >= -hedgeDelta && pd < 0) { hedgePutStrike = s; break; }
        }
        
        if (!hedgeCallStrike || !hedgePutStrike) continue;
        if (hedgeCallStrike <= callStrike || hedgePutStrike >= putStrike) continue;
        
        const hedgeCallPremium = bsPrice(spot, hedgeCallStrike, dte, vol, "CE");
        const hedgePutPremium = bsPrice(spot, hedgePutStrike, dte, vol, "PE");
        const hedgeCost = hedgeCallPremium + hedgePutPremium;
        const netCredit = totalCredit - hedgeCost;
        const width = callStrike - putStrike;
        const maxRisk = width - netCredit;
        const rr = maxRisk > 0 ? netCredit / maxRisk : 0;
        
        console.log("  Hedge ?" + hedgeDelta + ": Call " + hedgeCallStrike + " Put " + hedgePutStrike + " | Hedge Cost: " + hedgeCost.toFixed(2) + " Net: " + netCredit.toFixed(2) + " Width: " + width + " Risk: " + maxRisk.toFixed(2) + " R/R: " + rr.toFixed(3));
    }
}
