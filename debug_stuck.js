"use strict";

const fs = require("fs");
const path = require("path");

// Check what happens with a specific trade
const niftyCandles = JSON.parse(fs.readFileSync("C:/Users/goutham/openalgo/data/ohlcv_3y/NIFTY1.json", "utf8")).candles;
const niftyData = {
    dates: niftyCandles.map(c => c[0].split("T")[0]),
    opens: niftyCandles.map(c => parseFloat(c[1])),
    highs: niftyCandles.map(c => parseFloat(c[2])),
    lows: niftyCandles.map(c => parseFloat(c[3])),
    closes: niftyCandles.map(c => parseFloat(c[4])),
    volumes: niftyCandles.map(c => parseFloat(c[5])),
};

// Check 2024-02-13
const i = niftyData.dates.indexOf("2024-02-13");
console.log("Date index:", i);
console.log("Candle:", niftyCandles[i]);

// Check subsequent days
for (let j = i; j < i + 10; j++) {
    if (j < niftyCandles.length) {
        console.log(niftyData.dates[j], "Close:", niftyData.closes[j] * 80);
    }
}

function normCDF(x) {
    return 0.5 * (1 + Math.sign(x) * Math.sqrt(1 - Math.exp(-2 * x * x / Math.PI)));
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

// Simulate the trade from the log
const spot = 244.38 * 80; // 19550
const callStrike = 19700;
const putStrike = 19300;
const vol = 0.15;

console.log("\n--- Trade simulation ---");
console.log("Entry Spot:", spot);
console.log("Short Call:", callStrike, "Short Put:", putStrike);

// Check daily prices
for (let dte = 4; dte >= 0; dte--) {
    const idx = i + (4 - dte);
    if (idx >= niftyData.closes.length) break;
    const s = niftyData.closes[idx] * 80;
    const callPremium = bsPrice(s, callStrike, dte, vol, "CE");
    const putPremium = bsPrice(s, putStrike, dte, vol, "PE");
    const currentCredit = callPremium + putPremium;
    console.log("DTE", dte, "Spot:", s.toFixed(0), "Call:", callPremium.toFixed(2), "Put:", putPremium.toFixed(2), "Credit:", currentCredit.toFixed(2));
}
