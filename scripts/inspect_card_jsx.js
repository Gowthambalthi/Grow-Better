const fs = require('fs');
const lines = fs.readFileSync('src/scalping-app.jsx', 'utf8').split('\n');
console.log('Lines 4630-4735:');
lines.slice(4630, 4735).forEach((l, i) => console.log(4631 + i, l));
