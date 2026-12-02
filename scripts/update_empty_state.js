const fs = require('fs');

let code = fs.readFileSync('public/js/scalping-app.js', 'utf8');
const isCrlf = code.includes('\r\n');
if (isCrlf) code = code.replace(/\r\n/g, '\n');

const target = `    /*#__PURE__*/React.createElement("div", { style: { fontSize: '15px', fontWeight: 800, color: 'var(--text)', marginBottom: '8px' } },
      breakoutTab === 'CURRENT' ? "⚡ No stocks triggered into the buy pocket today" : "No setups found for this filter"
    ),
    /*#__PURE__*/React.createElement("div", { style: { fontSize: '12px', color: 'var(--text-muted)', maxWidth: '600px', margin: '0 auto 16px', lineHeight: 1.5 } },
      breakoutTab === 'CURRENT'
        ? \`Daily scan of 984 liquid NSE equities completed. 0 candidates closed inside the buy pocket today (Market Regime: Bullish). However, \${preCalls.length} high-conviction setups are coiling in the handle below pivot for tomorrow's open.\`
        : "Scanner executes daily across 984 liquid NSE equities."
    ),`;

const rep = `    /*#__PURE__*/React.createElement("div", { style: { fontSize: '15px', fontWeight: 800, color: 'var(--text)', marginBottom: '8px' } },
      breakoutTab === 'SUPPORT' ? "🛡️ 0 High-Conviction Support Bounces Passed Today" : breakoutTab === 'CURRENT' ? "⚡ No stocks triggered into the buy pocket today" : "No setups found for this filter"
    ),
    /*#__PURE__*/React.createElement("div", { style: { fontSize: '12px', color: 'var(--text-muted)', maxWidth: '600px', margin: '0 auto 16px', lineHeight: 1.5 } },
      breakoutTab === 'SUPPORT'
        ? \`Daily scan of 984 liquid NSE equities completed. 0 stocks satisfied all 6 strict institutional conditions (Volume Dry-Up on pullback + Rejection Wick + Structural Demand Floor + Volume Ignition). Inaccurate single-EMA bounces were strictly rejected.\`
        : breakoutTab === 'CURRENT'
        ? \`Daily scan of 984 liquid NSE equities completed. 0 candidates closed inside the buy pocket today (Market Regime: Bullish). However, \${preCalls.length} high-conviction setups are coiling below pivot for tomorrow's open.\`
        : "Scanner executes daily across 984 liquid NSE equities."
    ),
    (breakoutTab === 'SUPPORT' && (currentCalls.length > 0 || preCalls.length > 0)) && /*#__PURE__*/React.createElement("button", {
      onClick: () => setBreakoutTab(currentCalls.length > 0 ? 'CURRENT' : 'PRE'),
      style: {
        background: '#0f172a',
        color: '#ffffff',
        border: 'none',
        borderRadius: '6px',
        padding: '7px 16px',
        fontSize: '12px',
        fontWeight: 800,
        cursor: 'pointer',
        marginBottom: '12px'
      }
    }, currentCalls.length > 0 ? \`⚡ View Actionable Triggered Breakout (\${currentCalls.map(c => c.symbol).join(', ')}) →\` : \`🎯 View \${preCalls.length} Pre-Breakout Watchlist Setups →\`),`;

if (!code.includes(target)) {
  console.error('Target string not found in public/js/scalping-app.js');
  process.exit(1);
}

code = code.replace(target, rep);
if (isCrlf) code = code.replace(/\n/g, '\r\n');
fs.writeFileSync('public/js/scalping-app.js', code, 'utf8');
console.log('Successfully updated empty state with institutional messaging!');
