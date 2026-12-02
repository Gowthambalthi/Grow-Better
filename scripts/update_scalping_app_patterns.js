const fs = require('fs');
const path = require('path');

const targetPath = path.join(__dirname, '../public/js/scalping-app.js');
let s = fs.readFileSync(targetPath, 'utf8');

// Normalize CRLF to LF for reliable search/replace, then write back
const isCrlf = s.includes('\r\n');
if (isCrlf) s = s.replace(/\r\n/g, '\n');

// 1. Update filteredActiveCalls
const filterStart = "if (activeFilter === 'BREAKOUT' || activeFilter === 'CUP_AND_HANDLE') {";
const filterEnd = "return base;\n\n  }, [breakoutTab, currentCalls, preCalls, allBreakoutCalls, activeFilter]);";

const fIdx = s.indexOf(filterStart);
const fEndIdx = s.indexOf(filterEnd);

if (fIdx !== -1 && fEndIdx !== -1) {
  const newFilter = `if (activeFilter === 'BREAKOUT' || activeFilter === 'CUP_AND_HANDLE') {
      return base.filter(c => (c.setup || '').includes('CUP') || (c.patternName || '').includes('Cup'));
    } else if (activeFilter === 'DOUBLE_BOTTOM' || activeFilter === 'DOUBLE_BOTTOM_NECKLINE') {
      return base.filter(c => (c.setup || '').includes('DOUBLE_BOTTOM') || (c.patternName || '').includes('Bottom') || (c.patternName || '').includes('W-'));
    } else if (activeFilter === 'FALLING_WEDGE') {
      return base.filter(c => (c.setup || '').includes('WEDGE') || (c.patternName || '').includes('Wedge'));
    } else if (activeFilter === 'BULL_FLAG' || activeFilter === 'BULL_FLAG_PENNANT') {
      return base.filter(c => (c.setup || '').includes('FLAG') || (c.patternName || '').includes('Flag'));
    } else if (activeFilter === 'TRIANGLE' || activeFilter === 'ASCENDING_TRIANGLE') {
      return base.filter(c => (c.setup || '').includes('TRIANGLE') || (c.patternName || '').includes('Triangle'));
    } else if (activeFilter === 'SUPPORT' || activeFilter === 'SUPPORT_BOUNCE') {
      return base.filter(c => (c.setup || '').includes('SUPPORT') || (c.patternName || '').includes('Support') || (c.patternName || '').includes('Polarity'));
    }

    `;
  s = s.slice(0, fIdx) + newFilter + s.slice(fEndIdx);
  console.log('Successfully updated filteredActiveCalls!');
} else {
  console.log('Could not find filter indices:', { fIdx, fEndIdx });
}

// 2. Update filter pills
const pillStart = '}, "All Patterns"), /*#__PURE__*/React.createElement("button", {';
const pillEnd = '}, "\\uD83D\\uDCD0 Ascending Triangle"))), /*#__PURE__*/React.createElement("div", {';

const pIdx = s.indexOf(pillStart);
const pEndIdx = s.indexOf(pillEnd);

if (pIdx !== -1 && pEndIdx !== -1) {
  const newPills = `}, "All Patterns"), /*#__PURE__*/React.createElement("button", {
    className: \`filter-pill \${activeFilter === 'DOUBLE_BOTTOM' ? 'active' : ''}\`,
    onClick: () => setActiveFilter('DOUBLE_BOTTOM')
  }, "🔱 W-Bottom Neckline"), /*#__PURE__*/React.createElement("button", {
    className: \`filter-pill \${activeFilter === 'BREAKOUT' ? 'active' : ''}\`,
    onClick: () => setActiveFilter('BREAKOUT')
  }, "☕ Pure Cup & Handle"), /*#__PURE__*/React.createElement("button", {
    className: \`filter-pill \${activeFilter === 'FALLING_WEDGE' ? 'active' : ''}\`,
    onClick: () => setActiveFilter('FALLING_WEDGE')
  }, "📐 Falling Wedge"), /*#__PURE__*/React.createElement("button", {
    className: \`filter-pill \${activeFilter === 'BULL_FLAG' ? 'active' : ''}\`,
    onClick: () => setActiveFilter('BULL_FLAG')
  }, "🚩 Bull Flag"), /*#__PURE__*/React.createElement("button", {
    className: \`filter-pill \${activeFilter === 'TRIANGLE' ? 'active' : ''}\`,
    onClick: () => setActiveFilter('TRIANGLE')
  }, "📐 Ascending Triangle"))), /*#__PURE__*/React.createElement("div", {`;

  s = s.slice(0, pIdx) + pillStart.slice(0, 18) + newPills.slice(18) + s.slice(pEndIdx + pillEnd.length);
  console.log('Successfully updated filter pills!');
} else {
  console.log('Could not find pill indices:', { pIdx, pEndIdx });
}

if (isCrlf) s = s.replace(/\n/g, '\r\n');
fs.writeFileSync(targetPath, s, 'utf8');
