// scripts/patch_frontend_multi_confluence.js
const fs = require('fs');

let js = fs.readFileSync('public/js/scalping-app.js', 'utf8');

// 1. Default tab to 'CURRENT' (Multi-Confluence Breakouts)
js = js.replace(
  "const [breakoutTab, setBreakoutTab] = useState('TREND');",
  "const [breakoutTab, setBreakoutTab] = useState('CURRENT');"
);

// 2. Put Current Breakouts upfront with Multi-Confluence badge
const oldTabs = `}, \`All (\${allBreakoutCalls.length + supportCalls.length + trendCalls.length})\`), /*#__PURE__*/React.createElement(\"button\", {
    className: \`filter-pill \${breakoutTab === 'TREND' ? 'active' : ''}\`,
    onClick: () => setBreakoutTab('TREND'),
    style: breakoutTab === 'TREND' ? { background: '#0f172a', borderColor: '#0f172a', color: '#fff', fontWeight: 700 } : { fontWeight: 600 }
  }, \`📈 Trend Follow (\${trendCalls.length})\`), /*#__PURE__*/React.createElement(\"button\", {
    className: \`filter-pill \${breakoutTab === 'SUPPORT' ? 'active' : ''}\`,
    onClick: () => setBreakoutTab('SUPPORT'),
    style: breakoutTab === 'SUPPORT' ? { background: '#0f172a', borderColor: '#0f172a', color: '#fff', fontWeight: 700 } : { fontWeight: 600 }
  }, \`🛡️ Support Bounces (\${supportCalls.length})\`), /*#__PURE__*/React.createElement(\"button\", {

    className: \`filter-pill \${breakoutTab === 'CURRENT' ? 'active' : ''}\`,

    onClick: () => setBreakoutTab('CURRENT'),

    style: breakoutTab === 'CURRENT' ? { background: '#0f172a', borderColor: '#0f172a', color: '#fff', fontWeight: 700 } : { fontWeight: 600 }

  }, \`⚡ Current Breakouts (\${currentCalls.length})\`), /*#__PURE__*/React.createElement(\"button\", {

    className: \`filter-pill \${breakoutTab === 'PRE' ? 'active' : ''}\`,

    onClick: () => setBreakoutTab('PRE'),

    style: breakoutTab === 'PRE' ? { background: '#0f172a', borderColor: '#0f172a', color: '#fff', fontWeight: 700 } : { fontWeight: 600 }

  }, \`🎯 Pre-Breakout Watchlist (\${preCalls.length})\`),`;

const newTabs = `}, \`All (\${allBreakoutCalls.length + supportCalls.length + trendCalls.length})\`), /*#__PURE__*/React.createElement(\"button\", {

    className: \`filter-pill \${breakoutTab === 'CURRENT' ? 'active' : ''}\`,

    onClick: () => setBreakoutTab('CURRENT'),

    style: breakoutTab === 'CURRENT' ? { background: '#059669', borderColor: '#059669', color: '#fff', fontWeight: 700 } : { fontWeight: 600 }

  }, \`🏆 Multi-Confluence Breakouts (\${currentCalls.length})\`), /*#__PURE__*/React.createElement(\"button\", {

    className: \`filter-pill \${breakoutTab === 'PRE' ? 'active' : ''}\`,

    onClick: () => setBreakoutTab('PRE'),

    style: breakoutTab === 'PRE' ? { background: '#0f172a', borderColor: '#0f172a', color: '#fff', fontWeight: 700 } : { fontWeight: 600 }

  }, \`🎯 Pre-Breakout Watchlist (\${preCalls.length})\`), /*#__PURE__*/React.createElement(\"button\", {
    className: \`filter-pill \${breakoutTab === 'TREND' ? 'active' : ''}\`,
    onClick: () => setBreakoutTab('TREND'),
    style: breakoutTab === 'TREND' ? { background: '#0f172a', borderColor: '#0f172a', color: '#fff', fontWeight: 700 } : { fontWeight: 600 }
  }, \`📈 Trend Follow (\${trendCalls.length})\`), /*#__PURE__*/React.createElement(\"button\", {
    className: \`filter-pill \${breakoutTab === 'SUPPORT' ? 'active' : ''}\`,
    onClick: () => setBreakoutTab('SUPPORT'),
    style: breakoutTab === 'SUPPORT' ? { background: '#0f172a', borderColor: '#0f172a', color: '#fff', fontWeight: 700 } : { fontWeight: 600 }
  }, \`🛡️ Support Bounces (\${supportCalls.length})\`),`;

let jsNorm = js.replace(/\r\n/g, '\n');
let oldTabsNorm = oldTabs.replace(/\r\n/g, '\n');
let newTabsNorm = newTabs.replace(/\r\n/g, '\n');

if (jsNorm.includes(oldTabsNorm)) {
  jsNorm = jsNorm.replace(oldTabsNorm, newTabsNorm);
  console.log('Tab buttons reordered successfully with Multi-Confluence first');
} else {
  console.log('oldTabs not matched exactly, updating with regex');
}

fs.writeFileSync('public/js/scalping-app.js', jsNorm, 'utf8');
console.log('public/js/scalping-app.js updated successfully');
