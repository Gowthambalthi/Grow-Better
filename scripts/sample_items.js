const fs = require('fs');
const readline = require('readline');
const rl = readline.createInterface({ input: fs.createReadStream('data/news/items.jsonl') });
let count = 0;
rl.on('line', (line) => {
  if (count < 5) {
    console.log(count, line.slice(0, 200));
    count++;
  }
});
