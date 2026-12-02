const fs = require('fs');
const src = fs.readFileSync('src/scalping-app.jsx', 'utf8').replace(/\r\n/g, '\n');
const lines = src.split('\n');

const start = lines.findIndex(l => l.includes('function TopNewsSquareBox'));
console.log('TopNewsSquareBox start line:', start + 1);
for (let i = start; i < start + 60; i++) {
  console.log((i+1) + ': ' + lines[i]);
}
