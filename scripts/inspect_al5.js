const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

console.log(content.slice(0, 500));
