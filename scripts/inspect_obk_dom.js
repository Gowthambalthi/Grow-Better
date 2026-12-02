const fs = require('fs');
const code = fs.readFileSync('data/volumelens_dump/assets/OrderBlocks-D09uk4Io.js', 'utf8');

// Find snippets for key class names
const targets = [
  'obk-tile', 'obk-pboard', 'obk-idx-row', 'obk-th', 'obk-sym', 'obk-pc', 
  'obk-logo', 'obk-badge', 'obk-sc', 'obk-ptop', 'obk-rankline', 'obk-note',
  'obk-secpill', 'obk-tip', 'obk-tabs', 'obk-smcp', 'obk-cards', 'obk-flow',
  'obk-scroll', 'obk-layer', 'obk-pextra'
];

for (const t of targets) {
  let pos = 0;
  console.log(`\n=== ${t} ===`);
  while ((pos = code.indexOf(t, pos)) !== -1) {
    console.log(code.substring(Math.max(0, pos - 40), Math.min(code.length, pos + 100)));
    pos += t.length + 20;
    if (pos > code.indexOf(t) + 300) break; // just first 3
  }
}
