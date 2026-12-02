const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

let idx = content.lastIndexOf('Zs=', content.indexOf('te=(S,'));
console.log(content.slice(Math.max(0, idx - 100), idx + 200));
