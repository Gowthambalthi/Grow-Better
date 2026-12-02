const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

let idx = content.indexOf('"/market/indices"');
console.log(content.slice(Math.max(0, idx - 300), Math.min(content.length, idx + 400)));
