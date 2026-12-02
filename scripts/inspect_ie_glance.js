const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

let idx = 0;
while ((idx = content.indexOf('Market at a glance', idx)) !== -1) {
  console.log('=== AT GLANCE TEXT ===');
  console.log(content.slice(Math.max(0, idx - 500), idx + 100));
  idx += 20;
}
