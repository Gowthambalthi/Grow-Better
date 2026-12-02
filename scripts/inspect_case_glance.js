const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

let idx = 0;
while ((idx = content.indexOf('case"glance":', idx)) !== -1) {
  console.log('=== CASE GLANCE ===');
  console.log(content.slice(idx, idx + 600));
  idx += 15;
}
