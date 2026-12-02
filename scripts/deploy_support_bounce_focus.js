const fs = require('fs');
const path = require('path');

// 1. Update Server.js to format supportBounces properly
const serverPath = path.join(__dirname, '../Server.js');
let serverContent = fs.readFileSync(serverPath, 'utf8');

const oldServerTarget = `        board.currentBreakouts = currentCalls;
        board.preBreakouts = preCalls;
        board.allBreakouts = allBreakoutCalls;
        board.activeCalls = currentCalls;
        board.supportBounces = bounces;`;

const newServerReplacement = `        const formatSupportCall = (s) => {
          return {
            id: \`SUPPORT-\${s.symbol}\`,
            symbol: s.symbol,
            action: 'BUY / ACCUMULATE',
            setup: 'SUPPORT_BOUNCE',
            patternName: s.supportType || s.patternName || 'Polarity Retest Support',
            stage: 'Support Re-accumulation Held',
            status: 'SUPPORT_BOUNCE',
            entryPrice: s.ltp,
            pivot: s.supportPrice,
            supportFloor: s.supportPrice,
            stopLoss: s.stopLoss,
            target1: s.target1,
            target2: s.target2,
            riskPct: s.riskPct || 4.5,
            ltp: s.ltp,
            volumeSurge: s.volumeSurge || 1.5,
            dayChange: s.dayChange || 0,
            timeframe: 'Daily / 1H Multi-TF',
            conviction: 'HIGH CONVICTION SUPPORT',
            catalyst: \`\${s.supportType} [Vol: \${s.volumeSurge || 2.0}x]\`,
            scannedAt: rawCalls.generatedAt || new Date().toISOString(),
            sessionDate: rawCalls.sessionDate || new Date().toISOString().slice(0, 10)
          };
        };

        const supportCalls = bounces.map(s => formatSupportCall(s));

        board.currentBreakouts = currentCalls;
        board.preBreakouts = preCalls;
        board.allBreakouts = allBreakoutCalls;
        board.activeCalls = supportCalls.length > 0 ? supportCalls : currentCalls;
        board.supportBounces = supportCalls;`;

if (serverContent.includes(oldServerTarget)) {
  serverContent = serverContent.replace(oldServerTarget, newServerReplacement);
  fs.writeFileSync(serverPath, serverContent, 'utf8');
  console.log('Successfully updated Server.js with formatted supportBounces!');
} else {
  console.log('Could not find target in Server.js');
}

// 2. Update public/js/scalping-app.js
const appPath = path.join(__dirname, '../public/js/scalping-app.js');
let appContent = fs.readFileSync(appPath, 'utf8');
const isCrlf = appContent.includes('\r\n');
if (isCrlf) appContent = appContent.replace(/\r\n/g, '\n');

// 2A. Add supportCalls memo
const memoTarget = `  const allBreakoutCalls = useMemo(() => {

    return boardData.allBreakouts || [...currentCalls, ...preCalls];

  }, [boardData.allBreakouts, currentCalls, preCalls]);`;

const memoReplacement = `  const allBreakoutCalls = useMemo(() => {
    return boardData.allBreakouts || [...currentCalls, ...preCalls];
  }, [boardData.allBreakouts, currentCalls, preCalls]);

  const supportCalls = useMemo(() => {
    return boardData.supportBounces || [];
  }, [boardData.supportBounces]);`;

if (appContent.includes(memoTarget)) {
  appContent = appContent.replace(memoTarget, memoReplacement);
  console.log('Successfully added supportCalls useMemo');
}

// 2B. Set default tab to 'SUPPORT'
const tabTarget = "const [breakoutTab, setBreakoutTab] = useState('ALL');";
const tabReplacement = "const [breakoutTab, setBreakoutTab] = useState('SUPPORT');";
if (appContent.includes(tabTarget)) {
  appContent = appContent.replace(tabTarget, tabReplacement);
  console.log("Successfully set default tab to 'SUPPORT'");
}

// 2C. Update filteredActiveCalls base
const filterBaseTarget = "let base = breakoutTab === 'CURRENT' ? currentCalls : breakoutTab === 'PRE' ? preCalls : allBreakoutCalls;";
const filterBaseReplacement = "let base = breakoutTab === 'SUPPORT' ? supportCalls : breakoutTab === 'CURRENT' ? currentCalls : breakoutTab === 'PRE' ? preCalls : [...supportCalls, ...allBreakoutCalls];";
if (appContent.includes(filterBaseTarget)) {
  appContent = appContent.replace(filterBaseTarget, filterBaseReplacement);
  console.log('Successfully updated filteredActiveCalls base');
}

// 2D. Add Support Bounce Tab Pill
const pillTarget = `  }, \`All (\${allBreakoutCalls.length})\`), /*#__PURE__*/React.createElement("button", {`;
const pillReplacement = `  }, \`All (\${allBreakoutCalls.length + supportCalls.length})\`), /*#__PURE__*/React.createElement("button", {
    className: \`filter-pill \${breakoutTab === 'SUPPORT' ? 'active' : ''}\`,
    onClick: () => setBreakoutTab('SUPPORT'),
    style: breakoutTab === 'SUPPORT' ? { background: '#0f172a', borderColor: '#0f172a', color: '#fff', fontWeight: 700 } : { fontWeight: 600 }
  }, \`🛡️ Support Bounces (\${supportCalls.length})\`), /*#__PURE__*/React.createElement("button", {`;

if (appContent.includes(pillTarget)) {
  appContent = appContent.replace(pillTarget, pillReplacement);
  console.log('Successfully added Support Bounces pill');
}

// 2E. Update Heading Title
const headingTarget = `breakoutTab === 'CURRENT' ? "\\u26A1 Actionable Current Breakouts (In Buy Pocket)" : breakoutTab === 'PRE' ? "\\uD83C\\uDFAF Pre-Breakout Watchlist for Tomorrow" : "\\uD83C\\uDFDB\\uFE0F Institutional Swing Opportunities for Tomorrow"`;
const headingReplacement = `breakoutTab === 'SUPPORT' ? "🛡️ High-Conviction Support Bounces (Re-accumulation Held)" : breakoutTab === 'CURRENT' ? "⚡ Actionable Current Breakouts (In Buy Pocket)" : breakoutTab === 'PRE' ? "🎯 Pre-Breakout Watchlist for Tomorrow" : "🏛️ Institutional Swing Opportunities for Tomorrow"`;

if (appContent.includes(headingTarget)) {
  appContent = appContent.replace(headingTarget, headingReplacement);
  console.log('Successfully updated Heading Title');
}

if (isCrlf) appContent = appContent.replace(/\n/g, '\r\n');
fs.writeFileSync(appPath, appContent, 'utf8');
console.log('Finished updating scalping-app.js');
