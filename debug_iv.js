"use strict";

const fs = require("fs");

// Check actual NIFTY volatility over time
const niftyCandles = JSON.parse(fs.readFileSync("C:/Users/goutham/openalgo/data/ohlcv_3y/NIFTY1.json", "utf8")).candles;
const niftyData = {
    dates: niftyCandles.map(c => c[0].split("T")[0]),
    opens: niftyCandles.map(c => parseFloat(c[1])),
    highs: niftyCandles.map(c => parseFloat(c[2])),
    lows: niftyCandles.map(c => parseFloat(c[3])),
    closes: niftyCandles.map(c => parseFloat(c[4])),
    volumes: niftyCandles.map(c => parseFloat(c[5])),
};

function calculateRealizedVol(closes, period = 20) {
    const returns = [];
    for (let i = 1; i < closes.length; i++) {
        returns.push(Math.log(closes[i] / closes[i-1]));
    }
    const vol = Math.sqrt(returns.slice(-period).reduce((sum, r) => sum + r*r, 0) / period) * Math.sqrt(252);
    return vol * 100;
}

// Check yearly realized vol
const yearlyVol = {};
for (let i = 252; i < niftyData.closes.length; i++) {
    const date = niftyData.dates[i];
    const year = date.split("-")[0];
    if (!yearlyVol[year]) yearlyVol[year] = [];
    yearlyVol[year].push(niftyData.closes[i]);
}

console.log("Yearly Realized Volatility (%):");
for (const [year, closes] of Object.entries(yearlyVol)) {
    if (closes.length > 50) {
        const vol = calculateRealizedVol(closes, 252);
        console.log(year + ": " + vol.toFixed(2) + "%");
    }
}

// Check monthly
const monthlyVol = {};
for (let i = 20; i < niftyData.closes.length; i++) {
    const date = niftyData.dates[i];
    const month = date.substring(0, 7);
    if (!monthlyVol[month]) monthlyVol[month] = [];
    monthlyVol[month].push(niftyData.closes[i]);
}

console.log("\nMonthly Realized Vol 2025:");
for (const [month, closes] of Object.entries(monthlyVol).sort()) {
    if (month.startsWith("2025") && closes.length > 15) {
        const vol = calculateRealizedVol(closes, 20);
        console.log(month + ": " + vol.toFixed(2) + "%");
    }
}

console.log("\nMonthly Realized Vol 2023-2024:");
for (const [month, closes] of Object.entries(monthlyVol).sort()) {
    if ((month.startsWith("2023") || month.startsWith("2024")) && closes.length > 15) {
        const vol = calculateRealizedVol(closes, 20);
        console.log(month + ": " + vol.toFixed(2) + "%");
    }
}
