// scripts/patch_enable_trend_follow.js
const fs = require('fs');

// 1. Patch Server.js
let s = fs.readFileSync('Server.js', 'utf8');
const oldLine = "board.activeCalls = currentCalls.length > 0 ? currentCalls : (trendCalls.length > 0 ? trendCalls : supportCalls);";
const newLine = "board.activeCalls = [...trendCalls, ...currentCalls];";

if (s.includes(oldLine)) {
  s = s.replace(oldLine, newLine);
  fs.writeFileSync('Server.js', s, 'utf8');
  console.log('Server.js updated: board.activeCalls now includes all Trend Follow calls + Breakout calls.');
} else {
  console.log('Server.js target not found directly, checking...');
  s = s.replace(
    /board\.activeCalls = currentCalls\.length > 0 \? currentCalls : \(trendCalls\.length > 0 \? trendCalls : supportCalls\);/,
    newLine
  );
  fs.writeFileSync('Server.js', s, 'utf8');
  console.log('Server.js updated via regex.');
}

// 2. Patch public/js/scalping-app.js
let js = fs.readFileSync('public/js/scalping-app.js', 'utf8');
js = js.replace(
  "const [breakoutTab, setBreakoutTab] = useState('CURRENT');",
  "const [breakoutTab, setBreakoutTab] = useState('ALL');"
);
fs.writeFileSync('public/js/scalping-app.js', js, 'utf8');
console.log('scalping-app.js updated: default tab is now ALL (showing Trend Follow + Breakouts).');

// 3. Update cache-buster in public/scalping.html
let html = fs.readFileSync('public/scalping.html', 'utf8');
html = html.replace('20261109_v41_multi_confluence_champion', '20261109_v42_trend_follow_champion');
fs.writeFileSync('public/scalping.html', html, 'utf8');
console.log('scalping.html updated with cache-buster v42.');
