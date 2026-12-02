const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

// Find all A.get, A.post, or api paths
const calls = [];
const regex = /A\.(get|post|put|delete)\(([^)]+)\)/g;
let match;
while ((match = regex.exec(content)) !== null) {
  calls.push(match[0].slice(0, 100));
}
console.log('Dashboard calls:', calls);
