const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

let idx = 0;
while ((idx = content.indexOf('dashboard-stats', idx)) !== -1) {
  console.log(content.slice(Math.max(0, idx - 100), Math.min(content.length, idx + 300)));
  idx += 16;
}
