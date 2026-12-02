const fs = require('fs');
const code = fs.readFileSync('data/volumelens_dump/assets/OrderBlocks-D09uk4Io.js', 'utf8');

const classNames = new Set();
const matches = code.matchAll(/obk-[a-zA-Z0-9_-]+/g);
for (const m of matches) {
  classNames.add(m[0]);
}

console.log('Total obk classes:', classNames.size);
console.log(Array.from(classNames).sort());
