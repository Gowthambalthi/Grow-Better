"use strict";

const { FNOEngine } = require("./strategies/fno/engine");
const fs = require("fs");

// Load single day data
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

// Simulate the exact trade: 2024-02-13 BANKNIFTY
// From log: Entry spot 101980, Short Call 106000, Short Put 102900, NetCredit 1117.8, MaxRisk 1982.2

const spot = 101980;
const callStrike = 106000;
const putStrike = 102900;
const netCredit = 1117.8;

// Generate chain with 15% vol (what backtest uses at entry)
const volEntry = 0.15;
const dteEntry = 2; // From log DTE: 2

console.log("=== ENTRY (Chain with 15% vol) ===");
const callPremiumEntry = bsPrice(spot, callStrike, dteEntry, volEntry, "CE");
const putPremiumEntry = bsPrice(spot, putStrike, dteEntry, volEntry, "PE");
console.log("Call premium:", callPremiumEntry.toFixed(2));
console.log("Put premium:", putPremiumEntry.toFixed(2));
console.log("Total credit:", (callPremiumEntry + putPremiumEntry).toFixed(2));

// Now check management with 25% vol (what getImpliedVol returns for ivRank=50)
const volMgmt = 0.25; // 50/100*0.3 + 0.1 = 0.25
console.log("\n=== MANAGEMENT (with 25% vol) ===");
const callPremiumMgmt = bsPrice(spot, callStrike, dteEntry, volMgmt, "CE");
const putPremiumMgmt = bsPrice(spot, putStrike, dteEntry, volMgmt, "PE");
console.log("Call premium:", callPremiumMgmt.toFixed(2));
console.log("Put premium:", putPremiumMgmt.toFixed(2));
console.log("Total credit:", (callPremiumMgmt + putPremiumMgmt).toFixed(2));

// Now check next day spot: 101665, DTE=1
const nextSpot = 101665;
const dteNext = 1;

console.log("\n=== NEXT DAY (Spot: " + nextSpot + ", DTE: " + dteNext + ") ===");
const callPremiumNext = bsPrice(nextSpot, callStrike, dteNext, volMgmt, "CE");
const putPremiumNext = bsPrice(nextSpot, putStrike, dteNext, volMgmt, "PE");
console.log("Call premium:", callPremiumNext.toFixed(2));
console.log("Put premium:", putPremiumNext.toFixed(2));
const currentCredit = callPremiumNext + putPremiumNext;
console.log("Current credit:", currentCredit.toFixed(2));
console.log("PnL (management IV):", ((netCredit - currentCredit) * 9).toFixed(0)); // positionSize=9 from log

// Now with entry IV (15%) for next day
console.log("\n=== NEXT DAY with 15% vol ===");
const callPremiumNext15 = bsPrice(nextSpot, callStrike, dteNext, volEntry, "CE");
const putPremiumNext15 = bsPrice(nextSpot, putStrike, dteNext, volEntry, "PE");
console.log("Call premium:", callPremiumNext15.toFixed(2));
console.log("Put premium:", putPremiumNext15.toFixed(2));
const currentCredit15 = callPremiumNext15 + putPremiumNext15;
console.log("Current credit:", currentCredit15.toFixed(2));
console.log("PnL (entry IV):", ((netCredit - currentCredit15) * 9).toFixed(0));

// What IV gives the target?
// Profit target is 50% of netCredit = 558.9
// So currentCredit should be 1117.8 - 558.9 = 558.9
console.log("\n=== Target credit for 50% profit: " + (netCredit * 0.5).toFixed(2) + " ===");
console.log("With 25% vol, current credit: " + currentCredit.toFixed(2));
console.log("With 15% vol, current credit: " + currentCredit15.toFixed(2));
