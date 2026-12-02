const fs = require('fs');
const lines = fs.readFileSync('Server.js', 'utf8').split('\n');
lines.forEach((l, i) => {
  if (/dividend|corporate-action|board-meeting|events|calendar/i.test(l) && !l.includes('style=')) {
    if (l.trim().length < 150) console.log(i + 1, l.trim());
  }
});
