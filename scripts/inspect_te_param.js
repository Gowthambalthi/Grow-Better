const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

let idx = content.indexOf('te=(S,');
console.log(content.slice(idx, idx + 200));
