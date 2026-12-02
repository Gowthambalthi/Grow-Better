const fs = require('fs');
let s = fs.readFileSync('Server.js', 'utf8');
const target = "patternName: b.pattern === 'CUP_AND_HANDLE' ? 'Pure Cup & Handle' : (b.pattern === 'ASCENDING_TRIANGLE' ? 'Ascending Triangle' : 'Institutional Breakout'),";
const repl = "patternName: b.patternName || (b.pattern === 'CUP_AND_HANDLE' ? 'Pure Cup & Handle' : (b.pattern === 'DOUBLE_BOTTOM_NECKLINE' ? 'W-Bottom Neckline' : (b.pattern === 'FALLING_WEDGE' ? 'Falling Wedge' : (b.pattern === 'BULL_FLAG_PENNANT' ? 'Bull Flag & Pennant' : (b.pattern === 'ASCENDING_TRIANGLE' ? 'Ascending Triangle' : 'Institutional Breakout'))))),";

if (s.includes(target)) {
  s = s.replace(target, repl);
  fs.writeFileSync('Server.js', s, 'utf8');
  console.log('Successfully updated Server.js patternName mapping');
} else {
  console.log('Target not found in Server.js');
}
