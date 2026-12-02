const fs = require('fs');

let code = fs.readFileSync('src/scalping-app.jsx', 'utf8');

// 1. Add primaryPct definition if missing
const targetPrimary = 'const primarySub = isMarketOpen ? niftySub : (hasGiftChg ? giftSub : niftySub);';
if (!code.includes('const primaryPct =')) {
  if (code.includes(targetPrimary)) {
    code = code.replace(targetPrimary, targetPrimary + '\n  const primaryPct = isMarketOpen ? niftyPct : (hasGiftChg ? giftPct : niftyPct);');
    console.log('Added primaryPct definition');
  } else {
    console.log('Warning: targetPrimary string not found');
  }
}

// 2. Find and replace primary topbar triangle
const p1 = 'className: "topbar-index-triangle",\n              style: { color: isPrimaryPos ? \'#10B981\' : \'#D64D4D\', fontSize: \'8px\' }\n            }, isPrimaryPos ? \'▲\' : \'▼\')';
const r1 = 'className: "topbar-index-triangle",\n              style: { display: "inline-flex", alignItems: "center" }\n            }, /*#__PURE__*/React.createElement(ArrowMeter, {\n              percent: Math.min(100, Math.max(10, Math.round(Math.abs(primaryPct != null ? primaryPct : (niftyPct || 0)) * 100))),\n              isDown: !isPrimaryPos,\n              color: isPrimaryPos ? "#10B981" : "#D64D4D",\n              id: "topbar-nifty",\n              size: 13\n            }))';

// 3. Find and replace bank topbar triangle
const p2 = 'className: "topbar-index-triangle",\n              style: { color: isBankPos ? \'#10B981\' : \'#D64D4D\', fontSize: \'8px\' }\n            }, isBankPos ? \'▲\' : \'▼\')';
const r2 = 'className: "topbar-index-triangle",\n              style: { display: "inline-flex", alignItems: "center" }\n            }, /*#__PURE__*/React.createElement(ArrowMeter, {\n              percent: Math.min(100, Math.max(10, Math.round(Math.abs(bankPct || 0) * 100))),\n              isDown: !isBankPos,\n              color: isBankPos ? "#10B981" : "#D64D4D",\n              id: "topbar-banknifty",\n              size: 13\n            }))';

if (code.includes(p1)) {
  code = code.replace(p1, r1);
  console.log('Successfully replaced primary triangle with ArrowMeter');
} else {
  console.log('p1 pattern not matched, checking with regex');
  code = code.replace(
    /className:\s*"topbar-index-triangle"[\s\S]*?isPrimaryPos\s*\?\s*'▲'\s*:\s*'▼'\s*\)/,
    r1
  );
  console.log('Regex replace primary executed');
}

if (code.includes(p2)) {
  code = code.replace(p2, r2);
  console.log('Successfully replaced bank triangle with ArrowMeter');
} else {
  console.log('p2 pattern not matched, checking with regex');
  code = code.replace(
    /className:\s*"topbar-index-triangle"[\s\S]*?isBankPos\s*\?\s*'▲'\s*:\s*'▼'\s*\)/,
    r2
  );
  console.log('Regex replace bank executed');
}

fs.writeFileSync('src/scalping-app.jsx', code, 'utf8');
console.log('Saved src/scalping-app.jsx');
